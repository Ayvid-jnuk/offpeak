from datetime import datetime
from pydantic import BaseModel, Field


class PaymentIntentOut(BaseModel):
    id: str
    claim_id: str
    offer_id: str
    diner_id: str
    restaurant_id: str
    provider: str
    provider_intent_ref: str
    merchant_idempotency_key: str
    amount_original_cents: int
    discount_percent: int
    discount_amount_cents: int
    collected_amount_cents: int
    platform_commission_cents: int
    merchant_payable_cents: int
    currency: str
    plan_type: str
    plan_contract_version: str
    status: str
    refunded_amount_cents: int
    failure_reason: str | None
    is_simulated: bool
    simulation_label: str
    created_at: datetime
    completed_at: datetime | None
    settled_at: datetime | None

    class Config:
        from_attributes = True


class SimulatedProviderEventRequest(BaseModel):
    provider: str = "SIMULATED"
    provider_event_id: str = Field(min_length=1, max_length=160)
    event_type: str
    provider_intent_ref: str
    amount_cents: int
    currency: str = "NPR"
    restaurant_id: str
    claim_id: str | None = None
    outcome: str
    occurred_at: str | None = None
    signature: str


class RefundRequest(BaseModel):
    amount_cents: int = Field(gt=0, le=100_000_000)
    reason: str | None = Field(default=None, max_length=255)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)


class RefundOut(BaseModel):
    id: str
    payment_intent_id: str
    verified_payment_id: str
    amount_cents: int
    refunded_commission_cents: int
    reversed_payable_cents: int
    reason: str | None
    status: str
    idempotency_key: str
    ledger_journal_id: str | None
    is_simulated: bool
    simulation_label: str
    created_at: datetime

    class Config:
        from_attributes = True
