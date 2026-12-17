"""Versioned offer editor, schedules and owner approval workflow (C02).

Lifecycle: DRAFT -> SIMULATED (submitted/pending approval) -> APPROVED ->
SCHEDULED/ACTIVE. Published versions are immutable; editing an approved
offer creates a new draft version. Only the merchant owner (not staff) can
approve. Capacity lives in per-schedule slot counters consumed atomically by
the booking service.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models.foundation import (
    MenuItem, OfferApprovalStatus, OfferChangeAudit, OfferSchedule, OfferVersion,
)
from app.models.offer import Offer, OfferStatus
from app.models.user import User
from app.services import authz_service


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _validate_timezone(tz: str) -> str:
    if not tz:
        raise ValueError("timezone is required")
    try:
        ZoneInfo(tz)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Invalid timezone: {tz}") from exc
    return tz


def _normalize_schedule(raw: dict, fallback_tz: str) -> dict:
    start = raw.get("start_time")
    end = raw.get("end_time")
    valid_from = raw.get("valid_from")
    valid_to = raw.get("valid_to")
    if not isinstance(start, time) or not isinstance(end, time):
        raise ValueError("Schedule start_time and end_time are required")
    if not isinstance(valid_from, date) or not isinstance(valid_to, date):
        raise ValueError("Schedule valid_from and valid_to are required")
    if end <= start:
        raise ValueError("Schedule end_time must be after start_time")
    if valid_to < valid_from:
        raise ValueError("Schedule valid_to must be on or after valid_from")
    day = raw.get("day_of_week")
    if day is not None and (not isinstance(day, int) or day < 0 or day > 6):
        raise ValueError("day_of_week must be 0 (Mon) .. 6 (Sun) or null for daily")
    capacity = raw.get("capacity_per_slot")
    if not isinstance(capacity, int) or capacity <= 0:
        raise ValueError("capacity_per_slot must be a positive integer")
    limit = raw.get("booking_limit_per_diner", 1)
    if not isinstance(limit, int) or limit <= 0:
        raise ValueError("booking_limit_per_diner must be a positive integer")
    tz = _validate_timezone(raw.get("timezone") or fallback_tz)
    return {
        "day_of_week": day,
        "start_time": start,
        "end_time": end,
        "valid_from": valid_from,
        "valid_to": valid_to,
        "capacity_per_slot": capacity,
        "booking_limit_per_diner": limit,
        "timezone": tz,
        "is_active": bool(raw.get("is_active", True)),
    }


def _validate_eligible_items(db: Session, restaurant_id: str, ids: list[str]) -> list[str]:
    if len(set(ids)) != len(ids):
        raise ValueError("eligible_item_ids contains duplicates")
    for item_id in ids:
        item = db.get(MenuItem, item_id)
        if item is None or item.restaurant_id != restaurant_id:
            raise ValueError(f"Eligible menu item {item_id} does not belong to this restaurant")
    return ids


def latest_version(db: Session, offer_id: str) -> OfferVersion | None:
    return (
        db.query(OfferVersion)
        .filter(OfferVersion.offer_id == offer_id)
        .order_by(OfferVersion.version_no.desc())
        .first()
    )


def schedules_for_version(db: Session, version_id: str) -> list[OfferSchedule]:
    return (
        db.query(OfferSchedule)
        .filter(OfferSchedule.offer_version_id == version_id)
        .order_by(OfferSchedule.id)
        .all()
    )


def _content_hash(version: OfferVersion, schedules: list[OfferSchedule]) -> str:
    payload = {
        "offer_id": version.offer_id,
        "version_no": version.version_no,
        "title": version.title,
        "description": version.description,
        "discount_percent": version.discount_percent,
        "discount_type": version.discount_type,
        "discount_cap_cents": version.discount_cap_cents,
        "min_purchase_cents": version.min_purchase_cents,
        "baseline_price_source": version.baseline_price_source,
        "eligible_item_ids": json.loads(version.eligible_item_ids_json or "[]"),
        "stacking_policy": version.stacking_policy,
        "timezone": version.timezone,
        "schedules": [
            {
                "day_of_week": s.day_of_week,
                "start_time": s.start_time.isoformat(),
                "end_time": s.end_time.isoformat(),
                "valid_from": s.valid_from.isoformat(),
                "valid_to": s.valid_to.isoformat(),
                "timezone": s.timezone,
                "capacity_per_slot": s.capacity_per_slot,
                "booking_limit_per_diner": s.booking_limit_per_diner,
            }
            for s in sorted(schedules, key=lambda x: (x.valid_from, x.start_time.isoformat(), x.day_of_week or -1))
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def _create_schedule_rows(
    db: Session,
    offer: Offer,
    version: OfferVersion,
    normalized: list[dict],
) -> list[OfferSchedule]:
    rows = []
    for s in normalized:
        row = OfferSchedule(
            offer_id=offer.id,
            offer_version_id=version.id,
            restaurant_id=offer.restaurant_id,
            **s,
        )
        db.add(row)
        rows.append(row)
    db.flush()
    return rows


def _audit_change(
    db: Session,
    *,
    actor: User,
    offer: Offer,
    version: OfferVersion | None,
    action: str,
    before: dict | None,
    after: dict | None,
) -> None:
    db.add(OfferChangeAudit(
        offer_id=offer.id,
        offer_version_id=version.id if version else None,
        restaurant_id=offer.restaurant_id,
        actor_user_id=actor.id,
        action=action,
        before_json=json.dumps(before, sort_keys=True, default=str) if before is not None else None,
        after_json=json.dumps(after, sort_keys=True, default=str) if after is not None else None,
    ))
    authz_service.record_audit(
        db,
        actor=actor,
        action=f"OFFER_{action}",
        target_type="offer",
        target_id=offer.id,
        restaurant_id=offer.restaurant_id,
        metadata={"version_id": version.id if version else None, "action": action},
    )


def _version_snapshot(version: OfferVersion, schedules: list[OfferSchedule]) -> dict:
    return {
        "version_no": version.version_no,
        "title": version.title,
        "description": version.description,
        "discount_percent": version.discount_percent,
        "discount_type": version.discount_type,
        "discount_cap_cents": version.discount_cap_cents,
        "min_purchase_cents": version.min_purchase_cents,
        "eligible_item_ids": json.loads(version.eligible_item_ids_json or "[]"),
        "stacking_policy": version.stacking_policy,
        "timezone": version.timezone,
        "approval_status": version.approval_status.value if hasattr(version.approval_status, "value") else version.approval_status,
        "schedules": [
            {
                "day_of_week": s.day_of_week,
                "start_time": s.start_time.isoformat(),
                "end_time": s.end_time.isoformat(),
                "valid_from": s.valid_from.isoformat(),
                "valid_to": s.valid_to.isoformat(),
                "timezone": s.timezone,
                "capacity_per_slot": s.capacity_per_slot,
                "booking_limit_per_diner": s.booking_limit_per_diner,
            }
            for s in schedules
        ],
    }


def serialize_version(db: Session, version: OfferVersion) -> dict:
    schedules = schedules_for_version(db, version.id)
    return {
        "id": version.id,
        "offer_id": version.offer_id,
        "restaurant_id": version.restaurant_id,
        "version_no": version.version_no,
        "title": version.title,
        "description": version.description,
        "discount_percent": version.discount_percent,
        "discount_type": version.discount_type,
        "discount_cap_cents": version.discount_cap_cents,
        "min_purchase_cents": version.min_purchase_cents,
        "baseline_price_source": version.baseline_price_source,
        "eligible_item_ids": json.loads(version.eligible_item_ids_json or "[]"),
        "stacking_policy": version.stacking_policy,
        "timezone": version.timezone,
        "approval_status": version.approval_status.value,
        "content_hash": version.content_hash,
        "created_by_user_id": version.created_by_user_id,
        "approved_by_user_id": version.approved_by_user_id,
        "approved_at": version.approved_at,
        "created_at": version.created_at,
        "schedules": schedules,
    }


def create_offer_draft(
    db: Session, restaurant_id: str, actor: User, data: dict
) -> Offer:
    authz_service.ensure_permission(db, actor, "offers:write", restaurant_id)
    discount = data.get("discount_percent")
    if not isinstance(discount, int) or discount <= 0 or discount > 100:
        raise ValueError("discount_percent must be between 1 and 100")
    if data.get("discount_type", "PERCENT") != "PERCENT":
        raise ValueError("Only PERCENT discount_type is supported")
    if data.get("discount_cap_cents") is not None and data["discount_cap_cents"] <= 0:
        raise ValueError("discount_cap_cents must be positive when supplied")
    if data.get("min_purchase_cents", 0) < 0:
        raise ValueError("min_purchase_cents cannot be negative")
    tz = _validate_timezone(data.get("timezone") or "Asia/Kathmandu")
    raw_schedules = data.get("schedules") or []
    if not raw_schedules:
        raise ValueError("At least one schedule is required")
    normalized = [_normalize_schedule(s, tz) for s in raw_schedules]
    eligible = _validate_eligible_items(
        db, restaurant_id, list(data.get("eligible_item_ids") or [])
    )

    first = normalized[0]
    offer = Offer(
        restaurant_id=restaurant_id,
        title=data["title"],
        description=data.get("description"),
        discount_percent=discount,
        start_date=first["valid_from"],
        end_date=first["valid_to"],
        start_time=first["start_time"],
        end_time=first["end_time"],
        max_redemptions=first["capacity_per_slot"],
        redemptions_used=0,
        timezone=tz,
        status=OfferStatus.DRAFT,
    )
    db.add(offer)
    db.flush()

    version = OfferVersion(
        offer_id=offer.id,
        restaurant_id=restaurant_id,
        version_no=1,
        title=data["title"],
        description=data.get("description"),
        discount_percent=discount,
        discount_type=data.get("discount_type", "PERCENT"),
        discount_cap_cents=data.get("discount_cap_cents"),
        min_purchase_cents=data.get("min_purchase_cents", 0),
        baseline_price_source=data.get("baseline_price_source", "MENU_PRICE_VERSION"),
        eligible_item_ids_json=json.dumps(eligible),
        stacking_policy=data.get("stacking_policy", "NO_STACKING"),
        timezone=tz,
        approval_status=OfferApprovalStatus.DRAFT,
        created_by_user_id=actor.id,
    )
    db.add(version)
    db.flush()
    schedules = _create_schedule_rows(db, offer, version, normalized)
    _audit_change(
        db,
        actor=actor,
        offer=offer,
        version=version,
        action="CREATED",
        before=None,
        after=_version_snapshot(version, schedules),
    )
    db.commit()
    db.refresh(offer)
    return offer


def _apply_fields(version: OfferVersion, data: dict) -> None:
    if data.get("title") is not None:
        title = data["title"].strip()
        if not title:
            raise ValueError("title cannot be empty")
        version.title = title
    if data.get("description") is not None:
        version.description = data["description"]
    if data.get("discount_percent") is not None:
        discount = data["discount_percent"]
        if discount <= 0 or discount > 100:
            raise ValueError("discount_percent must be between 1 and 100")
        version.discount_percent = discount
    if data.get("discount_type") is not None:
        if data["discount_type"] != "PERCENT":
            raise ValueError("Only PERCENT discount_type is supported")
        version.discount_type = data["discount_type"]
    if "discount_cap_cents" in data and data.get("discount_cap_cents") is not None:
        if data["discount_cap_cents"] <= 0:
            raise ValueError("discount_cap_cents must be positive")
        version.discount_cap_cents = data["discount_cap_cents"]
    if data.get("min_purchase_cents") is not None:
        if data["min_purchase_cents"] < 0:
            raise ValueError("min_purchase_cents cannot be negative")
        version.min_purchase_cents = data["min_purchase_cents"]
    if data.get("baseline_price_source") is not None:
        version.baseline_price_source = data["baseline_price_source"]
    if data.get("eligible_item_ids") is not None:
        version.eligible_item_ids_json = json.dumps(list(data["eligible_item_ids"]))
    if data.get("stacking_policy") is not None:
        version.stacking_policy = data["stacking_policy"]
    if data.get("timezone") is not None:
        version.timezone = _validate_timezone(data["timezone"])


def update_offer_draft(
    db: Session, offer: Offer, actor: User, data: dict
) -> OfferVersion:
    authz_service.ensure_permission(db, actor, "offers:write", offer.restaurant_id)
    latest = latest_version(db, offer.id)
    if latest is None:
        raise ValueError("Offer has no version to update")
    if data.get("eligible_item_ids") is not None:
        data = dict(data)
        data["eligible_item_ids"] = _validate_eligible_items(
            db, offer.restaurant_id, list(data["eligible_item_ids"])
        )
    tz = data.get("timezone") or latest.timezone
    normalized_schedules = None
    if data.get("schedules") is not None:
        if not data["schedules"]:
            raise ValueError("At least one schedule is required")
        normalized_schedules = [_normalize_schedule(s, tz) for s in data["schedules"]]

    can_edit_in_place = latest.approval_status in (
        OfferApprovalStatus.DRAFT,
        OfferApprovalStatus.REJECTED,
    )
    before_schedules = schedules_for_version(db, latest.id)
    before = _version_snapshot(latest, before_schedules)

    if can_edit_in_place:
        version = latest
        _apply_fields(version, data)
        if normalized_schedules is not None:
            for row in before_schedules:
                db.delete(row)
            db.flush()
            schedules = _create_schedule_rows(db, offer, version, normalized_schedules)
        else:
            schedules = before_schedules
        action = "UPDATED"
    else:
        # Published/pending versions stay immutable; fork a new draft version.
        version = OfferVersion(
            offer_id=offer.id,
            restaurant_id=offer.restaurant_id,
            version_no=latest.version_no + 1,
            title=latest.title,
            description=latest.description,
            discount_percent=latest.discount_percent,
            discount_type=latest.discount_type,
            discount_cap_cents=latest.discount_cap_cents,
            min_purchase_cents=latest.min_purchase_cents,
            baseline_price_source=latest.baseline_price_source,
            eligible_item_ids_json=latest.eligible_item_ids_json,
            stacking_policy=latest.stacking_policy,
            timezone=latest.timezone,
            approval_status=OfferApprovalStatus.DRAFT,
            content_hash=None,
            created_by_user_id=actor.id,
        )
        db.add(version)
        db.flush()
        _apply_fields(version, data)
        if normalized_schedules is not None:
            schedules = _create_schedule_rows(db, offer, version, normalized_schedules)
        else:
            copied = []
            for s in before_schedules:
                row = OfferSchedule(
                    offer_id=offer.id,
                    offer_version_id=version.id,
                    restaurant_id=offer.restaurant_id,
                    day_of_week=s.day_of_week,
                    start_time=s.start_time,
                    end_time=s.end_time,
                    valid_from=s.valid_from,
                    valid_to=s.valid_to,
                    timezone=s.timezone,
                    capacity_per_slot=s.capacity_per_slot,
                    booking_limit_per_diner=s.booking_limit_per_diner,
                    is_active=s.is_active,
                )
                db.add(row)
                copied.append(row)
            db.flush()
            schedules = copied
        action = "VERSION_CREATED"

    # Keep legacy Offer columns aligned while still a draft.
    if offer.status in (OfferStatus.DRAFT, OfferStatus.SIMULATED) and schedules:
        first = schedules[0]
        offer.title = version.title
        offer.description = version.description
        offer.discount_percent = version.discount_percent
        offer.start_date = first.valid_from
        offer.end_date = first.valid_to
        offer.start_time = first.start_time
        offer.end_time = first.end_time
        offer.max_redemptions = first.capacity_per_slot
    offer.timezone = version.timezone
    _audit_change(
        db,
        actor=actor,
        offer=offer,
        version=version,
        action=action,
        before=before,
        after=_version_snapshot(version, schedules),
    )
    db.commit()
    db.refresh(version)
    return version


def submit_offer_for_approval(
    db: Session, offer: Offer, actor: User
) -> OfferVersion:
    authz_service.ensure_permission(db, actor, "offers:submit", offer.restaurant_id)
    latest = latest_version(db, offer.id)
    if latest is None:
        raise ValueError("Offer has no draft version")
    if latest.approval_status not in (
        OfferApprovalStatus.DRAFT,
        OfferApprovalStatus.REJECTED,
    ):
        raise ValueError("Only a DRAFT offer version can be submitted for approval")
    schedules = schedules_for_version(db, latest.id)
    if not schedules:
        raise ValueError("Offer requires at least one schedule before submission")
    latest.approval_status = OfferApprovalStatus.PENDING_APPROVAL
    if offer.status in (OfferStatus.DRAFT, OfferStatus.SIMULATED):
        offer.status = OfferStatus.SIMULATED
    _audit_change(
        db,
        actor=actor,
        offer=offer,
        version=latest,
        action="SUBMITTED",
        before=None,
        after=_version_snapshot(latest, schedules),
    )
    db.commit()
    db.refresh(latest)
    return latest


def approve_offer(
    db: Session, offer: Offer, actor: User, at_utc: datetime | None = None
) -> OfferVersion:
    """Merchant OWNER approval only (staff hold no offers:approve permission)."""
    authz_service.ensure_permission(db, actor, "offers:approve", offer.restaurant_id)
    from app.services import risk_service

    if risk_service.is_target_held(
        db, "OFFER_PUBLISHING", restaurant_id=offer.restaurant_id
    ) is not None:
        raise ValueError(
            "Offer publishing is paused by an active reversible risk hold; review required"
        )
    latest = latest_version(db, offer.id)
    if latest is None:
        raise ValueError("Offer has no version to approve")
    if latest.approval_status != OfferApprovalStatus.PENDING_APPROVAL:
        raise ValueError("Offer version must be submitted (PENDING_APPROVAL) before approval")
    schedules = schedules_for_version(db, latest.id)
    if not schedules:
        raise ValueError("Offer requires at least one schedule before approval")
    now = at_utc or _utcnow()
    local_today = now.astimezone(ZoneInfo(latest.timezone)).date()

    latest.approval_status = OfferApprovalStatus.APPROVED
    latest.approved_by_user_id = actor.id
    latest.approved_at = now
    latest.content_hash = _content_hash(latest, schedules)

    first = schedules[0]
    offer.current_version_id = latest.id
    offer.title = latest.title
    offer.description = latest.description
    offer.discount_percent = latest.discount_percent
    offer.start_date = first.valid_from
    offer.end_date = max(s.valid_to for s in schedules)
    offer.start_time = first.start_time
    offer.end_time = first.end_time
    offer.max_redemptions = first.capacity_per_slot
    offer.timezone = latest.timezone
    if local_today > offer.end_date:
        offer.status = OfferStatus.EXPIRED
    elif local_today < first.valid_from:
        offer.status = OfferStatus.SCHEDULED
    else:
        offer.status = OfferStatus.ACTIVE

    _audit_change(
        db,
        actor=actor,
        offer=offer,
        version=latest,
        action="APPROVED",
        before=None,
        after={
            "version_no": latest.version_no,
            "content_hash": latest.content_hash,
            "offer_status": offer.status.value,
        },
    )
    db.commit()
    db.refresh(latest)
    return latest


def approved_version_for_offer(db: Session, offer: Offer) -> OfferVersion | None:
    if offer.current_version_id:
        version = db.get(OfferVersion, offer.current_version_id)
        if version is not None and version.approval_status == OfferApprovalStatus.APPROVED:
            return version
    version = (
        db.query(OfferVersion)
        .filter(
            OfferVersion.offer_id == offer.id,
            OfferVersion.approval_status == OfferApprovalStatus.APPROVED,
        )
        .order_by(OfferVersion.version_no.desc())
        .first()
    )
    return version


def schedule_matches_date(schedule: OfferSchedule, slot_date: date) -> bool:
    if slot_date < schedule.valid_from or slot_date > schedule.valid_to:
        return False
    if schedule.day_of_week is not None and slot_date.weekday() != schedule.day_of_week:
        return False
    return True


def schedule_matches_instant(schedule: OfferSchedule, at_utc: datetime) -> bool:
    """Evaluate a window in the schedule's own timezone (default Kathmandu)."""
    if at_utc.tzinfo is None:
        at_utc = at_utc.replace(tzinfo=timezone.utc)
    local = at_utc.astimezone(ZoneInfo(schedule.timezone))
    if not schedule_matches_date(schedule, local.date()):
        return False
    local_time = local.timetz().replace(tzinfo=None)
    return schedule.start_time <= local_time < schedule.end_time


def slot_bounds_utc(schedule: OfferSchedule, slot_date: date) -> tuple[datetime, datetime]:
    tz = ZoneInfo(schedule.timezone)
    start_local = datetime.combine(slot_date, schedule.start_time, tzinfo=tz)
    end_local = datetime.combine(slot_date, schedule.end_time, tzinfo=tz)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)
