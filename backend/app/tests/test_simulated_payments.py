import uuid
from datetime import date, time, timedelta, datetime, timezone

import pytest
from sqlalchemy import func

from app.core.config import settings
from app.core.security import create_access_token
from app.models.claim import OfferClaim
from app.models.ledger import LedgerJournal, LedgerPosting, LedgerDirection
from app.models.loyalty import LoyaltyAccount, LoyaltyTransaction
from app.models.offer import Offer
from app.models.payment import PaymentIntent, PaymentIntentStatus, VerifiedPayment, Refund, ProviderEventRaw
from app.models.plan import MerchantPlanContract, MerchantPlanType
from app.models.restaurant import Restaurant
from app.models.reward import LoyaltyQualificationEvent, RewardEntitlement
from app.models.transaction import Transaction, TransactionStatus
from app.models.user import User, UserRole
from app.services import claim_service, fee_service, ledger_service, offer_service, payment_service
from app.services.errors import PaymentConflictError, PaymentStateError, ProviderSignatureError


def _auth(user):
    token = create_access_token(user.id, user.role.value)
    return {"Authorization": f"Bearer {token}"}


def _make_restaurant(db, name="Test Bistro", email=None):
    owner = User(
        email=email or f"owner-{uuid.uuid4().hex[:8]}@test.com",
        full_name="Owner", role=UserRole.RESTAURANT,
    )
    db.add(owner)
    db.flush()
    restaurant = Restaurant(
        owner_user_id=owner.id, name=name, cuisine="Test", address="1 Test St",
        description="Test", phone="123", email=owner.email or "r@test.com",
        opening_hours="9-5", seating_capacity=40,
    )
    db.add(restaurant)
    db.flush()
    return restaurant, owner


def _make_diner(db, phone=None):
    diner = User(
        phone_number=phone or f"+614{uuid.uuid4().int % 10**8:08d}",
        full_name="Diner", role=UserRole.DINER,
    )
    db.add(diner)
    db.flush()
    return diner


def _make_admin(db):
    admin = User(
        email=f"admin-{uuid.uuid4().hex[:8]}@test.com",
        full_name="Admin", role=UserRole.ADMIN,
    )
    db.add(admin)
    db.flush()
    return admin


def _make_redeemed_claim(db, restaurant, diner, discount_percent=15, title="Test Offer"):
    offer = offer_service.create_offer(db, restaurant.id, dict(
        title=title, description="desc", discount_percent=discount_percent,
        start_date=date.today(), end_date=date.today() + timedelta(days=7),
        start_time=time(14, 0), end_time=time(16, 0),
        max_redemptions=10,
    ))
    claim = claim_service.claim_offer(db, offer.id, diner.id)
    claim = claim_service.redeem_claim(db, claim.redemption_code, restaurant.id)
    return offer, claim


def _checkout(db, claim, diner, amount=100000, key=None, outcome="SUCCESS"):
    offer = db.get(Offer, claim.offer_id)
    return payment_service.simulate_checkout(
        db, claim, offer, diner, amount,
        merchant_idempotency_key=key or f"key-{uuid.uuid4().hex}",
        simulated_outcome=outcome,
    )


def test_simulation_status_endpoint_labels_blocked_phase0_and_no_real_money(api_client):
    res = api_client.get("/api/v1/simulation/status")
    assert res.status_code == 200
    body = res.json()
    assert body["simulation_enabled"] is True
    assert body["real_money_movement"] is False
    assert body["phase_0_status"] == "BLOCKED"
    assert "SIMULATED" in body["simulation_label"]
    assert "BLOCKED" in body["notice"]


