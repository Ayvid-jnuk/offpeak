"""Version-pinned quotes, concurrent-safe booking capacity and one-time
booking validation (C01/C02/C03).

A quote snapshots the approved offer version, schedule and exact menu price
versions used for its arithmetic, then signs the canonical payload with a
server-side HMAC. Booking consumes the quote and slot capacity atomically.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.foundation import (
    BookingStatus, MenuItem, OfferApprovalStatus, OfferBooking, OfferQuote,
    OfferSchedule, OfferSlotCapacity, QuoteStatus,
)
from app.models.offer import Offer, OfferStatus
from app.models.user import User
from app.services import (
    authz_service, menu_service, offer_workflow_service, risk_service,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _money(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def _quote_hash_payload(
    *,
    offer_id: str,
    offer_version_id: str,
    schedule_id: str,
    diner_id: str,
    slot_date: date,
    subtotal_cents: int,
    discount_amount_cents: int,
    total_cents: int,
    currency: str,
    baseline_snapshot_json: str,
    offer_snapshot_json: str,
) -> str:
    return _canonical({
        "offer_id": offer_id,
        "offer_version_id": offer_version_id,
        "schedule_id": schedule_id,
        "diner_id": diner_id,
        "slot_date": slot_date.isoformat(),
        "subtotal_cents": subtotal_cents,
        "discount_amount_cents": discount_amount_cents,
        "total_cents": total_cents,
        "currency": currency,
        "baseline_snapshot_json": baseline_snapshot_json,
        "offer_snapshot_json": offer_snapshot_json,
    })


def compute_quote_hash(quote: OfferQuote) -> str:
    payload = _quote_hash_payload(
        offer_id=quote.offer_id,
        offer_version_id=quote.offer_version_id,
        schedule_id=quote.schedule_id,
        diner_id=quote.diner_id,
        slot_date=quote.slot_date,
        subtotal_cents=quote.subtotal_cents,
        discount_amount_cents=quote.discount_amount_cents,
        total_cents=quote.total_cents,
        currency=quote.currency,
        baseline_snapshot_json=quote.baseline_snapshot_json,
        offer_snapshot_json=quote.offer_snapshot_json,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def sign_quote_hash(quote_hash: str) -> str:
    return hmac.new(
        settings.QUOTE_SIGNING_SECRET.encode("utf-8"),
        quote_hash.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def quote_integrity_ok(quote: OfferQuote) -> bool:
    expected_hash = compute_quote_hash(quote)
    expected_sig = sign_quote_hash(expected_hash)
    return (
        hmac.compare_digest(quote.quote_hash or "", expected_hash)
        and hmac.compare_digest(quote.quote_signature or "", expected_sig)
    )


def serialize_quote(quote: OfferQuote) -> dict:
    return {
        "id": quote.id,
        "quote_ref": quote.quote_ref,
        "offer_id": quote.offer_id,
        "offer_version_id": quote.offer_version_id,
        "restaurant_id": quote.restaurant_id,
        "schedule_id": quote.schedule_id,
        "diner_id": quote.diner_id,
        "slot_date": quote.slot_date,
        "subtotal_cents": quote.subtotal_cents,
        "discount_amount_cents": quote.discount_amount_cents,
        "total_cents": quote.total_cents,
        "currency": quote.currency,
        "baseline_snapshot": json.loads(quote.baseline_snapshot_json),
        "offer_snapshot": json.loads(quote.offer_snapshot_json),
        "quote_hash": quote.quote_hash,
        "quote_signature": quote.quote_signature,
        "status": quote.status.value,
        "expires_at": quote.expires_at,
        "created_at": quote.created_at,
        "booked_at": quote.booked_at,
    }


def serialize_booking(booking: OfferBooking, replayed: bool = False) -> dict:
    return {
        "id": booking.id,
        "booking_ref": booking.booking_ref,
        "booking_code": booking.booking_code,
        "quote_id": booking.quote_id,
        "offer_id": booking.offer_id,
        "offer_version_id": booking.offer_version_id,
        "restaurant_id": booking.restaurant_id,
        "schedule_id": booking.schedule_id,
        "diner_id": booking.diner_id,
        "slot_date": booking.slot_date,
        "slot_start_at": booking.slot_start_at,
        "slot_end_at": booking.slot_end_at,
        "subtotal_cents": booking.subtotal_cents,
        "discount_amount_cents": booking.discount_amount_cents,
        "total_cents": booking.total_cents,
        "currency": booking.currency,
        "status": booking.status.value,
        "idempotency_key": booking.idempotency_key,
        "valid_until": booking.valid_until,
        "validated_at": booking.validated_at,
        "validated_by_user_id": booking.validated_by_user_id,
        "created_at": booking.created_at,
        "replayed": replayed,
    }


def create_quote(
    db: Session,
    *,
    offer_id: str,
    diner_id: str,
    slot_date: date,
    items: list[dict],
    schedule_id: str | None = None,
    at_utc: datetime | None = None,
    ttl_seconds: int | None = None,
) -> OfferQuote:
    now = _ensure_utc(at_utc or _utcnow())
    diner = db.get(User, diner_id)
    if diner is None:
        raise ValueError("Diner not found")
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise ValueError("Offer not found")
    version = offer_workflow_service.approved_version_for_offer(db, offer)
    if version is None:
        raise ValueError("Offer has no approved version to quote against")
    if offer.status not in (OfferStatus.ACTIVE, OfferStatus.SCHEDULED):
        raise ValueError("Offer is not active or scheduled")

    schedules = [
        s for s in offer_workflow_service.schedules_for_version(db, version.id)
        if s.is_active
    ]
    schedule = None
    if schedule_id is not None:
        schedule = next((s for s in schedules if s.id == schedule_id), None)
        if schedule is None:
            raise ValueError("Schedule not found for the approved offer version")
    else:
        if len(schedules) > 1:
            raise ValueError("schedule_id is required when the offer has multiple schedules")
        schedule = schedules[0] if schedules else None
    if schedule is None:
        raise ValueError("Offer has no active schedule")
    if not offer_workflow_service.schedule_matches_date(schedule, slot_date):
        raise ValueError("slot_date is outside this offer schedule")

    if not items:
        raise ValueError("At least one menu item is required to quote")
    eligible_ids = json.loads(version.eligible_item_ids_json or "[]")
    eligible_set = set(eligible_ids)

    snapshot_items = []
    subtotal_cents = 0
    eligible_subtotal_cents = 0
    for raw in items:
        item_id = raw["menu_item_id"]
        quantity = raw.get("quantity", 1)
        if not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("Item quantity must be a positive integer")
        item = db.get(MenuItem, item_id)
        if item is None or item.restaurant_id != offer.restaurant_id or not item.is_active:
            raise ValueError("Menu item is not available at this restaurant")
        if eligible_set and item_id not in eligible_set:
            raise ValueError(f"Menu item {item.name} is not eligible for this offer")
        price_version = menu_service.price_version_at(db, item_id, now)
        if price_version is None:
            raise ValueError(f"Menu item {item.name} has no active price version")
        line_total = price_version.price_cents * quantity
        snapshot_items.append({
            "menu_item_id": item.id,
            "name": item.name,
            "quantity": quantity,
            "unit_price_cents": price_version.price_cents,
            "price_version_id": price_version.id,
            "price_version_no": price_version.version_no,
            "currency": price_version.currency,
            "line_total_cents": line_total,
        })
        subtotal_cents += line_total
        if not eligible_set or item_id in eligible_set:
            eligible_subtotal_cents += line_total

    if subtotal_cents <= 0:
        raise ValueError("Quote subtotal must be positive")
    if subtotal_cents < version.min_purchase_cents:
        raise ValueError(
            f"Minimum purchase of {version.min_purchase_cents} paisa not met"
        )
    discount = _money(
        Decimal(eligible_subtotal_cents) * Decimal(version.discount_percent) / Decimal(100)
    )
    if version.discount_cap_cents is not None:
        discount = min(discount, version.discount_cap_cents)
    discount = max(0, min(discount, subtotal_cents))
    total_cents = subtotal_cents - discount
    if total_cents < 0:
        raise ValueError("Computed quote total cannot be negative")

    baseline_snapshot = {
        "currency": "NPR",
        "priced_at": now.isoformat(),
        "items": snapshot_items,
        "subtotal_cents": subtotal_cents,
        "eligible_subtotal_cents": eligible_subtotal_cents,
    }
    offer_snapshot = {
        "offer_id": offer.id,
        "offer_version_id": version.id,
        "version_no": version.version_no,
        "restaurant_id": offer.restaurant_id,
        "title": version.title,
        "discount_percent": version.discount_percent,
        "discount_type": version.discount_type,
        "discount_cap_cents": version.discount_cap_cents,
        "min_purchase_cents": version.min_purchase_cents,
        "baseline_price_source": version.baseline_price_source,
        "eligible_item_ids": eligible_ids,
        "stacking_policy": version.stacking_policy,
        "timezone": version.timezone,
        "schedule": {
            "id": schedule.id,
            "day_of_week": schedule.day_of_week,
            "start_time": schedule.start_time.isoformat(),
            "end_time": schedule.end_time.isoformat(),
            "valid_from": schedule.valid_from.isoformat(),
            "valid_to": schedule.valid_to.isoformat(),
            "timezone": schedule.timezone,
            "capacity_per_slot": schedule.capacity_per_slot,
            "booking_limit_per_diner": schedule.booking_limit_per_diner,
        },
        "terms": "Price snapshot is fixed at quote issuance; approved offer version is immutable.",
    }

    baseline_json = _canonical(baseline_snapshot)
    offer_json = _canonical(offer_snapshot)
    quote_hash = _quote_hash_payload(
        offer_id=offer.id,
        offer_version_id=version.id,
        schedule_id=schedule.id,
        diner_id=diner_id,
        slot_date=slot_date,
        subtotal_cents=subtotal_cents,
        discount_amount_cents=discount,
        total_cents=total_cents,
        currency="NPR",
        baseline_snapshot_json=baseline_json,
        offer_snapshot_json=offer_json,
    )
    quote_hash = hashlib.sha256(quote_hash.encode("utf-8")).hexdigest()
    quote_signature = sign_quote_hash(quote_hash)
    ttl = settings.QUOTE_TTL_SECONDS if ttl_seconds is None else ttl_seconds
    if ttl <= 0:
        raise ValueError("Quote TTL must be positive")
    quote = OfferQuote(
        quote_ref="Q-" + secrets.token_hex(8).upper(),
        offer_id=offer.id,
        offer_version_id=version.id,
        restaurant_id=offer.restaurant_id,
        schedule_id=schedule.id,
        diner_id=diner_id,
        slot_date=slot_date,
        subtotal_cents=subtotal_cents,
        discount_amount_cents=discount,
        total_cents=total_cents,
        currency="NPR",
        baseline_snapshot_json=baseline_json,
        offer_snapshot_json=offer_json,
        quote_hash=quote_hash,
        quote_signature=quote_signature,
        status=QuoteStatus.ACTIVE,
        expires_at=now + timedelta(seconds=ttl),
    )
    db.add(quote)
    db.flush()
    authz_service.record_audit(
        db,
        actor=diner,
        action="QUOTE_CREATED",
        target_type="offer_quote",
        target_id=quote.id,
        restaurant_id=offer.restaurant_id,
        metadata={
            "offer_id": offer.id,
            "offer_version_id": version.id,
            "slot_date": slot_date.isoformat(),
            "subtotal_cents": subtotal_cents,
            "discount_amount_cents": discount,
            "total_cents": total_cents,
            "expires_at": quote.expires_at.isoformat(),
        },
        actor_role=authz_service.DINER,
    )
    db.commit()
    db.refresh(quote)
    return quote


def _reserve_capacity(
    db: Session, schedule: OfferSchedule, slot_date: date
) -> OfferSlotCapacity:
    cap = (
        db.query(OfferSlotCapacity)
        .filter(
            OfferSlotCapacity.schedule_id == schedule.id,
            OfferSlotCapacity.slot_date == slot_date,
        )
        .first()
    )
    if cap is None:
        try:
            with db.begin_nested():
                cap = OfferSlotCapacity(
                    id=str(uuid.uuid4()),
                    schedule_id=schedule.id,
                    offer_id=schedule.offer_id,
                    slot_date=slot_date,
                    capacity=schedule.capacity_per_slot,
                    booked_count=0,
                )
                db.add(cap)
                db.flush()
        except IntegrityError:
            cap = (
                db.query(OfferSlotCapacity)
                .filter(
                    OfferSlotCapacity.schedule_id == schedule.id,
                    OfferSlotCapacity.slot_date == slot_date,
                )
                .first()
            )
            if cap is None:
                raise ValueError("Could not allocate slot capacity")
    result = db.execute(
        update(OfferSlotCapacity)
        .where(
            OfferSlotCapacity.id == cap.id,
            OfferSlotCapacity.booked_count < OfferSlotCapacity.capacity,
        )
        .values(booked_count=OfferSlotCapacity.booked_count + 1)
    )
    if result.rowcount != 1:
        raise ValueError("Slot capacity exhausted")
    return cap


def book_quote(
    db: Session,
    *,
    quote_id: str,
    diner_id: str,
    idempotency_key: str | None = None,
    at_utc: datetime | None = None,
) -> tuple[OfferBooking, bool]:
    quote = db.get(OfferQuote, quote_id)
    if quote is None:
        raise ValueError("Quote not found")
    if quote.diner_id != diner_id:
        raise PermissionError("Quote belongs to another diner")
    if not quote_integrity_ok(quote):
        raise ValueError("Quote integrity check failed")

    existing = (
        db.query(OfferBooking).filter(OfferBooking.quote_id == quote.id).first()
    )
    if quote.status == QuoteStatus.BOOKED or existing is not None:
        if existing is not None and idempotency_key and existing.idempotency_key == idempotency_key:
            return existing, True
        raise ValueError("Quote has already been booked")
    if quote.status == QuoteStatus.EXPIRED:
        raise ValueError("Quote has expired")
    if quote.status != QuoteStatus.ACTIVE:
        raise ValueError("Quote is not active")

    now = _ensure_utc(at_utc or _utcnow())
    if now >= _ensure_utc(quote.expires_at):
        quote.status = QuoteStatus.EXPIRED
        db.commit()
        raise ValueError("Quote has expired")

    if idempotency_key:
        key_owner = (
            db.query(OfferBooking)
            .filter(OfferBooking.idempotency_key == idempotency_key)
            .first()
        )
        if key_owner is not None and key_owner.quote_id != quote.id:
            raise ValueError("Idempotency key has already been used for another booking")

    offer = db.get(Offer, quote.offer_id)
    if offer is None:
        raise ValueError("Offer not found")
    version = offer_workflow_service.approved_version_for_offer(db, offer)
    if version is None or version.id != quote.offer_version_id:
        raise ValueError("Approved offer version changed; quote can no longer be booked")
    if offer.current_version_id != quote.offer_version_id:
        raise ValueError("Quote references a superseded offer version")
    if offer.status not in (OfferStatus.ACTIVE, OfferStatus.SCHEDULED):
        raise ValueError("Offer is no longer active")
    schedule = db.get(OfferSchedule, quote.schedule_id)
    if schedule is None or schedule.offer_version_id != version.id:
        raise ValueError("Quote schedule is no longer valid")
    if not offer_workflow_service.schedule_matches_date(schedule, quote.slot_date):
        raise ValueError("Quote slot is outside the approved schedule")

    prior_count = (
        db.query(func.count(OfferBooking.id))
        .filter(
            OfferBooking.offer_id == quote.offer_id,
            OfferBooking.diner_id == diner_id,
            OfferBooking.slot_date == quote.slot_date,
            OfferBooking.status.in_([BookingStatus.BOOKED, BookingStatus.VALIDATED]),
        )
        .scalar()
        or 0
    )
    if prior_count >= schedule.booking_limit_per_diner:
        raise ValueError("Booking limit reached for this diner and slot")

    try:
        _reserve_capacity(db, schedule, quote.slot_date)
        consumed = db.execute(
            update(OfferQuote)
            .where(
                OfferQuote.id == quote.id,
                OfferQuote.status == QuoteStatus.ACTIVE,
            )
            .values(status=QuoteStatus.BOOKED, booked_at=now)
        )
        if consumed.rowcount != 1:
            db.rollback()
            raise ValueError("Quote has already been consumed")

        slot_start, slot_end = offer_workflow_service.slot_bounds_utc(
            schedule, quote.slot_date
        )
        booking = OfferBooking(
            booking_ref="BR-" + secrets.token_hex(8).upper(),
            booking_code="OPBK-" + secrets.token_hex(4).upper(),
            quote_id=quote.id,
            offer_id=quote.offer_id,
            offer_version_id=quote.offer_version_id,
            restaurant_id=quote.restaurant_id,
            schedule_id=quote.schedule_id,
            diner_id=diner_id,
            slot_date=quote.slot_date,
            slot_start_at=slot_start,
            slot_end_at=slot_end,
            subtotal_cents=quote.subtotal_cents,
            discount_amount_cents=quote.discount_amount_cents,
            total_cents=quote.total_cents,
            currency=quote.currency,
            status=BookingStatus.BOOKED,
            idempotency_key=idempotency_key,
            valid_until=slot_end,
        )
        db.add(booking)
        db.flush()
        diner = db.get(User, diner_id)
        authz_service.record_audit(
            db,
            actor=diner,
            action="BOOKING_CREATED",
            target_type="offer_booking",
            target_id=booking.id,
            restaurant_id=booking.restaurant_id,
            metadata={
                "quote_id": quote.id,
                "offer_id": booking.offer_id,
                "slot_date": booking.slot_date.isoformat(),
                "total_cents": booking.total_cents,
                "valid_until": booking.valid_until.isoformat(),
            },
            actor_role=authz_service.DINER,
        )
        db.commit()
        db.expire(quote)
        db.refresh(booking)
        return booking, False
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("Booking conflict; please retry") from exc
    except ValueError:
        if db.new or db.dirty or db.deleted:
            db.rollback()
        raise


def verify_booking_for_validation(
    db: Session,
    *,
    booking_code: str,
    actor: User,
    restaurant_id: str,
    at_utc: datetime | None = None,
) -> OfferBooking:
    """One-time booking validation. Replay and expired bookings are denied."""
    authz_service.ensure_permission(db, actor, "bookings:validate", restaurant_id)
    booking = (
        db.query(OfferBooking)
        .filter(OfferBooking.booking_code == booking_code)
        .first()
    )
    if booking is None:
        raise ValueError("Booking not found")
    if booking.restaurant_id != restaurant_id:
        raise PermissionError("Booking does not belong to your restaurant")
    if booking.status == BookingStatus.VALIDATED:
        risk_service.record_attempt_signal(
            db,
            rule_code="BOOKING_VALIDATION_REPLAY",
            actor=actor,
            restaurant_id=restaurant_id,
            source_type="booking_validation",
            source_id=booking.id,
            diner_id=booking.diner_id,
            evidence={
                "booking_id": booking.id,
                "booking_ref": booking.booking_ref,
                "restaurant_id": restaurant_id,
                "attempted_by_user_id": actor.id,
                "note": "Replay denied deterministically; original validation retained.",
            },
            commit=True,
        )
        raise ValueError("Booking has already been validated")
    if booking.status == BookingStatus.EXPIRED:
        raise ValueError("Booking has expired")
    if booking.status == BookingStatus.CANCELLED:
        raise ValueError("Booking was cancelled")
    if booking.status != BookingStatus.BOOKED:
        raise ValueError("Booking is not in a validatable state")

    now = _ensure_utc(at_utc or _utcnow())
    if now > _ensure_utc(booking.valid_until):
        booking.status = BookingStatus.EXPIRED
        db.commit()
        raise ValueError("Booking has expired")

    result = db.execute(
        update(OfferBooking)
        .where(
            OfferBooking.id == booking.id,
            OfferBooking.status == BookingStatus.BOOKED,
        )
        .values(
            status=BookingStatus.VALIDATED,
            validated_at=now,
            validated_by_user_id=actor.id,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        raise ValueError("Booking has already been validated")
    authz_service.record_audit(
        db,
        actor=actor,
        action="BOOKING_VALIDATED",
        target_type="offer_booking",
        target_id=booking.id,
        restaurant_id=booking.restaurant_id,
        metadata={
            "booking_ref": booking.booking_ref,
            "offer_id": booking.offer_id,
            "slot_date": booking.slot_date.isoformat(),
        },
    )
    db.commit()
    db.expire(booking)
    db.refresh(booking)
    return booking
