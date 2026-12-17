from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import require_diner, require_merchant_actor, require_restaurant
from app.db.session import get_db
from app.models.user import User
from app.schemas.loyalty import (
    DinerRewardsOverviewOut, LoyaltyAccountOut, LoyaltyRedeemRequest,
    RewardEntitlementOut, RewardRedeemRequest,
)
from app.services import authz_service, loyalty_service, reward_service, restaurant_service

router = APIRouter(prefix="/api/v1/loyalty", tags=["loyalty"])


@router.get("", response_model=LoyaltyAccountOut)
def my_loyalty(user: User = Depends(require_diner), db: Session = Depends(get_db)):
    account, activity = loyalty_service.get_account_with_activity(db, user.id)
    return LoyaltyAccountOut(
        points_balance=account.points_balance,
        lifetime_points_earned=account.lifetime_points_earned,
        credits_available_cents=account.credits_available_cents,
        recent_activity=activity,
    )


@router.post("/redeem", response_model=LoyaltyAccountOut)
def redeem(payload: LoyaltyRedeemRequest, user: User = Depends(require_diner), db: Session = Depends(get_db)):
    try:
        loyalty_service.redeem_points_for_credit(db, user.id, payload.points)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    account, activity = loyalty_service.get_account_with_activity(db, user.id)
    return LoyaltyAccountOut(
        points_balance=account.points_balance,
        lifetime_points_earned=account.lifetime_points_earned,
        credits_available_cents=account.credits_available_cents,
        recent_activity=activity,
    )


@router.get("/rewards", response_model=DinerRewardsOverviewOut)
def my_rewards(user: User = Depends(require_diner), db: Session = Depends(get_db)):
    overview = reward_service.get_diner_loyalty_overview(db, user.id)
    db.commit()
    return overview


@router.post("/rewards/{entitlement_id}/claim", response_model=RewardEntitlementOut)
def claim_reward(entitlement_id: str, user: User = Depends(require_diner), db: Session = Depends(get_db)):
    try:
        entitlement = reward_service.claim_reward(db, entitlement_id, user.id)
        db.commit()
    except ValueError as e:
        db.rollback()
        status_code = 404 if "not found" in str(e).lower() else 400
        raise HTTPException(status_code=status_code, detail=str(e))
    overview = reward_service.get_diner_loyalty_overview(db, user.id)
    for item in overview["entitlements"]:
        if item["id"] == entitlement.id:
            return item
    raise HTTPException(status_code=404, detail="Reward not found")


@router.post("/rewards/redeem")
def redeem_reward(payload: RewardRedeemRequest, user: User = Depends(require_merchant_actor), db: Session = Depends(get_db)):
    restaurant = authz_service.resolve_actor_restaurant(db, user)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account")
    try:
        authz_service.ensure_permission(db, user, "rewards:redeem", restaurant.id)
        entitlement = reward_service.redeem_reward(
            db, payload.redemption_code.strip().upper(), restaurant.id, actor=user
        )
        authz_service.record_audit(
            db,
            actor=user,
            action="REWARD_REDEEMED",
            target_type="reward_entitlement",
            target_id=entitlement.id,
            restaurant_id=restaurant.id,
            metadata={"tier": entitlement.tier.value, "cost_cents": entitlement.cost_cents},
        )
        db.commit()
    except PermissionError as e:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    return {
        "id": entitlement.id,
        "status": entitlement.status.value,
        "redeemed_at": entitlement.redeemed_at,
        "redemption_code": entitlement.redemption_code,
        "cost_cents": entitlement.cost_cents,
        "is_simulated": True,
        "simulation_label": entitlement.simulation_label,
    }
