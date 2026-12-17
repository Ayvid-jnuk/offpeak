from datetime import datetime
from pydantic import BaseModel, Field


class LoyaltyTxnOut(BaseModel):
    id: str
    type: str
    points: int
    reason: str
    created_at: datetime

    class Config:
        from_attributes = True


class LoyaltyAccountOut(BaseModel):
    points_balance: int
    lifetime_points_earned: int
    credits_available_cents: int
    recent_activity: list[LoyaltyTxnOut]
    currency: str = "NPR"
    is_simulated: bool = True
    simulation_label: str = "SIMULATED — NO REAL MONEY MOVED"


class LoyaltyRedeemRequest(BaseModel):
    points: int


class RewardEntitlementOut(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str
    tier: str
    benefit_name: str
    benefit_description: str | None = None
    period: str
    cost_cents: int
    status: str
    expires_at: datetime
    claimed_at: datetime | None = None
    redeemed_at: datetime | None = None
    redemption_code: str | None = None
    is_simulated: bool = True
    simulation_label: str = "SIMULATED — NO REAL MONEY MOVED"


class RestaurantTierProgressOut(BaseModel):
    restaurant_id: str
    restaurant_name: str
    diner_id: str
    policy_version: str
    as_of_date: str
    tier: str
    qualifying_visits_total: int
    tiers: dict
    is_simulated: bool = True
    simulation_label: str = "SIMULATED — NO REAL MONEY MOVED"


class DinerRewardsOverviewOut(BaseModel):
    tiers: list[RestaurantTierProgressOut]
    entitlements: list[RewardEntitlementOut]
    is_simulated: bool = True
    simulation_label: str = "SIMULATED — NO REAL MONEY MOVED"


class RewardRedeemRequest(BaseModel):
    redemption_code: str = Field(min_length=4, max_length=64)


class RewardBudgetUpdateRequest(BaseModel):
    approved_budget_cents: int = Field(ge=0, le=100_000_000)


class RewardCatalogCreateRequest(BaseModel):
    tier: str
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    cost_cents: int = Field(gt=0, le=100_000_000)
    stock_total: int = Field(default=0, ge=0)


class RewardCatalogUpdateRequest(BaseModel):
    is_active: bool
