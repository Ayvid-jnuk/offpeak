from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import require_diner
from app.db.session import get_db
from app.models.claim import OfferClaim
from app.models.offer import Offer
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.transaction import (
    CheckoutRequest, CheckoutResponse, TransactionOut, RewardIssuedOut,
)
from app.services import payment_service
from app.services.errors import (
    PaymentConflictError, PaymentSimulationDisabledError, PaymentStateError,
)

router = APIRouter(prefix="/api/v1/transactions", tags=["transactions"])


@router.post("", response_model=CheckoutResponse)
def checkout(payload: CheckoutRequest, user: User = Depends(require_diner), db: Session = Depends(get_db)):
    """Staging-only SIMULATED checkout. No real money movement occurs."""
    claim = db.get(OfferClaim, payload.claim_id)
    if claim is None or claim.diner_id != user.id:
        raise HTTPException(status_code=404, detail="Claim not found")
    offer = db.get(Offer, claim.offer_id)
    if offer is None:
        raise HTTPException(status_code=404, detail="Offer not found")
    try:
        result = payment_service.simulate_checkout(
            db,
            claim=claim,
            offer=offer,
            diner=user,
            original_amount_cents=payload.original_amount_cents,
            merchant_idempotency_key=payload.merchant_idempotency_key,
            simulated_outcome=payload.simulated_outcome,
        )
    except PaymentSimulationDisabledError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except (PaymentConflictError, PaymentStateError) as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    reward_out = (
        RewardIssuedOut.model_validate(result.entitlement) if result.entitlement else None
    )
    txn_out = TransactionOut.model_validate(result.transaction) if result.transaction else None
    return CheckoutResponse(
        payment_intent_id=result.intent.id,
        payment_status=result.intent.status.value,
        is_simulated=True,
        simulation_label=result.intent.simulation_label,
        replayed=result.replayed,
        transaction=txn_out,
        reward_entitlement=reward_out,
    )


@router.get("/{transaction_id}", response_model=TransactionOut)
def get_transaction(transaction_id: str, user: User = Depends(require_diner), db: Session = Depends(get_db)):
    txn = db.get(Transaction, transaction_id)
    if txn is None or txn.diner_id != user.id:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return txn
