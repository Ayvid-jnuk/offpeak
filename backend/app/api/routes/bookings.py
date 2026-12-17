from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_diner, require_merchant_actor
from app.db.session import get_db
from app.models.foundation import OfferBooking
from app.models.user import User, UserRole
from app.schemas.foundation import BookingOut, BookingValidateRequest
from app.services import authz_service, quote_service

router = APIRouter(prefix="/api/v1/bookings", tags=["bookings"])


@router.get("/mine", response_model=list[BookingOut])
def my_bookings(user: User = Depends(require_diner), db: Session = Depends(get_db)):
    rows = (
        db.query(OfferBooking)
        .filter(OfferBooking.diner_id == user.id)
        .order_by(OfferBooking.created_at.desc())
        .all()
    )
    return [quote_service.serialize_booking(b) for b in rows]


@router.get("", response_model=list[BookingOut])
def restaurant_bookings(
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    restaurant = authz_service.resolve_actor_restaurant(db, user)
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No approved restaurant for this account")
    try:
        authz_service.ensure_permission(db, user, "bookings:read", restaurant.id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    rows = (
        db.query(OfferBooking)
        .filter(OfferBooking.restaurant_id == restaurant.id)
        .order_by(OfferBooking.created_at.desc())
        .all()
    )
    return [quote_service.serialize_booking(b) for b in rows]


@router.post("/validate", response_model=BookingOut)
def validate_booking(
    payload: BookingValidateRequest,
    user: User = Depends(require_merchant_actor),
    db: Session = Depends(get_db),
):
    restaurant = authz_service.resolve_actor_restaurant(db, user)
    if restaurant is None:
        raise HTTPException(status_code=403, detail="No approved restaurant scope")
    try:
        booking = quote_service.verify_booking_for_validation(
            db,
            booking_code=payload.booking_code.strip().upper(),
            actor=user,
            restaurant_id=restaurant.id,
        )
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return quote_service.serialize_booking(booking)


@router.get("/{booking_id}", response_model=BookingOut)
def get_booking(
    booking_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    booking = db.get(OfferBooking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    if user.role == UserRole.DINER:
        if booking.diner_id != user.id:
            raise HTTPException(status_code=404, detail="Booking not found")
        return quote_service.serialize_booking(booking)
    if user.role in (UserRole.RESTAURANT, UserRole.STAFF):
        restaurant = authz_service.resolve_actor_restaurant(db, user)
        if restaurant is None or restaurant.id != booking.restaurant_id:
            raise HTTPException(status_code=403, detail="Booking belongs to another restaurant")
        try:
            authz_service.ensure_permission(db, user, "bookings:read", restaurant.id)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        return quote_service.serialize_booking(booking)
    if user.role == UserRole.ADMIN:
        return quote_service.serialize_booking(booking)
    raise HTTPException(status_code=403, detail="Insufficient permissions")
