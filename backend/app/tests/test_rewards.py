import uuid
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import func

from app.core.security import create_access_token
from app.models.plan import MerchantPlanContract
from app.models.reward import (
    LoyaltyQualificationEvent, RewardBudget, RewardBudgetReservation,
    RewardCatalogItem, RewardEntitlement, RewardEntitlementStatus,
    RewardRedemption, RewardReservationStatus,
)
from app.models.user import User, UserRole
from app.services import reward_service
from app.services.errors import PaymentConflictError


def _auth(user):
    token = create_access_token(user.id, user.role.value)
    return {"Authorization": f"Bearer {token}"}


def _make_restaurant(db, name=None, email=None):
    owner = User(
        email=email or f"owner-{uuid.uuid4().hex[:8]}@test.com",
        full_name="Owner", role=UserRole.RESTAURANT,
    )
    db.add(owner)
    db.flush()
    from app.models.restaurant import Restaurant
    restaurant = Restaurant(
        owner_user_id=owner.id,
        name=name or f"Reward Bistro {uuid.uuid4().hex[:4]}",
        cuisine="Test", address="1 Test St", description="Test",
        phone="123", email=owner.email, opening_hours="9-5", seating_capacity=40,
    )
    db.add(restaurant)
    db.flush()
    return restaurant, owner


def _make_diner(db, phone=None):
    diner = User(
        phone_number=phone or f"+97798{uuid.uuid4().int % 10**8:08d}",
        full_name="Diner", role=UserRole.DINER,
    )
    db.add(diner)
    db.flush()
    return diner


def _setup_rewards(db, restaurant_id, budget_cents=100000, silver_cost=2500,
                   gold_cost=10000, platinum_cost=40000, stock_total=0):
    reward_service.update_reward_budget(db, restaurant_id, budget_cents)
    silver = reward_service.create_catalog_item(
        db, restaurant_id, "SILVER", "Simulated side", "Simulated side description",
        silver_cost, stock_total=stock_total,
    )
    gold = reward_service.create_catalog_item(
        db, restaurant_id, "GOLD", "Simulated 50% item", "Simulated gold description",
        gold_cost,
    )
    platinum = reward_service.create_catalog_item(
        db, restaurant_id, "PLATINUM", "Simulated free meal", "Simulated platinum description",
        platinum_cost,
    )
    return silver, gold, platinum


def _verified_payment(db, restaurant_id, diner_id, *, currency="NPR", simulated=True):
    from app.models.payment import VerifiedPayment
    token = uuid.uuid4().hex
    vp = VerifiedPayment(
        payment_intent_id=f"intent-{token}",
        claim_id=f"claim-{token}",
        offer_id=f"offer-{token}",
        diner_id=diner_id,
        restaurant_id=restaurant_id,
        provider="SIMULATED",
        provider_transaction_ref=f"SIM-TXN-{token}",
        amount_cents=10000,
        currency=currency,
        plan_type="PERFORMANCE",
        plan_contract_version="SIM-PERF-2026-01",
        commission_cents=1500,
        payable_cents=8500,
        is_simulated=simulated,
    )
    db.add(vp)
    db.flush()
    return vp


def _qualify(db, restaurant_id, diner_id, qdate, **vp_kwargs):
    vp = _verified_payment(db, restaurant_id, diner_id, **vp_kwargs)
    return reward_service.record_payment_qualification(db, vp, qualifying_date=qdate)


def _qualify_many(db, restaurant_id, diner_id, start_date, count, step_days=1):
    results = []
    for i in range(count):
        qdate = start_date + timedelta(days=i * step_days)
        results.append(_qualify(db, restaurant_id, diner_id, qdate))
    return results


