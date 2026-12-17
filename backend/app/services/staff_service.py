"""Merchant staff membership management (B01/B03).

Only the restaurant owner holds staff:manage. Staff accounts are scoped to one
restaurant through merchant_staff and get a restricted permission set based on
MANAGER vs CASHIER role.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.foundation import MerchantStaff, StaffRole
from app.models.restaurant import Restaurant
from app.models.user import User, UserRole
from app.services import authz_service


def serialize_staff(db: Session, membership: MerchantStaff) -> dict:
    user = db.get(User, membership.user_id)
    return {
        "id": membership.id,
        "user_id": membership.user_id,
        "restaurant_id": membership.restaurant_id,
        "email": user.email if user else None,
        "full_name": user.full_name if user else None,
        "role": membership.role.value,
        "is_active": membership.is_active,
        "created_at": membership.created_at,
    }


def create_staff(
    db: Session,
    *,
    restaurant_id: str,
    actor: User,
    email: str,
    password: str,
    full_name: str,
    role: str,
) -> MerchantStaff:
    authz_service.ensure_permission(db, actor, "staff:manage", restaurant_id)
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise ValueError("Restaurant not found")
    try:
        staff_role = StaffRole(role)
    except ValueError as exc:
        raise ValueError("role must be MANAGER or CASHIER") from exc
    existing = db.query(User).filter(User.email == email).first()
    if existing is not None:
        raise ValueError("A user with this email already exists")
    user = User(
        email=email,
        hashed_password=hash_password(password),
        full_name=full_name,
        role=UserRole.STAFF,
        is_active=True,
    )
    db.add(user)
    db.flush()
    membership = MerchantStaff(
        restaurant_id=restaurant_id,
        user_id=user.id,
        role=staff_role,
        is_active=True,
        created_by_user_id=actor.id,
    )
    db.add(membership)
    db.flush()
    authz_service.record_audit(
        db,
        actor=actor,
        action="STAFF_CREATED",
        target_type="merchant_staff",
        target_id=membership.id,
        restaurant_id=restaurant_id,
        metadata={"user_id": user.id, "email": email, "role": staff_role.value},
    )
    db.commit()
    db.refresh(membership)
    return membership


def list_staff(db: Session, restaurant_id: str, actor: User) -> list[MerchantStaff]:
    authz_service.ensure_permission(db, actor, "staff:manage", restaurant_id)
    return (
        db.query(MerchantStaff)
        .filter(MerchantStaff.restaurant_id == restaurant_id)
        .order_by(MerchantStaff.created_at)
        .all()
    )


def update_staff(
    db: Session,
    *,
    restaurant_id: str,
    actor: User,
    membership_id: str,
    data: dict,
) -> MerchantStaff:
    authz_service.ensure_permission(db, actor, "staff:manage", restaurant_id)
    membership = db.get(MerchantStaff, membership_id)
    if membership is None or membership.restaurant_id != restaurant_id:
        raise ValueError("Staff member not found")
    before = {"role": membership.role.value, "is_active": membership.is_active}
    if data.get("role") is not None:
        try:
            membership.role = StaffRole(data["role"])
        except ValueError as exc:
            raise ValueError("role must be MANAGER or CASHIER") from exc
    if data.get("is_active") is not None:
        membership.is_active = bool(data["is_active"])
    user = db.get(User, membership.user_id)
    if user is not None:
        user.is_active = membership.is_active
    authz_service.record_audit(
        db,
        actor=actor,
        action="STAFF_UPDATED",
        target_type="merchant_staff",
        target_id=membership.id,
        restaurant_id=restaurant_id,
        metadata={
            "before": before,
            "after": {"role": membership.role.value, "is_active": membership.is_active},
        },
    )
    db.commit()
    db.refresh(membership)
    return membership


def my_staff_membership(db: Session, user: User) -> MerchantStaff | None:
    return authz_service.staff_membership(db, user.id)