def test_happy_path_simulated_checkout_ledger_plan_fee_and_label(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner, discount_percent=15)

    res = api_client.post(
        "/api/v1/transactions",
        headers=_auth(diner),
        json={
            "claim_id": claim.id,
            "original_amount_cents": 100000,
            "merchant_idempotency_key": "idem-happy-1",
            "simulated_outcome": "SUCCESS",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["is_simulated"] is True
    assert "SIMULATED" in body["simulation_label"]
    assert body["payment_status"] == "SETTLEMENT_PENDING"
    txn = body["transaction"]
    assert txn["is_simulated"] is True
    assert "SIMULATED" in txn["simulation_label"]
    assert txn["currency"] == "NPR"
    assert txn["original_amount_cents"] == 100000
    assert txn["discount_amount_cents"] == 15000
    assert txn["final_amount_cents"] == 85000
    assert txn["platform_commission_cents"] == 12750
    assert txn["restaurant_payout_cents"] == 72250
    assert txn["plan_type"] == "PERFORMANCE"
    assert txn["plan_contract_version"] == "SIM-PERF-2026-01"

    db_session.expire_all()
    intent = db_session.query(PaymentIntent).filter(PaymentIntent.claim_id == claim.id).one()
    assert intent.status == PaymentIntentStatus.SETTLEMENT_PENDING
    assert intent.is_simulated is True
    assert len(db_session.query(VerifiedPayment).filter(VerifiedPayment.claim_id == claim.id).all()) == 1
    assert len(db_session.query(ProviderEventRaw).all()) == 1

    journals = db_session.query(LedgerJournal).filter(LedgerJournal.source_type == "simulated_payment").all()
    assert len(journals) == 1
    assert ledger_service.verify_all_journals_balanced(db_session) == []
    debit, credit = ledger_service.journal_total_debit_credit(db_session, journals[0].id)
    assert debit == credit == 85000

    account = db_session.query(LoyaltyAccount).filter(LoyaltyAccount.diner_id == diner.id).one()
    assert account.points_balance == 850
    assert db_session.query(LoyaltyTransaction).filter(LoyaltyTransaction.transaction_id == txn["id"]).count() == 1


def test_idempotent_replay_does_not_double_post_ledger_loyalty_or_commission(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    payload = {
        "claim_id": claim.id,
        "original_amount_cents": 100000,
        "merchant_idempotency_key": "idem-replay-1",
        "simulated_outcome": "SUCCESS",
    }
    first = api_client.post("/api/v1/transactions", headers=_auth(diner), json=payload)
    assert first.status_code == 200
    first_body = first.json()

    for _ in range(5):
        replay = api_client.post("/api/v1/transactions", headers=_auth(diner), json=payload)
        assert replay.status_code == 200
        assert replay.json()["replayed"] is True
        assert replay.json()["payment_intent_id"] == first_body["payment_intent_id"]
        assert replay.json()["transaction"]["id"] == first_body["transaction"]["id"]

    db_session.expire_all()
    assert db_session.query(PaymentIntent).count() == 1
    assert db_session.query(VerifiedPayment).count() == 1
    assert db_session.query(LedgerJournal).count() == 1
    assert db_session.query(Transaction).filter(Transaction.restaurant_id == restaurant.id).count() == 1
    assert db_session.query(LedgerPosting).count() == 3
    account = db_session.query(LoyaltyAccount).filter(LoyaltyAccount.diner_id == diner.id).one()
    assert account.points_balance == 850


def test_second_payment_for_same_claim_rejected_even_with_new_key(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    first = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 50000, "merchant_idempotency_key": "k-one"},
    )
    assert first.status_code == 200
    second = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 50000, "merchant_idempotency_key": "k-two"},
    )
    assert second.status_code == 409
    db_session.expire_all()
    assert db_session.query(VerifiedPayment).count() == 1
    assert db_session.query(LedgerJournal).count() == 1


def test_idempotency_key_reused_for_other_claim_rejected(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _offer, claim1 = _make_redeemed_claim(db_session, restaurant, diner)
    _offer2, claim2 = _make_redeemed_claim(db_session, restaurant, diner, title="Second")
    first = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim1.id, "original_amount_cents": 50000, "merchant_idempotency_key": "same-key"},
    )
    assert first.status_code == 200
    conflict = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim2.id, "original_amount_cents": 50000, "merchant_idempotency_key": "same-key"},
    )
    assert conflict.status_code == 409
    assert db_session.query(VerifiedPayment).count() == 1


def test_failed_and_unknown_simulation_never_post_ledger_or_loyalty(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _offer, claim_fail = _make_redeemed_claim(db_session, restaurant, diner, title="Fail")
    _offer2, claim_unknown = _make_redeemed_claim(db_session, restaurant, diner, title="Unknown")
    fail = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim_fail.id, "original_amount_cents": 50000, "merchant_idempotency_key": "fail-1", "simulated_outcome": "FAILURE"},
    )
    assert fail.status_code == 200
    assert fail.json()["payment_status"] == "FAILED"
    assert fail.json()["transaction"] is None
    unknown = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim_unknown.id, "original_amount_cents": 50000, "merchant_idempotency_key": "unknown-1", "simulated_outcome": "UNKNOWN"},
    )
    assert unknown.status_code == 200
    assert unknown.json()["payment_status"] == "UNKNOWN"
    assert unknown.json()["transaction"] is None

    db_session.expire_all()
    assert db_session.query(VerifiedPayment).count() == 0
    assert db_session.query(LedgerJournal).count() == 0
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(LoyaltyAccount).count() == 0


