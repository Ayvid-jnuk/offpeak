from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_restaurant
from app.db.session import get_db
from app.models.foundation import MerchantStaff
from app.models.user import User, UserRole
from app.schemas.foundation import StaffCreateRequest, StaffOut, StaffUpdateRequest
from app.services import authz_service, restaurant_service, staff_service

router = APIRouter(prefix="/api/v1/staff", tags=["staff"])


def _owner_restaurant(db: Session, user: User):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account")
    return restaurant


@router.get("/me")
def my_staff_context(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == UserRole.STAFF:
        membership = staff_service.my_staff_membership(db, user)
        if membership is None or not membership.is_active:
            raise HTTPException(status_code=403, detail="No active staff membership")
        restaurant = authz_service.resolve_actor_restaurant(db, user)
        return {
            "user_id": user.id,
            "role": "STAFF",
            "staff_role": membership.role.value,
            "restaurant_id": membership.restaurant_id,
            "restaurant_name": restaurant.name if restaurant else None,
            "permissions": sorted(authz_service.permissions_for_principal(
                authz_service.staff_principal(membership.role)
            )),
        }
    if user.role == UserRole.RESTAURANT:
        restaurant = authz_service.resolve_actor_restaurant(db, user)
        if restaurant is None:
            raise HTTPException(status_code=404, detail="No approved restaurant for this account")
        return {
            "user_id": user.id,
            "role": "MERCHANT_OWNER",
            "staff_role": None,
            "restaurant_id": restaurant.id,
            "restaurant_name": restaurant.name,
            "permissions": sorted(authz_service.permissions_for_principal(authz_service.MERCHANT_OWNER)),
        }
    raise HTTPException(status_code=403, detail="Not a merchant or staff account")


@router.get("", response_model=list[StaffOut])
def list_staff(user: User = Depends(require_restaurant), db: Session = Depends(get_db)):
    restaurant = _owner_restaurant(db, user)
    try:
        memberships = staff_service.list_staff(db, restaurant.id, user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return [staff_service.serialize_staff(db, m) for m in memberships]


@router.post("", response_model=StaffOut)
def create_staff(
    payload: StaffCreateRequest,
    user: User = Depends(require_restaurant),
    db: Session = Depends(get_db),
):
    restaurant = _owner_restaurant(db, user)
    try:
        membership = staff_service.create_staff(
            db,
            restaurant_id=restaurant.id,
            actor=user,
            email=str(payload.email),
            password=payload.password,
            full_name=payload.full_name,
            role=payload.role,
        )
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return staff_service.serialize_staff(db, membership)


@router.patch("/{membership_id}", response_model=StaffOut)
def update_staff(
    membership_id: str,
    payload: StaffUpdateRequest,
    user: User = Depends(require_restaurant),
    db: Session = Depends(get_db),
):
    restaurant = _owner_restaurant(db, user)
    try:
        membership = staff_service.update_staff(
            db,
            restaurant_id=restaurant.id,
            actor=user,
            membership_id=membership_id,
            data=payload.model_dump(exclude_unset=True),
        )
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return staff_service.serialize_staff(db, membership)
