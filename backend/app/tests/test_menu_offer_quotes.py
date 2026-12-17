"""Phase 1 acceptance tests: C01 versioned menu pricing, C02 dynamic offer
editor/schedules/approval/atomic quotas, C03 quote/book and one-time validation."""
from __future__ import annotations

import json
import threading
import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
import app.models  # noqa: F401
from app.models.foundation import (
    BookingStatus, OfferBooking, OfferChangeAudit, OfferQuote, OfferSchedule,
    OfferSlotCapacity, QuoteStatus,
)
from app.models.offer import Offer, OfferStatus
from app.models.user import User, UserRole
from app.services import (
    offer_workflow_service, quote_service, staff_service,
)
from app.tests.phase1_helpers import (
    KATHMANDU, auth_headers, create_approved_offer, create_staff_via_service,
    draft_payload, make_menu_item, make_restaurant, make_user, schedule_dict,
)


def _local_today(at_utc: datetime | None = None) -> date:
    return (at_utc or datetime.now(timezone.utc)).astimezone(KATHMANDU).date()


def _parse_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


# ---------------------------------------------------------------------------
# C01 — versioned menu pricing, no retroactive quote changes, audit snapshots
# ---------------------------------------------------------------------------
def test_menu_price_versions_immutable_and_quotes_do_not_retroactively_change(
    api_client, db_session
):
    restaurant, owner = make_restaurant(db_session)
    owner_h = auth_headers(owner)
    diner = make_user(db_session, role=UserRole.DINER)
    admin = make_user(db_session, role=UserRole.ADMIN)
    now = datetime.now(timezone.utc).replace(microsecond=0)

    cat = api_client.post("/api/v1/restaurants/me/menu/categories", headers=owner_h, json={
        "name": "Pasta", "display_order": 1,
    })
    assert cat.status_code == 200
    item_res = api_client.post("/api/v1/restaurants/me/menu/items", headers=owner_h, json={
        "name": "Handmade Pasta", "category_id": cat.json()["id"],
        "description": "Fresh pasta",
    })
    assert item_res.status_code == 200
    item_id = item_res.json()["id"]

    v1_eff = now - timedelta(hours=1)
    v2_eff = now + timedelta(hours=1)
    v1_res = api_client.post(f"/api/v1/restaurants/me/menu/items/{item_id}/prices", headers=owner_h, json={
        "price_cents": 10000, "effective_from": v1_eff.isoformat(), "note": "launch price",
    })
    assert v1_res.status_code == 200, v1_res.text
    v1 = v1_res.json()
    assert v1["version_no"] == 1 and v1["price_cents"] == 10000

    # Price edits append immutable versions; effective_from must move forward.
    v2_res = api_client.post(f"/api/v1/restaurants/me/menu/items/{item_id}/prices", headers=owner_h, json={
        "price_cents": 15000, "effective_from": v2_eff.isoformat(), "note": "holiday price",
    })
    assert v2_res.status_code == 200, v2_res.text
    v2 = v2_res.json()
    assert v2["version_no"] == 2 and v2["price_cents"] == 15000
    backward = api_client.post(f"/api/v1/restaurants/me/menu/items/{item_id}/prices", headers=owner_h, json={
        "price_cents": 9000, "effective_from": now.isoformat(),
    })
    assert backward.status_code == 400

    history = api_client.get(f"/api/v1/restaurants/me/menu/items/{item_id}/prices", headers=owner_h)
    assert history.status_code == 200
    rows = history.json()
    assert [r["version_no"] for r in rows] == [2, 1]
    old_row = next(r for r in rows if r["id"] == v1["id"])
    new_row = next(r for r in rows if r["id"] == v2["id"])
    assert old_row["price_cents"] == 10000  # historical price preserved
    assert _parse_dt(old_row["effective_from"]) == v1_eff
    assert _parse_dt(old_row["effective_to"]) == v2_eff
    assert new_row["effective_to"] is None

    # Public menu before v2 takes effect still shows the v1 price.
    public_menu = api_client.get(f"/api/v1/restaurants/{restaurant.id}/menu")
    assert public_menu.status_code == 200
    public_item = next(i for i in public_menu.json()["items"] if i["id"] == item_id)
    assert public_item["current_price_cents"] == 10000

    offer, version = create_approved_offer(
        db_session, restaurant, owner, [item_id], discount_percent=20,
        schedules=[schedule_dict(capacity_per_slot=5, at_utc=now)], at_utc=now,
    )
    slot_date = _local_today(now)

    quote1 = quote_service.create_quote(
        db_session, offer_id=offer.id, diner_id=diner.id, slot_date=slot_date,
        items=[{"menu_item_id": item_id, "quantity": 1}], at_utc=now,
    )
    assert quote1.subtotal_cents == 10000
    assert quote1.discount_amount_cents == 2000
    assert quote1.total_cents == 8000
    snap1 = json.loads(quote1.baseline_snapshot_json)
    assert snap1["items"][0]["price_version_id"] == v1["id"]
    assert snap1["items"][0]["price_version_no"] == 1
    assert snap1["items"][0]["unit_price_cents"] == 10000
    assert quote_service.quote_integrity_ok(quote1)

    # A later quote uses the new price version while quote1 stays untouched.
    quote2 = quote_service.create_quote(
        db_session, offer_id=offer.id, diner_id=diner.id, slot_date=slot_date,
        items=[{"menu_item_id": item_id, "quantity": 1}],
        at_utc=now + timedelta(hours=2),
    )
    assert quote2.subtotal_cents == 15000
    assert quote2.discount_amount_cents == 3000
    assert quote2.total_cents == 12000
    snap2 = json.loads(quote2.baseline_snapshot_json)
    assert snap2["items"][0]["price_version_id"] == v2["id"]
    assert snap2["items"][0]["price_version_no"] == 2

    db_session.refresh(quote1)
    assert quote1.subtotal_cents == 10000
    assert quote1.total_cents == 8000
    assert quote1.baseline_snapshot_json == json.dumps(snap1, sort_keys=True, separators=(",", ":"))
    assert quote_service.quote_integrity_ok(quote1)
    # The historical version row is unchanged after a later version exists.
    db_session.refresh(quote1)
    history_again = api_client.get(
        f"/api/v1/restaurants/me/menu/items/{item_id}/prices", headers=owner_h
    ).json()
    old_again = next(r for r in history_again if r["id"] == v1["id"])
    assert old_again["price_cents"] == 10000
    assert old_again["version_no"] == 1

    # Audit snapshots record before/after price versions and quote subtotals.
    admin_h = auth_headers(admin)
    audit = api_client.get("/api/v1/admin/audit-events?limit=500", headers=admin_h)
    assert audit.status_code == 200
    events = [e for e in audit.json() if e["restaurant_id"] == restaurant.id]
    price_events = sorted(
        [e for e in events if e["action"] == "MENU_PRICE_VERSION_CREATED"],
        key=lambda e: e["created_at"],
    )
    assert len(price_events) == 2
    first_meta = json.loads(price_events[0]["metadata_json"])
    second_meta = json.loads(price_events[1]["metadata_json"])
    assert first_meta["before"] is None
    assert first_meta["after"]["version_no"] == 1
    assert second_meta["before"]["version_no"] == 1
    assert second_meta["before"]["price_cents"] == 10000
    assert second_meta["after"]["version_no"] == 2
    assert second_meta["after"]["price_cents"] == 15000
    quote_events = [e for e in events if e["action"] == "QUOTE_CREATED"]
    assert len(quote_events) == 2
    quote_metas = sorted(
        (json.loads(e["metadata_json"]) for e in quote_events),
        key=lambda m: m["subtotal_cents"],
    )
    assert quote_metas[0]["subtotal_cents"] == 10000
    assert quote_metas[0]["total_cents"] == 8000
    assert quote_metas[1]["subtotal_cents"] == 15000
    assert quote_metas[1]["total_cents"] == 12000