def test_silver_requires_three_visits_and_same_day_duplicate_excluded(db_session):
    restaurant, _ = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _setup_rewards(db_session, restaurant.id)
    start = date(2026, 3, 1)

    event1, ent1 = _qualify(db_session, restaurant.id, diner.id, start)
    assert event1 is not None and ent1 is None
    # Second payment on the same calendar day does not count as another visit.
    dup_event, dup_ent = _qualify(db_session, restaurant.id, diner.id, start)
    assert dup_event is None and dup_ent is None
    assert db_session.query(LoyaltyQualificationEvent).filter(
        LoyaltyQualificationEvent.restaurant_id == restaurant.id,
        LoyaltyQualificationEvent.diner_id == diner.id,
    ).count() == 1

    _qualify(db_session, restaurant.id, diner.id, start + timedelta(days=1))
    progress = reward_service.compute_tier_progress(
        db_session, restaurant.id, diner.id, start + timedelta(days=2)
    )
    assert progress["tier"] == "NEWCOMER"
    assert progress["tiers"]["silver"]["visits"] == 2

    _event3, ent3 = _qualify(db_session, restaurant.id, diner.id, start + timedelta(days=2))
    progress = reward_service.compute_tier_progress(
        db_session, restaurant.id, diner.id, start + timedelta(days=2)
    )
    assert progress["tier"] == "SILVER"
    assert ent3 is not None
    assert ent3.status == RewardEntitlementStatus.ISSUED
    assert ent3.tier.value == "SILVER"
    assert ent3.is_simulated is True
    assert "SIMULATED" in ent3.simulation_label
    assert progress["is_simulated"] is True
    assert "SIMULATED" in progress["simulation_label"]


def test_qualification_rejects_non_npr_or_non_simulated_payments(db_session):
    restaurant, _ = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    with pytest.raises(ValueError):
        _qualify(db_session, restaurant.id, diner.id, date(2026, 3, 1), currency="USD")
    with pytest.raises(ValueError):
        _qualify(db_session, restaurant.id, diner.id, date(2026, 3, 1), simulated=False)


def test_rolling_window_and_reversed_events_excluded(db_session):
    restaurant, _ = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _setup_rewards(db_session, restaurant.id)
    as_of = date(2026, 6, 30)
    # Three old events fall outside the 60-day Silver window.
    for d in (date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)):
        _qualify(db_session, restaurant.id, diner.id, d)
    progress = reward_service.compute_tier_progress(db_session, restaurant.id, diner.id, as_of)
    assert progress["tier"] == "NEWCOMER"
    assert progress["tiers"]["silver"]["visits"] == 0
    assert progress["qualifying_visits_total"] == 3

    # Recent events qualify Silver, then reversing one drops back below threshold.
    events = _qualify_many(db_session, restaurant.id, diner.id, date(2026, 6, 1), 3)
    progress = reward_service.compute_tier_progress(db_session, restaurant.id, diner.id, as_of)
    assert progress["tier"] == "SILVER"
    events[2][0].reversed_at = datetime.now(timezone.utc)
    db_session.flush()
    progress = reward_service.compute_tier_progress(db_session, restaurant.id, diner.id, as_of)
    assert progress["tier"] == "NEWCOMER"
    assert progress["tiers"]["silver"]["visits"] == 2