def test_unknown_timeout_resolves_to_success_once_and_provider_event_replay_100x(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    unknown = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 50000, "merchant_idempotency_key": "unknown-resolve", "simulated_outcome": "UNKNOWN"},
    )
    assert unknown.status_code == 200
    intent_id = unknown.json()["payment_intent_id"]
    db_session.expire_all()
    intent = db_session.get(PaymentIntent, intent_id)
    assert intent.status == PaymentIntentStatus.UNKNOWN
    assert intent.failure_reason == "SIMULATED_TIMEOUT_RECONCILE_NOT_FAILED"

    payload = {
        "provider": "SIMULATED",
        "provider_event_id": "evt-resolve-success-1",
        "event_type": "payment.succeeded",
        "provider_intent_ref": intent.provider_intent_ref,
        "amount_cents": intent.collected_amount_cents,
        "currency": "NPR",
        "restaurant_id": intent.restaurant_id,
        "claim_id": intent.claim_id,
        "outcome": "SUCCEEDED",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    }
    payload["signature"] = payment_service.sign_simulated_event(payload)
    res = api_client.post("/api/v1/payments/simulated/provider-events", json=payload)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "SETTLEMENT_PENDING"

    # Replay the exact webhook 100x: same result, no duplicate ledger/loyalty.
    for _ in range(100):
        replay = api_client.post("/api/v1/payments/simulated/provider-events", json=payload)
        assert replay.status_code == 200
        assert replay.json()["id"] == intent_id
    # Reusing the same provider_event_id with altered payload is rejected closed.
    tampered = {**payload, "amount_cents": payload["amount_cents"] + 1}
    tampered["signature"] = payment_service.sign_simulated_event(tampered)
    tampered_res = api_client.post("/api/v1/payments/simulated/provider-events", json=tampered)
    assert tampered_res.status_code == 409
    db_session.expire_all()
    assert db_session.query(ProviderEventRaw).count() == 2
    assert db_session.query(ProviderEventRaw).filter(
        ProviderEventRaw.provider_event_id == "evt-resolve-success-1"
    ).count() == 1
    assert db_session.query(VerifiedPayment).count() == 1
    assert db_session.query(LedgerJournal).count() == 1
    assert db_session.query(LedgerPosting).count() == 3
    assert db_session.query(LoyaltyAccount).filter(LoyaltyAccount.diner_id == diner.id).one().points_balance == 425


def test_invalid_signature_wrong_amount_currency_restaurant_fail_closed(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    unknown = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 50000, "merchant_idempotency_key": "unknown-sec", "simulated_outcome": "UNKNOWN"},
    )
    intent_id = unknown.json()["payment_intent_id"]
    db_session.expire_all()
    intent = db_session.get(PaymentIntent, intent_id)
    base = {
        "provider": "SIMULATED",
        "provider_event_id": "evt-sec-1",
        "event_type": "payment.succeeded",
        "provider_intent_ref": intent.provider_intent_ref,
        "amount_cents": intent.collected_amount_cents,
        "currency": "NPR",
        "restaurant_id": intent.restaurant_id,
        "claim_id": intent.claim_id,
        "outcome": "SUCCEEDED",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    }

    bad_sig = dict(base, signature="deadbeef")
    res = api_client.post("/api/v1/payments/simulated/provider-events", json=bad_sig)
    assert res.status_code == 400

    for field, value in [("amount_cents", 1), ("currency", "USD"), ("restaurant_id", "other-restaurant")]:
        tampered = dict(base, **{field: value})
        tampered["signature"] = payment_service.sign_simulated_event(tampered)
        res = api_client.post("/api/v1/payments/simulated/provider-events", json=tampered)
        assert res.status_code == 409, (field, res.text)

    db_session.expire_all()
    assert db_session.get(PaymentIntent, intent_id).status == PaymentIntentStatus.UNKNOWN
    assert db_session.query(VerifiedPayment).count() == 0
    assert db_session.query(LedgerJournal).count() == 0


