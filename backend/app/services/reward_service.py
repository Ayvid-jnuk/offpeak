"""Restaurant-specific loyalty qualification and budgeted single-use rewards.

Staging-only simulation:
  - tier progress is computed deterministically from verified, non-reversed
    simulated payments (one qualifying visit per restaurant/diner/calendar day);
  - reward issuance reserves merchant budget atomically and is unique per
    (restaurant, diner, policy version, month, benefit);
  - entitlements transition RESERVED_BUDGET -> ISSUED -> CLAIMED -> REDEEMED
    or EXPIRED/CANCELLED, and redemption is single-use and restaurant-bound.
"""
import json
import secrets
import string
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.payment import VerifiedPayment
from app.models.restaurant import Restaurant
from app.models.user import User
from app.models.reward import (
    LoyaltyPolicyVersion, LoyaltyQualificationEvent, LoyaltyTier,
    RewardBudget, RewardBudgetReservation, RewardCatalogItem, RewardEntitlement,
    RewardEntitlementStatus, RewardRedemption, RewardReservationStatus,
)

try:
    KATHMANDU = ZoneInfo("Asia/Kathmandu")
except Exception:  # pragma: no cover - system tzdata fallback
    KATHMANDU = timezone(timedelta(hours=5, minutes=45))

DEFAULT_POLICY_VERSION = "SIM-2026-01"
DEFAULT_POLICY_RULES = {
    "tiers": {
        "SILVER": {"visits": 3, "window_days": 60, "min_span_days": 0},
        "GOLD": {"visits": 8, "window_days": 120, "min_span_days": 42},
        "PLATINUM": {"visits": 20, "window_days": 180, "min_span_days": 84},
    },
    "note": "Staging simulation defaults; D-005–D-007 remain provisional/unapproved.",
}

ENTITLEMENT_TRANSITIONS = {
    RewardEntitlementStatus.RESERVED_BUDGET: {
        RewardEntitlementStatus.ISSUED,
        RewardEntitlementStatus.CANCELLED,
        RewardEntitlementStatus.EXPIRED,
    },
    RewardEntitlementStatus.ISSUED: {
        RewardEntitlementStatus.CLAIMED,
        RewardEntitlementStatus.EXPIRED,
        RewardEntitlementStatus.CANCELLED,
    },
    RewardEntitlementStatus.CLAIMED: {
        RewardEntitlementStatus.REDEEMED,
        RewardEntitlementStatus.EXPIRED,
        RewardEntitlementStatus.CANCELLED,
    },
    RewardEntitlementStatus.REDEEMED: set(),
    RewardEntitlementStatus.EXPIRED: set(),
    RewardEntitlementStatus.CANCELLED: set(),
}


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def local_date_of(dt: datetime | None = None) -> date:
    dt = _aware(dt) or datetime.now(timezone.utc)
    return dt.astimezone(KATHMANDU).date()


def _period_and_expiry(as_of_date: date) -> tuple[str, datetime]:
    period = as_of_date.strftime("%Y-%m")
    first_next = (as_of_date.replace(day=28) + timedelta(days=4)).replace(day=1)
    first_after_next = (first_next.replace(day=28) + timedelta(days=4)).replace(day=1)
    last_day_next = first_after_next - timedelta(days=1)
    expires_local = datetime.combine(last_day_next, time(23, 59, 59), tzinfo=KATHMANDU)
    return period, expires_local.astimezone(timezone.utc)


def get_or_create_policy_version(
    db: Session, restaurant_id: str, version: str = DEFAULT_POLICY_VERSION
) -> LoyaltyPolicyVersion:
    policy = (
        db.query(LoyaltyPolicyVersion)
        .filter(
            LoyaltyPolicyVersion.restaurant_id == restaurant_id,
            LoyaltyPolicyVersion.is_active == True,  # noqa: E712
        )
        .order_by(LoyaltyPolicyVersion.effective_from.desc())
        .first()
    )
    if policy is not None:
        return policy
    policy = LoyaltyPolicyVersion(
        restaurant_id=restaurant_id,
        version=version,
        rules_json=json.dumps(DEFAULT_POLICY_RULES, sort_keys=True),
        is_active=True,
        is_simulated=True,
    )
    db.add(policy)
    db.flush()
    return policy