def test_gold_and_platinum_thresholds_require_visit_span(db_session):
    restaurant, _ = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _, gold_item, platinum_item = _setup_rewards(db_session, restaurant.id)

    # 8 visits crammed inside 7 days meets visit count but not 42-day span.
    start = date(2026, 1, 1)
    _qualify_many(db_session, restaurant.id, diner.id, start, 8, step_days=1)
    progress = reward_service.compute_tier_progress(
        db_session, restaurant.id, diner.id, start + timedelta(days=10)
    )
    assert progress["tiers"]["gold"]["visits"] == 8
    assert progress["tiers"]["gold"]["span_days"] == 7
    assert progress["tiers"]["gold"]["achieved"] is False
    assert progress["tier"] == "SILVER"

    # A qualifying Gold progression: 8 visits spanning >= 42 days inside 120-day window.
    diner_gold = _make_diner(db_session)
    gold_start = date(2026, 2, 1)
    results = _qualify_many(db_session, restaurant.id, diner_gold.id, gold_start, 8, step_days=6)
    # Last event is at day 42, so span == 42.
    progress = reward_service.compute_tier_progress(
        db_session, restaurant.id, diner_gold.id, gold_start + timedelta(days=42)
    )
    assert progress["tiers"]["gold"]["achieved"] is True
    assert progress["tier"] == "GOLD"
    gold_entitlements = db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner_gold.id,
        RewardEntitlement.tier == reward_service.LoyaltyTier.GOLD,
    ).all()
    assert len(gold_entitlements) == 1
    assert gold_entitlements[0].catalog_item_id == gold_item.id
    # Silver issued earlier for the same diner in a prior progression is separate.
    assert any(r[1] is not None for r in results)

    # Platinum: 20 visits spanning >= 84 days inside 180-day window.
    diner_plat = _make_diner(db_session)
    plat_start = date(2026, 1, 1)
    _qualify_many(db_session, restaurant.id, diner_plat.id, plat_start, 20, step_days=5)
    progress = reward_service.compute_tier_progress(
        db_session, restaurant.id, diner_plat.id, plat_start + timedelta(days=95)
    )
    assert progress["tiers"]["platinum"]["visits"] == 20
    assert progress["tiers"]["platinum"]["span_days"] == 95
    assert progress["tiers"]["platinum"]["achieved"] is True
    assert progress["tier"] == "PLATINUM"
    plat_entitlements = db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner_plat.id,
        RewardEntitlement.tier == reward_service.LoyaltyTier.PLATINUM,
    ).all()
    assert len(plat_entitlements) == 1
    assert plat_entitlements[0].catalog_item_id == platinum_item.id


def test_monthly_unique_reward_issuance_and_budget_reservation(db_session):
    restaurant, _ = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    silver, _, _ = _setup_rewards(db_session, restaurant.id, budget_cents=10000, silver_cost=2500)
    start = date(2026, 4, 10)
    results = _qualify_many(db_session, restaurant.id, diner.id, start, 3)
    first_entitlement = results[2][1]
    assert first_entitlement is not None
    assert first_entitlement.period == "2026-04"

    # Further visits in the same month never issue a duplicate Silver entitlement.
    _qualify(db_session, restaurant.id, diner.id, start + timedelta(days=5))
    again = reward_service.issue_reward_for_tier(
        db_session, restaurant.id, diner.id, as_of_date=date(2026, 4, 20)
    )
    assert again.id == first_entitlement.id
    entitlements = db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner.id
    ).all()
    assert len(entitlements) == 1
    assert db_session.query(RewardBudgetReservation).count() == 1

    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    db_session.refresh(budget)
    assert budget.reserved_cents == 2500
    assert budget.consumed_cents == 0
    assert silver.cost_cents == 2500

    # Next month's visit can issue one new reward for the new period.
    _qualify(db_session, restaurant.id, diner.id, date(2026, 5, 1))
    next_month = reward_service.issue_reward_for_tier(
        db_session, restaurant.id, diner.id, as_of_date=date(2026, 5, 2)
    )
    # The May visit itself already issued it during qualification.
    assert next_month is not None
    assert next_month.period == "2026-05"
    assert next_month.id != first_entitlement.id
    assert db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner.id
    ).count() == 2
    db_session.expire_all()
    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    assert budget.reserved_cents == 5000


def test_budget_exhaustion_prevents_issuance_and_stock_is_restored(db_session):
    restaurant, _ = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    silver, _, _ = _setup_rewards(
        db_session, restaurant.id, budget_cents=1000, silver_cost=2500, stock_total=1
    )
    start = date(2026, 4, 10)
    _qualify_many(db_session, restaurant.id, diner.id, start, 3)
    assert db_session.query(RewardEntitlement).count() == 0
    assert db_session.query(RewardBudgetReservation).count() == 0
    db_session.expire_all()
    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    assert budget.reserved_cents == 0
    assert budget.consumed_cents == 0
    item = db_session.get(RewardCatalogItem, silver.id)
    assert item.stock_remaining == 1  # rolled back when reservation failed

    # Raising budget allows issuance, consuming reserved budget and stock.
    reward_service.update_reward_budget(db_session, restaurant.id, 2500)
    ent = reward_service.issue_reward_for_tier(
        db_session, restaurant.id, diner.id, as_of_date=start + timedelta(days=2)
    )
    assert ent is not None
    db_session.expire_all()
    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    assert budget.reserved_cents == 2500
    item = db_session.get(RewardCatalogItem, silver.id)
    assert item.stock_remaining == 0

    # Stock exhaustion blocks a second diner's Silver reward even with budget.
    reward_service.update_reward_budget(db_session, restaurant.id, 10000)
    diner2 = _make_diner(db_session)
    _qualify_many(db_session, restaurant.id, diner2.id, start, 3)
    assert db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner2.id
    ).count() == 0
    db_session.expire_all()
    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    assert budget.reserved_cents == 2500