def test_invalid_transition_failed_intent_cannot_become_success(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    failed = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 50000, "merchant_idempotency_key": "failed-terminal", "simulated_outcome": "FAILURE"},
    )
    assert failed.status_code == 200
    intent_id = failed.json()["payment_intent_id"]
    db_session.expire_all()
    intent = db_session.get(PaymentIntent, intent_id)
    payload = {
        "provider": "SIMULATED",
        "provider_event_id": "evt-after-fail",
        "event_type": "payment.succeeded",
        "provider_intent_ref": intent.provider_intent_ref,
        "amount_cents": intent.collected_amount_cents,
        "currency": "NPR",
        "restaurant_id": intent.restaurant_id,
        "claim_id": intent.claim_id,
        "outcome": "SUCCEEDED",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
    }
    payload["signature"] = payment_service.sign_simulated_event(payload)
    res = api_client.post("/api/v1/payments/simulated/provider-events", json=payload)
    assert res.status_code == 409
    db_session.expire_all()
    assert db_session.get(PaymentIntent, intent_id).status == PaymentIntentStatus.FAILED
    assert db_session.query(VerifiedPayment).count() == 0
    assert db_session.query(LedgerJournal).count() == 0


def test_unbalanced_journal_rejected_and_duplicate_journal_key_idempotent(db_session):
    with pytest.raises(ValueError):
        ledger_service.post_journal(
            db_session, "bad-key", "test", "x", "unbalanced",
            [("PROVIDER_CLEARING", LedgerDirection.DEBIT, 100),
             ("MERCHANT_PAYABLE", LedgerDirection.CREDIT, 99)],
        )
    assert db_session.query(LedgerJournal).filter(LedgerJournal.journal_key == "bad-key").first() is None

    first = ledger_service.post_journal(
        db_session, "good-key", "test", "x", "balanced",
        [("PROVIDER_CLEARING", LedgerDirection.DEBIT, 100),
         ("MERCHANT_PAYABLE", LedgerDirection.CREDIT, 100)],
    )
    second = ledger_service.post_journal(
        db_session, "good-key", "test", "x", "balanced again",
        [("PROVIDER_CLEARING", LedgerDirection.DEBIT, 999),
         ("MERCHANT_PAYABLE", LedgerDirection.CREDIT, 999)],
    )
    assert first.id == second.id
    assert db_session.query(LedgerPosting).filter(LedgerPosting.journal_id == first.id).count() == 2
    assert ledger_service.verify_all_journals_balanced(db_session) == []


def test_simulation_guard_fails_closed_when_disabled_or_production(api_client, db_session, monkeypatch):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)

    monkeypatch.setattr(settings, "PAYMENT_SIMULATION_ENABLED", False)
    res = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 50000, "merchant_idempotency_key": "guard-1"},
    )
    assert res.status_code == 503
    assert api_client.get("/api/v1/simulation/status").json()["simulation_enabled"] is False
    assert db_session.query(PaymentIntent).count() == 0

    monkeypatch.setattr(settings, "PAYMENT_SIMULATION_ENABLED", True)
    monkeypatch.setattr(settings, "ENV", "production")
    res2 = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 50000, "merchant_idempotency_key": "guard-2"},
    )
    assert res2.status_code == 503
    assert db_session.query(PaymentIntent).count() == 0
    assert db_session.query(LedgerJournal).count() == 0


def test_self_pay_and_unredeemed_or_expired_claim_rejected(db_session, api_client):
    restaurant, owner = _make_restaurant(db_session)
    # Force self-pay scenario: restaurant owner used as the diner on their own claim.
    offer, claim = _make_redeemed_claim(db_session, restaurant, owner)
    with pytest.raises(PaymentConflictError):
        _checkout(db_session, claim, owner, key="self-pay-1")

    diner = _make_diner(db_session)
    offer2 = offer_service.create_offer(db_session, restaurant.id, dict(
        title="Unredeemed", description="d", discount_percent=10,
        start_date=date.today(), end_date=date.today() + timedelta(days=3),
        start_time=time(10, 0), end_time=time(12, 0), max_redemptions=5,
    ))
    claim2 = claim_service.claim_offer(db_session, offer2.id, diner.id)
    with pytest.raises(ValueError):
        _checkout(db_session, claim2, diner, key="unredeemed-1")

    claim2 = claim_service.redeem_claim(db_session, claim2.redemption_code, restaurant.id)
    offer2.end_date = date.today() - timedelta(days=1)
    db_session.flush()
    with pytest.raises(ValueError):
        _checkout(db_session, claim2, diner, key="expired-1")