def _policy_rules(policy: LoyaltyPolicyVersion) -> dict:
    try:
        rules = json.loads(policy.rules_json)
    except Exception:
        rules = DEFAULT_POLICY_RULES
    return rules.get("tiers", DEFAULT_POLICY_RULES["tiers"])


def compute_tier_progress(
    db: Session,
    restaurant_id: str,
    diner_id: str,
    as_of_date: date | None = None,
) -> dict:
    as_of_date = as_of_date or local_date_of()
    policy = get_or_create_policy_version(db, restaurant_id)
    rules = _policy_rules(policy)

    events = (
        db.query(LoyaltyQualificationEvent)
        .filter(
            LoyaltyQualificationEvent.restaurant_id == restaurant_id,
            LoyaltyQualificationEvent.diner_id == diner_id,
            LoyaltyQualificationEvent.reversed_at.is_(None),
        )
        .order_by(LoyaltyQualificationEvent.qualifying_date.asc())
        .all()
    )

    tiers = {}
    achieved_tier = LoyaltyTier.NEWCOMER
    ordered = [(LoyaltyTier.PLATINUM, "PLATINUM"), (LoyaltyTier.GOLD, "GOLD"), (LoyaltyTier.SILVER, "SILVER")]
    for tier_enum, key in ordered:
        rule = rules.get(key, DEFAULT_POLICY_RULES["tiers"][key])
        window_start = as_of_date - timedelta(days=int(rule["window_days"]))
        in_window = [
            e for e in events
            if window_start <= e.qualifying_date <= as_of_date
        ]
        visits = len(in_window)
        span_days = (
            (in_window[-1].qualifying_date - in_window[0].qualifying_date).days
            if len(in_window) >= 2 else 0
        )
        achieved = (
            visits >= int(rule["visits"])
            and span_days >= int(rule.get("min_span_days", 0))
        )
        if achieved and achieved_tier == LoyaltyTier.NEWCOMER:
            achieved_tier = tier_enum
        tiers[key.lower()] = {
            "achieved": achieved,
            "visits": visits,
            "required_visits": int(rule["visits"]),
            "window_days": int(rule["window_days"]),
            "span_days": span_days,
            "min_span_days": int(rule.get("min_span_days", 0)),
        }

    return {
        "restaurant_id": restaurant_id,
        "diner_id": diner_id,
        "policy_version_id": policy.id,
        "policy_version": policy.version,
        "as_of_date": as_of_date.isoformat(),
        "tier": achieved_tier.value,
        "qualifying_visits_total": len(events),
        "tiers": tiers,
        "is_simulated": True,
        "simulation_label": settings.SIMULATION_LABEL,
    }


def _transition_entitlement(
    entitlement: RewardEntitlement, new_status: RewardEntitlementStatus
) -> None:
    if new_status == entitlement.status:
        return
    if new_status not in ENTITLEMENT_TRANSITIONS[entitlement.status]:
        raise ValueError(
            f"Invalid reward entitlement transition: {entitlement.status.value} -> {new_status.value}"
        )
    entitlement.status = new_status