def test_claim_and_redeem_single_use_and_budget_consumption(db_session):
    restaurant, _ = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    other_diner = _make_diner(db_session)
    _setup_rewards(db_session, restaurant.id, budget_cents=10000, silver_cost=2500)
    start = reward_service.local_date_of() - timedelta(days=2)
    _qualify_many(db_session, restaurant.id, diner.id, start, 3)
    ent = db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner.id
    ).one()

    # Wrong diner cannot claim, and an unclaimed reward cannot be redeemed.
    with pytest.raises(ValueError):
        reward_service.claim_reward(db_session, ent.id, other_diner.id)
    with pytest.raises(ValueError):
        reward_service.redeem_reward(db_session, "SIMREWARD-NOTREAL", restaurant.id)

    claimed = reward_service.claim_reward(db_session, ent.id, diner.id)
    assert claimed.status == RewardEntitlementStatus.CLAIMED
    assert claimed.redemption_code.startswith("SIMREWARD-")
    with pytest.raises(ValueError):
        reward_service.claim_reward(db_session, ent.id, diner.id)

    # Code cannot be redeemed by a different restaurant.
    other_restaurant, _ = _make_restaurant(db_session)
    with pytest.raises(PermissionError):
        reward_service.redeem_reward(db_session, claimed.redemption_code, other_restaurant.id)

    redeemed = reward_service.redeem_reward(db_session, claimed.redemption_code, restaurant.id)
    assert redeemed.status == RewardEntitlementStatus.REDEEMED
    assert redeemed.redeemed_at is not None
    redemptions = db_session.query(RewardRedemption).all()
    assert len(redemptions) == 1
    assert redemptions[0].entitlement_id == ent.id
    assert redemptions[0].is_simulated is True

    reservation = db_session.get(RewardBudgetReservation, ent.budget_reservation_id)
    assert reservation.status == RewardReservationStatus.CONSUMED
    db_session.expire_all()
    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    assert budget.reserved_cents == 0
    assert budget.consumed_cents == 2500

    # Single-use: repeated redemption and post-redemption claim are rejected.
    with pytest.raises(ValueError):
        reward_service.redeem_reward(db_session, claimed.redemption_code, restaurant.id)
    with pytest.raises(ValueError):
        reward_service.claim_reward(db_session, ent.id, diner.id)
    with pytest.raises(ValueError):
        reward_service.cancel_reward_entitlement(db_session, ent)

    # Budget cannot be set below already spaced cost.
    with pytest.raises(ValueError):
        reward_service.update_reward_budget(db_session, restaurant.id, 2499)


def _add_months(d: date, months: int) -> date:
    year = d.year + (d.month - 1 + months) // 12
    month = (d.month - 1 + months) % 12 + 1
    return date(year, month, 1)