# ---------------------------------------------------------------------------
# C02 — dynamic offer editor, owner approval, schedules and timezone rules
# ---------------------------------------------------------------------------
def test_offer_draft_workflow_permissions_versioning_and_audit(api_client, db_session):
    restaurant, owner = make_restaurant(db_session)
    _restaurant_b, owner_b = make_restaurant(db_session)
    admin = make_user(db_session, role=UserRole.ADMIN)
    _cat, item, _price = make_menu_item(db_session, restaurant, owner)
    manager_membership = create_staff_via_service(db_session, restaurant, owner, "MANAGER")
    cashier_membership = create_staff_via_service(db_session, restaurant, owner, "CASHIER")
    manager = db_session.get(User, manager_membership.user_id)
    cashier = db_session.get(User, cashier_membership.user_id)
    owner_h = auth_headers(owner)
    owner_b_h = auth_headers(owner_b)
    manager_h = auth_headers(manager)
    cashier_h = auth_headers(cashier)
    diner_h = auth_headers(make_user(db_session, role=UserRole.DINER))
    admin_h = auth_headers(admin)

    payload = draft_payload(
        title="Weekday lunch",
        eligible_item_ids=[item.id],
        schedules=[schedule_dict(capacity_per_slot=3)],
    )

    # Manager can create/edit/submit drafts; cashier cannot write offers.
    created = api_client.post("/api/v1/offers/drafts", headers=manager_h, json=payload)
    assert created.status_code == 200, created.text
    v1 = created.json()
    offer_id = v1["offer_id"]
    assert v1["version_no"] == 1
    assert v1["approval_status"] == "DRAFT"
    assert v1["created_by_user_id"] == manager.id
    assert len(v1["schedules"]) == 1
    assert v1["schedules"][0]["capacity_per_slot"] == 3
    assert v1["schedules"][0]["timezone"] == "Asia/Kathmandu"

    assert api_client.post("/api/v1/offers/drafts", headers=cashier_h, json=payload).status_code == 403

    # Cross-restaurant access is denied for reads, edits and approval.
    assert api_client.get(f"/api/v1/offers/drafts/{offer_id}", headers=owner_b_h).status_code == 403
    assert api_client.patch(
        f"/api/v1/offers/drafts/{offer_id}", headers=owner_b_h, json={"title": "Hijack"}
    ).status_code == 403
    assert api_client.get(f"/api/v1/offers/{offer_id}/versions", headers=owner_b_h).status_code == 403

    edited = api_client.patch(f"/api/v1/offers/drafts/{offer_id}", headers=manager_h, json={
        "title": "Weekday lunch v1", "discount_percent": 25,
    })
    assert edited.status_code == 200, edited.text
    assert edited.json()["title"] == "Weekday lunch v1"
    assert edited.json()["discount_percent"] == 25
    assert edited.json()["version_no"] == 1

    # Approval requires submission and is owner-only.
    pre_approve = api_client.post(f"/api/v1/offers/{offer_id}/approve", headers=owner_h)
    assert pre_approve.status_code == 400
    submitted = api_client.post(f"/api/v1/offers/drafts/{offer_id}/submit", headers=manager_h)
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["approval_status"] == "PENDING_APPROVAL"
    offer = db_session.get(Offer, offer_id)
    db_session.refresh(offer)
    assert offer.status == OfferStatus.SIMULATED

    for headers in (manager_h, cashier_h, owner_b_h, diner_h, admin_h):
        assert api_client.post(f"/api/v1/offers/{offer_id}/approve", headers=headers).status_code == 403

    approved = api_client.post(f"/api/v1/offers/{offer_id}/approve", headers=owner_h)
    assert approved.status_code == 200, approved.text
    approved_body = approved.json()
    assert approved_body["approval_status"] == "APPROVED"
    assert approved_body["content_hash"] and len(approved_body["content_hash"]) == 64
    assert approved_body["approved_by_user_id"] == owner.id
    assert api_client.post(f"/api/v1/offers/{offer_id}/approve", headers=owner_h).status_code == 400
    db_session.refresh(offer)
    assert offer.current_version_id == v1["id"]
    assert offer.status == OfferStatus.ACTIVE
    original_hash = approved_body["content_hash"]

    # Published versions are immutable: editing forks a new draft version.
    forked = api_client.patch(f"/api/v1/offers/drafts/{offer_id}", headers=owner_h, json={
        "title": "Weekday lunch v2",
    })
    assert forked.status_code == 200, forked.text
    v2 = forked.json()
    assert v2["version_no"] == 2
    assert v2["id"] != v1["id"]
    assert v2["approval_status"] == "DRAFT"
    db_session.refresh(offer)
    assert offer.current_version_id == v1["id"]  # old approved version still current

    versions = api_client.get(f"/api/v1/offers/{offer_id}/versions", headers=owner_h)
    assert versions.status_code == 200
    version_rows = {row["id"]: row for row in versions.json()}
    assert len(version_rows) == 2
    assert version_rows[v1["id"]]["approval_status"] == "APPROVED"
    assert version_rows[v1["id"]]["title"] == "Weekday lunch v1"
    assert version_rows[v1["id"]]["content_hash"] == original_hash
    assert len(version_rows[v1["id"]]["schedules"]) == 1
    assert version_rows[v2["id"]]["approval_status"] == "DRAFT"

    assert api_client.post(f"/api/v1/offers/drafts/{offer_id}/submit", headers=manager_h).status_code == 200
    v2_approved = api_client.post(f"/api/v1/offers/{offer_id}/approve", headers=owner_h)
    assert v2_approved.status_code == 200
    assert v2_approved.json()["id"] == v2["id"]
    db_session.refresh(offer)
    assert offer.current_version_id == v2["id"]
    assert offer.title == "Weekday lunch v2"
    # v1 remains intact even after v2 publication.
    versions2 = {
        row["id"]: row
        for row in api_client.get(f"/api/v1/offers/{offer_id}/versions", headers=owner_h).json()
    }
    assert versions2[v1["id"]]["content_hash"] == original_hash
    assert versions2[v1["id"]]["approval_status"] == "APPROVED"

    # Validation errors on schedule/tz/book fields.
    bad_tz_payload = dict(payload)
    bad_tz_payload["timezone"] = "Mars/Olympus"
    bad_tz_payload["schedules"] = [schedule_dict(timezone_name="Mars/Olympus")]
    assert api_client.post("/api/v1/offers/drafts", headers=owner_h, json=bad_tz_payload).status_code == 400
    bad_window = dict(payload)
    bad_window["schedules"] = [schedule_dict(start_time=time(16, 0), end_time=time(14, 0))]
    assert api_client.post("/api/v1/offers/drafts", headers=owner_h, json=bad_window).status_code == 400
    bad_dates = dict(payload)
    today = _local_today()
    bad_dates["schedules"] = [schedule_dict(
        valid_from=today + timedelta(days=5), valid_to=today + timedelta(days=1)
    )]
    assert api_client.post("/api/v1/offers/drafts", headers=owner_h, json=bad_dates).status_code == 400

    # Offer change audit + centralized audit trail capture lifecycle.
    change_rows = db_session.query(OfferChangeAudit).filter(
        OfferChangeAudit.offer_id == offer_id
    ).all()
    change_actions = [r.action for r in change_rows]
    assert {"CREATED", "UPDATED", "SUBMITTED", "APPROVED", "VERSION_CREATED"}.issubset(set(change_actions))
    assert change_actions.count("APPROVED") == 2
    events_res = api_client.get("/api/v1/admin/audit-events?limit=500", headers=admin_h)
    assert events_res.status_code == 200
    events = [e for e in events_res.json() if e["target_id"] == offer_id]
    assert {"OFFER_CREATED", "OFFER_UPDATED", "OFFER_SUBMITTED", "OFFER_APPROVED"}.issubset(
        {e["action"] for e in events}
    )
    assert [e for e in events if e["action"] == "OFFER_APPROVED"][0]["actor_role"] == "MERCHANT_OWNER"