def issue_reward_for_tier(
    db: Session,
    restaurant_id: str,
    diner_id: str,
    as_of_date: date | None = None,
) -> RewardEntitlement | None:
    from app.services import risk_service

    if risk_service.is_target_held(
        db, "REWARD_EARNING", diner_id=diner_id, restaurant_id=restaurant_id
    ) is not None:
        return None

    as_of_date = as_of_date or local_date_of()
    progress = compute_tier_progress(db, restaurant_id, diner_id, as_of_date)
    tier = LoyaltyTier(progress["tier"])
    if tier == LoyaltyTier.NEWCOMER:
        return None

    policy = db.get(LoyaltyPolicyVersion, progress["policy_version_id"])
    item = (
        db.query(RewardCatalogItem)
        .filter(
            RewardCatalogItem.restaurant_id == restaurant_id,
            RewardCatalogItem.tier == tier,
            RewardCatalogItem.is_active == True,  # noqa: E712
        )
        .order_by(RewardCatalogItem.cost_cents.asc())
        .first()
    )
    if item is None:
        return None  # future earning can be paused by disabling catalog items

    period, expires_at = _period_and_expiry(as_of_date)
    benefit_key = f"{tier.value.lower()}-{item.id}"

    existing = (
        db.query(RewardEntitlement)
        .filter(
            RewardEntitlement.restaurant_id == restaurant_id,
            RewardEntitlement.diner_id == diner_id,
            RewardEntitlement.policy_version_id == policy.id,
            RewardEntitlement.period == period,
            RewardEntitlement.benefit_key == benefit_key,
        )
        .first()
    )
    if existing is not None:
        return existing

    budget = db.query(RewardBudget).filter(RewardBudget.restaurant_id == restaurant_id).first()
    if budget is None or not budget.is_active:
        return None

    try:
        with db.begin_nested():
            # Stock is a distinct limit from budget. 0 stock_total = unlimited.
            if item.stock_total > 0:
                stock_res = db.execute(
                    update(RewardCatalogItem)
                    .where(
                        RewardCatalogItem.id == item.id,
                        RewardCatalogItem.stock_remaining > 0,
                    )
                    .values(stock_remaining=RewardCatalogItem.stock_remaining - 1)
                    .execution_options(synchronize_session=False)
                )
                if stock_res.rowcount != 1:
                    return None

            # Atomic budget allocation: concurrent requests cannot over-issue.
            budget_res = db.execute(
                update(RewardBudget)
                .where(
                    RewardBudget.id == budget.id,
                    RewardBudget.is_active == True,  # noqa: E712
                    RewardBudget.reserved_cents + RewardBudget.consumed_cents + item.cost_cents
                    <= RewardBudget.approved_budget_cents,
                )
                .values(reserved_cents=RewardBudget.reserved_cents + item.cost_cents)
                .execution_options(synchronize_session=False)
            )
            if budget_res.rowcount != 1:
                if item.stock_total > 0:
                    db.execute(
                        update(RewardCatalogItem)
                        .where(RewardCatalogItem.id == item.id)
                        .values(stock_remaining=RewardCatalogItem.stock_remaining + 1)
                        .execution_options(synchronize_session=False)
                    )
                return None

            reservation = RewardBudgetReservation(
                budget_id=budget.id,
                amount_cents=item.cost_cents,
                status=RewardReservationStatus.RESERVED,
                is_simulated=True,
            )
            db.add(reservation)
            db.flush()

            entitlement = RewardEntitlement(
                restaurant_id=restaurant_id,
                diner_id=diner_id,
                policy_version_id=policy.id,
                catalog_item_id=item.id,
                budget_reservation_id=reservation.id,
                tier=tier,
                benefit_key=benefit_key,
                period=period,
                cost_cents=item.cost_cents,
                status=RewardEntitlementStatus.RESERVED_BUDGET,
                is_simulated=True,
                simulation_label=settings.SIMULATION_LABEL,
                expires_at=expires_at,
            )
            db.add(entitlement)
            db.flush()
            _transition_entitlement(entitlement, RewardEntitlementStatus.ISSUED)
            entitlement.issued_at = datetime.now(timezone.utc)
            db.flush()
            return entitlement
    except IntegrityError:
        # Unique constraint guarantees at most one entitlement per period/benefit.
        return (
            db.query(RewardEntitlement)
            .filter(
                RewardEntitlement.restaurant_id == restaurant_id,
                RewardEntitlement.diner_id == diner_id,
                RewardEntitlement.policy_version_id == policy.id,
                RewardEntitlement.period == period,
                RewardEntitlement.benefit_key == benefit_key,
            )
            .first()
        )