def test_expiry_and_cancellation_release_budget_and_block_use(db_session):
    restaurant, _ = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _setup_rewards(db_session, restaurant.id, budget_cents=10000, silver_cost=2500)
    today = reward_service.local_date_of()

    # Issued entitlement expires and releases reserved budget.
    start = today - timedelta(days=2)
    _qualify_many(db_session, restaurant.id, diner.id, start, 3)
    ent = db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner.id,
        RewardEntitlement.period == start.strftime("%Y-%m"),
    ).one()
    ent.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.flush()
    with pytest.raises(ValueError):
        reward_service.claim_reward(db_session, ent.id, diner.id)
    db_session.refresh(ent)
    assert ent.status == RewardEntitlementStatus.EXPIRED
    reservation = db_session.get(RewardBudgetReservation, ent.budget_reservation_id)
    assert reservation.status == RewardReservationStatus.EXPIRED
    db_session.expire_all()
    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    assert budget.reserved_cents == 0
    with pytest.raises(ValueError):
        reward_service.claim_reward(db_session, ent.id, diner.id)

    # A claimed entitlement that expires also releases budget and cannot redeem.
    next_month = _add_months(today, 1)
    _qualify_many(db_session, restaurant.id, diner.id, next_month, 1)
    may_ent = db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner.id,
        RewardEntitlement.period == next_month.strftime("%Y-%m"),
    ).one()
    claimed = reward_service.claim_reward(db_session, may_ent.id, diner.id)
    claimed.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.flush()
    with pytest.raises(ValueError):
        reward_service.redeem_reward(db_session, claimed.redemption_code, restaurant.id)
    db_session.refresh(claimed)
    assert claimed.status == RewardEntitlementStatus.EXPIRED
    db_session.expire_all()
    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    assert budget.reserved_cents == 0

    # Cancellation releases budget exactly once.
    month_after = _add_months(today, 2)
    _qualify_many(db_session, restaurant.id, diner.id, month_after, 1)
    june_ent = db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner.id,
        RewardEntitlement.period == month_after.strftime("%Y-%m"),
    ).one()
    db_session.expire_all()
    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    assert budget.reserved_cents == 2500
    cancelled = reward_service.cancel_reward_entitlement(db_session, june_ent, reason="simulated cancel")
    assert cancelled.status == RewardEntitlementStatus.CANCELLED
    db_session.expire_all()
    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    assert budget.reserved_cents == 0
    with pytest.raises(ValueError):
        reward_service.cancel_reward_entitlement(db_session, cancelled)


def test_pausing_catalog_blocks_future_earning_but_honours_existing(db_session):
    restaurant, _ = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    silver, _, _ = _setup_rewards(db_session, restaurant.id, budget_cents=10000)
    start = reward_service.local_date_of() - timedelta(days=2)
    _qualify_many(db_session, restaurant.id, diner.id, start, 3)
    existing = db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner.id
    ).one()

    reward_service.set_catalog_item_active(db_session, restaurant.id, silver.id, False)
    future_diner = _make_diner(db_session)
    _qualify_many(db_session, restaurant.id, future_diner.id, start, 3)
    assert db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == future_diner.id
    ).count() == 0

    # Existing entitlement remains claimable and redeemable after future earning pauses.
    claimed = reward_service.claim_reward(db_session, existing.id, diner.id)
    redeemed = reward_service.redeem_reward(db_session, claimed.redemption_code, restaurant.id)
    assert redeemed.status == RewardEntitlementStatus.REDEEMED

    # Wrong restaurant cannot toggle catalog items.
    other_restaurant, _ = _make_restaurant(db_session)
    with pytest.raises(ValueError):
        reward_service.set_catalog_item_active(db_session, other_restaurant.id, silver.id, True)
    with pytest.raises(ValueError):
        reward_service.create_catalog_item(
            db_session, restaurant.id, "NEWCOMER", "Bad", "Bad", 100
        )
    with pytest.raises(ValueError):
        reward_service.create_catalog_item(
            db_session, restaurant.id, "SILVER", "Bad", "Bad", 0
        )