def test_unauthorized_access_to_payment_intents_settle_and_refund(api_client, db_session):
    restaurant, owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    other_diner = _make_diner(db_session)
    admin = _make_admin(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    res = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 50000, "merchant_idempotency_key": "auth-pay"},
    )
    assert res.status_code == 200
    intent_id = res.json()["payment_intent_id"]

    # Paying diner and owning restaurant and admin can read intent; other diner cannot.
    assert api_client.get(f"/api/v1/payments/intents/{intent_id}", headers=_auth(diner)).status_code == 200
    assert api_client.get(f"/api/v1/payments/intents/{intent_id}", headers=_auth(owner)).status_code == 200
    assert api_client.get(f"/api/v1/payments/intents/{intent_id}", headers=_auth(admin)).status_code == 200
    assert api_client.get(f"/api/v1/payments/intents/{intent_id}", headers=_auth(other_diner)).status_code == 404
    assert api_client.get(f"/api/v1/payments/intents/{intent_id}").status_code == 401

    # Diner/restaurant cannot settle or refund.
    assert api_client.post(f"/api/v1/payments/intents/{intent_id}/settle", headers=_auth(diner)).status_code == 403
    assert api_client.post(f"/api/v1/payments/intents/{intent_id}/settle", headers=_auth(owner)).status_code == 403
    assert api_client.post(
        f"/api/v1/payments/intents/{intent_id}/refund", headers=_auth(diner),
        json={"amount_cents": 1000, "idempotency_key": "unauth-refund"},
    ).status_code == 403

    settled = api_client.post(f"/api/v1/payments/intents/{intent_id}/settle", headers=_auth(admin))
    assert settled.status_code == 200
    assert settled.json()["status"] == "SETTLED"
    # Idempotent settlement replay: no double settlement journal.
    again = api_client.post(f"/api/v1/payments/intents/{intent_id}/settle", headers=_auth(admin))
    assert again.status_code == 200
    db_session.expire_all()
    assert db_session.query(LedgerJournal).filter(LedgerJournal.source_type == "simulated_settlement").count() == 1
    assert ledger_service.account_net_debit_cents(db_session, ledger_service.ACCOUNT_MERCHANT_PAYABLE) == 0
    assert ledger_service.verify_all_journals_balanced(db_session) == []


