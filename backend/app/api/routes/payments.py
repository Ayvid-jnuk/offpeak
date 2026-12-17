from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.db.session import get_db
from app.models.user import User
from app.schemas.payment import (
    PaymentIntentOut, RefundOut, RefundRequest, SimulatedProviderEventRequest,
)
from app.services import payment_service, simulation_guard
from app.services.errors import (
    PaymentConflictError, PaymentSimulationDisabledError, PaymentStateError,
    ProviderSignatureError,
)

router = APIRouter(prefix="/api/v1/payments", tags=["payments (simulated)"])
simulation_router = APIRouter(prefix="/api/v1/simulation", tags=["simulation"])


@simulation_router.get("/status")
def status():
    return simulation_guard.simulation_status()


@router.get("/intents/{intent_id}", response_model=PaymentIntentOut)
def get_intent(
    intent_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    intent = payment_service.get_intent_for_user(db, intent_id, user)
    if intent is None:
        raise HTTPException(status_code=404, detail="Payment intent not found")
    return intent


@router.post("/intents/{intent_id}/settle", response_model=PaymentIntentOut)
def settle(
    intent_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Admin-only staging simulation of settlement. No real payout is made."""
    try:
        intent = payment_service.settle_payment_intent(db, intent_id, admin.id)
    except PaymentSimulationDisabledError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except PaymentStateError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return intent


@router.post("/intents/{intent_id}/refund", response_model=RefundOut)
def refund(
    intent_id: str,
    payload: RefundRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Admin-only staging simulation of full/partial refund with compensating journal."""
    try:
        refund_row = payment_service.simulate_refund(
            db,
            intent_id=intent_id,
            amount_cents=payload.amount_cents,
            reason=payload.reason,
            idempotency_key=payload.idempotency_key,
            admin_id=admin.id,
        )
    except PaymentSimulationDisabledError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except (PaymentConflictError, PaymentStateError) as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return refund_row


@router.post("/simulated/provider-events", response_model=PaymentIntentOut)
def simulated_provider_event(
    payload: SimulatedProviderEventRequest,
    db: Session = Depends(get_db),
):
    """Staging-only signed simulated provider callback with replay dedup."""
    data = payload.model_dump()
    try:
        result = payment_service.apply_provider_event(db, data)
    except PaymentSimulationDisabledError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except ProviderSignatureError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except (PaymentConflictError, PaymentStateError) as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return result.intent
