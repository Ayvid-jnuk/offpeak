"""Versioned restaurant menu and immutable price history (C01).

Prices are append-only versions. A price change closes the previous version's
effective_to and inserts a new row; historical rows are never rewritten, so a
quote can always be traced to the exact price version it used.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.foundation import MenuCategory, MenuItem, MenuPriceVersion
from app.models.user import User
from app.services import authz_service


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_category(
    db: Session,
    restaurant_id: str,
    actor: User,
    name: str,
    display_order: int = 0,
) -> MenuCategory:
    authz_service.ensure_permission(db, actor, "menu:write", restaurant_id)
    name = name.strip()
    if not name:
        raise ValueError("Category name is required")
    existing = (
        db.query(MenuCategory)
        .filter(MenuCategory.restaurant_id == restaurant_id, MenuCategory.name == name)
        .first()
    )
    if existing is not None:
        raise ValueError("A menu category with this name already exists")
    category = MenuCategory(
        restaurant_id=restaurant_id, name=name, display_order=display_order
    )
    db.add(category)
    db.flush()
    authz_service.record_audit(
        db,
        actor=actor,
        action="MENU_CATEGORY_CREATED",
        target_type="menu_category",
        target_id=category.id,
        restaurant_id=restaurant_id,
        metadata={"name": name},
    )
    db.commit()
    db.refresh(category)
    return category


def create_item(
    db: Session,
    restaurant_id: str,
    actor: User,
    name: str,
    category_id: str | None = None,
    description: str | None = None,
) -> MenuItem:
    authz_service.ensure_permission(db, actor, "menu:write", restaurant_id)
    name = name.strip()
    if not name:
        raise ValueError("Item name is required")
    if category_id is not None:
        category = db.get(MenuCategory, category_id)
        if category is None or category.restaurant_id != restaurant_id:
            raise ValueError("Menu category not found for this restaurant")
    existing = (
        db.query(MenuItem)
        .filter(MenuItem.restaurant_id == restaurant_id, MenuItem.name == name)
        .first()
    )
    if existing is not None:
        raise ValueError("A menu item with this name already exists")
    item = MenuItem(
        restaurant_id=restaurant_id,
        category_id=category_id,
        name=name,
        description=description,
    )
    db.add(item)
    db.flush()
    authz_service.record_audit(
        db,
        actor=actor,
        action="MENU_ITEM_CREATED",
        target_type="menu_item",
        target_id=item.id,
        restaurant_id=restaurant_id,
        metadata={"name": name, "category_id": category_id},
    )
    db.commit()
    db.refresh(item)
    return item


def update_item(
    db: Session,
    restaurant_id: str,
    actor: User,
    item_id: str,
    data: dict,
) -> MenuItem:
    authz_service.ensure_permission(db, actor, "menu:write", restaurant_id)
    item = db.get(MenuItem, item_id)
    if item is None or item.restaurant_id != restaurant_id:
        raise ValueError("Menu item not found")
    before = {"name": item.name, "description": item.description, "is_active": item.is_active}
    if data.get("name") is not None:
        new_name = data["name"].strip()
        if not new_name:
            raise ValueError("Item name cannot be empty")
        duplicate = (
            db.query(MenuItem)
            .filter(
                MenuItem.restaurant_id == restaurant_id,
                MenuItem.name == new_name,
                MenuItem.id != item.id,
            )
            .first()
        )
        if duplicate is not None:
            raise ValueError("A menu item with this name already exists")
        item.name = new_name
    if data.get("description") is not None:
        item.description = data["description"]
    if data.get("is_active") is not None:
        item.is_active = bool(data["is_active"])
    if data.get("category_id") is not None:
        category = db.get(MenuCategory, data["category_id"])
        if category is None or category.restaurant_id != restaurant_id:
            raise ValueError("Menu category not found for this restaurant")
        item.category_id = data["category_id"]
    authz_service.record_audit(
        db,
        actor=actor,
        action="MENU_ITEM_UPDATED",
        target_type="menu_item",
        target_id=item.id,
        restaurant_id=restaurant_id,
        metadata={"before": before, "after": data},
    )
    db.commit()
    db.refresh(item)
    return item


def add_price_version(
    db: Session,
    restaurant_id: str,
    actor: User,
    item_id: str,
    price_cents: int,
    effective_from: datetime | None = None,
    note: str | None = None,
) -> MenuPriceVersion:
    """Append a new immutable price version; never rewrites prior prices.

    Only the merchant owner holds menu:prices:write (staff are denied by the
    centralized permission matrix).
    """
    authz_service.ensure_permission(db, actor, "menu:prices:write", restaurant_id)
    if not isinstance(price_cents, int) or price_cents <= 0:
        raise ValueError("price_cents must be a positive integer (NPR paisa)")
    item = db.get(MenuItem, item_id)
    if item is None or item.restaurant_id != restaurant_id:
        raise ValueError("Menu item not found")

    effective_from = _ensure_utc(effective_from or _utcnow())
    existing = (
        db.query(MenuPriceVersion)
        .filter(MenuPriceVersion.menu_item_id == item_id)
        .order_by(MenuPriceVersion.version_no.desc())
        .all()
    )
    if existing:
        latest = existing[0]
        if effective_from <= _ensure_utc(latest.effective_from):
            raise ValueError(
                "effective_from must be later than the latest price version to preserve price history"
            )
        before = {
            "version_no": latest.version_no,
            "price_cents": latest.price_cents,
            "effective_from": _ensure_utc(latest.effective_from).isoformat(),
        }
        for old in existing:
            if old.effective_to is None:
                old.effective_to = effective_from
        version_no = latest.version_no + 1
    else:
        before = None
        version_no = 1

    version = MenuPriceVersion(
        menu_item_id=item_id,
        restaurant_id=restaurant_id,
        version_no=version_no,
        price_cents=price_cents,
        currency="NPR",
        effective_from=effective_from,
        effective_to=None,
        created_by_user_id=actor.id,
        note=note,
    )
    db.add(version)
    db.flush()
    authz_service.record_audit(
        db,
        actor=actor,
        action="MENU_PRICE_VERSION_CREATED",
        target_type="menu_price_version",
        target_id=version.id,
        restaurant_id=restaurant_id,
        metadata={
            "menu_item_id": item_id,
            "before": before,
            "after": {
                "version_no": version.version_no,
                "price_cents": price_cents,
                "effective_from": effective_from.isoformat(),
            },
            "note": note,
        },
    )
    db.commit()
    db.refresh(version)
    return version


def list_price_versions(db: Session, item_id: str) -> list[MenuPriceVersion]:
    return (
        db.query(MenuPriceVersion)
        .filter(MenuPriceVersion.menu_item_id == item_id)
        .order_by(MenuPriceVersion.version_no.desc())
        .all()
    )


def price_version_at(
    db: Session, item_id: str, at: datetime | None = None
) -> MenuPriceVersion | None:
    at = _ensure_utc(at or _utcnow())
    versions = list_price_versions(db, item_id)
    for version in versions:  # ordered newest first
        start = _ensure_utc(version.effective_from)
        end = _ensure_utc(version.effective_to) if version.effective_to is not None else None
        if start <= at and (end is None or at < end):
            return version
    return None


def get_item_or_raise(db: Session, restaurant_id: str, item_id: str) -> MenuItem:
    item = db.get(MenuItem, item_id)
    if item is None or item.restaurant_id != restaurant_id:
        raise ValueError("Menu item not found")
    return item


def serialize_item(db: Session, item: MenuItem, at: datetime | None = None, include_versions: bool = False) -> dict:
    version = price_version_at(db, item.id, at)
    versions = list_price_versions(db, item.id) if include_versions else []
    return {
        "id": item.id,
        "restaurant_id": item.restaurant_id,
        "category_id": item.category_id,
        "name": item.name,
        "description": item.description,
        "is_active": item.is_active,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
        "current_price_cents": version.price_cents if version else None,
        "current_price_version_id": version.id if version else None,
        "price_versions": [
            {
                "id": v.id,
                "menu_item_id": v.menu_item_id,
                "restaurant_id": v.restaurant_id,
                "version_no": v.version_no,
                "price_cents": v.price_cents,
                "currency": v.currency,
                "effective_from": v.effective_from,
                "effective_to": v.effective_to,
                "created_by_user_id": v.created_by_user_id,
                "note": v.note,
                "created_at": v.created_at,
            }
            for v in versions
        ],
    }


def build_menu(db: Session, restaurant_id: str, at: datetime | None = None, include_versions: bool = False) -> dict:
    categories = (
        db.query(MenuCategory)
        .filter(
            MenuCategory.restaurant_id == restaurant_id,
            MenuCategory.is_active == True,  # noqa: E712
        )
        .order_by(MenuCategory.display_order, MenuCategory.name)
        .all()
    )
    items = (
        db.query(MenuItem)
        .filter(MenuItem.restaurant_id == restaurant_id)
        .order_by(MenuItem.name)
        .all()
    )
    return {
        "restaurant_id": restaurant_id,
        "categories": categories,
        "items": [serialize_item(db, item, at=at, include_versions=include_versions) for item in items],
    }
