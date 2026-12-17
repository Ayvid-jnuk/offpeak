import enum
import uuid
from datetime import date as date_type, datetime

from sqlalchemy import (
    String, Enum, DateTime, Date, Integer, ForeignKey, func, Boolean, Text,
    UniqueConstraint, CheckConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LoyaltyTier(str, enum.Enum):
    NEWCOMER = "NEWCOMER"
    SILVER = "SILVER"
    GOLD = "GOLD"
    PLATINUM = "PLATINUM"


class RewardEntitlementStatus(str, enum.Enum):
    RESERVED_BUDGET = "RESERVED_BUDGET"
    ISSUED = "ISSUED"
    CLAIMED = "CLAIMED"
    REDEEMED = "REDEEMED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class RewardReservationStatus(str, enum.Enum):
    RESERVED = "RESERVED"
    CONSUMED = "CONSUMED"
    RELEASED = "RELEASED"
    EXPIRED = "EXPIRED"


class LoyaltyPolicyVersion(Base):
    __tablename__ = "loyalty_policy_versions"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "version", name="uq_loyalty_policy_restaurant_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    version: Mapped[str] = mapped_column(String(64))
    rules_json: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoyaltyQualificationEvent(Base):
    """Event-sourced qualifying visit derived only from verified non-reversed payments."""
    __tablename__ = "loyalty_qualification_events"
    __table_args__ = (
        UniqueConstraint("verified_payment_id", name="uq_qualification_verified_payment"),
        UniqueConstraint(
            "restaurant_id", "diner_id", "qualifying_date",
            name="uq_qualification_one_per_day",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    diner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    verified_payment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("verified_payments.id"), index=True
    )
    claim_id: Mapped[str] = mapped_column(String(36), ForeignKey("offer_claims.id"))
    policy_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("loyalty_policy_versions.id")
    )
    qualifying_date: Mapped[date_type] = mapped_column(Date, index=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reversal_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RewardBudget(Base):
    __tablename__ = "reward_budgets"
    __table_args__ = (
        CheckConstraint("approved_budget_cents >= 0", name="ck_reward_budget_approved_nonneg"),
        CheckConstraint("reserved_cents >= 0", name="ck_reward_budget_reserved_nonneg"),
        CheckConstraint("consumed_cents >= 0", name="ck_reward_budget_consumed_nonneg"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("restaurants.id"), unique=True, index=True
    )
    approved_budget_cents: Mapped[int] = mapped_column(Integer, default=0)
    reserved_cents: Mapped[int] = mapped_column(Integer, default=0)
    consumed_cents: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="NPR")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RewardCatalogItem(Base):
    __tablename__ = "reward_catalog_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    tier: Mapped[LoyaltyTier] = mapped_column(Enum(LoyaltyTier), index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    cost_cents: Mapped[int] = mapped_column(Integer)  # incremental cost, not menu retail price
    stock_total: Mapped[int] = mapped_column(Integer, default=0)  # 0 = unlimited for staging demo
    stock_remaining: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    simulation_label: Mapped[str] = mapped_column(String(160), default="SIMULATED — NO REAL MONEY MOVED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RewardBudgetReservation(Base):
    __tablename__ = "reward_budget_reservations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    budget_id: Mapped[str] = mapped_column(String(36), ForeignKey("reward_budgets.id"), index=True)
    amount_cents: Mapped[int] = mapped_column(Integer)
    status: Mapped[RewardReservationStatus] = mapped_column(
        Enum(RewardReservationStatus), default=RewardReservationStatus.RESERVED, index=True
    )
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RewardEntitlement(Base):
    """Immutable benefit entitlement instance; duplicate issuance prevented by unique constraint."""
    __tablename__ = "reward_entitlements"
    __table_args__ = (
        UniqueConstraint(
            "restaurant_id", "diner_id", "policy_version_id", "period", "benefit_key",
            name="uq_reward_entitlement_period_benefit",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    diner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    policy_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("loyalty_policy_versions.id")
    )
    catalog_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("reward_catalog_items.id"))
    budget_reservation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reward_budget_reservations.id"), unique=True
    )
    tier: Mapped[LoyaltyTier] = mapped_column(Enum(LoyaltyTier))
    benefit_key: Mapped[str] = mapped_column(String(64))
    period: Mapped[str] = mapped_column(String(7), index=True)  # YYYY-MM Asia/Kathmandu
    cost_cents: Mapped[int] = mapped_column(Integer)
    status: Mapped[RewardEntitlementStatus] = mapped_column(
        Enum(RewardEntitlementStatus), default=RewardEntitlementStatus.RESERVED_BUDGET, index=True
    )
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    simulation_label: Mapped[str] = mapped_column(String(160), default="SIMULATED — NO REAL MONEY MOVED")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    redemption_code: Mapped[str | None] = mapped_column(String(32), unique=True, index=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RewardRedemption(Base):
    __tablename__ = "reward_redemptions"
    __table_args__ = (
        UniqueConstraint("entitlement_id", name="uq_reward_redemption_entitlement"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    entitlement_id: Mapped[str] = mapped_column(String(36), ForeignKey("reward_entitlements.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    diner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    catalog_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("reward_catalog_items.id"))
    cost_cents: Mapped[int] = mapped_column(Integer)
    redemption_code: Mapped[str] = mapped_column(String(32))
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    simulation_label: Mapped[str] = mapped_column(String(160), default="SIMULATED — NO REAL MONEY MOVED")
    redeemed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