def test_schedule_timezone_boundaries_and_slot_bounds():
    kathmandu = OfferSchedule(
        day_of_week=None, start_time=time(14, 0), end_time=time(16, 0),
        valid_from=date(2026, 12, 14), valid_to=date(2026, 12, 20),
        timezone="Asia/Kathmandu", capacity_per_slot=2, booking_limit_per_diner=1,
    )
    # Kathmandu is UTC+05:45: 14:00 local == 08:15 UTC.
    assert offer_workflow_service.schedule_matches_instant(
        kathmandu, datetime(2026, 12, 17, 8, 15, tzinfo=timezone.utc)
    )
    assert not offer_workflow_service.schedule_matches_instant(
        kathmandu, datetime(2026, 12, 17, 8, 14, 59, tzinfo=timezone.utc)
    )
    assert offer_workflow_service.schedule_matches_instant(
        kathmandu, datetime(2026, 12, 17, 10, 14, 59, tzinfo=timezone.utc)
    )
    assert not offer_workflow_service.schedule_matches_instant(
        kathmandu, datetime(2026, 12, 17, 10, 15, tzinfo=timezone.utc)
    )
    start_utc, end_utc = offer_workflow_service.slot_bounds_utc(kathmandu, date(2026, 12, 17))
    assert start_utc == datetime(2026, 12, 17, 8, 15, tzinfo=timezone.utc)
    assert end_utc == datetime(2026, 12, 17, 10, 15, tzinfo=timezone.utc)

    # Weekday boundary: local Monday 00:30 is still Sunday in UTC.
    monday_early = OfferSchedule(
        day_of_week=0, start_time=time(0, 30), end_time=time(1, 30),
        valid_from=date(2026, 12, 14), valid_to=date(2026, 12, 28),
        timezone="Asia/Kathmandu", capacity_per_slot=2, booking_limit_per_diner=1,
    )
    assert offer_workflow_service.schedule_matches_instant(
        monday_early, datetime(2026, 12, 13, 18, 45, tzinfo=timezone.utc)
    )
    assert not offer_workflow_service.schedule_matches_instant(
        monday_early, datetime(2026, 12, 13, 18, 29, tzinfo=timezone.utc)
    )
    assert not offer_workflow_service.schedule_matches_instant(
        monday_early, datetime(2026, 12, 14, 18, 45, tzinfo=timezone.utc)
    )

    # DST transition (America/New_York 2026-03-08): 01:30 EST -> 03:30 EDT.
    dst_schedule = OfferSchedule(
        day_of_week=None, start_time=time(1, 30), end_time=time(3, 30),
        valid_from=date(2026, 3, 1), valid_to=date(2026, 3, 31),
        timezone="America/New_York", capacity_per_slot=2, booking_limit_per_diner=1,
    )
    dst_start, dst_end = offer_workflow_service.slot_bounds_utc(dst_schedule, date(2026, 3, 8))
    assert dst_start == datetime(2026, 3, 8, 6, 30, tzinfo=timezone.utc)
    assert dst_end == datetime(2026, 3, 8, 7, 30, tzinfo=timezone.utc)
    assert not offer_workflow_service.schedule_matches_instant(
        dst_schedule, datetime(2026, 3, 8, 6, 25, tzinfo=timezone.utc)
    )
    assert offer_workflow_service.schedule_matches_instant(
        dst_schedule, datetime(2026, 3, 8, 6, 45, tzinfo=timezone.utc)
    )
    assert offer_workflow_service.schedule_matches_instant(
        dst_schedule, datetime(2026, 3, 8, 7, 0, tzinfo=timezone.utc)
    )
    assert not offer_workflow_service.schedule_matches_instant(
        dst_schedule, datetime(2026, 3, 8, 7, 30, tzinfo=timezone.utc)
    )


