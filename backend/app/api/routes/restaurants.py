from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_restaurant
from app.db.session import get_db
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.restaurant import RestaurantApplyRequest, RestaurantApplicationOut, RestaurantOut
from app.schemas.loyalty import (
    RewardBudgetUpdateRequest, RewardCatalogCreateRequest, RewardCatalogUpdateRequest,
)
from app.services import restaurant_service, analytics_service, reward_service

router = APIRouter(prefix="/api/v1/restaurants", tags=["restaurants"])


@router.get("", response_model=list[RestaurantOut])
def list_restaurants(db: Session = Depends(get_db)):
    return db.query(Restaurant).filter(Restaurant.is_active == True).all()  # noqa: E712


@router.get("/{restaurant_id}", response_model=RestaurantOut)
def get_restaurant(restaurant_id: str, db: Session = Depends(get_db)):
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    return restaurant


@router.post("/apply", response_model=RestaurantApplicationOut)
def apply(payload: RestaurantApplyRequest, db: Session = Depends(get_db)):
    application = restaurant_service.submit_application(db, payload.model_dump())
    return application


@router.get("/me/profile", response_model=RestaurantOut)
def my_restaurant(user: User = Depends(require_restaurant), db: Session = Depends(get_db)):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account yet")
    return restaurant


@router.get("/me/analytics")
def my_analytics(user: User = Depends(require_restaurant), db: Session = Depends(get_db)):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account yet")
    return analytics_service.restaurant_analytics(db, restaurant.id)


@router.get("/me/rewards")
def my_rewards(user: User = Depends(require_restaurant), db: Session = Depends(get_db)):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account yet")
    return reward_service.merchant_reward_summary(db, restaurant.id)


@router.put("/me/rewards/budget")
def update_budget(
    payload: RewardBudgetUpdateRequest,
    user: User = Depends(require_restaurant),
    db: Session = Depends(get_db),
):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account yet")
    try:
        reward_service.update_reward_budget(db, restaurant.id, payload.approved_budget_cents)
        db.commit()
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    return reward_service.merchant_reward_summary(db, restaurant.id)


@router.post("/me/rewards/catalog")
def create_catalog_item(
    payload: RewardCatalogCreateRequest,
    user: User = Depends(require_restaurant),
    db: Session = Depends(get_db),
):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account yet")
    try:
        item = reward_service.create_catalog_item(
            db, restaurant.id, payload.tier, payload.name, payload.description,
            payload.cost_cents, payload.stock_total,
        )
        db.commit()
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    return {
        "id": item.id,
        "tier": item.tier.value,
        "name": item.name,
        "description": item.description,
        "cost_cents": item.cost_cents,
        "stock_total": item.stock_total,
        "stock_remaining": item.stock_remaining,
        "is_active": item.is_active,
        "is_simulated": item.is_simulated,
        "simulation_label": item.simulation_label,
    }


@router.patch("/me/rewards/catalog/{item_id}")
def update_catalog_item(
    item_id: str,
    payload: RewardCatalogUpdateRequest,
    user: User = Depends(require_restaurant),
    db: Session = Depends(get_db),
):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account yet")
    try:
        item = reward_service.set_catalog_item_active(
            db, restaurant.id, item_id, payload.is_active
        )
        db.commit()
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    return {
        "id": item.id,
        "tier": item.tier.value,
        "name": item.name,
        "description": item.description,
        "cost_cents": item.cost_cents,
        "stock_total": item.stock_total,
        "stock_remaining": item.stock_remaining,
        "is_active": item.is_active,
        "is_simulated": item.is_simulated,
        "simulation_label": item.simulation_label,
    }