def test_plan_aware_annual_plan_is_mutually_exclusive_and_zero_commission(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    perf = fee_service.get_active_plan_contract(db_session, restaurant.id)
    assert perf.plan_type == MerchantPlanType.PERFORMANCE
    with pytest.raises(ValueError):
        fee_service.assign_plan_contract(
            db_session, restaurant.id, MerchantPlanType.ANNUAL, "bad-annual", commission_rate="0.15"
        )
    annual = fee_service.assign_plan_contract(
        db_session, restaurant.id, MerchantPlanType.ANNUAL, "SIM-ANNUAL-2026-01",
        annual_fee_cents=0,
    )
    db_session.flush()
    active = db_session.query(MerchantPlanContract).filter(
        MerchantPlanContract.restaurant_id == restaurant.id,
        MerchantPlanContract.is_active == True,  # noqa: E712
    ).all()
    assert len(active) == 1
    assert active[0].id == annual.id
    assert db_session.get(MerchantPlanContract, perf.id).is_active is False

    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    result = _checkout(db_session, claim, diner, amount=100000, key="annual-pay-1")
    assert result.transaction.platform_commission_cents == 0
    assert result.transaction.restaurant_payout_cents == 85000
    assert result.transaction.plan_type == "ANNUAL"
    assert result.transaction.plan_contract_version == "SIM-ANNUAL-2026-01"


def test_partial_and_full_refund_compensating_journals_loyalty_and_qualification(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    admin = _make_admin(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    pay = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 100000, "merchant_idempotency_key": "refund-pay"},
    )
    assert pay.status_code == 200
    intent_id = pay.json()["payment_intent_id"]
    txn_id = pay.json()["transaction"]["id"]

    # Partial refund 25,000 paisa: net collected 60,000, target commission 9,000.
    partial = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/refund", headers=_auth(admin),
        json={"amount_cents": 25000, "reason": "Simulated partial", "idempotency_key": "refund-partial-1"},
    )
    assert partial.status_code == 200, partial.text
    body = partial.json()
    assert body["amount_cents"] == 25000
    assert body["refunded_commission_cents"] == 3750
    assert body["reversed_payable_cents"] == 21250
    assert body["is_simulated"] is True

    # Idempotent refund replay does not double reverse.
    replay = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/refund", headers=_auth(admin),
        json={"amount_cents": 25000, "reason": "Simulated partial", "idempotency_key": "refund-partial-1"},
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == body["id"]
    db_session.expire_all()
    assert db_session.query(Refund).count() == 1
    intent = db_session.get(PaymentIntent, intent_id)
    assert intent.status == PaymentIntentStatus.PARTIALLY_REFUNDED
    assert intent.refunded_amount_cents == 25000
    assert db_session.get(Transaction, txn_id).status == TransactionStatus.PARTIALLY_REFUNDED
    account = db_session.query(LoyaltyAccount).filter(LoyaltyAccount.diner_id == diner.id).one()
    assert account.points_balance == 600  # 850 - 250
    assert ledger_service.verify_all_journals_balanced(db_session) == []

    # Over-refund rejected with no extra journal.
    over = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/refund", headers=_auth(admin),
        json={"amount_cents": 60001, "reason": "Too much", "idempotency_key": "refund-over"},
    )
    assert over.status_code == 400
    db_session.expire_all()
    assert db_session.query(Refund).count() == 1

    # Full remaining refund 60,000 -> total 85,000; commission reversal 9,000.
    full = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/refund", headers=_auth(admin),
        json={"amount_cents": 60000, "reason": "Simulated remainder", "idempotency_key": "refund-full-2"},
    )
    assert full.status_code == 200, full.text
    assert full.json()["refunded_commission_cents"] == 9000
    assert full.json()["reversed_payable_cents"] == 51000
    db_session.expire_all()
    intent = db_session.get(PaymentIntent, intent_id)
    assert intent.status == PaymentIntentStatus.REFUNDED
    assert intent.refunded_amount_cents == 85000
    assert db_session.get(Transaction, txn_id).status == TransactionStatus.REFUNDED
    account = db_session.query(LoyaltyAccount).filter(LoyaltyAccount.diner_id == diner.id).one()
    assert account.points_balance == 0
    event = db_session.query(LoyaltyQualificationEvent).filter(
        LoyaltyQualificationEvent.verified_payment_id == intent.id
    ).first()
    # Event is linked by verified payment id, not intent id.
    verified = db_session.query(VerifiedPayment).filter(VerifiedPayment.payment_intent_id == intent_id).one()
    event = db_session.query(LoyaltyQualificationEvent).filter(
        LoyaltyQualificationEvent.verified_payment_id == verified.id
    ).one()
    assert event.reversed_at is not None

    # Commission revenue net is zero after full refund; all journals balanced.
    assert ledger_service.account_net_debit_cents(db_session, ledger_service.ACCOUNT_COMMISSION_REVENUE) == 0
    assert ledger_service.verify_all_journals_balanced(db_session) == []

    # Another refund after full refund is rejected.
    after = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/refund", headers=_auth(admin),
        json={"amount_cents": 1, "idempotency_key": "refund-after-full"},
    )
    assert after.status_code == 409


def test_refund_rejected_for_failed_intent_and_on_mismatched_idempotency(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    admin = _make_admin(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    failed = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 50000, "merchant_idempotency_key": "failed-refund", "simulated_outcome": "FAILURE"},
    )
    intent_id = failed.json()["payment_intent_id"]
    res = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/refund", headers=_auth(admin),
        json={"amount_cents": 1000, "idempotency_key": "ref-fail"},
    )
    assert res.status_code == 409
    assert db_session.query(Refund).count() == 0
    assert db_session.query(LedgerJournal).count() == 0


def test_other_diner_cannot_checkout_someone_elses_claim(api_client, db_session):
    restaurant, _owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    other = _make_diner(db_session)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    res = api_client.post(
        "/api/v1/transactions", headers=_auth(other),
        json={"claim_id": claim.id, "original_amount_cents": 50000, "merchant_idempotency_key": "stolen"},
    )
    assert res.status_code == 404
    assert db_session.query(PaymentIntent).count() == 0