# ---------------------------------------------------------------------------
# C03 — quotes, signed snapshots, atomic quotas, one-time validation
# ---------------------------------------------------------------------------
def test_quote_calculation_snapshot_permissions_and_tamper_detection(api_client, db_session):
    restaurant, owner = make_restaurant(db_session)
    _restaurant_b, owner_b = make_restaurant(db_session)
    _cat, item, price_version = make_menu_item(db_session, restaurant, owner, price_cents=10000)
    _cat2, foreign_item, _pv2 = make_menu_item(db_session, restaurant, owner, price_cents=5000)
    diner1 = make_user(db_session, role=UserRole.DINER)
    diner2 = make_user(db_session, role=UserRole.DINER)
    admin = make_user(db_session, role=UserRole.ADMIN)
    diner1_h = auth_headers(diner1)
    diner2_h = auth_headers(diner2)
    owner_h = auth_headers(owner)
    owner_b_h = auth_headers(owner_b)
    admin_h = auth_headers(admin)
    today = _local_today()

    offer, version = create_approved_offer(
        db_session, restaurant, owner, [item.id], discount_percent=20,
        discount_cap_cents=1500,
        schedules=[schedule_dict(capacity_per_slot=5, booking_limit_per_diner=2)],
    )

    quote_res = api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": offer.id,
        "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id, "quantity": 2}],
    })
    assert quote_res.status_code == 200, quote_res.text
    quote = quote_res.json()
    assert quote["subtotal_cents"] == 20000
    assert quote["discount_amount_cents"] == 1500  # capped, would be 4000 uncapped
    assert quote["total_cents"] == 18500
    assert quote["currency"] == "NPR"
    assert quote["status"] == "ACTIVE"
    assert quote["quote_ref"].startswith("Q-")
    assert len(quote["quote_hash"]) == 64
    assert len(quote["quote_signature"]) == 64
    assert quote["offer_version_id"] == version.id
    item_snap = quote["baseline_snapshot"]["items"][0]
    assert item_snap["menu_item_id"] == item.id
    assert item_snap["quantity"] == 2
    assert item_snap["unit_price_cents"] == 10000
    assert item_snap["line_total_cents"] == 20000
    assert item_snap["price_version_id"] == price_version.id
    assert item_snap["price_version_no"] == 1
    assert quote["baseline_snapshot"]["subtotal_cents"] == 20000
    assert quote["offer_snapshot"]["offer_version_id"] == version.id
    assert quote["offer_snapshot"]["version_no"] == 1
    assert quote["offer_snapshot"]["discount_percent"] == 20
    assert quote["offer_snapshot"]["timezone"] == "Asia/Kathmandu"

    # Quote ownership and role boundaries.
    assert api_client.get(f"/api/v1/quotes/{quote['id']}", headers=diner1_h).status_code == 200
    assert api_client.get(f"/api/v1/quotes/{quote['id']}", headers=diner2_h).status_code == 404
    for headers in (owner_h, owner_b_h, admin_h):
        assert api_client.post("/api/v1/quotes", headers=headers, json={
            "offer_id": offer.id, "slot_date": today.isoformat(),
            "items": [{"menu_item_id": item.id}],
        }).status_code == 403
        assert api_client.get(f"/api/v1/quotes/{quote['id']}", headers=headers).status_code == 403

    # Ineligible item, foreign item, minimum purchase and schedule date checks.
    ineligible = api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": offer.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": foreign_item.id}],
    })
    assert ineligible.status_code == 400
    foreign_restaurant, foreign_owner = make_restaurant(db_session)
    _fcat, other_restaurant_item, _fpv = make_menu_item(
        db_session, foreign_restaurant, foreign_owner, price_cents=5000
    )
    assert api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": offer.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": other_restaurant_item.id}],
    }).status_code == 400
    assert api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": offer.id, "slot_date": (today + timedelta(days=30)).isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).status_code == 400

    expensive_offer, _v = create_approved_offer(
        db_session, restaurant, owner, [item.id], discount_percent=10,
        min_purchase_cents=50000,
    )
    min_fail = api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": expensive_offer.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    })
    assert min_fail.status_code == 400
    assert "Minimum purchase" in min_fail.json()["detail"]

    # Draft/unapproved offers cannot be quoted.
    draft_offer = api_client.post("/api/v1/offers/drafts", headers=owner_h, json=draft_payload(
        eligible_item_ids=[item.id],
    ))
    assert draft_offer.status_code == 200
    assert api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": draft_offer.json()["offer_id"], "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).status_code == 400

    # Quote integrity: tampering with persisted totals or signature is rejected.
    row = db_session.get(OfferQuote, quote["id"])
    row.total_cents += 1
    db_session.commit()
    tampered = api_client.post(f"/api/v1/quotes/{quote['id']}/book", headers=diner1_h, json={
        "idempotency_key": "tampered-total",
    })
    assert tampered.status_code == 400
    assert "integrity" in tampered.json()["detail"].lower()
    row = db_session.get(OfferQuote, quote["id"])
    row.total_cents -= 1
    row.quote_signature = "0" * 64
    db_session.commit()
    bad_sig = api_client.post(f"/api/v1/quotes/{quote['id']}/book", headers=diner1_h, json={
        "idempotency_key": "tampered-sig",
    })
    assert bad_sig.status_code == 400
    assert "integrity" in bad_sig.json()["detail"].lower()

    # Quote creation audit snapshot exists.
    events = api_client.get("/api/v1/admin/audit-events?limit=500", headers=admin_h)
    created_events = [
        e for e in events.json()
        if e["action"] == "QUOTE_CREATED" and e["target_id"] == quote["id"]
    ]
    assert len(created_events) == 1
    meta = json.loads(created_events[0]["metadata_json"])
    assert meta["subtotal_cents"] == 20000
    assert meta["discount_amount_cents"] == 1500
    assert meta["total_cents"] == 18500
    assert meta["offer_version_id"] == version.id


