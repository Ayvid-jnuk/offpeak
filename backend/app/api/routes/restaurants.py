from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_user, require_merchant_actor, require_restaurant,
)
from app.db.session import get_db
from app.models.plan import MerchantPlanType
from app.models.restaurant import Restaurant
from app.models.user import User, UserRole
from app.schemas.foundation import (
    MenuCategoryCreateRequest, MenuCategoryOut, MenuItemCreateRequest,
    MenuItemOut, MenuItemUpdateRequest, MenuOut, MenuPriceCreateRequest,
    MenuPriceVersionOut, PlanUpdateRequest,
)
from app.schemas.restaurant import RestaurantApplyRequest, RestaurantApplicationOut, RestaurantOut
from app.schemas.loyalty import (
    RewardBudgetUpdateRequest, RewardCatalogCreateRequest, RewardCatalogUpdateRequest,
)
from app.services import (
    analytics_service, authz_service, fee_service, menu_service,
    restaurant_service, reward_service,
)

router = APIRouter(prefix="/api/v1/restaurants", tags=["restaurants"])


def _merchant_restaurant(db: Session, user: User) -> Restaurant:
    restaurant = authz_service.resolve_actor_restaurant(db, user)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account")
    return restaurant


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


# ---------------------------------------------------------------------------
# Merchant menu & immutable price versions (C01) — owner + staff can read,
# only owner can write prices.
# ---------------------------------------------------------------------------
@router.get("/me/menu", response_model=MenuOut)
def my_menu(user: User = Depends(require_merchant_actor), db: Session = Depends(get_db)):
    restaurant = _merchant_restaurant(db, user)
    try:
        authz_service.ensure_permission(db, user, "menu:read", restaurant.id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return menu_service.build_menu(db, restaurant.id, include_versions=True)


@router.post("/me/menu/categories", response_model=MenuCategoryOut)
def create_menu_category(
    payload: MenuCategoryCreateRequest,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    restaurant = _merchant_restaurant(db, user)
    try:
        return menu_service.create_category(
            db, restaurant.id, user, payload.name, payload.display_order
        )
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/me/menu/items", response_model=MenuItemOut)
def create_menu_item(
    payload: MenuItemCreateRequest,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    restaurant = _merchant_restaurant(db, user)
    try:
        item = menu_service.create_item(
            db, restaurant.id, user, payload.name, payload.category_id, payload.description
        )
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return menu_service.serialize_item(db, item, include_versions=True)


@router.patch("/me/menu/items/{item_id}", response_model=MenuItemOut)
def update_menu_item(
    item_id: str,
    payload: MenuItemUpdateRequest,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    restaurant = _merchant_restaurant(db, user)
    try:
        item = menu_service.update_item(
            db, restaurant.id, user, item_id, payload.model_dump(exclude_unset=True)
        )
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return menu_service.serialize_item(db, item, include_versions=True)


@router.post("/me/menu/items/{item_id}/prices", response_model=MenuPriceVersionOut)
def create_menu_price_version(
    item_id: str,
    payload: MenuPriceCreateRequest,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    restaurant = _merchant_restaurant(db, user)
    try:
        return menu_service.add_price_version(
            db,
            restaurant.id,
            user,
            item_id,
            payload.price_cents,
            effective_from=payload.effective_from,
            note=payload.note,
        )
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/me/menu/items/{item_id}/prices", response_model=list[MenuPriceVersionOut])
def list_menu_price_versions(
    item_id: str,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    restaurant = _merchant_restaurant(db, user)
    try:
        authz_service.ensure_permission(db, user, "menu:prices:read", restaurant.id)
        menu_service.get_item_or_raise(db, restaurant.id, item_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return menu_service.list_price_versions(db, item_id)


# ---------------------------------------------------------------------------
# Merchant plan management — OWNER only (staff are denied plans:*).
# ---------------------------------------------------------------------------
@router.get("/me/plan")
def get_my_plan(user: User = Depends(require_restaurant), db: Session = Depends(get_db)):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account")
    try:
        authz_service.ensure_permission(db, user, "plans:read", restaurant.id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    contract = fee_service.get_active_plan_contract(db, restaurant.id)
    db.commit()
    return {
        "id": contract.id,
        "restaurant_id": contract.restaurant_id,
        "plan_type": contract.plan_type.value,
        "contract_version": contract.contract_version,
        "commission_rate": contract.commission_rate,
        "annual_fee_cents": contract.annual_fee_cents,
        "currency": contract.currency,
        "is_active": contract.is_active,
        "is_simulated": contract.is_simulated,
    }


@router.put("/me/plan")
def update_my_plan(
    payload: PlanUpdateRequest,
    user: User = Depends(require_restaurant),
    db: Session = Depends(get_db),
):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account")
    try:
        authz_service.ensure_permission(db, user, "plans:write", restaurant.id)
        try:
            plan_type = MerchantPlanType(payload.plan_type)
        except ValueError as exc:
            raise ValueError("plan_type must be PERFORMANCE or ANNUAL") from exc
        contract = fee_service.assign_plan_contract(
            db,
            restaurant.id,
            plan_type,
            payload.contract_version,
            commission_rate=payload.commission_rate,
            annual_fee_cents=payload.annual_fee_cents,
        )
        authz_service.record_audit(
            db,
            actor=user,
            action="PLAN_UPDATED",
            target_type="merchant_plan_contract",
            target_id=contract.id,
            restaurant_id=restaurant.id,
            metadata={
                "plan_type": contract.plan_type.value,
                "contract_version": contract.contract_version,
                "commission_rate": contract.commission_rate,
                "annual_fee_cents": contract.annual_fee_cents,
            },
        )
        db.commit()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "id": contract.id,
        "restaurant_id": contract.restaurant_id,
        "plan_type": contract.plan_type.value,
        "contract_version": contract.contract_version,
        "commission_rate": contract.commission_rate,
        "annual_fee_cents": contract.annual_fee_cents,
        "currency": contract.currency,
        "is_active": contract.is_active,
        "is_simulated": contract.is_simulated,
    }


# ---------------------------------------------------------------------------
# Public menu (pinned to current effective price versions) — declared after
# the /me/menu routes so "me" is never captured as a restaurant_id.
# ---------------------------------------------------------------------------
@router.get("/{restaurant_id}/menu", response_model=MenuOut)
def public_menu(restaurant_id: str, db: Session = Depends(get_db)):
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    return menu_service.build_menu(db, restaurant_id, include_versions=False)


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
