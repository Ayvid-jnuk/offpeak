"""Staging-only simulated payment orchestration.

No real payment provider exists. Every intent, provider event, verified
payment, ledger journal and refund is explicitly labelled as simulated and
fails closed outside allowed non-production environments.
"""
import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.admin_action import AdminAction
from app.models.claim import ClaimStatus, OfferClaim
from app.models.ledger import LedgerDirection
from app.models.loyalty import LoyaltyAccount, LoyaltyTransaction, LoyaltyTxnType
from app.models.offer import Offer
from app.models.payment import (
    PaymentIntent, PaymentIntentStatus, ProviderEventRaw, Refund, RefundStatus, VerifiedPayment,
)
from app.models.plan import MerchantPlanContract
from app.models.restaurant import Restaurant
from app.models.reward import RewardEntitlement
from app.models.transaction import Transaction, TransactionStatus
from app.models.user import User
from app.services import (
    fee_service, ledger_service, loyalty_service, reward_service, risk_service,
    simulation_guard,
)
from app.services.errors import (
    PaymentConflictError, PaymentStateError, ProviderSignatureError,
)

PROVIDER = "SIMULATED"

ALLOWED_TRANSITIONS = {
    PaymentIntentStatus.CREATED: {
        PaymentIntentStatus.PROVIDER_PENDING,
        PaymentIntentStatus.CANCELLED,
        PaymentIntentStatus.EXPIRED,
        PaymentIntentStatus.FAILED,
    },
    PaymentIntentStatus.PROVIDER_PENDING: {
        PaymentIntentStatus.SUCCEEDED,
        PaymentIntentStatus.FAILED,
        PaymentIntentStatus.UNKNOWN,
        PaymentIntentStatus.CANCELLED,
        PaymentIntentStatus.EXPIRED,
    },
    PaymentIntentStatus.UNKNOWN: {
        PaymentIntentStatus.SUCCEEDED,
        PaymentIntentStatus.FAILED,
        PaymentIntentStatus.CANCELLED,
        PaymentIntentStatus.EXPIRED,
    },
    PaymentIntentStatus.SUCCEEDED: {
        PaymentIntentStatus.SETTLEMENT_PENDING,
        PaymentIntentStatus.REFUND_PENDING,
        PaymentIntentStatus.PARTIALLY_REFUNDED,
        PaymentIntentStatus.REFUNDED,
        PaymentIntentStatus.DISPUTED,
        PaymentIntentStatus.CHARGEBACK,
    },
    PaymentIntentStatus.SETTLEMENT_PENDING: {
        PaymentIntentStatus.SETTLED,
        PaymentIntentStatus.REFUND_PENDING,
        PaymentIntentStatus.PARTIALLY_REFUNDED,
        PaymentIntentStatus.REFUNDED,
        PaymentIntentStatus.DISPUTED,
        PaymentIntentStatus.CHARGEBACK,
    },
    PaymentIntentStatus.SETTLED: {
        PaymentIntentStatus.REFUND_PENDING,
        PaymentIntentStatus.PARTIALLY_REFUNDED,
        PaymentIntentStatus.REFUNDED,
        PaymentIntentStatus.DISPUTED,
        PaymentIntentStatus.CHARGEBACK,
    },
    PaymentIntentStatus.REFUND_PENDING: {
        PaymentIntentStatus.PARTIALLY_REFUNDED,
        PaymentIntentStatus.REFUNDED,
    },
    PaymentIntentStatus.PARTIALLY_REFUNDED: {
        PaymentIntentStatus.PARTIALLY_REFUNDED,
        PaymentIntentStatus.REFUNDED,
        PaymentIntentStatus.DISPUTED,
        PaymentIntentStatus.CHARGEBACK,
    },
    PaymentIntentStatus.REFUNDED: set(),
    PaymentIntentStatus.FAILED: set(),
    PaymentIntentStatus.CANCELLED: set(),
    PaymentIntentStatus.EXPIRED: set(),
    PaymentIntentStatus.DISPUTED: {
        PaymentIntentStatus.CHARGEBACK,
        PaymentIntentStatus.REFUNDED,
        PaymentIntentStatus.PARTIALLY_REFUNDED,
    },
    PaymentIntentStatus.CHARGEBACK: set(),
}

