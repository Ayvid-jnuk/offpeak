"""Phase 2 F01-F03 tests: fraud threat register, risk signals/holds, and
complaints/cases/appeals workflow.

These tests exercise the public API plus the risk/case services directly where
historical fixtures are easier to build, and assert the security invariants:
server-derived provenance, versioned immutable rules, advisory-only scores,
narrow reversible deterministic holds, full audit/case timeline, evidence hash
chain, role/restaurant scoping and notification history.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.models.foundation import AuditEvent, MerchantStaff, OfferBooking, BookingStatus
from app.models.payment import PaymentIntent, Refund, VerifiedPayment
from app.models.reward import RewardRedemption
from app.models.risk import (
    CaseAction, CaseNotification, CustomerComplaint, FraudSignal, MerchantAppeal,
    RiskCase, RiskCaseStatus, RiskDecision, RiskEvidence, RiskHold, RiskHoldScope,
    RiskHoldStatus, RiskRuleVersion, RiskSeverity, RiskSignalStatus,
)
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.services import (
    case_service, claim_service, ledger_service, offer_service, payment_service,
    reward_service, risk_service,
)
from app.services.risk_rules import RULES, THREAT_REGISTER

from app.tests.phase1_helpers import (
    KATHMANDU, auth_headers, create_approved_offer, create_staff_via_service,
    draft_payload, make_menu_item, make_restaurant, make_user, schedule_dict,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _local_today() -> date:
    return datetime.now(timezone.utc).astimezone(KATHMANDU).date()


def _make_verified_payment(
    db, restaurant_id: str, diner_id: str, *, amount_cents: int = 10000,
    verified_at: datetime | None = None,
) -> VerifiedPayment:
    token = uuid.uuid4().hex
    vp = VerifiedPayment(
        payment_intent_id=f"intent-{token}",
        claim_id=f"claim-{token}",
        offer_id=f"offer-{token}",
        diner_id=diner_id,
        restaurant_id=restaurant_id,
        provider="SIMULATED",
        provider_transaction_ref=f"SIM-TXN-{token}",
        amount_cents=amount_cents,
        currency="NPR",
        plan_type="PERFORMANCE",
        plan_contract_version="SIM-PERF-2026-01",
        commission_cents=int(amount_cents * 0.15),
        payable_cents=amount_cents - int(amount_cents * 0.15),
        is_simulated=True,
    )
    if verified_at is not None:
        vp.verified_at = verified_at
    db.add(vp)
    db.flush()
    return vp


def _make_redeemed_claim(db, restaurant, diner, *, title: str | None = None):
    offer = offer_service.create_offer(db, restaurant.id, dict(
        title=title or f"Risk Test Offer {uuid.uuid4().hex[:6]}",
        description="desc",
        discount_percent=15,
        start_date=date.today(),
        end_date=date.today() + timedelta(days=7),
        start_time=time(0, 0),
        end_time=time(23, 59),
        max_redemptions=10,
    ))
    claim = claim_service.claim_offer(db, offer.id, diner.id)
    claim = claim_service.redeem_claim(db, claim.redemption_code, restaurant.id)
    return offer, claim


def _setup_rewards(db, restaurant_id: str, *, budget_cents: int = 100000):
    reward_service.update_reward_budget(db, restaurant_id, budget_cents)
    silver = reward_service.create_catalog_item(
        db, restaurant_id, "SILVER", "Simulated side", "Simulated side description", 2500
    )
    return silver


def _qualify_three_visits(db, restaurant_id: str, diner_id: str):
    today = reward_service.local_date_of()
    start = today - timedelta(days=4)
    results = []
    for offset in range(3):
        vp = _make_verified_payment(db, restaurant_id, diner_id)
        results.append(
            reward_service.record_payment_qualification(
                db, vp, qualifying_date=start + timedelta(days=offset)
            )
        )
    db.flush()
    return results


def _complaint_payload(restaurant_id: str, *, category: str = "OTHER", **extra) -> dict:
    payload = {
        "restaurant_id": restaurant_id,
        "category": category,
        "description": "The merchant did not honour the offer as quoted.",
        "evidence": [],
    }
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# F01: threat register and integrity rules
# ---------------------------------------------------------------------------
def test_threat_register_covers_all_backlog_threats_and_rules_are_versioned(api_client, db_session):
    admin = make_user(db_session, role=UserRole.ADMIN)
    diner = make_user(db_session, role=UserRole.DINER)
    admin_h = auth_headers(admin)

    assert api_client.get("/api/v1/admin/risk/threat-register").status_code == 401
    assert api_client.get(
        "/api/v1/admin/risk/threat-register", headers=auth_headers(diner)
    ).status_code == 403
    res = api_client.get("/api/v1/admin/risk/threat-register", headers=admin_h)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["version"] == "1.0.0"
    assert "no score-only punishment" in body["note"].lower()
    threat_types = {t["threat_type"] for t in body["threats"]}
    for required in {
        "BYPASS", "FAKE_SALES", "COLLUSION", "SPLIT_BILL", "REPLAY",
        "FAKE_BOOKING", "SUSPICIOUS_REFUND", "SUSPICIOUS_REWARD",
        "PRICE_INFLATION", "GHOST_REDEMPTION", "ACCOUNT_FARMING",
        "RATE_ABUSE", "INSIDER",
    }:
        assert required in threat_types
    for threat in body["threats"]:
        assert threat["title"]
        assert threat["prevention"] and threat["detection"] and threat["enforcement"]
        assert threat["rule_codes"], threat["threat_type"]
        assert set(threat["rule_codes"]).issubset(set(RULES.keys()))

    assert api_client.get(
        "/api/v1/admin/risk/rules", headers=auth_headers(diner)
    ).status_code == 403
    rules_res = api_client.get("/api/v1/admin/risk/rules", headers=admin_h)
    assert rules_res.status_code == 200, rules_res.text
    rules = rules_res.json()
    assert len(rules) == len(RULES)
    by_code = {r["rule_code"]: r for r in rules}
    assert set(by_code) == set(RULES)
    for row in rules:
        assert row["version"] == "1.0.0"
        assert row["is_active"] is True
        assert isinstance(row["config"], dict)
        assert row["deterministic_guard"] in (True, False)
    # Deterministic guards are narrow; most rules are advisory only.
    guards = {r["rule_code"] for r in rules if r["deterministic_guard"]}
    assert guards == {
        "BOOKING_VALIDATION_REPLAY", "CLAIM_REDEMPTION_REPLAY",
        "REWARD_REDEMPTION_REPLAY", "DUPLICATE_TRANSACTION_RECORD",
        "FAKE_SALE_SELF_PAYMENT", "FAKE_BOOKING_VALIDATION",
    }
    # Only self-payment/duplicate txn guards carry a reversible hold scope.
    hold_scoped = {
        r["rule_code"] for r in rules
        if r["deterministic_guard"] and r["config"].get("reversible_hold_scope")
    }
    assert hold_scoped == {"DUPLICATE_TRANSACTION_RECORD", "FAKE_SALE_SELF_PAYMENT"}
    assert all(
        r["config"]["reversible_hold_scope"] == "REWARD_EARNING"
        for r in rules if r["rule_code"] in hold_scoped
    )


def test_rule_versions_immutable_superseding_and_audited(api_client, db_session):
    admin = make_user(db_session, role=UserRole.ADMIN)
    diner = make_user(db_session, role=UserRole.DINER)
    admin_h = auth_headers(admin)

    new_version = {
        "rule_code": "SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY",
        "version": "2.0.0",
        "name": "Split bill v2",
        "description": "Updated deterministic detection thresholds.",
        "score": 60,
        "severity": "HIGH",
        "config": {"min_payments": 3, "reversible_hold_scope": None},
    }
    assert api_client.post(
        "/api/v1/admin/risk/rules", headers=auth_headers(diner), json=new_version
    ).status_code == 403
    created = api_client.post("/api/v1/admin/risk/rules", headers=admin_h, json=new_version)
    assert created.status_code == 200, created.text
    created_body = created.json()
    assert created_body["rule_code"] == "SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY"
    assert created_body["version"] == "2.0.0"
    assert created_body["score"] == 60
    assert created_body["is_active"] is True
    assert created_body["created_by_user_id"] == admin.id

    # Same code/version is rejected: published versions are immutable.
    duplicate = api_client.post("/api/v1/admin/risk/rules", headers=admin_h, json={
        **new_version, "score": 10,
    })
    assert duplicate.status_code == 400
    assert "immutable" in duplicate.json()["detail"].lower()

    # Prior version is superseded and remains in history.
    listed = api_client.get("/api/v1/admin/risk/rules", headers=admin_h).json()
    versions = [
        r for r in listed
        if r["rule_code"] == "SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY"
    ]
    assert {r["version"] for r in versions} == {"1.0.0", "2.0.0"}
    active = [r for r in versions if r["is_active"]]
    assert len(active) == 1 and active[0]["version"] == "2.0.0"

    bad_severity = api_client.post("/api/v1/admin/risk/rules", headers=admin_h, json={
        **new_version, "version": "2.1.0", "severity": "NOT_A_SEVERITY",
    })
    assert bad_severity.status_code == 400
    # Out-of-range score rejected at schema validation.
    assert api_client.post("/api/v1/admin/risk/rules", headers=admin_h, json={
        **new_version, "version": "2.2.0", "score": 101,
    }).status_code == 422

    # New signals use the new active version and record it in provenance/decision.
    signal, decision, created_flag = risk_service.record_signal(
        db_session,
        rule_code="SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY",
        source_type="test",
        source_id="split-v2-check",
        evidence={"payment_count": 3},
        restaurant_id=None,
        diner_id=diner.id,
        commit=True,
    )
    assert created_flag is True
    assert signal.rule_version == "2.0.0"
    assert signal.score == 60
    assert signal.severity == RiskSeverity.HIGH
    assert decision.rule_versions_json.find("2.0.0") != -1
    assert decision.risk_score == 60

    audit = db_session.query(AuditEvent).filter(
        AuditEvent.action == "RISK_RULE_VERSION_CREATED"
    ).all()
    assert len(audit) == 1
    assert '"superseded_versions": ["1.0.0"]' in audit[0].metadata_json


def test_scores_are_advisory_only_and_signal_review_is_audited(api_client, db_session):
    admin = make_user(db_session, role=UserRole.ADMIN)
    diner = make_user(db_session, role=UserRole.DINER)
    restaurant, _owner = make_restaurant(db_session)
    admin_h = auth_headers(admin)

    # Publish a maximum-score advisory rule to prove score alone never punishes.
    rule_res = api_client.post("/api/v1/admin/risk/rules", headers=admin_h, json={
        "rule_code": "HIGH_SCORE_ADVISORY_TEST",
        "version": "1.0.0",
        "name": "Max score advisory",
        "description": "Test-only advisory rule with score 100.",
        "threat_type": "COLLUSION",
        "deterministic_guard": False,
        "score": 100,
        "severity": "CRITICAL",
        "config": {"reversible_hold_scope": "REWARD_EARNING"},
    })
    assert rule_res.status_code == 200, rule_res.text
    rule_id = rule_res.json()["id"]

    signal, decision, created = risk_service.record_signal(
        db_session,
        rule_code="HIGH_SCORE_ADVISORY_TEST",
        source_type="unit_test",
        source_id="advisory-100",
        evidence={"note": "score-only test"},
        actor_user_id=None,
        restaurant_id=restaurant.id,
        diner_id=diner.id,
        commit=True,
    )
    assert created is True
    assert signal.score == 100
    assert signal.deterministic_guard is False
    assert signal.status == RiskSignalStatus.OPEN
    assert signal.rule_version_id == rule_id
    # Provenance is server-generated and includes version, config and evidence.
    provenance = risk_service._parse_json(signal.provenance_json, {})
    assert provenance["server_generated"] is True
    assert provenance["source"] == "SERVER_RISK_ENGINE"
    assert provenance["rule_code"] == "HIGH_SCORE_ADVISORY_TEST"
    assert provenance["rule_version"] == "1.0.0"
    assert provenance["rule_version_id"] == rule_id
    assert provenance["rule_config"]["reversible_hold_scope"] == "REWARD_EARNING"
    assert provenance["evaluated_at"]
    assert risk_service._parse_json(signal.evidence_json, {}) == {"note": "score-only test"}

    # Even score 100 with a hold scope configured is advisory-only because the
    # rule is not a deterministic guard. No hold, no user/restaurant change.
    assert decision.is_advisory is True
    assert decision.applied_action == "NONE"
    assert decision.recommendation == "MANUAL_REVIEW"
    assert decision.risk_score == 100
    assert decision.requires_human_review is True
    assert "no automatic punishment" in decision.rationale.lower()
    assert db_session.query(RiskHold).count() == 0
    db_session.refresh(diner)
    db_session.refresh(restaurant)
    assert diner.is_active is True
    assert restaurant.name

    # Admin lists signals and decisions through API with filters.
    listed_signals = api_client.get(
        "/api/v1/admin/risk/signals?rule_code=HIGH_SCORE_ADVISORY_TEST",
        headers=admin_h,
    )
    assert listed_signals.status_code == 200
    listed = listed_signals.json()
    assert len(listed) == 1
    assert listed[0]["score"] == 100
    assert listed[0]["provenance"]["server_generated"] is True
    decisions = api_client.get("/api/v1/admin/risk/decisions", headers=admin_h)
    assert decisions.status_code == 200
    assert any(d["id"] == decision.id and d["is_advisory"] for d in decisions.json())

    # Review records reviewer, notes, audit and refuses silent reopen.
    assert api_client.post(
        f"/api/v1/admin/risk/signals/{signal.id}/review",
        headers=auth_headers(diner),
        json={"status": "DISMISSED"},
    ).status_code == 403
    reviewed = api_client.post(
        f"/api/v1/admin/risk/signals/{signal.id}/review",
        headers=admin_h,
        json={"status": "DISMISSED", "notes": "Benign explanation accepted"},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["status"] == "DISMISSED"
    assert reviewed.json()["reviewed_by_user_id"] == admin.id
    assert reviewed.json()["review_notes"] == "Benign explanation accepted"
    reopen = api_client.post(
        f"/api/v1/admin/risk/signals/{signal.id}/review",
        headers=admin_h,
        json={"status": "OPEN"},
    )
    assert reopen.status_code == 400
    assert api_client.post(
        f"/api/v1/admin/risk/signals/{signal.id}/review",
        headers=admin_h,
        json={"status": "NOT_REAL"},
    ).status_code == 400
    audit_actions = {
        row.action for row in db_session.query(AuditEvent).all()
    }
    assert "RISK_SIGNAL_REVIEWED" in audit_actions
    assert "RISK_RULE_VERSION_CREATED" in audit_actions


# ---------------------------------------------------------------------------
# F02: deterministic reversible holds and enforcement
# ---------------------------------------------------------------------------
def test_deterministic_hold_is_reversible_and_blocks_earning_until_released(api_client, db_session):
    admin = make_user(db_session, role=UserRole.ADMIN)
    diner = make_user(db_session, role=UserRole.DINER)
    restaurant, owner = make_restaurant(db_session)
    admin_h = auth_headers(admin)
    _setup_rewards(db_session, restaurant.id, budget_cents=100000)

    signal, decision, created = risk_service.record_signal(
        db_session,
        rule_code="FAKE_SALE_SELF_PAYMENT",
        source_type="test",
        source_id="self-pay-signal-1",
        evidence={
            "verified_payment_id": "fake-vp",
            "restaurant_id": restaurant.id,
            "diner_id": diner.id,
            "reason": "Diner is the restaurant owner.",
        },
        restaurant_id=restaurant.id,
        diner_id=diner.id,
        commit=True,
    )
    assert created is True
    assert signal.deterministic_guard is True
    assert decision.applied_action == "REVERSIBLE_HOLD"
    assert decision.is_advisory is False
    assert decision.requires_human_review is True
    assert "reversible" in decision.rationale.lower()

    holds = db_session.query(RiskHold).all()
    assert len(holds) == 1
    hold = holds[0]
    assert hold.scope == RiskHoldScope.REWARD_EARNING
    assert hold.target_type == "DINER"
    assert hold.target_id == diner.id
    assert hold.status == RiskHoldStatus.ACTIVE
    assert hold.is_reversible is True
    assert hold.signal_id == signal.id

    # Duplicate active hold is reused, never duplicated.
    _signal2, decision2, _created2 = risk_service.record_signal(
        db_session,
        rule_code="FAKE_SALE_SELF_PAYMENT",
        source_type="test",
        source_id="self-pay-signal-2",
        evidence={"verified_payment_id": "fake-vp-2"},
        restaurant_id=restaurant.id,
        diner_id=diner.id,
        commit=True,
    )
    assert decision2.applied_action == "REVERSIBLE_HOLD_EXISTING"
    assert db_session.query(RiskHold).filter(RiskHold.status == RiskHoldStatus.ACTIVE).count() == 1

    # Hold freezes future reward earning but does not touch payment history.
    vp = _make_verified_payment(db_session, restaurant.id, diner.id)
    event, entitlement = reward_service.record_payment_qualification(db_session, vp)
    assert event is None and entitlement is None
    assert db_session.query(RiskHold).count() == 1

    # Non-admin cannot release; admin release records reason/reviewer/audit.
    assert api_client.post(
        f"/api/v1/admin/risk/holds/{hold.id}/release",
        headers=auth_headers(diner),
        json={"reason": "should fail"},
    ).status_code == 403
    released = api_client.post(
        f"/api/v1/admin/risk/holds/{hold.id}/release",
        headers=admin_h,
        json={"reason": "False positive confirmed by reviewer"},
    )
    assert released.status_code == 200, released.text
    rel_body = released.json()
    assert rel_body["status"] == "RELEASED"
    assert rel_body["is_reversible"] is True
    assert rel_body["released_by_user_id"] == admin.id
    assert rel_body["released_at"] is not None
    assert rel_body["release_reason"] == "False positive confirmed by reviewer"
    # Releasing twice is rejected; history remains.
    assert api_client.post(
        f"/api/v1/admin/risk/holds/{hold.id}/release",
        headers=admin_h,
        json={"reason": "again"},
    ).status_code == 400
    assert db_session.query(RiskHold).count() == 1
    assert db_session.get(RiskHold, hold.id).status == RiskHoldStatus.RELEASED

    # After release, qualification proceeds normally again.
    vp_after = _make_verified_payment(db_session, restaurant.id, diner.id)
    event_after, _ent = reward_service.record_payment_qualification(db_session, vp_after)
    assert event_after is not None
    audit_actions = {row.action for row in db_session.query(AuditEvent).all()}
    assert "RISK_HOLD_APPLIED" in audit_actions
    assert "RISK_HOLD_RELEASED" in audit_actions


def test_hold_enforcement_blocks_offer_publishing_payment_settlement_and_reward_redemption(
    api_client, db_session
):
    admin = make_user(db_session, role=UserRole.ADMIN)
    restaurant, owner = make_restaurant(db_session)
    diner = make_user(db_session, role=UserRole.DINER)
    _cat, item, _price = make_menu_item(db_session, restaurant, owner)
    admin_h = auth_headers(admin)
    owner_h = auth_headers(owner)
    _setup_rewards(db_session, restaurant.id, budget_cents=100000)

    # --- Offer publishing hold ---
    draft = api_client.post(
        "/api/v1/offers/drafts", headers=owner_h,
        json=draft_payload(title="Hold test offer", eligible_item_ids=[item.id]),
    )
    assert draft.status_code == 200, draft.text
    offer_id = draft.json()["offer_id"]
    assert api_client.post(
        f"/api/v1/offers/drafts/{offer_id}/submit", headers=owner_h
    ).status_code == 200
    hold_res = api_client.post("/api/v1/admin/risk/holds", headers=admin_h, json={
        "scope": "OFFER_PUBLISHING",
        "target_type": "RESTAURANT",
        "target_id": restaurant.id,
        "reason": "Review pending for offer quality",
    })
    assert hold_res.status_code == 200, hold_res.text
    publishing_hold = hold_res.json()
    assert publishing_hold["scope"] == "OFFER_PUBLISHING"
    assert publishing_hold["is_reversible"] is True
    blocked = api_client.post(f"/api/v1/offers/{offer_id}/approve", headers=owner_h)
    assert blocked.status_code == 400
    assert "hold" in blocked.json()["detail"].lower()
    assert api_client.post(
        f"/api/v1/admin/risk/holds/{publishing_hold['id']}/release",
        headers=admin_h, json={"reason": "Offer verified"},
    ).status_code == 200
    approved = api_client.post(f"/api/v1/offers/{offer_id}/approve", headers=owner_h)
    assert approved.status_code == 200, approved.text

    # Invalid hold inputs are rejected and non-admins cannot manage holds.
    assert api_client.post("/api/v1/admin/risk/holds", headers=admin_h, json={
        "scope": "INVALID_SCOPE", "target_type": "RESTAURANT",
        "target_id": restaurant.id, "reason": "bad",
    }).status_code == 400
    assert api_client.post("/api/v1/admin/risk/holds", headers=admin_h, json={
        "scope": "PAYMENT_SETTLEMENT", "target_type": "DINER",
        "target_id": "missing-user", "reason": "bad target",
    }).status_code == 404
    assert api_client.post("/api/v1/admin/risk/holds", headers=owner_h, json={
        "scope": "PAYMENT_SETTLEMENT", "target_type": "RESTAURANT",
        "target_id": restaurant.id, "reason": "unauthorised",
    }).status_code == 403

    # --- Payment settlement hold ---
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    pay = api_client.post(
        "/api/v1/transactions", headers=auth_headers(diner),
        json={
            "claim_id": claim.id,
            "original_amount_cents": 50000,
            "merchant_idempotency_key": "hold-settle-pay",
            "simulated_outcome": "SUCCESS",
        },
    )
    assert pay.status_code == 200, pay.text
    intent_id = pay.json()["payment_intent_id"]
    settle_hold_res = api_client.post("/api/v1/admin/risk/holds", headers=admin_h, json={
        "scope": "PAYMENT_SETTLEMENT",
        "target_type": "RESTAURANT",
        "target_id": restaurant.id,
        "reason": "Settlement review pending",
    })
    assert settle_hold_res.status_code == 200
    settle_hold = settle_hold_res.json()
    blocked_settle = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/settle", headers=admin_h
    )
    assert blocked_settle.status_code == 409
    assert "hold" in blocked_settle.json()["detail"].lower()
    db_session.expire_all()
    assert db_session.query(VerifiedPayment).count() == 1
    assert db_session.query(Transaction).count() == 1
    assert api_client.post(
        f"/api/v1/admin/risk/holds/{settle_hold['id']}/release",
        headers=admin_h, json={"reason": "Settlement cleared"},
    ).status_code == 200
    settled = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/settle", headers=admin_h
    )
    assert settled.status_code == 200, settled.text
    assert settled.json()["status"] == "SETTLED"
    assert ledger_service.verify_all_journals_balanced(db_session) == []

    # --- Reward redemption hold (diner target) ---
    reward_diner = make_user(db_session, role=UserRole.DINER)
    _qualify_three_visits(db_session, restaurant.id, reward_diner.id)
    entitlement = db_session.query(reward_service.RewardEntitlement).filter(
        reward_service.RewardEntitlement.diner_id == reward_diner.id
    ).one()
    claimed = api_client.post(
        f"/api/v1/loyalty/rewards/{entitlement.id}/claim",
        headers=auth_headers(reward_diner),
    )
    assert claimed.status_code == 200, claimed.text
    code = claimed.json()["redemption_code"]
    redeem_hold_res = api_client.post("/api/v1/admin/risk/holds", headers=admin_h, json={
        "scope": "REWARD_REDEMPTION",
        "target_type": "DINER",
        "target_id": reward_diner.id,
        "restaurant_id": restaurant.id,
        "reason": "Reward redemption under review",
    })
    assert redeem_hold_res.status_code == 200
    redeem_hold = redeem_hold_res.json()
    blocked_redeem = api_client.post(
        "/api/v1/loyalty/rewards/redeem", headers=owner_h,
        json={"redemption_code": code},
    )
    assert blocked_redeem.status_code == 400
    assert "hold" in blocked_redeem.json()["detail"].lower()
    assert api_client.post(
        f"/api/v1/admin/risk/holds/{redeem_hold['id']}/release",
        headers=admin_h, json={"reason": "Redemption verified"},
    ).status_code == 200
    redeemed = api_client.post(
        "/api/v1/loyalty/rewards/redeem", headers=owner_h,
        json={"redemption_code": code},
    )
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["status"] == "REDEEMED"


# ---------------------------------------------------------------------------
# F01/F02: deterministic replay + event hooks
# ---------------------------------------------------------------------------
def test_replay_hooks_record_deterministic_signals_and_preserve_original_state(
    api_client, db_session
):
    restaurant, owner = make_restaurant(db_session)
    _other_restaurant, other_owner = make_restaurant(db_session)
    _cat, item, _price = make_menu_item(db_session, restaurant, owner)
    cashier_membership = create_staff_via_service(db_session, restaurant, owner, "CASHIER")
    cashier = db_session.get(User, cashier_membership.user_id)
    diner = make_user(db_session, role=UserRole.DINER)

    # --- Booking validation replay ---
    offer, _version = create_approved_offer(
        db_session, restaurant, owner, [item.id], discount_percent=20,
        schedules=[schedule_dict(capacity_per_slot=2, booking_limit_per_diner=1,
                                 at_utc=datetime.now(timezone.utc))],
    )
    quote_res = api_client.post("/api/v1/quotes", headers=auth_headers(diner), json={
        "offer_id": offer.id, "slot_date": _local_today().isoformat(),
        "items": [{"menu_item_id": item.id}],
    })
    assert quote_res.status_code == 200, quote_res.text
    booking_res = api_client.post(
        f"/api/v1/quotes/{quote_res.json()['id']}/book",
        headers=auth_headers(diner),
        json={"idempotency_key": "risk-replay-book-1"},
    )
    assert booking_res.status_code == 200, booking_res.text
    booking_code = booking_res.json()["booking_code"]
    validated = api_client.post(
        "/api/v1/bookings/validate", headers=auth_headers(cashier),
        json={"booking_code": booking_code},
    )
    assert validated.status_code == 200, validated.text
    replay_validate = api_client.post(
        "/api/v1/bookings/validate", headers=auth_headers(cashier),
        json={"booking_code": booking_code},
    )
    assert replay_validate.status_code == 400
    assert "already been validated" in replay_validate.json()["detail"]
    db_session.expire_all()
    booking_signal = db_session.query(FraudSignal).filter(
        FraudSignal.rule_code == "BOOKING_VALIDATION_REPLAY"
    ).one()
    assert booking_signal.deterministic_guard is True
    assert booking_signal.source_type == "booking_validation"
    assert booking_signal.rule_version == "1.0.0"
    booking_decision = db_session.query(RiskDecision).filter(
        RiskDecision.signal_ids_json.contains(booking_signal.id)
    ).one()
    assert booking_decision.is_advisory is True
    assert booking_decision.applied_action == "NONE"
    assert "deterministic" in booking_decision.rationale.lower()
    booking = db_session.get(OfferBooking, booking_res.json()["id"])
    assert booking.status == BookingStatus.VALIDATED
    assert booking.validated_by_user_id == cashier.id

    # --- Claim redemption replay ---
    claim_offer = offer_service.create_offer(db_session, restaurant.id, dict(
        title="Claim replay offer", description="d", discount_percent=10,
        start_date=date.today(), end_date=date.today() + timedelta(days=7),
        start_time=time(0, 0), end_time=time(23, 59), max_redemptions=5,
    ))
    claim = claim_service.claim_offer(db_session, claim_offer.id, diner.id)
    claim_service.redeem_claim(db_session, claim.redemption_code, restaurant.id, actor=owner)
    with pytest.raises(ValueError, match="already been redeemed"):
        claim_service.redeem_claim(db_session, claim.redemption_code, restaurant.id, actor=owner)
    db_session.expire_all()
    claim_signal = db_session.query(FraudSignal).filter(
        FraudSignal.rule_code == "CLAIM_REDEMPTION_REPLAY"
    ).one()
    assert claim_signal.source_id == claim.id
    assert claim_signal.restaurant_id == restaurant.id
    assert risk_service._parse_json(claim_signal.provenance_json, {})["server_generated"] is True

    # --- Reward redemption replay ---
    _setup_rewards(db_session, restaurant.id, budget_cents=100000)
    _qualify_three_visits(db_session, restaurant.id, diner.id)
    entitlement = db_session.query(reward_service.RewardEntitlement).filter(
        reward_service.RewardEntitlement.diner_id == diner.id
    ).one()
    claimed_ent = reward_service.claim_reward(db_session, entitlement.id, diner.id)
    reward_service.redeem_reward(
        db_session, claimed_ent.redemption_code, restaurant.id, actor=owner
    )
    with pytest.raises(ValueError, match="already been redeemed"):
        reward_service.redeem_reward(
            db_session, claimed_ent.redemption_code, restaurant.id, actor=owner
        )
    db_session.expire_all()
    reward_signal = db_session.query(FraudSignal).filter(
        FraudSignal.rule_code == "REWARD_REDEMPTION_REPLAY"
    ).one()
    assert reward_signal.source_id == entitlement.id
    # Replayed validations/redemptions were denied deterministically; original
    # state is intact and no irreversible punishment was applied.
    assert db_session.get(OfferBooking, booking_res.json()["id"]).status == BookingStatus.VALIDATED
    assert db_session.query(RewardRedemption).count() == 1
    assert db_session.query(RiskHold).count() == 0
    # Unrelated restaurant still has no access to the signal records.
    assert api_client.get(
        f"/api/v1/admin/risk/signals?restaurant_id={restaurant.id}",
        headers=auth_headers(other_owner),
    ).status_code == 403


def test_provider_event_replay_emits_advisory_signal_without_duplicate_posting(
    api_client, db_session
):
    restaurant, _owner = make_restaurant(db_session)
    diner = make_user(db_session, role=UserRole.DINER)
    admin = make_user(db_session, role=UserRole.ADMIN)
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)

    unknown = api_client.post(
        "/api/v1/transactions", headers=auth_headers(diner),
        json={
            "claim_id": claim.id,
            "original_amount_cents": 50000,
            "merchant_idempotency_key": "risk-provider-replay-1",
            "simulated_outcome": "UNKNOWN",
        },
    )
    assert unknown.status_code == 200, unknown.text
    intent_id = unknown.json()["payment_intent_id"]
    db_session.expire_all()
    intent = db_session.get(PaymentIntent, intent_id)
    payload = {
        "provider": "SIMULATED",
        "provider_event_id": "evt-risk-replay-1",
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
    first = api_client.post("/api/v1/payments/simulated/provider-events", json=payload)
    assert first.status_code == 200, first.text
    for _ in range(2):
        replay = api_client.post("/api/v1/payments/simulated/provider-events", json=payload)
        assert replay.status_code == 200
        assert replay.json()["id"] == intent_id

    db_session.expire_all()
    signals = db_session.query(FraudSignal).filter(
        FraudSignal.rule_code == "PROVIDER_EVENT_REPLAY"
    ).all()
    assert len(signals) == 1
    assert signals[0].deterministic_guard is False
    assert signals[0].status == RiskSignalStatus.OPEN
    assert signals[0].severity == RiskSeverity.LOW
    decision = db_session.query(RiskDecision).filter(
        RiskDecision.signal_ids_json.contains(signals[0].id)
    ).one()
    assert decision.is_advisory is True
    assert decision.applied_action == "NONE"
    # Replay dedupe preserved ledger/payment integrity; advisory signal only.
    assert db_session.query(VerifiedPayment).count() == 1
    assert ledger_service.verify_all_journals_balanced(db_session) == []
    assert db_session.query(RiskHold).count() == 0
    # Signal visible to admins through the API with provenance.
    listed = api_client.get(
        "/api/v1/admin/risk/signals?rule_code=PROVIDER_EVENT_REPLAY",
        headers=auth_headers(admin),
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["evidence"]["provider_event_id"] == "evt-risk-replay-1"


def test_payment_refund_and_reward_velocity_hooks_are_advisory_and_preserve_ledgers(
    api_client, db_session
):
    admin = make_user(db_session, role=UserRole.ADMIN)
    restaurant, owner = make_restaurant(db_session)
    diner = make_user(db_session, role=UserRole.DINER)
    # Linked contact identity: diner phone matches restaurant contact phone.
    restaurant.phone = diner.phone_number
    db_session.flush()
    admin_h = auth_headers(admin)

    # Normal flow still works with risk hooks enabled; first payment triggers
    # only the advisory linked-identity signal (no hold, no punishment).
    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    pay = api_client.post(
        "/api/v1/transactions", headers=auth_headers(diner),
        json={
            "claim_id": claim.id,
            "original_amount_cents": 100000,
            "merchant_idempotency_key": "risk-hooks-pay-1",
            "simulated_outcome": "SUCCESS",
        },
    )
    assert pay.status_code == 200, pay.text
    intent_id = pay.json()["payment_intent_id"]
    assert pay.json()["payment_status"] == "SETTLEMENT_PENDING"
    db_session.expire_all()
    linked = db_session.query(FraudSignal).filter(
        FraudSignal.rule_code == "COLLUSION_LINKED_IDENTITY"
    ).all()
    assert len(linked) == 1
    assert linked[0].deterministic_guard is False
    linked_decision = db_session.query(RiskDecision).filter(
        RiskDecision.signal_ids_json.contains(linked[0].id)
    ).one()
    assert linked_decision.is_advisory is True
    assert linked_decision.applied_action == "NONE"
    assert db_session.query(RiskHold).count() == 0

    # Record a reward redemption for the same diner/restaurant, then refund.
    token = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    for i in range(2):
        db_session.add(RewardRedemption(
            entitlement_id=f"ent-{token}-{i}",
            restaurant_id=restaurant.id,
            diner_id=diner.id,
            catalog_item_id=f"cat-{token}",
            cost_cents=2500,
            redemption_code=f"SIMREWARD-{token[:8].upper()}{i}",
            is_simulated=True,
            redeemed_at=now,
        ))
    db_session.flush()

    refund = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/refund", headers=admin_h,
        json={
            "amount_cents": 50000,
            "reason": "Simulated partial refund hook test",
            "idempotency_key": "risk-refund-1",
        },
    )
    assert refund.status_code == 200, refund.text
    db_session.expire_all()
    after_reward = db_session.query(FraudSignal).filter(
        FraudSignal.rule_code == "SUSPICIOUS_REFUND_AFTER_REWARD_REDEMPTION"
    ).one()
    assert after_reward.deterministic_guard is False
    ratio_signal = db_session.query(FraudSignal).filter(
        FraudSignal.rule_code == "SUSPICIOUS_REFUND_RATIO"
    ).one()
    assert ratio_signal.deterministic_guard is False
    evidence = risk_service._parse_json(ratio_signal.evidence_json, {})
    assert evidence["collected_cents"] == 85000
    assert evidence["refunded_cents"] == 50000
    assert db_session.query(RiskHold).count() == 0
    assert ledger_service.verify_all_journals_balanced(db_session) == []
    # Reward redemptions and financial history remain intact (no automatic reversal).
    assert db_session.query(RewardRedemption).filter(
        RewardRedemption.restaurant_id == restaurant.id
    ).count() == 2
    assert db_session.query(Refund).count() == 1

    # Reward redemption velocity advisory rule.
    signals = risk_service.evaluate_reward_redemption(
        db_session,
        entitlement=SimpleNamespace(
            restaurant_id=restaurant.id, diner_id=diner.id, redeemed_at=now
        ),
        actor=owner,
    )
    velocity = [s for s in signals if s.rule_code == "REWARD_REDEMPTION_VELOCITY"]
    assert len(velocity) == 1
    assert velocity[0].deterministic_guard is False
    velocity_decision = db_session.query(RiskDecision).filter(
        RiskDecision.signal_ids_json.contains(velocity[0].id)
    ).one()
    assert velocity_decision.is_advisory is True
    assert velocity_decision.applied_action == "NONE"
    db_session.commit()


def test_integrity_scan_detects_threats_is_idempotent_and_respects_admin_rbac(
    api_client, db_session
):
    admin = make_user(db_session, role=UserRole.ADMIN)
    diner = make_user(db_session, role=UserRole.DINER)
    restaurant, owner = make_restaurant(db_session)
    restaurant.phone = diner.phone_number  # linked identity for scan coverage
    db_session.flush()
    admin_h = auth_headers(admin)
    diner_h = auth_headers(diner)

    # 1. Historical self-payment (owner as diner).
    _make_verified_payment(
        db_session, restaurant.id, owner.id, amount_cents=10000,
        verified_at=datetime.now(timezone.utc),
    )
    # 2. Duplicate transaction rows referencing one verified payment.
    dup_vp = _make_verified_payment(
        db_session, restaurant.id, diner.id, amount_cents=10000,
        verified_at=datetime.now(timezone.utc),
    )
    for _ in range(2):
        token = uuid.uuid4().hex
        db_session.add(Transaction(
            claim_id=f"claim-{token}",
            offer_id=f"offer-{token}",
            diner_id=diner.id,
            restaurant_id=restaurant.id,
            original_amount_cents=10000,
            discount_amount_cents=0,
            final_amount_cents=10000,
            platform_commission_cents=1500,
            restaurant_payout_cents=8500,
            payment_intent_id=dup_vp.payment_intent_id,
            verified_payment_id=dup_vp.id,
            is_simulated=True,
        ))
    # 3. Split-bill / repeated same-day payments for the same diner+restaurant.
    _make_verified_payment(
        db_session, restaurant.id, diner.id, amount_cents=10000,
        verified_at=datetime.now(timezone.utc),
    )
    # 4. Validated booking by an out-of-scope user (not owner/active staff).
    token = uuid.uuid4().hex
    slot_date = _local_today()
    db_session.add(OfferBooking(
        booking_ref=f"BK-{token[:10].upper()}",
        booking_code=f"OPBK-{token[:10].upper()}",
        quote_id=f"quote-{token}",
        offer_id=f"offer-{token}",
        offer_version_id=f"version-{token}",
        restaurant_id=restaurant.id,
        schedule_id=f"schedule-{token}",
        diner_id=diner.id,
        slot_date=slot_date,
        slot_start_at=datetime.now(timezone.utc),
        slot_end_at=datetime.now(timezone.utc) + timedelta(hours=1),
        subtotal_cents=10000,
        discount_amount_cents=1000,
        total_cents=9000,
        idempotency_key=f"idem-{token}",
        valid_until=datetime.now(timezone.utc) + timedelta(days=1),
        status=BookingStatus.VALIDATED,
        validated_at=datetime.now(timezone.utc),
        validated_by_user_id=diner.id,
    ))
    db_session.flush()

    assert api_client.post(
        "/api/v1/admin/risk/integrity-scan", headers=diner_h
    ).status_code == 403
    scan = api_client.post("/api/v1/admin/risk/integrity-scan", headers=admin_h)
    assert scan.status_code == 200, scan.text
    body = scan.json()
    assert body["is_advisory_except_reversible_guards"] is True
    assert "no irreversible punishment" in body["note"].lower()
    assert body["checked"]["duplicate_transactions"] == 1
    assert body["checked"]["self_payments"] == 1
    assert body["checked"]["split_bill_groups"] >= 1
    assert body["checked"]["fake_booking_validations"] == 1
    assert body["signals_created"] >= 4
    codes = {s["rule_code"] for s in body["signals"]}
    assert {
        "DUPLICATE_TRANSACTION_RECORD", "FAKE_SALE_SELF_PAYMENT",
        "SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY", "FAKE_BOOKING_VALIDATION",
    }.issubset(codes)
    for sig in body["signals"]:
        assert sig["provenance"]["server_generated"] is True
        assert sig["provenance"]["rule_version"] == sig["rule_version"]
        assert sig["rule_version_id"]

    # Deterministic guards created reversible REWARD_EARNING holds for the
    # self-payment diner (owner) and the duplicate-transaction diner.
    holds = db_session.query(RiskHold).all()
    assert len(holds) == 2
    assert all(h.scope == RiskHoldScope.REWARD_EARNING for h in holds)
    assert all(h.is_reversible is True for h in holds)
    assert {h.target_type for h in holds} == {"DINER"}
    assert {h.target_id for h in holds} == {owner.id, diner.id}
    # Duplicate transaction and self-payment decisions are explainable/human reviewed.
    decisions = db_session.query(RiskDecision).all()
    assert decisions
    for decision in decisions:
        assert decision.rationale
        assert decision.requires_human_review is True
        assert decision.rule_versions_json

    # Second scan creates no duplicate signals and preserves history.
    signal_count = db_session.query(FraudSignal).count()
    second = api_client.post("/api/v1/admin/risk/integrity-scan", headers=admin_h)
    assert second.status_code == 200
    assert second.json()["signals_created"] == 0
    db_session.expire_all()
    assert db_session.query(FraudSignal).count() == signal_count
    scan_audits = db_session.query(AuditEvent).filter(
        AuditEvent.action == "INTEGRITY_SCAN_RUN"
    ).all()
    assert len(scan_audits) == 2
    assert '"advisory_policy": "no_score_only_punishment"' in scan_audits[0].metadata_json


# ---------------------------------------------------------------------------
# F03: complaints, cases, evidence, merchant response, appeals
# ---------------------------------------------------------------------------
def test_complaint_intake_evidence_chain_notifications_and_restaurant_scoping(
    api_client, db_session
):
    restaurant, owner = make_restaurant(db_session)
    other_restaurant, other_owner = make_restaurant(db_session)
    manager_membership = create_staff_via_service(db_session, restaurant, owner, "MANAGER")
    cashier_membership = create_staff_via_service(db_session, restaurant, owner, "CASHIER")
    manager = db_session.get(User, manager_membership.user_id)
    cashier = db_session.get(User, cashier_membership.user_id)
    diner = make_user(db_session, role=UserRole.DINER, full_name="Complainant")
    other_diner = make_user(db_session, role=UserRole.DINER)
    admin = make_user(db_session, role=UserRole.ADMIN)
    db_session.commit()

    # Diner submits a BYPASS complaint with optional receipt evidence.
    assert api_client.post("/api/v1/complaints").status_code == 401
    assert api_client.post(
        "/api/v1/complaints", headers=auth_headers(owner),
        json=_complaint_payload(restaurant.id),
    ).status_code == 403
    created = api_client.post(
        "/api/v1/complaints", headers=auth_headers(diner),
        json=_complaint_payload(
            restaurant.id,
            category="BYPASS",
            booking_id="booking-that-does-not-belong",
        ),
    )
    assert created.status_code == 400
    created = api_client.post(
        "/api/v1/complaints", headers=auth_headers(diner),
        json=_complaint_payload(
            restaurant.id,
            category="BYPASS",
            evidence=[{
                "evidence_type": "RECEIPT",
                "title": "Receipt photo",
                "content_text": "Receipt text showing full price charged",
                "reference_ref": "https://example.test/receipt-1",
            }],
        ),
    )
    assert created.status_code == 200, created.text
    case = created.json()
    case_id = case["id"]
    assert case["case_ref"].startswith("CASE-")
    assert case["case_type"] == "COMPLAINT"
    assert case["status"] == "OPEN"
    assert case["priority"] == "HIGH"  # BYPASS defaults to high priority
    assert case["restaurant_id"] == restaurant.id
    assert case["complaint"]["category"] == "BYPASS"
    assert case["version"] == 1

    # Evidence chain: complaint statement + receipt, chained hashes, valid.
    assert len(case["evidence"]) == 2
    first_ev, second_ev = case["evidence"]
    assert first_ev["evidence_type"] == "CUSTOMER_STATEMENT"
    assert second_ev["evidence_type"] == "RECEIPT"
    assert first_ev["previous_hash"] is None
    assert second_ev["previous_hash"] == first_ev["chain_hash"]
    assert case["evidence_chain"]["valid"] is True
    assert case["evidence_chain"]["evidence_count"] == 2
    action_names = [a["action"] for a in case["actions"]]
    assert action_names[:2] == ["COMPLAINT_FILED", "EVIDENCE_ADDED"]
    assert "RISK_SIGNAL_LINKED" in action_names

    # Complaint created an advisory bypass signal (allegation, not proof).
    signal = db_session.query(FraudSignal).filter(
        FraudSignal.rule_code == "OFF_PLATFORM_BYPASS_COMPLAINT"
    ).one()
    assert signal.deterministic_guard is False
    assert signal.source_type == "customer_complaint"
    assert signal.status == RiskSignalStatus.OPEN
    decision = db_session.query(RiskDecision).filter(
        RiskDecision.signal_ids_json.contains(signal.id)
    ).one()
    assert decision.is_advisory is True
    assert decision.applied_action == "NONE"
    assert db_session.query(RiskHold).count() == 0

    # Notification history: diner ack, merchant owner, admins; in-app only.
    notifications = db_session.query(CaseNotification).filter(
        CaseNotification.case_id == case_id
    ).all()
    recipient_ids = {n.recipient_user_id for n in notifications}
    assert diner.id in recipient_ids
    assert owner.id in recipient_ids
    assert admin.id in recipient_ids
    assert all(n.channel == "IN_APP" for n in notifications)
    assert all(n.delivery_status == "AVAILABLE_IN_APP" for n in notifications)
    assert case["notifications"], "diner sees own notification history"
    assert all(n["recipient_user_id"] == diner.id for n in case["notifications"])

    # Scoped read access: diner own, merchant same restaurant, admin; denied others.
    assert api_client.get(f"/api/v1/cases/{case_id}").status_code == 401
    assert api_client.get(
        f"/api/v1/cases/{case_id}", headers=auth_headers(diner)
    ).status_code == 200
    assert api_client.get(
        f"/api/v1/cases/{case_id}", headers=auth_headers(other_diner)
    ).status_code == 403
    assert api_client.get(
        f"/api/v1/cases/{case_id}", headers=auth_headers(owner)
    ).status_code == 200
    assert api_client.get(
        f"/api/v1/cases/{case_id}", headers=auth_headers(manager)
    ).status_code == 200
    assert api_client.get(
        f"/api/v1/cases/{case_id}", headers=auth_headers(cashier)
    ).status_code == 403
    assert api_client.get(
        f"/api/v1/cases/{case_id}", headers=auth_headers(other_owner)
    ).status_code == 403
    admin_detail = api_client.get(
        f"/api/v1/admin/cases/{case_id}", headers=auth_headers(admin)
    )
    assert admin_detail.status_code == 200, admin_detail.text
    assert any(s["rule_code"] == "OFF_PLATFORM_BYPASS_COMPLAINT" for s in admin_detail.json()["signals"])
    assert api_client.get(
        f"/api/v1/cases/{case_id}", headers=auth_headers(admin)
    ).status_code == 200

    mine = api_client.get("/api/v1/complaints/mine", headers=auth_headers(diner))
    assert mine.status_code == 200
    assert [c["id"] for c in mine.json()] == [case_id]
    other_mine = api_client.get("/api/v1/cases", headers=auth_headers(other_diner))
    assert other_mine.status_code == 200 and other_mine.json() == []
    assert api_client.get(
        "/api/v1/admin/cases", headers=auth_headers(diner)
    ).status_code == 403
    admin_list = api_client.get("/api/v1/admin/cases?status=OPEN", headers=auth_headers(admin))
    assert admin_list.status_code == 200
    assert any(c["id"] == case_id for c in admin_list.json())
    scoped_merchant_list = api_client.get("/api/v1/cases", headers=auth_headers(owner))
    assert scoped_merchant_list.status_code == 200
    assert any(c["id"] == case_id for c in scoped_merchant_list.json())
    # Merchant cannot request another restaurant's cases or view another case.
    assert api_client.get(
        f"/api/v1/cases?restaurant_id={other_restaurant.id}",
        headers=auth_headers(owner),
    ).status_code == 403

    # Unsafe evidence reference scheme rejected; diner restrictions enforced.
    assert api_client.post(
        "/api/v1/cases/{}/evidence".format(case_id), headers=auth_headers(diner),
        json={"evidence_type": "LINK", "content_text": "bad", "reference_ref": "javascript:alert(1)"},
    ).status_code == 400
    assert api_client.post(
        f"/api/v1/cases/{case_id}/evidence", headers=auth_headers(diner),
        json={"evidence_type": "SYSTEM_RECORD", "content_text": "not allowed kind"},
    ).status_code == 400
    assert api_client.post(
        f"/api/v1/cases/{case_id}/evidence", headers=auth_headers(diner),
        json={"evidence_type": "NOTE", "content_text": "hidden", "visibility": "ADMIN_ONLY"},
    ).status_code == 400
    assert api_client.post(
        f"/api/v1/cases/{case_id}/evidence", headers=auth_headers(cashier),
        json={"evidence_type": "NOTE", "content_text": "cashier cannot respond"},
    ).status_code == 403

    # Admin-only evidence is hidden from diner and merchant, visible to admin.
    admin_ev = api_client.post(
        f"/api/v1/admin/cases/{case_id}/evidence", headers=auth_headers(admin),
        json={
            "evidence_type": "ADMIN_NOTE",
            "title": "Internal note",
            "content_text": "Fraud team internal assessment",
            "visibility": "ADMIN_ONLY",
            "metadata": {"tag": "internal"},
        },
    )
    assert admin_ev.status_code == 200, admin_ev.text
    diner_view = api_client.get(f"/api/v1/cases/{case_id}", headers=auth_headers(diner)).json()
    merchant_view = api_client.get(f"/api/v1/cases/{case_id}", headers=auth_headers(owner)).json()
    admin_view = api_client.get(f"/api/v1/admin/cases/{case_id}", headers=auth_headers(admin)).json()
    assert all(e["visibility"] != "ADMIN_ONLY" for e in diner_view["evidence"])
    assert all(e["visibility"] != "ADMIN_ONLY" for e in merchant_view["evidence"])
    assert any(e["visibility"] == "ADMIN_ONLY" for e in admin_view["evidence"])
    assert len(diner_view["evidence"]) == 2
    assert len(merchant_view["evidence"]) == 2
    assert len(admin_view["evidence"]) == 3

    # Diner and merchant can append allowed evidence; chain remains verifiable.
    assert api_client.post(
        f"/api/v1/cases/{case_id}/evidence", headers=auth_headers(diner),
        json={"evidence_type": "SCREENSHOT", "title": "Chat screenshot",
              "content_text": "Merchant offered same discount off-platform"},
    ).status_code == 200
    assert api_client.post(
        f"/api/v1/cases/{case_id}/evidence", headers=auth_headers(owner),
        json={"evidence_type": "MERCHANT_STATEMENT", "title": "Owner note",
              "content_text": "We honourof the offer; here is the record."},
    ).status_code == 200
    verify = api_client.get(
        f"/api/v1/admin/cases/{case_id}/evidence/verify", headers=auth_headers(admin)
    )
    assert verify.status_code == 200
    assert verify.json()["valid"] is True
    assert verify.json()["evidence_count"] == 5
    # Direct tampering with stored evidence breaks chain verification.
    ev_row = db_session.query(RiskEvidence).filter(
        RiskEvidence.case_id == case_id, RiskEvidence.title == "Chat screenshot"
    ).one()
    ev_row.content_text = "tampered"
    db_session.commit()
    tampered = api_client.get(
        f"/api/v1/admin/cases/{case_id}/evidence/verify", headers=auth_headers(admin)
    )
    assert tampered.status_code == 200
    assert tampered.json()["valid"] is False
    assert tampered.json()["broken_at_evidence_id"] == ev_row.id

    # Notification list/read behaves per recipient.
    diner_notifs = api_client.get(
        "/api/v1/cases/notifications", headers=auth_headers(diner)
    )
    assert diner_notifs.status_code == 200
    assert len(diner_notifs.json()) >= 1
    notif_id = diner_notifs.json()[0]["id"]
    read = api_client.post(
        f"/api/v1/cases/notifications/{notif_id}/read", headers=auth_headers(diner)
    )
    assert read.status_code == 200
    assert read.json()["read_at"] is not None
    assert api_client.post(
        f"/api/v1/cases/notifications/{notif_id}/read",
        headers=auth_headers(other_diner),
    ).status_code == 404
    # Access reads are audit-logged.
    viewed_audits = db_session.query(AuditEvent).filter(
        AuditEvent.action == "CASE_VIEWED",
        AuditEvent.target_id == case_id,
    ).all()
    assert len(viewed_audits) >= 1
    assert any('"viewer_role": "DINER"' in a.metadata_json for a in viewed_audits)
    # Timeline actions append-only and include evidence records.
    action_rows = db_session.query(CaseAction).filter(CaseAction.case_id == case_id).all()
    assert len(action_rows) == 6
    assert len({a.id for a in action_rows}) == len(action_rows)
    action_names = {a.action for a in action_rows}
    assert {"COMPLAINT_FILED", "EVIDENCE_ADDED", "RISK_SIGNAL_LINKED"} <= action_names
    assert sum(1 for a in action_rows if a.action == "EVIDENCE_ADDED") == 4


def test_case_workflow_merchant_response_decision_hold_appeal_and_close(
    api_client, db_session
):
    restaurant, owner = make_restaurant(db_session)
    _other_restaurant, other_owner = make_restaurant(db_session)
    manager_membership = create_staff_via_service(db_session, restaurant, owner, "MANAGER")
    manager = db_session.get(User, manager_membership.user_id)
    diner = make_user(db_session, role=UserRole.DINER)
    other_diner = make_user(db_session, role=UserRole.DINER)
    admin = make_user(db_session, role=UserRole.ADMIN)
    admin_h = auth_headers(admin)
    owner_h = auth_headers(owner)
    manager_h = auth_headers(manager)
    diner_h = auth_headers(diner)

    created = api_client.post(
        "/api/v1/complaints", headers=diner_h,
        json=_complaint_payload(restaurant.id, category="OTHER"),
    )
    assert created.status_code == 200, created.text
    case_id = created.json()["id"]
    assert created.json()["priority"] == "NORMAL"

    # Invalid admin transition is rejected (OPEN cannot jump to DECISION).
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/transition", headers=admin_h,
        json={"status": "DECISION"},
    ).status_code == 400
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/transition", headers=owner_h,
        json={"status": "TRIAGE"},
    ).status_code == 403
    triage = api_client.post(
        f"/api/v1/admin/cases/{case_id}/transition", headers=admin_h,
        json={"status": "TRIAGE", "notes": "Queued for review", "assigned_admin_id": admin.id},
    )
    assert triage.status_code == 200, triage.text
    assert triage.json()["status"] == "TRIAGE"
    assert triage.json()["assigned_admin_id"] == admin.id
    evidence_step = api_client.post(
        f"/api/v1/admin/cases/{case_id}/transition", headers=admin_h,
        json={"status": "EVIDENCE_COLLECTION", "notes": "Collecting records"},
    )
    assert evidence_step.status_code == 200
    assert evidence_step.json()["status"] == "EVIDENCE_COLLECTION"

    # Merchant response allowed for owner/manager of the case restaurant only.
    assert api_client.post(
        f"/api/v1/cases/{case_id}/respond", headers=auth_headers(other_owner),
        json={"message": "Not our case"},
    ).status_code == 403
    assert api_client.post(
        f"/api/v1/cases/{case_id}/respond", headers=diner_h,
        json={"message": "Diner cannot respond as merchant"},
    ).status_code == 403
    responded = api_client.post(
        f"/api/v1/cases/{case_id}/respond", headers=manager_h,
        json={"message": "We honoured the offer; attached internal record.",
              "reference_ref": "https://example.test/merchant-record"},
    )
    assert responded.status_code == 200, responded.text
    resp_body = responded.json()
    assert resp_body["status"] == "MERCHANT_RESPONSE"
    merchant_evidence = [e for e in resp_body["evidence"] if e["evidence_type"] == "MERCHANT_STATEMENT"]
    assert len(merchant_evidence) == 1
    assert merchant_evidence[0]["submitted_by_user_id"] == manager.id
    assert merchant_evidence[0]["visibility"] == "ALL_PARTIES"
    assert resp_body["evidence_chain"]["valid"] is True
    db_session.expire_all()
    assert db_session.query(CaseNotification).filter(
        CaseNotification.case_id == case_id,
        CaseNotification.recipient_user_id == diner.id,
        CaseNotification.event_type == "MERCHANT_RESPONDED",
    ).count() == 1

    # Admin moves to decision and records a proportionate resolution.
    move_decision = api_client.post(
        f"/api/v1/admin/cases/{case_id}/transition", headers=admin_h,
        json={"status": "DECISION", "notes": "Ready for determination"},
    )
    assert move_decision.status_code == 200
    assert move_decision.json()["status"] == "DECISION"
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/decision", headers=admin_h,
        json={"outcome": "AUTOMATIC_FINE", "notes": "not allowed"},
    ).status_code == 400
    decision = api_client.post(
        f"/api/v1/admin/cases/{case_id}/decision", headers=admin_h,
        json={"outcome": "WARNING", "notes": "First warning; customer remedy offered."},
    )
    assert decision.status_code == 200, decision.text
    dec_body = decision.json()
    assert dec_body["status"] == "ACTION"
    assert dec_body["resolution_outcome"] == "WARNING"
    assert dec_body["decided_by_user_id"] == admin.id
    assert dec_body["decided_at"] is not None
    assert dec_body["complaint"]["status"] == "ACTION"
    # Cannot record a second decision after ACTION.
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/decision", headers=admin_h,
        json={"outcome": "WARNING", "notes": "again"},
    ).status_code == 400

    # Admin applies an explicit reversible hold on the case.
    hold_res = api_client.post(
        f"/api/v1/admin/cases/{case_id}/holds", headers=admin_h,
        json={
            "scope": "REWARD_EARNING",
            "target_type": "DINER",
            "target_id": diner.id,
            "reason": "Temporary earning review while appeal window open",
        },
    )
    assert hold_res.status_code == 200, hold_res.text
    hold = hold_res.json()["holds"][0]
    assert hold["status"] == "ACTIVE"
    assert hold["is_reversible"] is True
    assert hold["case_id"] == case_id

    # Appeal: cannot file before decision (new case) and only parties involved.
    assert api_client.post(
        f"/api/v1/cases/{case_id}/appeal", headers=admin_h,
        json={"reason": "Admins cannot appeal"},
    ).status_code == 403
    assert api_client.post(
        f"/api/v1/cases/{case_id}/appeal", headers=auth_headers(other_diner),
        json={"reason": "Unrelated diner"},
    ).status_code == 403
    assert api_client.post(
        f"/api/v1/cases/{case_id}/appeal", headers=auth_headers(other_owner),
        json={"reason": "Other restaurant"},
    ).status_code == 403
    appeal_res = api_client.post(
        f"/api/v1/cases/{case_id}/appeal", headers=owner_h,
        json={"reason": "The warning was based on incomplete context."},
    )
    assert appeal_res.status_code == 200, appeal_res.text
    appeal_body = appeal_res.json()
    assert appeal_body["status"] == "APPEAL"
    assert len(appeal_body["appeals"]) == 1
    appeal = appeal_body["appeals"][0]
    assert appeal["appellant_party"] == "MERCHANT"
    assert appeal["status"] == "PENDING"
    # Duplicate pending appeal and same-party repeat appeal rejected.
    assert api_client.post(
        f"/api/v1/cases/{case_id}/appeal", headers=diner_h,
        json={"reason": "Diner appeal while merchant pending"},
    ).status_code == 400
    assert api_client.post(
        f"/api/v1/cases/{case_id}/appeal", headers=owner_h,
        json={"reason": "Second merchant appeal"},
    ).status_code == 400
    # Closing while appeal pending is rejected.
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/close", headers=admin_h,
        json={"notes": "too early"},
    ).status_code == 400

    # Admin decides appeal (accepted), releasing active reversible holds.
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/appeals/{appeal['id']}/decide",
        headers=admin_h, json={"accepted": "not-bool", "notes": "bad"},
    ).status_code == 422
    appeal_decision = api_client.post(
        f"/api/v1/admin/cases/{case_id}/appeals/{appeal['id']}/decide",
        headers=admin_h,
        json={"accepted": True, "notes": "Appeal accepted; warning withdrawn."},
    )
    assert appeal_decision.status_code == 200, appeal_decision.text
    ad_body = appeal_decision.json()
    assert ad_body["status"] == "FINAL_REVIEW"
    assert ad_body["appeals"][0]["status"] == "ACCEPTED"
    assert ad_body["appeals"][0]["decision_notes"] == "Appeal accepted; warning withdrawn."
    active_hold_rows = db_session.query(RiskHold).filter(
        RiskHold.case_id == case_id, RiskHold.status == RiskHoldStatus.ACTIVE
    ).all()
    assert active_hold_rows == []
    released_hold = db_session.get(RiskHold, hold["id"])
    db_session.refresh(released_hold)
    assert released_hold.status == RiskHoldStatus.RELEASED
    assert released_hold.release_reason and "appeal" in released_hold.release_reason.lower()
    # Deciding the same appeal again is rejected.
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/appeals/{appeal['id']}/decide",
        headers=admin_h, json={"accepted": False, "notes": "again"},
    ).status_code == 400

    # Close and verify immutable history/closed guards.
    closed = api_client.post(
        f"/api/v1/admin/cases/{case_id}/close", headers=admin_h,
        json={"notes": "Resolved and appeal decided."},
    )
    assert closed.status_code == 200, closed.text
    cl_body = closed.json()
    assert cl_body["status"] == "CLOSED"
    assert cl_body["closed_at"] is not None
    assert cl_body["complaint"]["status"] == "CLOSED"
    assert cl_body["version"] == 10
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/close", headers=admin_h,
        json={"notes": "again"},
    ).status_code == 400
    assert api_client.post(
        f"/api/v1/cases/{case_id}/evidence", headers=diner_h,
        json={"evidence_type": "NOTE", "content_text": "After close"},
    ).status_code == 400
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/holds", headers=admin_h,
        json={
            "scope": "REWARD_EARNING", "target_type": "DINER",
            "target_id": diner.id, "reason": "after close",
        },
    ).status_code == 400

    actions = [a["action"] for a in cl_body["actions"]]
    expected_sequence = [
        "COMPLAINT_FILED", "CASE_TRANSITIONED", "CASE_TRANSITIONED",
        "MERCHANT_RESPONDED", "CASE_TRANSITIONED", "DECISION_RECORDED",
        "CASE_DECISION_APPLIED", "HOLD_APPLIED", "APPEAL_FILED",
        "APPEAL_DECIDED", "HOLD_RELEASED", "CASE_CLOSED",
    ]
    assert actions == expected_sequence
    audit_actions = {e.action for e in db_session.query(AuditEvent).all()}
    for expected in {
        "COMPLAINT_CREATED", "RISK_CASE_TRANSITIONED", "CASE_MERCHANT_RESPONDED",
        "RISK_CASE_DECIDED", "CASE_HOLD_APPLIED", "CASE_APPEAL_FILED",
        "CASE_APPEAL_DECIDED", "CASE_HOLD_RELEASED", "RISK_CASE_CLOSED",
    }:
        assert expected in audit_actions
    # Case detail accessible to diner and merchant with full timeline and evidence.
    diner_closed = api_client.get(f"/api/v1/cases/{case_id}", headers=diner_h)
    assert diner_closed.status_code == 200
    assert diner_closed.json()["status"] == "CLOSED"
    assert diner_closed.json()["evidence_chain"]["valid"] is True
    assert len(diner_closed.json()["actions"]) == len(expected_sequence)
    assert any(n["event_type"] == "CASE_CLOSED" for n in diner_closed.json()["notifications"])


def test_case_no_action_outcome_and_close_path(api_client, db_session):
    restaurant, _owner = make_restaurant(db_session)
    diner = make_user(db_session, role=UserRole.DINER)
    admin = make_user(db_session, role=UserRole.ADMIN)
    admin_h = auth_headers(admin)

    created = api_client.post(
        "/api/v1/complaints", headers=auth_headers(diner),
        json=_complaint_payload(restaurant.id, category="OTHER"),
    )
    assert created.status_code == 200
    case_id = created.json()["id"]
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/transition", headers=admin_h,
        json={"status": "TRIAGE"},
    ).status_code == 200
    decided = api_client.post(
        f"/api/v1/admin/cases/{case_id}/decision", headers=admin_h,
        json={"outcome": "DISMISSED", "notes": "No evidence of dishonoured offer."},
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "NO_ACTION"
    assert decided.json()["resolution_outcome"] == "DISMISSED"
    closed = api_client.post(
        f"/api/v1/admin/cases/{case_id}/close", headers=admin_h,
        json={"notes": "Closed after dismissal"},
    )
    assert closed.status_code == 200
    assert closed.json()["status"] == "CLOSED"
    # Diner receives their own in-app notification history for the closure.
    diner_final = api_client.get(
        f"/api/v1/cases/{case_id}", headers=auth_headers(diner)
    ).json()
    assert all(n["recipient_user_id"] == diner.id for n in diner_final["notifications"])
    assert any(n["event_type"] == "CASE_CLOSED" for n in diner_final["notifications"])
    actions = [a["action"] for a in closed.json()["actions"]]
    assert actions == [
        "COMPLAINT_FILED", "CASE_TRANSITIONED", "DECISION_RECORDED",
        "CASE_DECISION_APPLIED", "CASE_CLOSED",
    ]


def test_admin_investigation_case_signal_linking_holds_and_isolation(api_client, db_session):
    admin = make_user(db_session, role=UserRole.ADMIN)
    diner = make_user(db_session, role=UserRole.DINER)
    restaurant, owner = make_restaurant(db_session)
    other_restaurant, other_owner = make_restaurant(db_session)
    admin_h = auth_headers(admin)

    sig_a, _dec_a, _ = risk_service.record_signal(
        db_session,
        rule_code="SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY",
        source_type="test",
        source_id="inv-signal-a",
        evidence={"note": "A"},
        restaurant_id=restaurant.id,
        diner_id=diner.id,
        commit=True,
    )
    sig_a2, _, _ = risk_service.record_signal(
        db_session,
        rule_code="COLLUSION_REPEATED_SMALL_BILLS",
        source_type="test",
        source_id="inv-signal-a2",
        evidence={"note": "A2"},
        restaurant_id=restaurant.id,
        diner_id=diner.id,
        commit=True,
    )
    sig_b, _, _ = risk_service.record_signal(
        db_session,
        rule_code="SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY",
        source_type="test",
        source_id="inv-signal-b",
        evidence={"note": "B"},
        restaurant_id=other_restaurant.id,
        diner_id=diner.id,
        commit=True,
    )

    # Only admin can open investigation cases / link signals / manage holds.
    assert api_client.post("/api/v1/admin/cases", headers=auth_headers(owner), json={
        "summary": "Unauthorised",
    }).status_code == 403
    created = api_client.post("/api/v1/admin/cases", headers=admin_h, json={
        "summary": "Investigate repeated split bills",
        "restaurant_id": restaurant.id,
        "signal_id": sig_a.id,
        "priority": "HIGH",
    })
    assert created.status_code == 200, created.text
    case = created.json()
    case_id = case["id"]
    assert case["case_type"] == "FRAUD_INVESTIGATION"
    assert case["status"] == "OPEN"
    assert case["related_type"] == "fraud_signal"
    assert case["related_id"] == sig_a.id
    assert case["priority"] == "HIGH"
    assert [s["id"] for s in case["signals"]] == [sig_a.id]
    db_session.expire_all()
    assert db_session.get(FraudSignal, sig_a.id).status == RiskSignalStatus.CASE_LINKED
    actions = [a["action"] for a in case["actions"]]
    assert actions[:2] == ["CASE_OPENED", "SIGNAL_LINKED"]

    # Cross-restaurant signal linking is denied; same-restaurant linking works.
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/signals", headers=admin_h,
        json={"signal_id": sig_b.id},
    ).status_code == 403
    linked = api_client.post(
        f"/api/v1/admin/cases/{case_id}/signals", headers=admin_h,
        json={"signal_id": sig_a2.id},
    )
    assert linked.status_code == 200, linked.text
    linked_ids = {s["id"] for s in linked.json()["signals"]}
    assert {sig_a.id, sig_a2.id}.issubset(linked_ids)
    assert db_session.get(FraudSignal, sig_a2.id).status == RiskSignalStatus.CASE_LINKED

    # Holds applied/released through case endpoint stay reversible and audited.
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/holds", headers=admin_h,
        json={
            "scope": "OFFER_PUBLISHING", "target_type": "RESTAURANT",
            "target_id": restaurant.id, "reason": "Pause publishing during investigation",
        },
    ).status_code == 200
    # Cross-restaurant target rejected by risk_service hold scope check.
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/holds", headers=admin_h,
        json={
            "scope": "OFFER_PUBLISHING", "target_type": "RESTAURANT",
            "target_id": other_restaurant.id, "reason": "Wrong target restaurant",
        },
    ).status_code == 400
    detail = api_client.get(
        f"/api/v1/admin/cases/{case_id}", headers=auth_headers(admin)
    ).json()
    assert len(detail["holds"]) == 1
    hold_id = detail["holds"][0]["id"]
    assert detail["holds"][0]["status"] == "ACTIVE"
    released = api_client.post(
        f"/api/v1/admin/cases/{case_id}/holds/{hold_id}/release", headers=admin_h,
        json={"reason": "Investigation cleared"},
    )
    assert released.status_code == 200, released.text
    released_body = released.json()
    assert released_body["holds"][0]["status"] == "RELEASED"
    actions_all = [a["action"] for a in released_body["actions"]]
    assert "HOLD_APPLIED" in actions_all and "HOLD_RELEASED" in actions_all
    # Releasing through the wrong case id is rejected.
    assert api_client.post(
        f"/api/v1/admin/cases/{case_id}/holds/{hold_id}/release",
        headers=admin_h, json={"reason": "again"},
    ).status_code == 400
    # Holding a target lambda when target not found/closed case handled elsewhere.
    # Merchant owner of the subject restaurant cannot see an unlinked foreign case.
    other_owner_case = api_client.post("/api/v1/admin/cases", headers=admin_h, json={
        "summary": "Other restaurant investigation",
        "restaurant_id": other_restaurant.id,
        "subject_diner_id": diner.id,
    })
    assert other_owner_case.status_code == 200
    other_case_id = other_owner_case.json()["id"]
    assert api_client.get(
        f"/api/v1/cases/{other_case_id}", headers=auth_headers(owner)
    ).status_code == 403
    assert api_client.get(
        f"/api/v1/cases/{other_case_id}", headers=auth_headers(other_owner)
    ).status_code == 200
    # Admin lists filtered by restaurant and type.
    filtered = api_client.get(
        f"/api/v1/admin/cases?restaurant_id={other_restaurant.id}&case_type=FRAUD_INVESTIGATION",
        headers=admin_h,
    )
    assert filtered.status_code == 200
    assert [c["id"] for c in filtered.json()] == [other_case_id]
    # Hold/decision/signal list endpoints are admin-only and filterable.
    assert api_client.get(
        f"/api/v1/admin/risk/holds?restaurant_id={restaurant.id}",
        headers=admin_h,
    ).status_code == 200
    assert api_client.get(
        "/api/v1/admin/risk/holds", headers=auth_headers(other_owner)
    ).status_code == 403


def test_rbac_matrix_for_risk_and_case_endpoints(api_client, db_session):
    admin = make_user(db_session, role=UserRole.ADMIN)
    diner = make_user(db_session, role=UserRole.DINER)
    restaurant, owner = make_restaurant(db_session)
    staff_membership = create_staff_via_service(db_session, restaurant, owner, "CASHIER")
    cashier = db_session.get(User, staff_membership.user_id)
    admin_h = auth_headers(admin)
    diner_h = auth_headers(diner)
    owner_h = auth_headers(owner)
    cashier_h = auth_headers(cashier)

    admin_get_paths = [
        "/api/v1/admin/risk/threat-register",
        "/api/v1/admin/risk/rules",
        "/api/v1/admin/risk/signals",
        "/api/v1/admin/risk/decisions",
        "/api/v1/admin/risk/holds",
        "/api/v1/admin/cases",
    ]
    for path in admin_get_paths:
        assert api_client.get(path).status_code == 401, path
        assert api_client.get(path, headers=diner_h).status_code == 403, path
        assert api_client.get(path, headers=owner_h).status_code == 403, path
        assert api_client.get(path, headers=cashier_h).status_code == 403, path
        assert api_client.get(path, headers=admin_h).status_code == 200, path

    for path in [
        "/api/v1/admin/risk/integrity-scan",
        "/api/v1/admin/risk/rules",
        "/api/v1/admin/risk/holds",
        "/api/v1/admin/cases",
    ]:
        assert api_client.post(path, json={}).status_code == 401, path
        assert api_client.post(path, headers=diner_h, json={}).status_code == 403, path
        assert api_client.post(path, headers=owner_h, json={}).status_code == 403, path

    # Case and complaint self-service endpoints require authentication.
    assert api_client.get("/api/v1/cases").status_code == 401
    assert api_client.get("/api/v1/cases/notifications").status_code == 401
    assert api_client.get("/api/v1/complaints/mine").status_code == 401
    assert api_client.get("/api/v1/cases", headers=diner_h).status_code == 200
    assert api_client.get("/api/v1/cases/notifications", headers=diner_h).status_code == 200
    assert api_client.get("/api/v1/complaints/mine", headers=diner_h).status_code == 200
    # Cashier lacks case read scope; owner has scoped manager permissions.
    assert api_client.get("/api/v1/cases", headers=cashier_h).status_code == 403
    assert api_client.get("/api/v1/cases", headers=owner_h).status_code == 200
    # Admin does not hold diner complaint-create permission.
    assert api_client.post(
        "/api/v1/complaints", headers=admin_h,
        json=_complaint_payload(restaurant.id),
    ).status_code == 403
    # Merchant cannot file diner complaint.
    assert api_client.post(
        "/api/v1/complaints", headers=owner_h,
        json=_complaint_payload(restaurant.id),
    ).status_code == 403


def test_normal_booking_payment_reward_regression_without_risk_holds(api_client, db_session):
    """Sanity check that adding risk hooks did not break the happy paths."""
    restaurant, owner = make_restaurant(db_session)
    _cat, item, _price = make_menu_item(db_session, restaurant, owner)
    admin = make_user(db_session, role=UserRole.ADMIN)
    diner = make_user(db_session, role=UserRole.DINER)
    admin_h = auth_headers(admin)

    offer, _version = create_approved_offer(
        db_session, restaurant, owner, [item.id], discount_percent=20,
        schedules=[schedule_dict(capacity_per_slot=2, booking_limit_per_diner=1,
                                 at_utc=datetime.now(timezone.utc))],
    )
    quote = api_client.post("/api/v1/quotes", headers=auth_headers(diner), json={
        "offer_id": offer.id, "slot_date": _local_today().isoformat(),
        "items": [{"menu_item_id": item.id}],
    })
    assert quote.status_code == 200
    booking = api_client.post(
        f"/api/v1/quotes/{quote.json()['id']}/book", headers=auth_headers(diner),
        json={"idempotency_key": "regression-book"},
    )
    assert booking.status_code == 200
    validated = api_client.post(
        "/api/v1/bookings/validate", headers=auth_headers(owner),
        json={"booking_code": booking.json()["booking_code"]},
    )
    assert validated.status_code == 200

    _offer, claim = _make_redeemed_claim(db_session, restaurant, diner)
    pay = api_client.post(
        "/api/v1/transactions", headers=auth_headers(diner),
        json={
            "claim_id": claim.id,
            "original_amount_cents": 100000,
            "merchant_idempotency_key": "regression-pay",
            "simulated_outcome": "SUCCESS",
        },
    )
    assert pay.status_code == 200, pay.text
    intent_id = pay.json()["payment_intent_id"]
    settled = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/settle", headers=admin_h
    )
    assert settled.status_code == 200, settled.text
    refund = api_client.post(
        f"/api/v1/payments/intents/{intent_id}/refund", headers=admin_h,
        json={"amount_cents": 10000, "reason": "regression", "idempotency_key": "reg-ok"},
    )
    assert refund.status_code == 200, refund.text
    assert ledger_service.verify_all_journals_balanced(db_session) == []
    # No holds or penalties should exist for a single normal party.
    db_session.expire_all()
    assert db_session.query(RiskHold).count() == 0
    assert db_session.query(FraudSignal).count() == 0
    assert db_session.query(RiskDecision).count() == 0
