from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class CheckoutRequest(BaseModel):
    claim_id: str
    original_amount_cents: int = Field(gt=0, le=100_000_000)
    merchant_idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)
    # Staging-only simulation control; no real provider outcome exists.
    simulated_outcome: Literal["SUCCESS", "FAILURE", "UNKNOWN"] = "SUCCESS"


class TransactionOut(BaseModel):
    id: str
    claim_id: str
    offer_id: str
    diner_id: str
    restaurant_id: str
    original_amount_cents: int
    discount_amount_cents: int
    final_amount_cents: int
    platform_commission_cents: int
    restaurant_payout_cents: int
    currency: str
    status: str
    payment_intent_id: str | None = None
    verified_payment_id: str | None = None
    plan_type: str | None = None
    plan_contract_version: str | None = None
    is_simulated: bool = True
    simulation_label: str = "SIMULATED — NO REAL MONEY MOVED"
    created_at: datetime

    class Config:
        from_attributes = True


class RewardIssuedOut(BaseModel):
    id: str
    restaurant_id: str
    tier: str
    benefit_key: str
    period: str
    cost_cents: int
    status: str
    expires_at: datetime
    is_simulated: bool = True
    simulation_label: str = "SIMULATED — NO REAL MONEY MOVED"

    class Config:
        from_attributes = True


class CheckoutResponse(BaseModel):
    payment_intent_id: str
    payment_status: str
    is_simulated: bool = True
    simulation_label: str = "SIMULATED — NO REAL MONEY MOVED"
    replayed: bool = False
    transaction: TransactionOut | None = None
    reward_entitlement: RewardIssuedOut | None = None