ACTIVE_INTENT_STATUSES = {
    PaymentIntentStatus.CREATED,
    PaymentIntentStatus.PROVIDER_PENDING,
    PaymentIntentStatus.UNKNOWN,
    PaymentIntentStatus.SUCCEEDED,
    PaymentIntentStatus.SETTLEMENT_PENDING,
    PaymentIntentStatus.SETTLED,
    PaymentIntentStatus.REFUND_PENDING,
    PaymentIntentStatus.PARTIALLY_REFUNDED,
    PaymentIntentStatus.DISPUTED,
    PaymentIntentStatus.CHARGEBACK,
}


@dataclass
class CheckoutResult:
    intent: PaymentIntent
    transaction: Transaction | None = None
    entitlement: RewardEntitlement | None = None
    replayed: bool = False


def transition_intent(intent: PaymentIntent, new_status: PaymentIntentStatus) -> None:
    if new_status == intent.status:
        return
    allowed = ALLOWED_TRANSITIONS.get(intent.status, set())
    if new_status not in allowed:
        raise PaymentStateError(
            f"Invalid payment state transition: {intent.status.value} -> {new_status.value}"
        )
    intent.status = new_status


def _canonical_json(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sign_simulated_event(payload: dict, secret: str | None = None) -> str:
    secret = secret if secret is not None else settings.SIMULATED_WEBHOOK_SECRET
    unsigned = {k: v for k, v in payload.items() if k != "signature"}
    return hmac.new(
        secret.encode("utf-8"), _canonical_json(unsigned).encode("utf-8"), hashlib.sha256
    ).hexdigest()


def verify_simulated_signature(payload: dict, signature: str | None) -> None:
    if not signature:
        raise ProviderSignatureError("Missing simulated provider event signature")
    expected = sign_simulated_event(payload)
    if not hmac.compare_digest(expected, str(signature)):
        raise ProviderSignatureError("Invalid simulated provider event signature")


def _transaction_for_intent(db: Session, intent_id: str) -> Transaction | None:
    return db.query(Transaction).filter(Transaction.payment_intent_id == intent_id).first()


def _create_intent(
    db: Session,
    claim: OfferClaim,
    offer: Offer,
    diner: User,
    original_amount_cents: int,
    merchant_idempotency_key: str | None,
    simulated_outcome: str,
) -> tuple[PaymentIntent, bool]:
    simulation_guard.assert_simulation_allowed()
    if simulated_outcome not in {"SUCCESS", "FAILURE", "UNKNOWN"}:
        raise ValueError("simulated_outcome must be SUCCESS, FAILURE or UNKNOWN")

    if merchant_idempotency_key is not None:
        key = merchant_idempotency_key.strip()
        if not key or len(key) > 160:
            raise ValueError("merchant_idempotency_key must be 1-160 characters")
    else:
        key = f"auto-{uuid.uuid4()}"

    existing_by_key = (
        db.query(PaymentIntent)
        .filter(
            PaymentIntent.provider == PROVIDER,
            PaymentIntent.merchant_idempotency_key == key,
        )
        .first()
    )
    if existing_by_key is not None:
        if existing_by_key.claim_id != claim.id or existing_by_key.diner_id != diner.id:
            raise PaymentConflictError(
                "merchant_idempotency_key was already used for a different claim or diner"
            )
        return existing_by_key, True

    if claim.diner_id != diner.id:
        raise PaymentConflictError("Claim does not belong to this diner")
    if claim.offer_id != offer.id:
        raise PaymentConflictError("Claim/offer mismatch")
    if claim.status != ClaimStatus.REDEEMED:
        raise ValueError("Claim must be redeemed before simulated checkout")
    if date.today() > offer.end_date:
        raise ValueError("Offer has expired and cannot be paid")

    restaurant = db.get(Restaurant, offer.restaurant_id)
    if restaurant is None:
        raise ValueError("Restaurant not found")
    if restaurant.owner_user_id == diner.id:
        raise PaymentConflictError("Self-pay transactions are not eligible for simulated payment/rewards")

    existing_verified = (
        db.query(VerifiedPayment).filter(VerifiedPayment.claim_id == claim.id).first()
    )
    if existing_verified is not None:
        raise PaymentConflictError("Claim already has a completed simulated payment")

    active_for_claim = (
        db.query(PaymentIntent)
        .filter(
            PaymentIntent.claim_id == claim.id,
            PaymentIntent.status.in_(ACTIVE_INTENT_STATUSES),
        )
        .first()
    )
    if active_for_claim is not None:
        raise PaymentConflictError(
            "A payment intent for this claim is already active or completed; reuse its idempotency key"
        )

    contract = fee_service.get_active_plan_contract(db, restaurant.id)
    amounts = fee_service.calculate_charge(
        original_amount_cents, offer.discount_percent, contract, settings.DEFAULT_CURRENCY
    )

    intent = PaymentIntent(
        claim_id=claim.id,
        offer_id=offer.id,
        diner_id=diner.id,
        restaurant_id=restaurant.id,
        plan_contract_id=contract.id,
        provider=PROVIDER,
        provider_intent_ref=f"SIM-INTENT-{uuid.uuid4().hex}",
        merchant_idempotency_key=key,
        amount_original_cents=amounts["original_amount_cents"],
        discount_percent=offer.discount_percent,
        discount_amount_cents=amounts["discount_amount_cents"],
        collected_amount_cents=amounts["collected_amount_cents"],
        platform_commission_cents=amounts["platform_commission_cents"],
        merchant_payable_cents=amounts["merchant_payable_cents"],
        currency=amounts["currency"],
        plan_type=amounts["plan_type"],
        plan_contract_version=amounts["plan_contract_version"],
        status=PaymentIntentStatus.CREATED,
        refunded_amount_cents=0,
        is_simulated=True,
        simulation_label=settings.SIMULATION_LABEL,
    )
    db.add(intent)
    db.flush()
    return intent, False


def _make_event_for_intent(intent: PaymentIntent, simulated_outcome: str) -> dict:
    event_type_map = {
        "SUCCESS": "payment.succeeded",
        "FAILURE": "payment.failed",
        "UNKNOWN": "payment.unknown",
    }
    outcome_map = {
        "SUCCESS": "SUCCEEDED",
        "FAILURE": "FAILED",
        "UNKNOWN": "UNKNOWN",
    }
    payload = {
        "provider": PROVIDER,
        "provider_event_id": f"SIM-EVT-{intent.id}-{simulated_outcome}-{uuid.uuid4().hex[:8]}",
        "event_type": event_type_map[simulated_outcome],
        "provider_intent_ref": intent.provider_intent_ref,
        "amount_cents": intent.collected_amount_cents,
        "currency": intent.currency,
        "restaurant_id": intent.restaurant_id,
        "claim_id": intent.claim_id,
        "outcome": outcome_map[simulated_outcome],
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    }
    return payload


def _reverse_loyalty_for_refund(
    db: Session,
    transaction: Transaction,
    net_collected_cents: int,
    refund_id: str,
) -> int:
    original_points = (
        max(0, transaction.final_amount_cents // 100) * settings.LOYALTY_POINTS_PER_DOLLAR
    )
    target_points = (
        max(0, net_collected_cents // 100) * settings.LOYALTY_POINTS_PER_DOLLAR
    )
    desired_cumulative_reversal = max(0, original_points - target_points)
    existing_adjustments = (
        db.query(LoyaltyTransaction)
        .filter(
            LoyaltyTransaction.transaction_id == transaction.id,
            LoyaltyTransaction.type == LoyaltyTxnType.ADJUSTED,
            LoyaltyTransaction.points < 0,
        )
        .all()
    )
    prior_reversed = sum(-t.points for t in existing_adjustments)
    additional = desired_cumulative_reversal - prior_reversed
    if additional <= 0:
        return 0

    account = loyalty_service.ensure_loyalty_account(db, transaction.diner_id)
    applied = min(additional, max(0, account.points_balance))
    if applied <= 0:
        return 0
    account.points_balance -= applied
    db.add(LoyaltyTransaction(
        loyalty_account_id=account.id,
        type=LoyaltyTxnType.ADJUSTED,
        points=-applied,
        reason=f"Simulated refund loyalty adjustment ({refund_id})",
        transaction_id=transaction.id,
    ))
    db.flush()
    return applied


def _process_provider_event_core(
    db: Session, payload: dict, *, signature_already_verified: bool = False
) -> CheckoutResult:
    if not signature_already_verified:
        verify_simulated_signature(payload, payload.get("signature"))

    provider = payload.get("provider") or PROVIDER
    provider_event_id = str(payload.get("provider_event_id") or "")
    event_type = str(payload.get("event_type") or "")
    provider_intent_ref = str(payload.get("provider_intent_ref") or "")
    if not provider_event_id or not event_type or not provider_intent_ref:
        raise ValueError("Provider event is missing required fields")

    existing_raw = (
        db.query(ProviderEventRaw)
        .filter(
            ProviderEventRaw.provider == provider,
            ProviderEventRaw.provider_event_id == provider_event_id,
        )
        .first()
    )
    if existing_raw is not None:
        incoming_payload = _canonical_json({k: v for k, v in payload.items() if k != "signature"})
        if existing_raw.payload != incoming_payload:
            raise PaymentConflictError(
                "Replayed provider_event_id has different payload (fail closed)"
            )
        intent = (
            db.query(PaymentIntent)
            .filter(PaymentIntent.provider_intent_ref == provider_intent_ref)
            .first()
        )
        if intent is None:
            raise PaymentConflictError("Replayed event references unknown payment intent")
        risk_service.record_provider_event_replay(db, payload, intent)
        return CheckoutResult(
            intent=intent,
            transaction=_transaction_for_intent(db, intent.id),
            replayed=True,
        )

    intent = (
        db.query(PaymentIntent)
        .filter(PaymentIntent.provider_intent_ref == provider_intent_ref)
        .first()
    )
    if intent is None:
        raise PaymentConflictError("Unknown simulated payment intent reference")
    if provider != intent.provider:
        raise PaymentConflictError("Provider mismatch on simulated callback")

    # Fail-closed verification of authoritative fields before any state change.
    if payload.get("amount_cents") != intent.collected_amount_cents:
        raise PaymentConflictError("Callback amount does not match payment intent (fail closed)")
    if payload.get("currency") != intent.currency:
        raise PaymentConflictError("Callback currency does not match payment intent (fail closed)")
    if payload.get("restaurant_id") != intent.restaurant_id:
        raise PaymentConflictError("Callback restaurant does not match payment intent (fail closed)")
    if payload.get("claim_id") and payload.get("claim_id") != intent.claim_id:
        raise PaymentConflictError("Callback claim does not match payment intent (fail closed)")

    raw = ProviderEventRaw(
        provider=provider,
        provider_event_id=provider_event_id,
        event_type=event_type,
        provider_intent_ref=provider_intent_ref,
        payload=_canonical_json({k: v for k, v in payload.items() if k != "signature"}),
        signature_verified=True,
        is_simulated=True,
        simulation_label=settings.SIMULATION_LABEL,
    )
    db.add(raw)
    db.flush()

    outcome = str(payload.get("outcome") or "")
    expected_outcome_by_type = {
        "payment.succeeded": "SUCCEEDED",
        "payment.failed": "FAILED",
        "payment.unknown": "UNKNOWN",
    }
    if event_type not in expected_outcome_by_type:
        raw.processing_result = "REJECTED_UNKNOWN_EVENT_TYPE"
        raise ValueError(f"Unsupported simulated provider event_type: {event_type}")
    if outcome != expected_outcome_by_type[event_type]:
        raw.processing_result = "REJECTED_OUTCOME_MISMATCH"
        raise PaymentConflictError("Event type/outcome mismatch (fail closed)")

    now = datetime.now(timezone.utc)

    if outcome == "FAILED":
        transition_intent(intent, PaymentIntentStatus.FAILED)
        intent.failure_reason = "SIMULATED_PAYMENT_FAILED"
        raw.processing_result = "PROCESSED_FAILURE"
        db.flush()
        return CheckoutResult(intent=intent)

    if outcome == "UNKNOWN":
        transition_intent(intent, PaymentIntentStatus.UNKNOWN)
        intent.failure_reason = "SIMULATED_TIMEOUT_RECONCILE_NOT_FAILED"
        raw.processing_result = "PROCESSED_UNKNOWN_RECONCILE"
        db.flush()
        return CheckoutResult(intent=intent)

    # Success path.
    existing_verified = (
        db.query(VerifiedPayment).filter(VerifiedPayment.payment_intent_id == intent.id).first()
    )
    if existing_verified is not None:
        raw.processing_result = "IDEMPOTENT_ALREADY_SUCCEEDED"
        return CheckoutResult(
            intent=intent,
            transaction=_transaction_for_intent(db, intent.id),
            replayed=True,
        )

    transition_intent(intent, PaymentIntentStatus.SUCCEEDED)
    intent.completed_at = now
    intent.failure_reason = None

    verified = VerifiedPayment(
        payment_intent_id=intent.id,
        claim_id=intent.claim_id,
        offer_id=intent.offer_id,
        diner_id=intent.diner_id,
        restaurant_id=intent.restaurant_id,
        provider=PROVIDER,
        provider_transaction_ref=f"SIM-TXN-{uuid.uuid4().hex}",
        amount_cents=intent.collected_amount_cents,
        currency=intent.currency,
        plan_type=intent.plan_type,
        plan_contract_version=intent.plan_contract_version,
        commission_cents=intent.platform_commission_cents,
        payable_cents=intent.merchant_payable_cents,
        refunded_amount_cents=0,
        is_simulated=True,
        simulation_label=settings.SIMULATION_LABEL,
        verified_at=now,
    )
    db.add(verified)
    db.flush()

    ledger_service.post_journal(
        db,
        journal_key=f"payment:{verified.id}",
        source_type="simulated_payment",
        source_id=verified.id,
        description=f"SIMULATED payment collected for claim {intent.claim_id}",
        postings=[
            (ledger_service.ACCOUNT_PROVIDER_CLEARING, LedgerDirection.DEBIT, intent.collected_amount_cents),
            (ledger_service.ACCOUNT_MERCHANT_PAYABLE, LedgerDirection.CREDIT, intent.merchant_payable_cents),
            (ledger_service.ACCOUNT_COMMISSION_REVENUE, LedgerDirection.CREDIT, intent.platform_commission_cents),
        ],
        currency=intent.currency,
    )

    offer = db.get(Offer, intent.offer_id)
    offer_title = offer.title if offer else intent.offer_id
    txn = Transaction(
        claim_id=intent.claim_id,
        offer_id=intent.offer_id,
        diner_id=intent.diner_id,
        restaurant_id=intent.restaurant_id,
        original_amount_cents=intent.amount_original_cents,
        discount_amount_cents=intent.discount_amount_cents,
        final_amount_cents=intent.collected_amount_cents,
        platform_commission_cents=intent.platform_commission_cents,
        restaurant_payout_cents=intent.merchant_payable_cents,
        currency=intent.currency,
        status=TransactionStatus.COMPLETED,
        payment_intent_id=intent.id,
        verified_payment_id=verified.id,
        plan_type=intent.plan_type,
        plan_contract_version=intent.plan_contract_version,
        is_simulated=True,
        simulation_label=settings.SIMULATION_LABEL,
    )
    db.add(txn)
    db.flush()

    points = (
        max(0, intent.collected_amount_cents // 100) * settings.LOYALTY_POINTS_PER_DOLLAR
    )
    if points > 0:
        loyalty_service.earn_points(
            db,
            intent.diner_id,
            points,
            reason=f"SIMULATED purchase at offer {offer_title} — no real money moved",
            transaction_id=txn.id,
        )

    _event, entitlement = reward_service.record_payment_qualification(db, verified)
    transition_intent(intent, PaymentIntentStatus.SETTLEMENT_PENDING)
    risk_service.evaluate_payment_event(
        db, verified=verified, intent=intent, transaction=txn, entitlement=entitlement
    )
    raw.processing_result = "PROCESSED_SUCCESS"
    db.flush()
    return CheckoutResult(intent=intent, transaction=txn, entitlement=entitlement)


def simulate_checkout(
    db: Session,
    claim: OfferClaim,
    offer: Offer,
    diner: User,
    original_amount_cents: int,
    merchant_idempotency_key: str | None = None,
    simulated_outcome: str = "SUCCESS",
) -> CheckoutResult:
    try:
        intent, replayed = _create_intent(
            db, claim, offer, diner, original_amount_cents,
            merchant_idempotency_key, simulated_outcome,
        )
        if replayed:
            return CheckoutResult(
                intent=intent,
                transaction=_transaction_for_intent(db, intent.id),
                replayed=True,
            )

        transition_intent(intent, PaymentIntentStatus.PROVIDER_PENDING)
        db.flush()
        payload = _make_event_for_intent(intent, simulated_outcome)
        payload["signature"] = sign_simulated_event(payload)
        result = _process_provider_event_core(db, payload)
        db.commit()
        db.refresh(result.intent)
        if result.transaction is not None:
            db.refresh(result.transaction)
        if result.entitlement is not None:
            db.refresh(result.entitlement)
        return result
    except Exception:
        db.rollback()
        raise


def apply_provider_event(db: Session, payload: dict) -> CheckoutResult:
    simulation_guard.assert_simulation_allowed()
    try:
        verify_simulated_signature(payload, payload.get("signature"))
        result = _process_provider_event_core(db, payload, signature_already_verified=True)
        db.commit()
        db.refresh(result.intent)
        if result.transaction is not None:
            db.refresh(result.transaction)
        return result
    except Exception:
        db.rollback()
        raise


def settle_payment_intent(db: Session, intent_id: str, admin_id: str) -> PaymentIntent:
    """Admin-only staged settlement. Explicitly simulated, never a real payout."""
    simulation_guard.assert_simulation_allowed()
    intent = db.get(PaymentIntent, intent_id)
    if intent is None:
        raise ValueError("Payment intent not found")
    if intent.status == PaymentIntentStatus.SETTLED:
        return intent
    if intent.status != PaymentIntentStatus.SETTLEMENT_PENDING:
        raise PaymentStateError(
            f"Only SETTLEMENT_PENDING intents can be settled (current: {intent.status.value})"
        )
    hold = risk_service.is_target_held(
        db, "PAYMENT_SETTLEMENT", restaurant_id=intent.restaurant_id
    )
    if hold is not None:
        raise PaymentStateError(
            "Simulated settlement is paused by an active reversible risk hold; review and release the hold first"
        )
    now = datetime.now(timezone.utc)
    transition_intent(intent, PaymentIntentStatus.SETTLED)
    intent.settled_at = now
    if intent.merchant_payable_cents > 0:
        ledger_service.post_journal(
            db,
            journal_key=f"settlement:{intent.id}",
            source_type="simulated_settlement",
            source_id=intent.id,
            description=f"SIMULATED settlement to merchant payable for intent {intent.id}",
            postings=[
                (ledger_service.ACCOUNT_MERCHANT_PAYABLE, LedgerDirection.DEBIT, intent.merchant_payable_cents),
                (ledger_service.ACCOUNT_PROVIDER_CLEARING, LedgerDirection.CREDIT, intent.merchant_payable_cents),
            ],
            currency=intent.currency,
        )
    db.add(AdminAction(
        admin_id=admin_id,
        action="SIMULATE_SETTLE_PAYMENT",
        target_type="payment_intent",
        target_id=intent.id,
        notes="Staging-only simulated settlement — no real money moved",
    ))
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(intent)
    return intent


def simulate_refund(
    db: Session,
    intent_id: str,
    amount_cents: int,
    reason: str | None = None,
    idempotency_key: str | None = None,
    admin_id: str | None = None,
) -> Refund:
    simulation_guard.assert_simulation_allowed()
    if not isinstance(amount_cents, int) or isinstance(amount_cents, bool) or amount_cents <= 0:
        raise ValueError("Refund amount must be a positive integer in paisa")
    if idempotency_key is not None:
        key = idempotency_key.strip()
        if not key or len(key) > 160:
            raise ValueError("refund idempotency_key must be 1-160 characters")
    else:
        key = f"auto-refund-{uuid.uuid4()}"

    existing_by_key = db.query(Refund).filter(Refund.idempotency_key == key).first()
    if existing_by_key is not None:
        if existing_by_key.payment_intent_id != intent_id:
            raise PaymentConflictError("Refund idempotency_key was used for a different intent")
        return existing_by_key

    intent = db.get(PaymentIntent, intent_id)
    if intent is None:
        raise ValueError("Payment intent not found")
    if intent.status not in {
        PaymentIntentStatus.SUCCEEDED,
        PaymentIntentStatus.SETTLEMENT_PENDING,
        PaymentIntentStatus.SETTLED,
        PaymentIntentStatus.PARTIALLY_REFUNDED,
    }:
        raise PaymentStateError(
            f"Cannot refund a payment intent in status {intent.status.value}"
        )
    verified = (
        db.query(VerifiedPayment).filter(VerifiedPayment.payment_intent_id == intent.id).first()
    )
    if verified is None:
        raise PaymentStateError("Cannot refund without a verified simulated payment")

    prior_refunds = (
        db.query(Refund)
        .filter(
            Refund.payment_intent_id == intent.id,
            Refund.status == RefundStatus.COMPLETED,
        )
        .all()
    )
    already_refunded = sum(r.amount_cents for r in prior_refunds)
    new_total_refunded = already_refunded + amount_cents
    if new_total_refunded > intent.collected_amount_cents:
        raise ValueError("Refund would exceed the collected simulated amount (financial inconsistency)")

    contract = db.get(MerchantPlanContract, intent.plan_contract_id)
    if contract is None:
        raise ValueError("Plan contract snapshot missing for payment intent")
    net_collected = intent.collected_amount_cents - new_total_refunded
    target_commission = fee_service.calculate_commission_for_collected_cents(net_collected, contract)
    prior_commission_reversed = sum(r.refunded_commission_cents for r in prior_refunds)
    this_commission_reversed = (
        intent.platform_commission_cents - target_commission - prior_commission_reversed
    )
    if this_commission_reversed < 0:
        raise ValueError("Commission reversal inconsistency (fail closed)")

    prior_payable_reversed = sum(r.reversed_payable_cents for r in prior_refunds)
    target_payable = net_collected - target_commission
    this_payable_reversed = (
        intent.merchant_payable_cents - target_payable - prior_payable_reversed
    )
    if this_payable_reversed < 0 or this_commission_reversed + this_payable_reversed != amount_cents:
        raise ValueError("Refund ledger split inconsistency (fail closed)")

    try:
        refund = Refund(
            payment_intent_id=intent.id,
            verified_payment_id=verified.id,
            amount_cents=amount_cents,
            refunded_commission_cents=this_commission_reversed,
            reversed_payable_cents=this_payable_reversed,
            reason=reason,
            status=RefundStatus.COMPLETED,
            idempotency_key=key,
            is_simulated=True,
            simulation_label=settings.SIMULATION_LABEL,
        )
        db.add(refund)
        db.flush()

        journal = ledger_service.post_journal(
            db,
            journal_key=f"refund:{refund.id}",
            source_type="simulated_refund",
            source_id=refund.id,
            description=f"SIMULATED refund/reversal for intent {intent.id}",
            postings=[
                (ledger_service.ACCOUNT_MERCHANT_PAYABLE, LedgerDirection.DEBIT, this_payable_reversed),
                (ledger_service.ACCOUNT_COMMISSION_REVENUE, LedgerDirection.DEBIT, this_commission_reversed),
                (ledger_service.ACCOUNT_PROVIDER_CLEARING, LedgerDirection.CREDIT, amount_cents),
            ],
            currency=intent.currency,
        )
        refund.ledger_journal_id = journal.id

        verified.refunded_amount_cents = new_total_refunded
        intent.refunded_amount_cents = new_total_refunded
        new_status = (
            PaymentIntentStatus.REFUNDED
            if new_total_refunded == intent.collected_amount_cents
            else PaymentIntentStatus.PARTIALLY_REFUNDED
        )
        transition_intent(intent, new_status)

        txn = _transaction_for_intent(db, intent.id)
        if txn is not None:
            txn.status = (
                TransactionStatus.REFUNDED
                if new_status == PaymentIntentStatus.REFUNDED
                else TransactionStatus.PARTIALLY_REFUNDED
            )
            _reverse_loyalty_for_refund(db, txn, net_collected, refund.id)

        if new_status == PaymentIntentStatus.REFUNDED:
            event = (
                db.query(reward_service.LoyaltyQualificationEvent)
                .filter(
                    reward_service.LoyaltyQualificationEvent.verified_payment_id == verified.id,
                    reward_service.LoyaltyQualificationEvent.reversed_at.is_(None),
                )
                .first()
            )
            if event is not None:
                event.reversed_at = datetime.now(timezone.utc)
                event.reversal_reason = f"Simulated full refund {refund.id}"

        risk_service.evaluate_refund_event(
            db, refund=refund, intent=intent, verified=verified, transaction=txn
        )
        db.add(AdminAction(
            admin_id=admin_id,
            action="SIMULATE_REFUND",
            target_type="payment_intent",
            target_id=intent.id,
            notes=f"Staging-only simulated refund {refund.id} of {amount_cents} paisa — no real money moved",
        ))
        db.commit()
        db.refresh(refund)
        return refund
    except Exception:
        db.rollback()
        raise


def get_intent_for_user(db: Session, intent_id: str, user: User) -> PaymentIntent | None:
    intent = db.get(PaymentIntent, intent_id)
    if intent is None:
        return None
    if user.role.value == "ADMIN":
        return intent
    if user.role.value == "DINER":
        return intent if intent.diner_id == user.id else None
    if user.role.value == "RESTAURANT":
        restaurant = db.query(Restaurant).filter(Restaurant.owner_user_id == user.id).first()
        if restaurant is not None and restaurant.id == intent.restaurant_id:
            return intent
    return None
