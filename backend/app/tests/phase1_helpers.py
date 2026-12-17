"""Shared builders for Phase 1 foundation tests (B01-B03, C01-C03)."""
from __future__ import annotations

import uuid
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.core.security import create_access_token
from app.models.restaurant import Restaurant
from app.models.user import User, UserRole
from app.services import menu_service, offer_workflow_service

KATHMANDU = ZoneInfo("Asia/Kathmandu")


def auth_headers(user: User) -> dict[str, str]:
    token = create_access_token(user.id, user.role.value)
    return {"Authorization": f"Bearer {token}"}


def make_user(
    db,
    *,
    role: UserRole = UserRole.DINER,
    email: str | None = None,
    phone: str | None = None,
    full_name: str | None = None,
) -> User:
    if role == UserRole.DINER:
        phone = phone or f"+97798{uuid.uuid4().int % 10**8:08d}"
        user = User(phone_number=phone, full_name=full_name or "Diner", role=role)
    else:
        email = email or f"{role.value.lower()}-{uuid.uuid4().hex[:8]}@test.com"
        user = User(email=email, full_name=full_name or role.value.title(), role=role)
    db.add(user)
    db.flush()
    return user


def make_restaurant(
    db, *, name: str | None = None, owner: User | None = None
) -> tuple[Restaurant, User]:
    owner = owner or make_user(db, role=UserRole.RESTAURANT)
    tag = uuid.uuid4().hex[:6]
    restaurant = Restaurant(
        owner_user_id=owner.id,
        name=name or f"Test Bistro {tag}",
        cuisine="Test",
        address="1 Test St",
        description="Test restaurant",
        phone="+977-1-0000000",
        email=owner.email or f"r-{tag}@test.com",
        opening_hours="09:00-23:00",
        seating_capacity=40,
        timezone="Asia/Kathmandu",
    )
    db.add(restaurant)
    db.flush()
    return restaurant, owner


def make_menu_item(
    db,
    restaurant: Restaurant,
    owner: User,
    *,
    name: str | None = None,
    price_cents: int = 10000,
    effective_from: datetime | None = None,
    note: str | None = None,
):
    tag = uuid.uuid4().hex[:6]
    category = menu_service.create_category(
        db, restaurant.id, owner, f"Cat {tag}"
    )
    item = menu_service.create_item(
        db, restaurant.id, owner, name or f"Item {tag}", category.id, "Test item"
    )
    version = menu_service.add_price_version(
        db,
        restaurant.id,
        owner,
        item.id,
        price_cents,
        effective_from=effective_from or datetime(2020, 1, 1, tzinfo=timezone.utc),
        note=note or "initial",
    )
    return category, item, version


def schedule_dict(
    *,
    day_of_week: int | None = None,
    start_time: time = time(0, 0),
    end_time: time = time(23, 59),
    valid_from=None,
    valid_to=None,
    capacity_per_slot: int = 2,
    booking_limit_per_diner: int = 1,
    timezone_name: str = "Asia/Kathmandu",
    at_utc: datetime | None = None,
) -> dict:
    now = at_utc or datetime.now(timezone.utc)
    today = now.astimezone(KATHMANDU).date()
    return {
        "day_of_week": day_of_week,
        "start_time": start_time.isoformat(),
        "end_time": end_time.isoformat(),
        "valid_from": (valid_from or today).isoformat(),
        "valid_to": (valid_to or (today + timedelta(days=7))).isoformat(),
        "capacity_per_slot": capacity_per_slot,
        "booking_limit_per_diner": booking_limit_per_diner,
        "timezone": timezone_name,
    }


def _service_schedules(schedules: list[dict]) -> list[dict]:
    from datetime import date as date_type, time as time_type

    converted = []
    for raw in schedules:
        row = dict(raw)
        if isinstance(row.get("start_time"), str):
            row["start_time"] = time_type.fromisoformat(row["start_time"])
        if isinstance(row.get("end_time"), str):
            row["end_time"] = time_type.fromisoformat(row["end_time"])
        if isinstance(row.get("valid_from"), str):
            row["valid_from"] = date_type.fromisoformat(row["valid_from"])
        if isinstance(row.get("valid_to"), str):
            row["valid_to"] = date_type.fromisoformat(row["valid_to"])
        converted.append(row)
    return converted


def draft_payload(
    *,
    title: str = "Test Offer",
    discount_percent: int = 20,
    eligible_item_ids: list[str] | None = None,
    schedules: list[dict] | None = None,
    timezone_name: str = "Asia/Kathmandu",
    discount_cap_cents: int | None = None,
    min_purchase_cents: int = 0,
) -> dict:
    payload = {
        "title": title,
        "description": "Test offer description",
        "discount_percent": discount_percent,
        "discount_type": "PERCENT",
        "min_purchase_cents": min_purchase_cents,
        "eligible_item_ids": eligible_item_ids or [],
        "stacking_policy": "NO_STACKING",
        "timezone": timezone_name,
        "schedules": schedules or [schedule_dict()],
    }
    if discount_cap_cents is not None:
        payload["discount_cap_cents"] = discount_cap_cents
    return payload


def create_approved_offer(
    db,
    restaurant: Restaurant,
    owner: User,
    item_ids: list[str],
    *,
    title: str = "Test Offer",
    discount_percent: int = 20,
    schedules: list[dict] | None = None,
    discount_cap_cents: int | None = None,
    min_purchase_cents: int = 0,
    timezone_name: str = "Asia/Kathmandu",
    at_utc: datetime | None = None,
):
    data = draft_payload(
        title=title,
        discount_percent=discount_percent,
        eligible_item_ids=item_ids,
        schedules=schedules,
        timezone_name=timezone_name,
        discount_cap_cents=discount_cap_cents,
        min_purchase_cents=min_purchase_cents,
    )
    now = at_utc or datetime.now(timezone.utc)
    if schedules is None:
        data["schedules"] = [schedule_dict(at_utc=now)]
    data["schedules"] = _service_schedules(data["schedules"])
    offer = offer_workflow_service.create_offer_draft(db, restaurant.id, owner, data)
    offer_workflow_service.submit_offer_for_approval(db, offer, owner)
    version = offer_workflow_service.approve_offer(db, offer, owner, at_utc=now)
    db.refresh(offer)
    return offer, version


def create_staff_via_service(db, restaurant, owner, role="CASHIER"):
    from app.services import staff_service

    tag = uuid.uuid4().hex[:8]
    return staff_service.create_staff(
        db,
        restaurant_id=restaurant.id,
        actor=owner,
        email=f"{role.lower()}-{tag}@test.com",
        password="password123",
        full_name=f"{role.title()} {tag}",
        role=role,
    )