def record_payment_qualification(
    db: Session,
    verified_payment: VerifiedPayment,
    qualifying_date: date | None = None,
) -> tuple[LoyaltyQualificationEvent | None, RewardEntitlement | None]:
    existing = (
        db.query(LoyaltyQualificationEvent)
        .filter(LoyaltyQualificationEvent.verified_payment_id == verified_payment.id)
        .first()
    )
    if existing is not None:
        return existing, None

    from app.services import risk_service

    if risk_service.is_target_held(
        db,
        "REWARD_EARNING",
        diner_id=verified_payment.diner_id,
        restaurant_id=verified_payment.restaurant_id,
    ) is not None:
        # Reversible hold freezes future earning only; payment/ledger stay intact.
        return None, None

    if verified_payment.currency != "NPR" or not verified_payment.is_simulated:
        raise ValueError("Qualification requires a simulated NPR verified payment")

    qdate = qualifying_date or local_date_of(verified_payment.verified_at)
    same_day = (
        db.query(LoyaltyQualificationEvent)
        .filter(
            LoyaltyQualificationEvent.restaurant_id == verified_payment.restaurant_id,
            LoyaltyQualificationEvent.diner_id == verified_payment.diner_id,
            LoyaltyQualificationEvent.qualifying_date == qdate,
        )
        .first()
    )
    if same_day is not None:
        # Max one qualifying visit per restaurant/diner/calendar day.
        return None, None

    policy = get_or_create_policy_version(db, verified_payment.restaurant_id)
    event = LoyaltyQualificationEvent(
        restaurant_id=verified_payment.restaurant_id,
        diner_id=verified_payment.diner_id,
        verified_payment_id=verified_payment.id,
        claim_id=verified_payment.claim_id,
        policy_version_id=policy.id,
        qualifying_date=qdate,
        is_simulated=True,
    )
    db.add(event)
    db.flush()

    entitlement = issue_reward_for_tier(
        db, verified_payment.restaurant_id, verified_payment.diner_id, qdate
    )
    return event, entitlement


def expire_due_entitlements(
    db: Session,
    diner_id: str | None = None,
    restaurant_id: str | None = None,
    now: datetime | None = None,
) -> int:
    now = _aware(now) or datetime.now(timezone.utc)
    q = db.query(RewardEntitlement).filter(
        RewardEntitlement.status.in_([
            RewardEntitlementStatus.ISSUED,
            RewardEntitlementStatus.CLAIMED,
        ])
    )
    if diner_id:
        q = q.filter(RewardEntitlement.diner_id == diner_id)
    if restaurant_id:
        q = q.filter(RewardEntitlement.restaurant_id == restaurant_id)
    count = 0
    for entitlement in q.all():
        if _aware(entitlement.expires_at) and _aware(entitlement.expires_at) < now:
            _transition_entitlement(entitlement, RewardEntitlementStatus.EXPIRED)
            reservation = db.get(RewardBudgetReservation, entitlement.budget_reservation_id)
            if reservation is not None and reservation.status == RewardReservationStatus.RESERVED:
                reservation.status = RewardReservationStatus.EXPIRED
                db.execute(
                    update(RewardBudget)
                    .where(
                        RewardBudget.id == reservation.budget_id,
                        RewardBudget.reserved_cents >= reservation.amount_cents,
                    )
                    .values(reserved_cents=RewardBudget.reserved_cents - reservation.amount_cents)
                    .execution_options(synchronize_session=False)
                )
            count += 1
    if count:
        db.flush()
    return count


def _generate_reward_code() -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "SIMREWARD-" + "".join(secrets.choice(alphabet) for _ in range(8))