def test_reward_api_claim_redeem_and_authorization(api_client, db_session):
    restaurant, owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    other_diner = _make_diner(db_session)
    other_restaurant, other_owner = _make_restaurant(db_session)
    admin = User(
        email=f"admin-{uuid.uuid4().hex[:8]}@test.com",
        full_name="Admin", role=UserRole.ADMIN,
    )
    db_session.add(admin)
    db_session.flush()
    _setup_rewards(db_session, restaurant.id, budget_cents=10000, silver_cost=2500)
    start = reward_service.local_date_of() - timedelta(days=2)
    _qualify_many(db_session, restaurant.id, diner.id, start, 3)
    ent = db_session.query(RewardEntitlement).filter(
        RewardEntitlement.diner_id == diner.id
    ).one()

    # Auth and role checks on reward overview.
    assert api_client.get("/api/v1/loyalty/rewards").status_code == 401
    assert api_client.get("/api/v1/loyalty/rewards", headers=_auth(owner)).status_code == 403
    overview = api_client.get("/api/v1/loyalty/rewards", headers=_auth(diner))
    assert overview.status_code == 200
    body = overview.json()
    assert body["is_simulated"] is True
    assert "SIMULATED" in body["simulation_label"]
    assert any(t["restaurant_id"] == restaurant.id and t["tier"] == "SILVER" for t in body["tiers"])
    assert len(body["entitlements"]) == 1
    assert body["entitlements"][0]["status"] == "ISSUED"
    assert body["entitlements"][0]["is_simulated"] is True

    # Wrong diner/role cannot claim; anonymous cannot claim.
    assert api_client.post(
        f"/api/v1/loyalty/rewards/{ent.id}/claim", headers=_auth(other_diner)
    ).status_code == 404
    assert api_client.post(
        f"/api/v1/loyalty/rewards/{ent.id}/claim", headers=_auth(owner)
    ).status_code == 403
    assert api_client.post(f"/api/v1/loyalty/rewards/{ent.id}/claim").status_code == 401
    claimed_res = api_client.post(
        f"/api/v1/loyalty/rewards/{ent.id}/claim", headers=_auth(diner)
    )
    assert claimed_res.status_code == 200, claimed_res.text
    claimed_body = claimed_res.json()
    assert claimed_body["status"] == "CLAIMED"
    code = claimed_body["redemption_code"]
    assert code.startswith("SIMREWARD-")
    # Duplicate claim is rejected.
    assert api_client.post(
        f"/api/v1/loyalty/rewards/{ent.id}/claim", headers=_auth(diner)
    ).status_code == 400

    # Merchant reward summary and role auth.
    assert api_client.get("/api/v1/restaurants/me/rewards", headers=_auth(diner)).status_code == 403
    summary = api_client.get("/api/v1/restaurants/me/rewards", headers=_auth(owner))
    assert summary.status_code == 200, summary.text
    summary_body = summary.json()
    assert summary_body["is_simulated"] is True
    assert summary_body["budget"]["reserved_cents"] == 2500
    assert summary_body["counts"]["claimed"] == 1
    assert len(summary_body["catalog"]) == 3

    # Diner cannot redeem (merchant-only); wrong restaurant forbidden; owner succeeds once.
    assert api_client.post(
        "/api/v1/loyalty/rewards/redeem", headers=_auth(diner),
        json={"redemption_code": code},
    ).status_code == 403
    assert api_client.post(
        "/api/v1/loyalty/rewards/redeem", headers=_auth(other_owner),
        json={"redemption_code": code},
    ).status_code == 403
    redeemed = api_client.post(
        "/api/v1/loyalty/rewards/redeem", headers=_auth(owner),
        json={"redemption_code": code},
    )
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["status"] == "REDEEMED"
    assert redeemed.json()["is_simulated"] is True
    replay = api_client.post(
        "/api/v1/loyalty/rewards/redeem", headers=_auth(owner),
        json={"redemption_code": code},
    )
    assert replay.status_code == 400
    assert api_client.post(
        "/api/v1/loyalty/rewards/redeem", headers=_auth(owner),
        json={"redemption_code": "SIMREWARD-NOPE1234"},
    ).status_code == 400

    # Merchant budget/catalog management and validation.
    bad_budget = api_client.put(
        "/api/v1/restaurants/me/rewards/budget", headers=_auth(owner),
        json={"approved_budget_cents": 2499},
    )
    assert bad_budget.status_code == 400  # consumed 2500 cannot be underfunded
    db_session.expire_all()
    budget_ok = api_client.put(
        "/api/v1/restaurants/me/rewards/budget", headers=_auth(owner),
        json={"approved_budget_cents": 20000},
    )
    assert budget_ok.status_code == 200
    assert budget_ok.json()["budget"]["approved_budget_cents"] == 20000
    assert budget_ok.json()["budget"]["consumed_cents"] == 2500
    assert budget_ok.json()["budget"]["reserved_cents"] == 0

    created = api_client.post(
        "/api/v1/restaurants/me/rewards/catalog", headers=_auth(owner),
        json={"tier": "GOLD", "name": "Simulated new gold", "description": "new",
              "cost_cents": 5000, "stock_total": 3},
    )
    assert created.status_code == 200, created.text
    item_id = created.json()["id"]
    assert created.json()["stock_remaining"] == 3
    bad_item = api_client.post(
        "/api/v1/restaurants/me/rewards/catalog", headers=_auth(owner),
        json={"tier": "NOT_A_TIER", "name": "Bad", "cost_cents": 100},
    )
    assert bad_item.status_code == 400
    assert api_client.post(
        "/api/v1/restaurants/me/rewards/catalog", headers=_auth(diner),
        json={"tier": "GOLD", "name": "No", "cost_cents": 100},
    ).status_code == 403
    # Another restaurant cannot modify this restaurant's catalog item.
    assert api_client.patch(
        f"/api/v1/restaurants/me/rewards/catalog/{item_id}", headers=_auth(other_owner),
        json={"is_active": False},
    ).status_code == 400
    patched = api_client.patch(
        f"/api/v1/restaurants/me/rewards/catalog/{item_id}", headers=_auth(owner),
        json={"is_active": False},
    )
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False


