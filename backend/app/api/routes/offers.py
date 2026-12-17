from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import require_merchant_actor, require_restaurant
from app.db.session import get_db
from app.models.foundation import OfferVersion
from app.models.offer import Offer
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.foundation import (
    OfferDraftCreateRequest, OfferDraftUpdateRequest, OfferVersionOut,
)
from app.schemas.offer import OfferCreateRequest, OfferUpdateRequest, OfferOut, OfferWithRestaurantOut
from app.services import (
    authz_service, offer_service, offer_workflow_service, restaurant_service,
)

router = APIRouter(prefix="/api/v1/offers", tags=["offers"])


def _require_offer(db: Session, offer_id: str) -> Offer:
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    return offer


def _merchant_scope(db: Session, user: User) -> Restaurant:
    restaurant = authz_service.resolve_actor_restaurant(db, user)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account")
    return restaurant


def _to_discovery_out(offer: Offer, restaurant: Restaurant) -> OfferWithRestaurantOut:
    return OfferWithRestaurantOut(
        **OfferOut.model_validate(offer).model_dump(),
        restaurant_name=restaurant.name,
        restaurant_cuisine=restaurant.cuisine,
        restaurant_rating=float(restaurant.rating),
        restaurant_image_url=restaurant.image_url,
    )


@router.get("", response_model=list[OfferWithRestaurantOut])
def discover_offers(db: Session = Depends(get_db)):
    offers = offer_service.list_discoverable_offers(db)
    out = []
    for o in offers:
        restaurant = db.get(Restaurant, o.restaurant_id)
        if restaurant:
            out.append(_to_discovery_out(o, restaurant))
    return out


@router.get("/{offer_id}", response_model=OfferWithRestaurantOut)
def get_offer(offer_id: str, db: Session = Depends(get_db)):
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    restaurant = db.get(Restaurant, offer.restaurant_id)
    return _to_discovery_out(offer, restaurant)


@router.post("", response_model=OfferOut)
def create_offer(payload: OfferCreateRequest, user: User = Depends(require_restaurant), db: Session = Depends(get_db)):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account")
    try:
        offer = offer_service.create_offer(db, restaurant.id, payload.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return offer


@router.get("/mine/list", response_model=list[OfferOut])
def my_offers(user: User = Depends(require_restaurant), db: Session = Depends(get_db)):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account")
    return db.query(Offer).filter(Offer.restaurant_id == restaurant.id).all()


# ---------------------------------------------------------------------------
# Versioned offer editor, schedules and owner approval workflow (C02)
# ---------------------------------------------------------------------------
@router.post("/drafts", response_model=OfferVersionOut)
def create_offer_draft(
    payload: OfferDraftCreateRequest,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    restaurant = _merchant_scope(db, user)
    try:
        offer = offer_workflow_service.create_offer_draft(
            db, restaurant.id, user, payload.model_dump()
        )
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    version = offer_workflow_service.latest_version(db, offer.id)
    return offer_workflow_service.serialize_version(db, version)


@router.get("/drafts/{offer_id}", response_model=OfferVersionOut)
def get_offer_draft(
    offer_id: str,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    offer = _require_offer(db, offer_id)
    try:
        authz_service.ensure_permission(db, user, "offers:read", offer.restaurant_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    version = offer_workflow_service.latest_version(db, offer_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Offer version not found")
    return offer_workflow_service.serialize_version(db, version)


@router.patch("/drafts/{offer_id}", response_model=OfferVersionOut)
def update_offer_draft(
    offer_id: str,
    payload: OfferDraftUpdateRequest,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    offer = _require_offer(db, offer_id)
    try:
        version = offer_workflow_service.update_offer_draft(
            db, offer, user, payload.model_dump(exclude_unset=True)
        )
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return offer_workflow_service.serialize_version(db, version)


@router.post("/drafts/{offer_id}/submit", response_model=OfferVersionOut)
def submit_offer_draft(
    offer_id: str,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    offer = _require_offer(db, offer_id)
    try:
        version = offer_workflow_service.submit_offer_for_approval(db, offer, user)
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return offer_workflow_service.serialize_version(db, version)


@router.post("/{offer_id}/approve", response_model=OfferVersionOut)
def approve_offer(
    offer_id: str,
    user: User = Depends(require_restaurant),
    db: Session = Depends(get_db),
):
    """Owner-only merchant approval. Staff (even managers) are denied."""
    offer = _require_offer(db, offer_id)
    try:
        version = offer_workflow_service.approve_offer(db, offer, user)
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return offer_workflow_service.serialize_version(db, version)


@router.get("/{offer_id}/booking-info", response_model=OfferVersionOut)
def public_offer_booking_info(offer_id: str, db: Session = Depends(get_db)):
    """Public read of the approved version and active schedules for diner quoting."""
    offer = _require_offer(db, offer_id)
    version = offer_workflow_service.approved_version_for_offer(db, offer)
    if version is None:
        raise HTTPException(status_code=404, detail="Offer has no approved version")
    return offer_workflow_service.serialize_version(db, version)


@router.get("/{offer_id}/versions", response_model=list[OfferVersionOut])
def list_offer_versions(
    offer_id: str,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    offer = _require_offer(db, offer_id)
    try:
        authz_service.ensure_permission(db, user, "offers:read", offer.restaurant_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    versions = (
        db.query(OfferVersion)
        .filter(OfferVersion.offer_id == offer_id)
        .order_by(OfferVersion.version_no.desc())
        .all()
    )
    return [offer_workflow_service.serialize_version(db, v) for v in versions]


@router.patch("/{offer_id}", response_model=OfferOut)
def update_offer(offer_id: str, payload: OfferUpdateRequest, user: User = Depends(require_restaurant), db: Session = Depends(get_db)):
    restaurant = restaurant_service.get_restaurant_for_owner(db, user.id)
    offer = db.get(Offer, offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    if restaurant is None or offer.restaurant_id != restaurant.id:
        raise HTTPException(status_code=403, detail="You can only manage your own restaurant's offers")
    try:
        offer = offer_service.update_offer(db, offer, payload.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return offer
