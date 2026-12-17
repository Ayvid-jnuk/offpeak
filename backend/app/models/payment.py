import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    String, Enum, DateTime, Integer, ForeignKey, func, Boolean, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PaymentIntentStatus(str, enum.Enum):
    CREATED = "CREATED"
    PROVIDER_PENDING = "PROVIDER_PENDING"
    SUCCEEDED = "SUCCEEDED"
    SETTLEMENT_PENDING = "SETTLEMENT_PENDING"
    SETTLED = "SETTLED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    UNKNOWN = "UNKNOWN"  # local timeout / reconcile — never a declaration of failure
    REFUND_PENDING = "REFUND_PENDING"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"
    REFUNDED = "REFUNDED"
    DISPUTED = "DISPUTED"
    CHARGEBACK = "CHARGEBACK"


class PaymentIntent(Base):
    """Staging-only simulated payment intent with a strict state machine.

    Amounts are integer paisa (NPR minor units). The offer discount and plan
    contract are snapshotted when the intent is created.
    """
    __tablename__ = "payment_intents"
    __table_args__ = (
        UniqueConstraint("provider", "merchant_idempotency_key", name="uq_payment_intent_provider_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    claim_id: Mapped[str] = mapped_column(String(36), ForeignKey("offer_claims.id"), index=True)
    offer_id: Mapped[str] = mapped_column(String(36), ForeignKey("offers.id"), index=True)
    diner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    plan_contract_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("merchant_plan_contracts.id"), index=True
    )

    provider: Mapped[str] = mapped_column(String(32), default="SIMULATED")
    provider_intent_ref: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    merchant_idempotency_key: Mapped[str] = mapped_column(String(160))

    amount_original_cents: Mapped[int] = mapped_column(Integer)
    discount_percent: Mapped[int] = mapped_column(Integer)
    discount_amount_cents: Mapped[int] = mapped_column(Integer)
    collected_amount_cents: Mapped[int] = mapped_column(Integer)
    platform_commission_cents: Mapped[int] = mapped_column(Integer)
    merchant_payable_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="NPR")
    plan_type: Mapped[str] = mapped_column(String(32))
    plan_contract_version: Mapped[str] = mapped_column(String(64))

    status: Mapped[PaymentIntentStatus] = mapped_column(
        Enum(PaymentIntentStatus), default=PaymentIntentStatus.CREATED, index=True
    )
    refunded_amount_cents: Mapped[int] = mapped_column(Integer, default=0)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    simulation_label: Mapped[str] = mapped_column(String(160), default="SIMULATED — NO REAL MONEY MOVED")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProviderEventRaw(Base):
    """Raw simulated provider event with provider-level dedup key."""
    __tablename__ = "provider_events_raw"
    __table_args__ = (
        UniqueConstraint("provider", "provider_event_id", name="uq_provider_event_dedup"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    provider: Mapped[str] = mapped_column(String(32), default="SIMULATED")
    provider_event_id: Mapped[str] = mapped_column(String(160))
    event_type: Mapped[str] = mapped_column(String(64))
    provider_intent_ref: Mapped[str] = mapped_column(String(120), index=True)
    payload: Mapped[str] = mapped_column(Text)
    signature_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    processing_result: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    simulation_label: Mapped[str] = mapped_column(String(160), default="SIMULATED — NO REAL MONEY MOVED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VerifiedPayment(Base):
    """One logical completed simulated payment per claim, enforced by unique keys."""
    __tablename__ = "verified_payments"
    __table_args__ = (
        UniqueConstraint("claim_id", name="uq_verified_payment_claim"),
        UniqueConstraint("payment_intent_id", name="uq_verified_payment_intent"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    payment_intent_id: Mapped[str] = mapped_column(String(36), ForeignKey("payment_intents.id"), index=True)
    claim_id: Mapped[str] = mapped_column(String(36), ForeignKey("offer_claims.id"), index=True)
    offer_id: Mapped[str] = mapped_column(String(36), ForeignKey("offers.id"), index=True)
    diner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    provider: Mapped[str] = mapped_column(String(32), default="SIMULATED")
    provider_transaction_ref: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    amount_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="NPR")
    plan_type: Mapped[str] = mapped_column(String(32))
    plan_contract_version: Mapped[str] = mapped_column(String(64))
    commission_cents: Mapped[int] = mapped_column(Integer)
    payable_cents: Mapped[int] = mapped_column(Integer)
    refunded_amount_cents: Mapped[int] = mapped_column(Integer, default=0)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    simulation_label: Mapped[str] = mapped_column(String(160), default="SIMULATED — NO REAL MONEY MOVED")
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RefundStatus(str, enum.Enum):
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class Refund(Base):
    """Separate simulated refund/reversal record — never deletes financial history."""
    __tablename__ = "refunds"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_refund_idempotency_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    payment_intent_id: Mapped[str] = mapped_column(String(36), ForeignKey("payment_intents.id"), index=True)
    verified_payment_id: Mapped[str] = mapped_column(String(36), ForeignKey("verified_payments.id"), index=True)
    amount_cents: Mapped[int] = mapped_column(Integer)
    refunded_commission_cents: Mapped[int] = mapped_column(Integer)
    reversed_payable_cents: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[RefundStatus] = mapped_column(Enum(RefundStatus), default=RefundStatus.COMPLETED)
    idempotency_key: Mapped[str] = mapped_column(String(160))
    ledger_journal_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ledger_journals.id"), nullable=True
    )
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    simulation_label: Mapped[str] = mapped_column(String(160), default="SIMULATED — NO REAL MONEY MOVED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