def test_booking_capacity_idempotency_expiry_and_one_time_validation(api_client, db_session):
    restaurant, owner = make_restaurant(db_session)
    _restaurant_b, owner_b = make_restaurant(db_session)
    _cat, item, _pv = make_menu_item(db_session, restaurant, owner, price_cents=10000)
    cashier_membership = create_staff_via_service(db_session, restaurant, owner, "CASHIER")
    cashier = db_session.get(User, cashier_membership.user_id)
    diner1 = make_user(db_session, role=UserRole.DINER)
    diner2 = make_user(db_session, role=UserRole.DINER)
    diner3 = make_user(db_session, role=UserRole.DINER)
    admin = make_user(db_session, role=UserRole.ADMIN)
    diner1_h = auth_headers(diner1)
    diner2_h = auth_headers(diner2)
    diner3_h = auth_headers(diner3)
    cashier_h = auth_headers(cashier)
    owner_h = auth_headers(owner)
    owner_b_h = auth_headers(owner_b)
    admin_h = auth_headers(admin)
    today = _local_today()

    offer, _version = create_approved_offer(
        db_session, restaurant, owner, [item.id], discount_percent=20,
        schedules=[schedule_dict(capacity_per_slot=1, booking_limit_per_diner=1)],
    )
    quote1_res = api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": offer.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    })
    assert quote1_res.status_code == 200
    quote1 = quote1_res.json()
    booking_res = api_client.post(f"/api/v1/quotes/{quote1['id']}/book", headers=diner1_h, json={
        "idempotency_key": "idem-booking-1",
    })
    assert booking_res.status_code == 200, booking_res.text
    booking = booking_res.json()
    assert booking["status"] == "BOOKED"
    assert booking["replayed"] is False
    assert booking["total_cents"] == 8000
    assert booking["booking_code"].startswith("OPBK-")
    assert booking["quote_id"] == quote1["id"]
    assert booking["diner_id"] == diner1.id
    assert booking["valid_until"]

    booked_quote = api_client.get(f"/api/v1/quotes/{quote1['id']}", headers=diner1_h).json()
    assert booked_quote["status"] == "BOOKED"
    assert booked_quote["booked_at"] is not None

    # Same idempotency key replays safely; second consumption/replay denied.
    replay = api_client.post(f"/api/v1/quotes/{quote1['id']}/book", headers=diner1_h, json={
        "idempotency_key": "idem-booking-1",
    })
    assert replay.status_code == 200
    assert replay.json()["replayed"] is True
    assert replay.json()["id"] == booking["id"]
    different_key = api_client.post(f"/api/v1/quotes/{quote1['id']}/book", headers=diner1_h, json={
        "idempotency_key": "idem-booking-2",
    })
    assert different_key.status_code == 400
    assert "already been booked" in different_key.json()["detail"]

    # Simultaneous capacity cap: second diner cannot book the exhausted slot.
    quote2_res = api_client.post("/api/v1/quotes", headers=diner2_h, json={
        "offer_id": offer.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    })
    assert quote2_res.status_code == 200
    quote2 = quote2_res.json()
    exhausted = api_client.post(f"/api/v1/quotes/{quote2['id']}/book", headers=diner2_h, json={
        "idempotency_key": "idem-booking-3",
    })
    assert exhausted.status_code == 400
    assert "capacity" in exhausted.json()["detail"].lower()
    capacity_row = db_session.query(OfferSlotCapacity).filter(
        OfferSlotCapacity.offer_id == offer.id,
        OfferSlotCapacity.slot_date == today,
    ).one()
    assert capacity_row.capacity == 1 and capacity_row.booked_count == 1

    # Booking read scoping across diners and restaurants.
    mine = api_client.get("/api/v1/bookings/mine", headers=diner1_h)
    assert mine.status_code == 200 and [b["id"] for b in mine.json()] == [booking["id"]]
    assert api_client.get("/api/v1/bookings/mine", headers=diner2_h).json() == []
    assert api_client.get(f"/api/v1/bookings/{booking['id']}", headers=diner2_h).status_code == 404
    assert api_client.get(f"/api/v1/bookings/{booking['id']}", headers=cashier_h).status_code == 200
    other_restaurant_staff = create_staff_via_service(
        db_session, _restaurant_b, owner_b, "CASHIER"
    )
    other_staff = db_session.get(User, other_restaurant_staff.user_id)
    assert api_client.get(
        f"/api/v1/bookings/{booking['id']}", headers=auth_headers(other_staff)
    ).status_code == 403

    # One-time validation: staff only, single use, restaurant scoped.
    assert api_client.post("/api/v1/bookings/validate", headers=diner1_h, json={
        "booking_code": booking["booking_code"],
    }).status_code == 403
    assert api_client.post("/api/v1/bookings/validate", headers=owner_b_h, json={
        "booking_code": booking["booking_code"],
    }).status_code == 403
    validated = api_client.post("/api/v1/bookings/validate", headers=cashier_h, json={
        "booking_code": booking["booking_code"],
    })
    assert validated.status_code == 200, validated.text
    assert validated.json()["status"] == "VALIDATED"
    assert validated.json()["validated_by_user_id"] == cashier.id
    assert validated.json()["validated_at"] is not None
    replay_validation = api_client.post("/api/v1/bookings/validate", headers=cashier_h, json={
        "booking_code": booking["booking_code"],
    })
    assert replay_validation.status_code == 400
    assert "already been validated" in replay_validation.json()["detail"]

    # Expired quote is denied and marked EXPIRED.
    expired_quote = quote_service.create_quote(
        db_session, offer_id=offer.id, diner_id=diner2.id, slot_date=today,
        items=[{"menu_item_id": item.id}],
        at_utc=datetime.now(timezone.utc) - timedelta(hours=1), ttl_seconds=60,
    )
    expired_book = api_client.post(f"/api/v1/quotes/{expired_quote.id}/book", headers=diner2_h, json={
        "idempotency_key": "expired-quote",
    })
    assert expired_book.status_code == 400
    assert "expired" in expired_book.json()["detail"].lower()
    assert api_client.get(f"/api/v1/quotes/{expired_quote.id}", headers=diner2_h).json()["status"] == "EXPIRED"

    # Expired booking is rejected during validation and marked EXPIRED.
    offer2, _v2 = create_approved_offer(
        db_session, restaurant, owner, [item.id], discount_percent=10,
        schedules=[schedule_dict(capacity_per_slot=5, booking_limit_per_diner=1)],
    )
    quote3 = api_client.post("/api/v1/quotes", headers=diner3_h, json={
        "offer_id": offer2.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).json()
    booking2 = api_client.post(f"/api/v1/quotes/{quote3['id']}/book", headers=diner3_h, json={
        "idempotency_key": "idem-booking-4",
    }).json()
    with pytest.raises(ValueError, match="expired"):
        quote_service.verify_booking_for_validation(
            db_session,
            booking_code=booking2["booking_code"],
            actor=cashier,
            restaurant_id=restaurant.id,
            at_utc=_parse_dt(booking2["valid_until"]) + timedelta(minutes=1),
        )
    booking_row = db_session.get(OfferBooking, booking2["id"])
    db_session.refresh(booking_row)
    assert booking_row.status == BookingStatus.EXPIRED
    expired_validate = api_client.post("/api/v1/bookings/validate", headers=cashier_h, json={
        "booking_code": booking2["booking_code"],
    })
    assert expired_validate.status_code == 400
    assert "expired" in expired_validate.json()["detail"].lower()

    # Per-diner booking limit and idempotency key reuse across quotes.
    offer3, _v3 = create_approved_offer(
        db_session, restaurant, owner, [item.id], discount_percent=10,
        schedules=[schedule_dict(booking_limit_per_diner=2)],
    )
    qa = api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": offer3.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).json()
    qb = api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": offer3.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).json()
    book_a = api_client.post(f"/api/v1/quotes/{qa['id']}/book", headers=diner1_h, json={
        "idempotency_key": "shared-key",
    })
    assert book_a.status_code == 200
    reused_key = api_client.post(f"/api/v1/quotes/{qb['id']}/book", headers=diner1_h, json={
        "idempotency_key": "shared-key",
    })
    assert reused_key.status_code == 400
    assert "idempotency key" in reused_key.json()["detail"].lower()

    offer4, _v4 = create_approved_offer(
        db_session, restaurant, owner, [item.id], discount_percent=10,
        schedules=[schedule_dict(capacity_per_slot=5, booking_limit_per_diner=1)],
    )
    qc = api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": offer4.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).json()
    qd = api_client.post("/api/v1/quotes", headers=diner1_h, json={
        "offer_id": offer4.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).json()
    assert api_client.post(f"/api/v1/quotes/{qc['id']}/book", headers=diner1_h, json={
        "idempotency_key": "limit-first",
    }).status_code == 200
    limit_block = api_client.post(f"/api/v1/quotes/{qd['id']}/book", headers=diner1_h, json={
        "idempotency_key": "limit-second",
    })
    assert limit_block.status_code == 400
    assert "limit" in limit_block.json()["detail"].lower()

    # Validation audit trail.
    events = api_client.get("/api/v1/admin/audit-events?limit=500", headers=admin_h)
    validation_events = [
        e for e in events.json() if e["action"] == "BOOKING_VALIDATED"
    ]
    assert len(validation_events) == 1
    assert validation_events[0]["actor_role"] == "STAFF_CASHIER"
    assert validation_events[0]["target_id"] == booking["id"]


def test_existing_booking_survives_offer_version_supersession(api_client, db_session):
    restaurant, owner = make_restaurant(db_session)
    _cat, item, _pv = make_menu_item(db_session, restaurant, owner, price_cents=10000)
    cashier_membership = create_staff_via_service(db_session, restaurant, owner, "CASHIER")
    cashier = db_session.get(User, cashier_membership.user_id)
    diner = make_user(db_session, role=UserRole.DINER)
    diner_h = auth_headers(diner)
    owner_h = auth_headers(owner)
    today = _local_today()

    offer, v1 = create_approved_offer(
        db_session, restaurant, owner, [item.id], discount_percent=20,
        schedules=[schedule_dict(capacity_per_slot=5, booking_limit_per_diner=2)],
    )
    q1 = api_client.post("/api/v1/quotes", headers=diner_h, json={
        "offer_id": offer.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).json()
    q2 = api_client.post("/api/v1/quotes", headers=diner_h, json={
        "offer_id": offer.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).json()
    booked = api_client.post(f"/api/v1/quotes/{q1['id']}/book", headers=diner_h, json={
        "idempotency_key": "v1-booking",
    })
    assert booked.status_code == 200
    booking = booked.json()
    assert booking["offer_version_id"] == v1.id
    assert booking["total_cents"] == 8000

    # Editing a published offer creates a draft v2; approving it supersedes v1
    # for new quotes only after publication.
    forked = api_client.patch(f"/api/v1/offers/drafts/{offer.id}", headers=owner_h, json={
        "discount_percent": 50,
    })
    assert forked.status_code == 200
    v2 = forked.json()
    assert v2["version_no"] == 2 and v2["approval_status"] == "DRAFT"
    # Unbooked v1 quote is still bookable while v2 is only a draft.
    q2_draft_book = api_client.post(f"/api/v1/quotes/{q2['id']}/book", headers=diner_h, json={
        "idempotency_key": "v2-still-draft",
    })
    assert q2_draft_book.status_code == 200
    assert q2_draft_book.json()["offer_version_id"] == v1.id

    # Publish v2 and verify a fresh quote uses v2 while v1 quote snapshot is intact.
    q3 = api_client.post("/api/v1/quotes", headers=diner_h, json={
        "offer_id": offer.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).json()
    assert q3["offer_version_id"] == v1.id  # v2 not approved yet
    assert api_client.post(f"/api/v1/offers/drafts/{offer.id}/submit", headers=owner_h).status_code == 200
    assert api_client.post(f"/api/v1/offers/{offer.id}/approve", headers=owner_h).status_code == 200
    db_session.refresh(offer)
    assert offer.current_version_id == v2["id"]

    superseded = api_client.post(f"/api/v1/quotes/{q3['id']}/book", headers=diner_h, json={
        "idempotency_key": "v2-superseded",
    })
    assert superseded.status_code == 400
    assert "superseded" in superseded.json()["detail"].lower() or "changed" in superseded.json()["detail"].lower()

    q4 = api_client.post("/api/v1/quotes", headers=diner_h, json={
        "offer_id": offer.id, "slot_date": today.isoformat(),
        "items": [{"menu_item_id": item.id}],
    }).json()
    assert q4["offer_version_id"] == v2["id"]
    assert q4["discount_amount_cents"] == 5000 and q4["total_cents"] == 5000

    # Existing accepted bookings retain their original v1 quote and validate.
    old_quote_row = db_session.get(OfferQuote, q1["id"])
    db_session.refresh(old_quote_row)
    assert old_quote_row.total_cents == 8000
    assert old_quote_row.offer_version_id == v1.id
    validated = api_client.post("/api/v1/bookings/validate", headers=auth_headers(cashier), json={
        "booking_code": booking["booking_code"],
    })
    assert validated.status_code == 200, validated.text
    assert validated.json()["status"] == "VALIDATED"
    assert validated.json()["total_cents"] == 8000


# ---------------------------------------------------------------------------
# C03 — true concurrent booking / quote-consumption atomicity
# ---------------------------------------------------------------------------
def _concurrency_engine(tmp_path, name: str):
    engine = create_engine(
        f"sqlite:///{tmp_path / name}",
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_pre_ping=True,
    )

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    @event.listens_for(engine, "begin")
    def _begin_immediate(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    Base.metadata.create_all(engine)
    return engine


def test_concurrent_bookings_respect_capacity_cap(tmp_path):
    engine = _concurrency_engine(tmp_path, "concurrent_capacity.db")
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    setup = Session()
    try:
        restaurant, owner = make_restaurant(setup)
        _cat, item, _pv = make_menu_item(setup, restaurant, owner, price_cents=10000)
        offer, version = create_approved_offer(
            setup, restaurant, owner, [item.id], discount_percent=20,
            schedules=[schedule_dict(capacity_per_slot=1, booking_limit_per_diner=1)],
        )
        schedule = offer_workflow_service.schedules_for_version(setup, version.id)[0]
        slot_date = _local_today()
        setup.add(OfferSlotCapacity(
            schedule_id=schedule.id, offer_id=offer.id, slot_date=slot_date,
            capacity=1, booked_count=0,
        ))
        diner1 = make_user(setup, role=UserRole.DINER)
        diner2 = make_user(setup, role=UserRole.DINER)
        q1 = quote_service.create_quote(
            setup, offer_id=offer.id, diner_id=diner1.id, slot_date=slot_date,
            items=[{"menu_item_id": item.id}],
        )
        q2 = quote_service.create_quote(
            setup, offer_id=offer.id, diner_id=diner2.id, slot_date=slot_date,
            items=[{"menu_item_id": item.id}],
        )
        offer_id, q1_id, q2_id = offer.id, q1.id, q2.id
        d1_id, d2_id = diner1.id, diner2.id
    finally:
        setup.close()

    barrier = threading.Barrier(2)
    results = []
    lock = threading.Lock()

    def worker(quote_id, diner_id, key):
        db = Session()
        try:
            barrier.wait(timeout=10)
            booking, _replayed = quote_service.book_quote(
                db, quote_id=quote_id, diner_id=diner_id, idempotency_key=key
            )
            with lock:
                results.append(("ok", booking.id))
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            with lock:
                results.append(("err", type(exc).__name__, str(exc)))
        finally:
            db.close()

    threads = [
        threading.Thread(target=worker, args=(q1_id, d1_id, "conc-key-1")),
        threading.Thread(target=worker, args=(q2_id, d2_id, "conc-key-2")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    successes = [r for r in results if r[0] == "ok"]
    failures = [r for r in results if r[0] == "err"]
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert failures[0][1] == "ValueError", results
    assert "capacity" in failures[0][2].lower()
    assert all(not t.is_alive() for t in threads)

    check = Session()
    try:
        assert check.query(OfferBooking).filter(OfferBooking.offer_id == offer_id).count() == 1
        row = check.query(OfferSlotCapacity).filter(
            OfferSlotCapacity.offer_id == offer_id,
            OfferSlotCapacity.slot_date == slot_date,
        ).one()
        assert row.booked_count == 1 and row.capacity == 1
    finally:
        check.close()


def test_concurrent_double_book_same_quote_allows_single_consumption(tmp_path):
    engine = _concurrency_engine(tmp_path, "concurrent_quote.db")
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    setup = Session()
    try:
        restaurant, owner = make_restaurant(setup)
        _cat, item, _pv = make_menu_item(setup, restaurant, owner, price_cents=10000)
        offer, version = create_approved_offer(
            setup, restaurant, owner, [item.id], discount_percent=20,
            schedules=[schedule_dict(capacity_per_slot=5, booking_limit_per_diner=2)],
        )
        schedule = offer_workflow_service.schedules_for_version(setup, version.id)[0]
        slot_date = _local_today()
        setup.add(OfferSlotCapacity(
            schedule_id=schedule.id, offer_id=offer.id, slot_date=slot_date,
            capacity=5, booked_count=0,
        ))
        diner = make_user(setup, role=UserRole.DINER)
        quote = quote_service.create_quote(
            setup, offer_id=offer.id, diner_id=diner.id, slot_date=slot_date,
            items=[{"menu_item_id": item.id}],
        )
        offer_id, quote_id, diner_id = offer.id, quote.id, diner.id
    finally:
        setup.close()

    barrier = threading.Barrier(2)
    results = []
    lock = threading.Lock()

    def worker(key):
        db = Session()
        try:
            barrier.wait(timeout=10)
            booking, _replayed = quote_service.book_quote(
                db, quote_id=quote_id, diner_id=diner_id, idempotency_key=key
            )
            with lock:
                results.append(("ok", booking.id))
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            with lock:
                results.append(("err", type(exc).__name__, str(exc)))
        finally:
            db.close()

    threads = [
        threading.Thread(target=worker, args=("same-quote-key-1",)),
        threading.Thread(target=worker, args=("same-quote-key-2",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    successes = [r for r in results if r[0] == "ok"]
    failures = [r for r in results if r[0] == "err"]
    assert len(successes) == 1, results
    assert len(failures) == 1 and failures[0][1] == "ValueError", results
    check = Session()
    try:
        assert check.query(OfferBooking).filter(OfferBooking.offer_id == offer_id).count() == 1
        quote_row = check.get(OfferQuote, quote_id)
        assert quote_row.status == QuoteStatus.BOOKED
    finally:
        check.close()


def test_public_booking_info_exposes_approved_schedule_and_eligible_items(
    api_client, db_session
):
    restaurant, owner = make_restaurant(db_session)
    _cat, item, _pv = make_menu_item(db_session, restaurant, owner, price_cents=7000)
    offer, version = create_approved_offer(
        db_session, restaurant, owner, [item.id], discount_percent=10,
        schedules=[schedule_dict(capacity_per_slot=4, booking_limit_per_diner=1)],
    )
    res = api_client.get(f"/api/v1/offers/{offer.id}/booking-info")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["offer_id"] == offer.id and body["version_no"] == version.version_no
    assert body["approval_status"] == "APPROVED"
    assert body["eligible_item_ids"] == [item.id]
    assert len(body["schedules"]) == 1
    assert body["schedules"][0]["capacity_per_slot"] == 4
