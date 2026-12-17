"""Centralized server-side access-control matrix and audit logging.

Never trust a client-supplied role or restaurant id. The matrix below is the
single source of truth for what each principal may do, and every privileged
mutation records an Append-only AuditEvent.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.foundation import AuditEvent, MerchantStaff, StaffRole
from app.models.restaurant import Restaurant
from app.models.user import User, UserRole

GUEST = "GUEST"
DINER = "DINER"
MERCHANT_OWNER = "MERCHANT_OWNER"
STAFF_MANAGER = "STAFF_MANAGER"
STAFF_CASHIER = "STAFF_CASHIER"
ADMIN = "ADMIN"

PUBLIC_PERMISSIONS = frozenset({
    "offers:discover",
    "restaurants:read",
    "menu:read",
    "menu:prices:read",
})

DINER_PERMISSIONS = PUBLIC_PERMISSIONS | frozenset({
    "quotes:create",
    "bookings:create",
    "bookings:read_own",
    "claims:create",
    "claims:read_own",
    "loyalty:read_own",
    "complaints:create",
    "complaints:read_own",
    "cases:read_own",
    "appeals:create_own",
})

STAFF_SHARED = frozenset({
    "offers:discover",
    "restaurants:read",
    "offers:read",
    "bookings:validate",
    "bookings:read",
    "claims:redeem",
    "claims:read",
    "rewards:redeem",
    "rewards:manage",
    "menu:read",
    "menu:prices:read",
    "merchant:profile:read",
})

STAFF_MANAGER_PERMISSIONS = STAFF_SHARED | frozenset({
    "offers:write",
    "offers:submit",
    "offers:schedule",
    "menu:write",
    "cases:read_scoped",
    "cases:respond",
    "appeals:create_scoped",
})

STAFF_CASHIER_PERMISSIONS = STAFF_SHARED

OWNER_PERMISSIONS = STAFF_SHARED | STAFF_MANAGER_PERMISSIONS | frozenset({
    "offers:approve",
    "offers:update_legacy",
    "menu:prices:write",
    "plans:read",
    "plans:write",
    "financials:read",
    "staff:manage",
    "onboarding:submit",
})

ADMIN_PERMISSIONS = PUBLIC_PERMISSIONS | frozenset({
    "admin:applications:review",
    "admin:verifications:review",
    "admin:audit:read",
    "admin:restaurants:read",
    "admin:dashboard",
    "admin:payments:simulate",
    "financials:read",
    "plans:read",
    "risk:read",
    "risk:manage",
    "risk:rules:manage",
    "holds:manage",
    "cases:read",
    "cases:manage",
    "complaints:read",
})

PERMISSION_MATRIX: dict[str, frozenset[str]] = {
    GUEST: PUBLIC_PERMISSIONS,
    DINER: DINER_PERMISSIONS,
    MERCHANT_OWNER: OWNER_PERMISSIONS,
    STAFF_MANAGER: STAFF_MANAGER_PERMISSIONS,
    STAFF_CASHIER: STAFF_CASHIER_PERMISSIONS,
    ADMIN: ADMIN_PERMISSIONS,
}


def permissions_for_principal(principal: str) -> frozenset[str]:
    return PERMISSION_MATRIX.get(principal, frozenset())


def staff_membership(db: Session, user_id: str) -> MerchantStaff | None:
    return (
        db.query(MerchantStaff)
        .filter(MerchantStaff.user_id == user_id, MerchantStaff.is_active == True)  # noqa: E712
        .first()
    )


def staff_principal(staff_role: StaffRole) -> str:
    if staff_role == StaffRole.MANAGER:
        return STAFF_MANAGER
    return STAFF_CASHIER


def principal_for(
    db: Session, user: User | None, restaurant_id: str | None = None
) -> tuple[str, str | None]:
    """Resolve a user to (principal, scoped_restaurant_id).

    If restaurant_id is supplied, a scoped actor must belong to that
    restaurant or the returned principal is GUEST (deny).
    """
    if user is None:
        return GUEST, None
    if user.role == UserRole.ADMIN:
        return ADMIN, restaurant_id
    if user.role == UserRole.DINER:
        if restaurant_id is not None:
            # Diners are not scoped to a merchant location for staff actions.
            return DINER, None
        return DINER, None
    if user.role == UserRole.RESTAURANT:
        restaurant = (
            db.query(Restaurant)
            .filter(Restaurant.owner_user_id == user.id)
            .first()
        )
        if restaurant is None:
            return GUEST, None
        if restaurant_id is not None and restaurant.id != restaurant_id:
            return GUEST, None
        return MERCHANT_OWNER, restaurant.id
    if user.role == UserRole.STAFF:
        membership = staff_membership(db, user.id)
        if membership is None:
            return GUEST, None
        if restaurant_id is not None and membership.restaurant_id != restaurant_id:
            return GUEST, None
        return staff_principal(membership.role), membership.restaurant_id
    return GUEST, None


def has_permission(
    db: Session,
    user: User | None,
    permission: str,
    restaurant_id: str | None = None,
) -> bool:
    if permission in PUBLIC_PERMISSIONS and user is None:
        return True
    principal, scoped_id = principal_for(db, user, restaurant_id)
    if user is not None and restaurant_id is not None:
        # A non-admin merchant actor must be scoped to the requested restaurant.
        if user.role in (UserRole.RESTAURANT, UserRole.STAFF) and scoped_id != restaurant_id:
            return False
    return permission in permissions_for_principal(principal)


def ensure_permission(
    db: Session,
    user: User | None,
    permission: str,
    restaurant_id: str | None = None,
) -> str:
    """Raise PermissionError unless the actor holds the permission.

    Returns the resolved principal name for audit logging.
    """
    principal, _ = principal_for(db, user, restaurant_id)
    if not has_permission(db, user, permission, restaurant_id):
        raise PermissionError(f"Permission denied: {permission}")
    return principal


def resolve_actor_restaurant(
    db: Session, user: User | None, restaurant_id: str | None = None
) -> Restaurant | None:
    """Resolve the merchant location a RESTAURANT or STAFF user acts for."""
    if user is None:
        return None
    if user.role == UserRole.RESTAURANT:
        restaurant = (
            db.query(Restaurant)
            .filter(Restaurant.owner_user_id == user.id)
            .first()
        )
        if restaurant is None:
            return None
        if restaurant_id is not None and restaurant.id != restaurant_id:
            return None
        return restaurant
    if user.role == UserRole.STAFF:
        membership = staff_membership(db, user.id)
        if membership is None:
            return None
        if restaurant_id is not None and membership.restaurant_id != restaurant_id:
            return None
        return db.get(Restaurant, membership.restaurant_id)
    if user.role == UserRole.ADMIN and restaurant_id is not None:
        return db.get(Restaurant, restaurant_id)
    return None


def actor_principal_label(db: Session, user: User | None) -> str:
    principal, _ = principal_for(db, user)
    return principal


def record_audit(
    db: Session,
    *,
    actor: User | None,
    action: str,
    target_type: str,
    target_id: str,
    restaurant_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    actor_role: str | None = None,
) -> AuditEvent:
    """Append an immutable audit event. Caller owns the surrounding commit."""
    role_label = actor_role or actor_principal_label(db, actor)
    event = AuditEvent(
        actor_user_id=actor.id if actor is not None else None,
        actor_role=role_label,
        restaurant_id=restaurant_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        metadata_json=json.dumps(metadata or {}, sort_keys=True, default=str),
    )
    db.add(event)
    return event