def claim_reward(
    db: Session,
    entitlement_id: str,
    diner_id: str,
    now: datetime | None = None,
) -> RewardEntitlement:
    now = _aware(now) or datetime.now(timezone.utc)
    expire_due_entitlements(db, diner_id=diner_id, now=now)
    entitlement = db.get(RewardEntitlement, entitlement_id)
    if entitlement is None or entitlement.diner_id != diner_id:
        raise ValueError("Reward not found")
    if entitlement.status != RewardEntitlementStatus.ISSUED:
        raise ValueError(f"Reward cannot be claimed from status {entitlement.status.value}")
    if _aware(entitlement.expires_at) < now:
        raise ValueError("Reward has expired")

    code = _generate_reward_code()
    for _ in range(5):
        if db.query(RewardEntitlement).filter(RewardEntitlement.redemption_code == code).first() is None:
            break
        code = _generate_reward_code()

    res = db.execute(
        update(RewardEntitlement)
        .where(
            RewardEntitlement.id == entitlement.id,
            RewardEntitlement.status == RewardEntitlementStatus.ISSUED,
        )
        .values(
            status=RewardEntitlementStatus.CLAIMED,
            claimed_at=now,
            redemption_code=code,
        )
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:
        raise ValueError("Reward was already claimed or changed state")
    db.flush()
    db.refresh(entitlement)
    return entitlement


def redeem_reward(
    db: Session,
    redemption_code: str,
    restaurant_id: str,
    now: datetime | None = None,
    actor: User | None = None,
) -> RewardEntitlement:
    from app.services import risk_service

    now = _aware(now) or datetime.now(timezone.utc)
    expire_due_entitlements(db, restaurant_id=restaurant_id, now=now)
    entitlement = (
        db.query(RewardEntitlement)
        .filter(RewardEntitlement.redemption_code == redemption_code)
        .first()
    )
    if entitlement is None:
        raise ValueError("Reward redemption code not found")
    if entitlement.restaurant_id != restaurant_id:
        raise PermissionError("This reward belongs to another restaurant")
    if entitlement.status == RewardEntitlementStatus.REDEEMED:
        risk_service.record_attempt_signal(
            db,
            rule_code="REWARD_REDEMPTION_REPLAY",
            actor=actor,
            restaurant_id=restaurant_id,
            source_type="reward_redemption",
            source_id=entitlement.id,
            diner_id=entitlement.diner_id,
            evidence={
                "entitlement_id": entitlement.id,
                "restaurant_id": restaurant_id,
                "attempted_by_user_id": actor.id if actor else None,
                "note": "Replay denied deterministically; existing redemption preserved.",
            },
            commit=True,
        )
        raise ValueError("Reward has already been redeemed")
    if risk_service.is_target_held(
        db,
        "REWARD_REDEMPTION",
        diner_id=entitlement.diner_id,
        restaurant_id=restaurant_id,
    ) is not None:
        raise ValueError("Reward redemption is on an active reversible risk hold; review required")
    if entitlement.status != RewardEntitlementStatus.CLAIMED:
        raise ValueError(
            f"Reward must be claimed by the diner before redemption (status: {entitlement.status.value})"
        )
    if _aware(entitlement.expires_at) < now:
        raise ValueError("Reward has expired")

    res = db.execute(
        update(RewardEntitlement)
        .where(
            RewardEntitlement.id == entitlement.id,
            RewardEntitlement.status == RewardEntitlementStatus.CLAIMED,
        )
        .values(status=RewardEntitlementStatus.REDEEMED, redeemed_at=now)
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:
        raise ValueError("Reward has already been redeemed or changed state")

    reservation = db.get(RewardBudgetReservation, entitlement.budget_reservation_id)
    if reservation is None or reservation.status != RewardReservationStatus.RESERVED:
        raise ValueError("Reward budget reservation is not in a consumable state")
    budget_res = db.execute(
        update(RewardBudget)
        .where(
            RewardBudget.id == reservation.budget_id,
            RewardBudget.reserved_cents >= reservation.amount_cents,
        )
        .values(
            reserved_cents=RewardBudget.reserved_cents - reservation.amount_cents,
            consumed_cents=RewardBudget.consumed_cents + reservation.amount_cents,
        )
        .execution_options(synchronize_session=False)
    )
    if budget_res.rowcount != 1:
        raise ValueError("Reward budget reservation inconsistency")
    reservation.status = RewardReservationStatus.CONSUMED

    existing_redemption = (
        db.query(RewardRedemption)
        .filter(RewardRedemption.entitlement_id == entitlement.id)
        .first()
    )
    if existing_redemption is not None:
        raise ValueError("Reward has already been redeemed")

    db.add(RewardRedemption(
        entitlement_id=entitlement.id,
        restaurant_id=entitlement.restaurant_id,
        diner_id=entitlement.diner_id,
        catalog_item_id=entitlement.catalog_item_id,
        cost_cents=entitlement.cost_cents,
        redemption_code=redemption_code,
        is_simulated=True,
        simulation_label=settings.SIMULATION_LABEL,
    ))
    db.flush()
    db.refresh(entitlement)
    risk_service.evaluate_reward_redemption(db, entitlement=entitlement, actor=actor)
    return entitlement


def cancel_reward_entitlement(
    db: Session,
    entitlement: RewardEntitlement,
    reason: str | None = None,
) -> RewardEntitlement:
    if entitlement.status in (
        RewardEntitlementStatus.REDEEMED,
        RewardEntitlementStatus.EXPIRED,
        RewardEntitlementStatus.CANCELLED,
    ):
        raise ValueError(f"Cannot cancel reward from status {entitlement.status.value}")
    _transition_entitlement(entitlement, RewardEntitlementStatus.CANCELLED)
    reservation = db.get(RewardBudgetReservation, entitlement.budget_reservation_id)
    if reservation is not None and reservation.status == RewardReservationStatus.RESERVED:
        reservation.status = RewardReservationStatus.RELEASED
        db.execute(
            update(RewardBudget)
            .where(
                RewardBudget.id == reservation.budget_id,
                RewardBudget.reserved_cents >= reservation.amount_cents,
            )
            .values(reserved_cents=RewardBudget.reserved_cents - reservation.amount_cents)
            .execution_options(synchronize_session=False)
        )
    db.flush()
    return entitlement


def list_diner_entitlements(db: Session, diner_id: str) -> list[dict]:
    expire_due_entitlements(db, diner_id=diner_id)
    rows = (
        db.query(RewardEntitlement, Restaurant, RewardCatalogItem)
        .join(Restaurant, Restaurant.id == RewardEntitlement.restaurant_id)
        .join(RewardCatalogItem, RewardCatalogItem.id == RewardEntitlement.catalog_item_id)
        .filter(RewardEntitlement.diner_id == diner_id)
        .order_by(RewardEntitlement.created_at.desc())
        .all()
    )
    out = []
    for ent, restaurant, item in rows:
        out.append({
            "id": ent.id,
            "restaurant_id": ent.restaurant_id,
            "restaurant_name": restaurant.name,
            "tier": ent.tier.value,
            "benefit_name": item.name,
            "benefit_description": item.description,
            "period": ent.period,
            "cost_cents": ent.cost_cents,
            "status": ent.status.value,
            "expires_at": ent.expires_at,
            "claimed_at": ent.claimed_at,
            "redeemed_at": ent.redeemed_at,
            "redemption_code": ent.redemption_code,
            "is_simulated": ent.is_simulated,
            "simulation_label": ent.simulation_label,
        })
    return out


def get_diner_loyalty_overview(db: Session, diner_id: str) -> dict:
    expire_due_entitlements(db, diner_id=diner_id)
    restaurants = db.query(Restaurant).filter(Restaurant.is_active == True).all()  # noqa: E712
    tiers = []
    for restaurant in restaurants:
        progress = compute_tier_progress(db, restaurant.id, diner_id)
        progress["restaurant_name"] = restaurant.name
        tiers.append(progress)
    return {
        "tiers": tiers,
        "entitlements": list_diner_entitlements(db, diner_id),
        "is_simulated": True,
        "simulation_label": settings.SIMULATION_LABEL,
    }


def update_reward_budget(db: Session, restaurant_id: str, approved_budget_cents: int) -> RewardBudget:
    if approved_budget_cents < 0:
        raise ValueError("approved_budget_cents cannot be negative")
    budget = db.query(RewardBudget).filter(RewardBudget.restaurant_id == restaurant_id).first()
    if budget is None:
        budget = RewardBudget(
            restaurant_id=restaurant_id,
            approved_budget_cents=approved_budget_cents,
            reserved_cents=0,
            consumed_cents=0,
            currency=settings.DEFAULT_CURRENCY,
            is_active=True,
            is_simulated=True,
        )
        db.add(budget)
    else:
        if approved_budget_cents < budget.reserved_cents + budget.consumed_cents:
            raise ValueError("Approved budget cannot be below already reserved + consumed reward cost")
        budget.approved_budget_cents = approved_budget_cents
    db.flush()
    return budget


def create_catalog_item(
    db: Session,
    restaurant_id: str,
    tier: str,
    name: str,
    description: str | None,
    cost_cents: int,
    stock_total: int = 0,
) -> RewardCatalogItem:
    if cost_cents <= 0:
        raise ValueError("cost_cents must be positive")
    if stock_total < 0:
        raise ValueError("stock_total cannot be negative")
    try:
        tier_enum = LoyaltyTier(tier)
    except ValueError:
        raise ValueError("Invalid loyalty tier")
    if tier_enum == LoyaltyTier.NEWCOMER:
        raise ValueError("Newcomer has no funded reward tier")
    item = RewardCatalogItem(
        restaurant_id=restaurant_id,
        tier=tier_enum,
        name=name,
        description=description,
        cost_cents=cost_cents,
        stock_total=stock_total,
        stock_remaining=stock_total,
        is_active=True,
        is_simulated=True,
        simulation_label=settings.SIMULATION_LABEL,
    )
    db.add(item)
    db.flush()
    return item


def set_catalog_item_active(
    db: Session, restaurant_id: str, item_id: str, is_active: bool
) -> RewardCatalogItem:
    item = db.get(RewardCatalogItem, item_id)
    if item is None or item.restaurant_id != restaurant_id:
        raise ValueError("Reward catalog item not found")
    item.is_active = bool(is_active)
    db.flush()
    return item


def merchant_reward_summary(db: Session, restaurant_id: str) -> dict:
    budget = db.query(RewardBudget).filter(RewardBudget.restaurant_id == restaurant_id).first()
    items = (
        db.query(RewardCatalogItem)
        .filter(RewardCatalogItem.restaurant_id == restaurant_id)
        .order_by(RewardCatalogItem.cost_cents.asc())
        .all()
    )
    entitlements = (
        db.query(RewardEntitlement)
        .filter(RewardEntitlement.restaurant_id == restaurant_id)
        .order_by(RewardEntitlement.created_at.desc())
        .all()
    )
    redemptions = (
        db.query(RewardRedemption)
        .filter(RewardRedemption.restaurant_id == restaurant_id)
        .order_by(RewardRedemption.created_at.desc())
        .all()
    )
    return {
        "budget": {
            "approved_budget_cents": budget.approved_budget_cents if budget else 0,
            "reserved_cents": budget.reserved_cents if budget else 0,
            "consumed_cents": budget.consumed_cents if budget else 0,
            "available_cents": (
                max(0, budget.approved_budget_cents - budget.reserved_cents - budget.consumed_cents)
                if budget else 0
            ),
            "is_active": budget.is_active if budget else False,
            "currency": budget.currency if budget else settings.DEFAULT_CURRENCY,
        },
        "catalog": [
            {
                "id": i.id,
                "tier": i.tier.value,
                "name": i.name,
                "description": i.description,
                "cost_cents": i.cost_cents,
                "stock_total": i.stock_total,
                "stock_remaining": i.stock_remaining,
                "is_active": i.is_active,
                "is_simulated": i.is_simulated,
                "simulation_label": i.simulation_label,
            }
            for i in items
        ],
        "counts": {
            "issued": sum(1 for e in entitlements if e.status == RewardEntitlementStatus.ISSUED),
            "claimed": sum(1 for e in entitlements if e.status == RewardEntitlementStatus.CLAIMED),
            "redeemed": sum(1 for e in entitlements if e.status == RewardEntitlementStatus.REDEEMED),
            "expired": sum(1 for e in entitlements if e.status == RewardEntitlementStatus.EXPIRED),
            "cancelled": sum(1 for e in entitlements if e.status == RewardEntitlementStatus.CANCELLED),
            "redemptions_recorded": len(redemptions),
        },
        "is_simulated": True,
        "simulation_label": settings.SIMULATION_LABEL,
    }
