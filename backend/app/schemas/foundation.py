from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from pydantic import BaseModel, EmailStr, Field


# ---------------------------------------------------------------------------
# Onboarding verification gates (B02)
# ---------------------------------------------------------------------------
class VerificationOut(BaseModel):
    id: str
    application_id: str
    kind: str
    status: str
    evidence_ref: str | None
    notes: str | None
    reviewed_by_admin_id: str | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class VerificationReviewRequest(BaseModel):
    status: str  # VERIFIED or REJECTED
    notes: str | None = None
    evidence_ref: str | None = None


# ---------------------------------------------------------------------------
# Staff (B01 / B03)
# ---------------------------------------------------------------------------
class StaffCreateRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    full_name: str = Field(min_length=1, max_length=255)
    role: str = "CASHIER"  # MANAGER or CASHIER


class StaffUpdateRequest(BaseModel):
    is_active: bool | None = None
    role: str | None = None


class StaffOut(BaseModel):
    id: str
    user_id: str
    restaurant_id: str
    email: str | None
    full_name: str | None
    role: str
    is_active: bool
    created_at: datetime


# ---------------------------------------------------------------------------
# Menu & versioned prices (C01)
# ---------------------------------------------------------------------------
class MenuCategoryCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    display_order: int = 0


class MenuCategoryOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    display_order: int
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class MenuItemCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    category_id: str | None = None
    description: str | None = None


class MenuItemUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    category_id: str | None = None
    is_active: bool | None = None


class MenuPriceCreateRequest(BaseModel):
    price_cents: int = Field(gt=0)
    effective_from: datetime | None = None
    note: str | None = None


class MenuPriceVersionOut(BaseModel):
    id: str
    menu_item_id: str
    restaurant_id: str
    version_no: int
    price_cents: int
    currency: str
    effective_from: datetime
    effective_to: datetime | None
    created_by_user_id: str | None
    note: str | None
    created_at: datetime

    class Config:
        from_attributes = True


class MenuItemOut(BaseModel):
    id: str
    restaurant_id: str
    category_id: str | None
    name: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    current_price_cents: int | None = None
    current_price_version_id: str | None = None
    price_versions: list[MenuPriceVersionOut] = []


class MenuOut(BaseModel):
    restaurant_id: str
    categories: list[MenuCategoryOut]
    items: list[MenuItemOut]


# ---------------------------------------------------------------------------
# Versioned offer editor & schedules (C02)
# ---------------------------------------------------------------------------
class OfferScheduleInput(BaseModel):
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    start_time: time
    end_time: time
    valid_from: date
    valid_to: date
    capacity_per_slot: int = Field(gt=0)
    booking_limit_per_diner: int = Field(default=1, gt=0)
    timezone: str | None = None


class OfferDraftCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    discount_percent: int = Field(gt=0, le=100)
    discount_type: str = "PERCENT"
    discount_cap_cents: int | None = Field(default=None, gt=0)
    min_purchase_cents: int = Field(default=0, ge=0)
    baseline_price_source: str | None = "MENU_PRICE_VERSION"
    eligible_item_ids: list[str] = Field(default_factory=list)
    stacking_policy: str = "NO_STACKING"
    timezone: str = "Asia/Kathmandu"
    schedules: list[OfferScheduleInput] = Field(min_length=1)


class OfferDraftUpdateRequest(BaseModel):
    title: str | None = None
    description: str | None = None
    discount_percent: int | None = Field(default=None, gt=0, le=100)
    discount_type: str | None = None
    discount_cap_cents: int | None = Field(default=None, gt=0)
    min_purchase_cents: int | None = Field(default=None, ge=0)
    baseline_price_source: str | None = None
    eligible_item_ids: list[str] | None = None
    stacking_policy: str | None = None
    timezone: str | None = None
    schedules: list[OfferScheduleInput] | None = None


class OfferScheduleOut(BaseModel):
    id: str
    offer_id: str
    offer_version_id: str
    restaurant_id: str
    day_of_week: int | None
    start_time: time
    end_time: time
    valid_from: date
    valid_to: date
    timezone: str
    capacity_per_slot: int
    booking_limit_per_diner: int
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class OfferVersionOut(BaseModel):
    id: str
    offer_id: str
    restaurant_id: str
    version_no: int
    title: str
    description: str | None
    discount_percent: int
    discount_type: str
    discount_cap_cents: int | None
    min_purchase_cents: int
    baseline_price_source: str | None
    eligible_item_ids: list[str] = []
    stacking_policy: str
    timezone: str
    approval_status: str
    content_hash: str | None
    created_by_user_id: str | None
    approved_by_user_id: str | None
    approved_at: datetime | None
    created_at: datetime
    schedules: list[OfferScheduleOut] = []


# ---------------------------------------------------------------------------
# Quotes, bookings, one-time validation (C03)
# ---------------------------------------------------------------------------
class QuoteItemRequest(BaseModel):
    menu_item_id: str
    quantity: int = Field(default=1, gt=0)


class QuoteCreateRequest(BaseModel):
    offer_id: str
    schedule_id: str | None = None
    slot_date: date
    items: list[QuoteItemRequest] = Field(min_length=1)


class QuoteOut(BaseModel):
    id: str
    quote_ref: str
    offer_id: str
    offer_version_id: str
    restaurant_id: str
    schedule_id: str
    diner_id: str
    slot_date: date
    subtotal_cents: int
    discount_amount_cents: int
    total_cents: int
    currency: str
    baseline_snapshot: dict[str, Any]
    offer_snapshot: dict[str, Any]
    quote_hash: str
    quote_signature: str
    status: str
    expires_at: datetime
    created_at: datetime
    booked_at: datetime | None


class BookQuoteRequest(BaseModel):
    idempotency_key: str | None = Field(default=None, max_length=160)


class BookingOut(BaseModel):
    id: str
    booking_ref: str
    booking_code: str
    quote_id: str
    offer_id: str
    offer_version_id: str
    restaurant_id: str
    schedule_id: str
    diner_id: str
    slot_date: date
    slot_start_at: datetime
    slot_end_at: datetime
    subtotal_cents: int
    discount_amount_cents: int
    total_cents: int
    currency: str
    status: str
    idempotency_key: str | None
    valid_until: datetime
    validated_at: datetime | None
    validated_by_user_id: str | None
    created_at: datetime
    replayed: bool = False

    class Config:
        from_attributes = True


class BookingValidateRequest(BaseModel):
    booking_code: str = Field(min_length=4, max_length=64)


# ---------------------------------------------------------------------------
# Plan management & audit (B03)
# ---------------------------------------------------------------------------
class PlanUpdateRequest(BaseModel):
    plan_type: str  # PERFORMANCE / ANNUAL
    contract_version: str = Field(min_length=1, max_length=64)
    commission_rate: str | None = None
    annual_fee_cents: int = 0


class AuditEventOut(BaseModel):
    id: str
    actor_user_id: str | None
    actor_role: str
    restaurant_id: str | None
    action: str
    target_type: str
    target_id: str
    metadata_json: str
    created_at: datetime

    class Config:
        from_attributes = True
