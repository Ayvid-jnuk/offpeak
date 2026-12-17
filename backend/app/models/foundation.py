"""Phase 1 foundation models: identities/staff, onboarding gates, menu
pricing versions, versioned offers/schedules, quotes and bookings.
All identifiers are string UUIDs, monetary amounts are integer NPR paisa.
"""
import enum
import uuid
from datetime import date as date_type, datetime, time

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, Enum, ForeignKey, Integer,
    String, Text, Time, UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class StaffRole(str, enum.Enum):
    MANAGER = "MANAGER"
    CASHIER = "CASHIER"


class VerificationKind(str, enum.Enum):
    IDENTITY = "IDENTITY"
    BRANCH = "BRANCH"
    SETTLEMENT = "SETTLEMENT"


class VerificationStatus(str, enum.Enum):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


class OfferApprovalStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class QuoteStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    BOOKED = "BOOKED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class BookingStatus(str, enum.Enum):
    BOOKED = "BOOKED"
    VALIDATED = "VALIDATED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class MerchantStaff(Base):
    __tablename__ = "merchant_staff"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_merchant_staff_user"),
        UniqueConstraint("restaurant_id", "user_id", name="uq_merchant_staff_restaurant_user"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    role: Mapped[StaffRole] = mapped_column(Enum(StaffRole))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MerchantVerification(Base):
    """One verification gate per application: identity, branch and settlement."""
    __tablename__ = "merchant_verifications"
    __table_args__ = (
        UniqueConstraint("application_id", "kind", name="uq_merchant_verification_application_kind"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    application_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("restaurant_applications.id"), index=True
    )
    kind: Mapped[VerificationKind] = mapped_column(Enum(VerificationKind))
    status: Mapped[VerificationStatus] = mapped_column(
        Enum(VerificationStatus), default=VerificationStatus.PENDING, index=True
    )
    evidence_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_admin_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AuditEvent(Base):
    """Append-only audit trail for privileged/staff/merchant actions."""
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    actor_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(32))
    restaurant_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("restaurants.id"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(100), index=True)
    target_type: Mapped[str] = mapped_column(String(100))
    target_id: Mapped[str] = mapped_column(String(36))
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MenuCategory(Base):
    __tablename__ = "menu_categories"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "name", name="uq_menu_category_restaurant_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MenuItem(Base):
    __tablename__ = "menu_items"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "name", name="uq_menu_item_restaurant_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    category_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("menu_categories.id"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class MenuPriceVersion(Base):
    """Immutable price version. Price changes close the old version and append."""
    __tablename__ = "menu_price_versions"
    __table_args__ = (
        UniqueConstraint("menu_item_id", "version_no", name="uq_menu_price_item_version"),
        CheckConstraint("price_cents > 0", name="ck_menu_price_positive"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    menu_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("menu_items.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    price_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="NPR")
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OfferVersion(Base):
    __tablename__ = "offer_versions"
    __table_args__ = (
        UniqueConstraint("offer_id", "version_no", name="uq_offer_version_offer_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    offer_id: Mapped[str] = mapped_column(String(36), ForeignKey("offers.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    discount_percent: Mapped[int] = mapped_column(Integer)
    discount_type: Mapped[str] = mapped_column(String(32), default="PERCENT")
    discount_cap_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_purchase_cents: Mapped[int] = mapped_column(Integer, default=0)
    baseline_price_source: Mapped[str | None] = mapped_column(String(255), nullable=True)
    eligible_item_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    stacking_policy: Mapped[str] = mapped_column(String(64), default="NO_STACKING")
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kathmandu")
    approval_status: Mapped[OfferApprovalStatus] = mapped_column(
        Enum(OfferApprovalStatus), default=OfferApprovalStatus.DRAFT, index=True
    )
    content_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    approved_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OfferSchedule(Base):
    __tablename__ = "offer_schedules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    offer_id: Mapped[str] = mapped_column(String(36), ForeignKey("offers.id"), index=True)
    offer_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("offer_versions.id"), index=True
    )
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0=Mon..6=Sun, None=daily
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    valid_from: Mapped[date_type] = mapped_column(Date)
    valid_to: Mapped[date_type] = mapped_column(Date)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kathmandu")
    capacity_per_slot: Mapped[int] = mapped_column(Integer)
    booking_limit_per_diner: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OfferSlotCapacity(Base):
    """Atomic capacity counter per schedule/date slot."""
    __tablename__ = "offer_capacity_reservations"
    __table_args__ = (
        UniqueConstraint("schedule_id", "slot_date", name="uq_offer_capacity_schedule_date"),
        CheckConstraint("booked_count >= 0", name="ck_offer_capacity_nonneg"),
        CheckConstraint("booked_count <= capacity", name="ck_offer_capacity_not_over"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    schedule_id: Mapped[str] = mapped_column(String(36), ForeignKey("offer_schedules.id"), index=True)
    offer_id: Mapped[str] = mapped_column(String(36), ForeignKey("offers.id"), index=True)
    slot_date: Mapped[date_type] = mapped_column(Date, index=True)
    capacity: Mapped[int] = mapped_column(Integer)
    booked_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OfferChangeAudit(Base):
    __tablename__ = "offer_change_audit"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    offer_id: Mapped[str] = mapped_column(String(36), ForeignKey("offers.id"), index=True)
    offer_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("offer_versions.id"), nullable=True
    )
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    before_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OfferQuote(Base):
    __tablename__ = "offer_quotes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    quote_ref: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    offer_id: Mapped[str] = mapped_column(String(36), ForeignKey("offers.id"), index=True)
    offer_version_id: Mapped[str] = mapped_column(String(36), ForeignKey("offer_versions.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    schedule_id: Mapped[str] = mapped_column(String(36), ForeignKey("offer_schedules.id"), index=True)
    diner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    slot_date: Mapped[date_type] = mapped_column(Date, index=True)
    subtotal_cents: Mapped[int] = mapped_column(Integer)
    discount_amount_cents: Mapped[int] = mapped_column(Integer)
    total_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="NPR")
    baseline_snapshot_json: Mapped[str] = mapped_column(Text)
    offer_snapshot_json: Mapped[str] = mapped_column(Text)
    quote_hash: Mapped[str] = mapped_column(String(128))
    quote_signature: Mapped[str] = mapped_column(String(128))
    status: Mapped[QuoteStatus] = mapped_column(
        Enum(QuoteStatus), default=QuoteStatus.ACTIVE, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    booked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OfferBooking(Base):
    __tablename__ = "offer_bookings"
    __table_args__ = (
        UniqueConstraint("quote_id", name="uq_offer_booking_quote"),
        UniqueConstraint("idempotency_key", name="uq_offer_booking_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    booking_ref: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    booking_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    quote_id: Mapped[str] = mapped_column(String(36), ForeignKey("offer_quotes.id"), index=True)
    offer_id: Mapped[str] = mapped_column(String(36), ForeignKey("offers.id"), index=True)
    offer_version_id: Mapped[str] = mapped_column(String(36), ForeignKey("offer_versions.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    schedule_id: Mapped[str] = mapped_column(String(36), ForeignKey("offer_schedules.id"), index=True)
    diner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    slot_date: Mapped[date_type] = mapped_column(Date, index=True)
    slot_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    slot_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    subtotal_cents: Mapped[int] = mapped_column(Integer)
    discount_amount_cents: Mapped[int] = mapped_column(Integer)
    total_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="NPR")
    status: Mapped[BookingStatus] = mapped_column(
        Enum(BookingStatus), default=BookingStatus.BOOKED, index=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    validated_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
