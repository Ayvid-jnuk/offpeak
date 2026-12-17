from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import require_diner
from app.db.session import get_db
from app.models.foundation import OfferQuote
from app.models.user import User
from app.schemas.foundation import BookQuoteRequest, QuoteCreateRequest, QuoteOut
from app.services import quote_service

router = APIRouter(prefix="/api/v1/quotes", tags=["quotes"])


@router.post("", response_model=QuoteOut)
def create_quote(
    payload: QuoteCreateRequest,
    user: User = Depends(require_diner),
    db: Session = Depends(get_db),
):
    try:
        quote = quote_service.create_quote(
            db,
            offer_id=payload.offer_id,
            diner_id=user.id,
            slot_date=payload.slot_date,
            items=[item.model_dump() for item in payload.items],
            schedule_id=payload.schedule_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return quote_service.serialize_quote(quote)


@router.get("/{quote_id}", response_model=QuoteOut)
def get_quote(
    quote_id: str,
    user: User = Depends(require_diner),
    db: Session = Depends(get_db),
):
    quote = db.get(OfferQuote, quote_id)
    if quote is None or quote.diner_id != user.id:
        raise HTTPException(status_code=404, detail="Quote not found")
    return quote_service.serialize_quote(quote)


@router.post("/{quote_id}/book", response_model=dict)
def book_quote(
    quote_id: str,
    payload: BookQuoteRequest,
    user: User = Depends(require_diner),
    db: Session = Depends(get_db),
):
    try:
        booking, replayed = quote_service.book_quote(
            db,
            quote_id=quote_id,
            diner_id=user.id,
            idempotency_key=payload.idempotency_key,
        )
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return quote_service.serialize_booking(booking, replayed=replayed)