def test_end_to_end_checkout_triggers_silver_reward_claim_redeem(api_client, db_session):
    from app.models.offer import Offer
    from app.models.claim import OfferClaim
    from app.services import claim_service, offer_service, payment_service
    restaurant, owner = _make_restaurant(db_session)
    diner = _make_diner(db_session)
    _setup_rewards(db_session, restaurant.id, budget_cents=10000, silver_cost=2500)
    today = reward_service.local_date_of()
    # Two prior qualifying simulated visits on earlier days.
    _qualify_many(db_session, restaurant.id, diner.id, today - timedelta(days=3), 2)

    offer = offer_service.create_offer(db_session, restaurant.id, dict(
        title="Reward integration offer", description="desc", discount_percent=15,
        start_date=today, end_date=today + timedelta(days=7),
        start_time=time(0, 0), end_time=time(23, 59),
        max_redemptions=10,
    ))
    claim = claim_service.claim_offer(db_session, offer.id, diner.id)
    claim = claim_service.redeem_claim(db_session, claim.redemption_code, restaurant.id)
    res = api_client.post(
        "/api/v1/transactions", headers=_auth(diner),
        json={"claim_id": claim.id, "original_amount_cents": 100000,
              "merchant_idempotency_key": "reward-e2e-1", "simulated_outcome": "SUCCESS"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["payment_status"] == "SETTLEMENT_PENDING"
    assert body["reward_entitlement"] is not None
    reward = body["reward_entitlement"]
    assert reward["tier"] == "SILVER"
    assert reward["status"] == "ISSUED"
    assert reward["is_simulated"] is True

    # Diner sees and claims the reward via API; restaurant redeems it.
    overview = api_client.get("/api/v1/loyalty/rewards", headers=_auth(diner))
    assert overview.status_code == 200
    assert any(e["id"] == reward["id"] for e in overview.json()["entitlements"])
    claimed = api_client.post(
        f"/api/v1/loyalty/rewards/{reward['id']}/claim", headers=_auth(diner)
    )
    assert claimed.status_code == 200, claimed.text
    code = claimed.json()["redemption_code"]
    redeemed = api_client.post(
        "/api/v1/loyalty/rewards/redeem", headers=_auth(owner),
        json={"redemption_code": code},
    )
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["status"] == "REDEEMED"
    db_session.expire_all()
    budget = db_session.query(RewardBudget).filter_by(restaurant_id=restaurant.id).one()
    assert budget.consumed_cents == 2500
    assert budget.reserved_cents == 0
