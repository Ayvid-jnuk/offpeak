"""Server-side risk signals, versioned rules, explainable decisions and
reversible holds (F01/F02).

Design invariants:
- Signals always record rule code/version, source provenance, timestamps and
  canonical evidence.
- Scores are advisory and never alone trigger a hold, suspension, ban, fund
  seizure or any irreversible punishment.
- Only narrowly deterministic integrity rules may apply an explicitly
  reversible hold; a human review and appeal path remain available.
- Nothing here deletes or mutates financial/audit history.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date as date_type, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.foundation import BookingStatus, MerchantStaff, OfferBooking
from app.models.payment import PaymentIntent, Refund, RefundStatus, VerifiedPayment
from app.models.restaurant import Restaurant
from app.models.reward import RewardEntitlement, RewardRedemption
from app.models.risk import (
    CaseAction, CaseNotification, FraudSignal, RiskCase, RiskDecision, RiskHold,
    RiskHoldScope, RiskHoldStatus, RiskRuleVersion, RiskSeverity,
    RiskSignalStatus,
)
from app.models.transaction import Transaction
from app.models.user import User
from app.services import authz_service
from app.services.risk_rules import RULES, THREAT_REGISTER, RuleDefinition

try:
    KATHMANDU = ZoneInfo("Asia/Kathmandu")
except Exception:  # pragma: no cover
    KATHMANDU = timezone(timedelta(hours=5, minutes=45))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _local_date(dt: datetime | None) -> date_type:
    return _aware(dt).astimezone(KATHMANDU).date()


def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _parse_json(raw: str | None, default):
    try:
        return json.loads(raw) if raw else default
    except Exception:
        return default


def _ref(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


# ---------------------------------------------------------------------------
# Rule versions
# ---------------------------------------------------------------------------
def ensure_default_rules(db: Session) -> dict[tuple[str, str], RiskRuleVersion]:
    existing = {
        (r.rule_code, r.version): r
        for r in db.query(RiskRuleVersion).all()
    }
    changed = False
    for code, defn in RULES.items():
        key = (defn.rule_code, defn.version)
        if key in existing:
            continue
        row = RiskRuleVersion(
            rule_code=defn.rule_code,
            version=defn.version,
            name=defn.name,
            description=defn.description,
            threat_type=defn.threat_type,
            deterministic_guard=defn.deterministic_guard,
            default_severity=RiskSeverity(defn.default_severity),
            score=defn.score,
            config_json=_canonical(defn.config),
            is_active=True,
        )
        db.add(row)
        existing[key] = row
        changed = True
    if changed:
        db.flush()
    return existing


def active_rule_version(db: Session, rule_code: str) -> RiskRuleVersion:
    ensure_default_rules(db)
    row = (
        db.query(RiskRuleVersion)
        .filter(
            RiskRuleVersion.rule_code == rule_code,
            RiskRuleVersion.is_active == True,  # noqa: E712
        )
        .order_by(RiskRuleVersion.effective_from.desc(), RiskRuleVersion.created_at.desc())
        .first()
    )
    if row is None:
        raise ValueError(f"No active risk rule version for {rule_code}")
    return row


def list_rule_versions(db: Session, actor: User) -> list[RiskRuleVersion]:
    authz_service.ensure_permission(db, actor, "risk:read")
    ensure_default_rules(db)
    db.commit()
    return (
        db.query(RiskRuleVersion)
        .order_by(RiskRuleVersion.rule_code, RiskRuleVersion.effective_from.desc())
        .all()
    )


def create_rule_version(db: Session, actor: User, data: dict) -> RiskRuleVersion:
    authz_service.ensure_permission(db, actor, "risk:rules:manage")
    # Seed the built-in versions first so the first published override for a
    # built-in rule properly supersedes (and does not duplicate) the default.
    ensure_default_rules(db)
    rule_code = str(data.get("rule_code") or "").strip().upper()
    version = str(data.get("version") or "").strip()
    if not rule_code or len(rule_code) > 100:
        raise ValueError("rule_code is required (max 100 chars)")
    if not version or len(version) > 32:
        raise ValueError("version is required (max 32 chars)")
    exists = (
        db.query(RiskRuleVersion)
        .filter(RiskRuleVersion.rule_code == rule_code, RiskRuleVersion.version == version)
        .first()
    )
    if exists is not None:
        raise ValueError("This rule_code/version already exists; versions are immutable")
    score = data.get("score")
    if not isinstance(score, int) or score < 0 or score > 100:
        raise ValueError("score must be an integer between 0 and 100")
    try:
        severity = RiskSeverity(str(data.get("severity") or "LOW"))
    except ValueError as exc:
        raise ValueError("severity must be LOW, MEDIUM, HIGH or CRITICAL") from exc
    base = RULES.get(rule_code)
    threat_type = str(data.get("threat_type") or (base.threat_type if base else "CUSTOM").upper())
    config = data.get("config") or {}
    if not isinstance(config, dict):
        raise ValueError("config must be an object")
    # A newly published version supersedes the prior active version for the code.
    prior = (
        db.query(RiskRuleVersion)
        .filter(RiskRuleVersion.rule_code == rule_code, RiskRuleVersion.is_active == True)  # noqa: E712
        .all()
    )
    for row in prior:
        row.is_active = False
    new_row = RiskRuleVersion(
        rule_code=rule_code,
        version=version,
        name=str(data.get("name") or (base.name if base else rule_code)),
        description=str(data.get("description") or (base.description if base else "")),
        threat_type=threat_type,
        deterministic_guard=bool(data.get("deterministic_guard", base.deterministic_guard if base else False)),
        default_severity=severity,
        score=score,
        config_json=_canonical(config),
        is_active=True,
        created_by_user_id=actor.id,
    )
    db.add(new_row)
    db.flush()
    authz_service.record_audit(
        db,
        actor=actor,
        action="RISK_RULE_VERSION_CREATED",
        target_type="risk_rule_version",
        target_id=new_row.id,
        metadata={
            "rule_code": rule_code,
            "version": version,
            "superseded_versions": [r.version for r in prior],
            "score": score,
            "deterministic_guard": new_row.deterministic_guard,
        },
    )
    db.commit()
    db.refresh(new_row)
    return new_row


# ---------------------------------------------------------------------------
# Holds (reversible by design)
# ---------------------------------------------------------------------------
def is_target_held(
    db: Session,
    scope: str | RiskHoldScope,
    *,
    diner_id: str | None = None,
    restaurant_id: str | None = None,
) -> RiskHold | None:
    scope_enum = RiskHoldScope(scope) if isinstance(scope, str) else scope
    holds = (
        db.query(RiskHold)
        .filter(
            RiskHold.scope == scope_enum,
            RiskHold.status == RiskHoldStatus.ACTIVE,
        )
        .all()
    )
    now = _utcnow()
    for hold in holds:
        if hold.expires_at is not None and _aware(hold.expires_at) <= now:
            continue
        if hold.target_type == "DINER" and diner_id and hold.target_id == diner_id:
            return hold
        if hold.target_type == "RESTAURANT" and restaurant_id and hold.target_id == restaurant_id:
            return hold
    return None


def _apply_hold_core(
    db: Session,
    *,
    scope: str | RiskHoldScope,
    target_type: str,
    target_id: str,
    reason: str,
    actor: User | None = None,
    created_by_user_id: str | None = None,
    restaurant_id: str | None = None,
    case_id: str | None = None,
    signal_id: str | None = None,
    expires_at: datetime | None = None,
) -> tuple[RiskHold, bool]:
    try:
        scope_enum = RiskHoldScope(scope) if isinstance(scope, str) else scope
    except ValueError as exc:
        raise ValueError(
            "scope must be REWARD_EARNING, REWARD_REDEMPTION, PAYMENT_SETTLEMENT or OFFER_PUBLISHING"
        ) from exc
    target_type = target_type.upper()
    if target_type not in {"DINER", "RESTAURANT"}:
        raise ValueError("target_type must be DINER or RESTAURANT")
    if not reason or len(reason.strip()) < 3:
        raise ValueError("Hold reason is required")
    if target_type == "DINER":
        target = db.get(User, target_id)
    else:
        target = db.get(Restaurant, target_id)
    if target is None:
        raise ValueError("Hold target not found")
    if target_type == "RESTAURANT" and restaurant_id is not None and restaurant_id != target_id:
        raise ValueError("Hold restaurant scope mismatch")
    if target_type == "RESTAURANT" and restaurant_id is None:
        restaurant_id = target_id

    # Reuse an active hold instead of creating duplicate enforcement records.
    existing = is_target_held(
        db, scope_enum,
        diner_id=target_id if target_type == "DINER" else None,
        restaurant_id=target_id if target_type == "RESTAURANT" else None,
    )
    if existing is not None:
        return existing, False

    hold = RiskHold(
        hold_ref=_ref("HLD"),
        case_id=case_id,
        signal_id=signal_id,
        scope=scope_enum,
        target_type=target_type,
        target_id=target_id,
        restaurant_id=restaurant_id,
        reason=reason.strip(),
        status=RiskHoldStatus.ACTIVE,
        is_reversible=True,
        expires_at=expires_at,
        created_by_user_id=actor.id if actor else created_by_user_id,
    )
    db.add(hold)
    db.flush()
    if case_id:
        db.add(CaseAction(
            case_id=case_id,
            actor_user_id=actor.id if actor else None,
            actor_role=(authz_service.actor_principal_label(db, actor) if actor else "SYSTEM"),
            action="HOLD_APPLIED",
            notes=reason.strip(),
            created_at=_utcnow(),
            metadata_json=_canonical({
                "hold_id": hold.id,
                "scope": scope_enum.value,
                "target_type": target_type,
                "target_id": target_id,
                "reversible": True,
            }),
        ))
    authz_service.record_audit(
        db,
        actor=actor,
        actor_role=(
            authz_service.actor_principal_label(db, actor) if actor is not None else "SYSTEM"
        ),
        action="RISK_HOLD_APPLIED",
        target_type="risk_hold",
        target_id=hold.id,
        restaurant_id=restaurant_id,
        metadata={
            "scope": scope_enum.value,
            "target_type": target_type,
            "target_id": target_id,
            "reason": reason.strip(),
            "case_id": case_id,
            "signal_id": signal_id,
            "reversible": True,
        },
    )
    return hold, True


def apply_hold(
    db: Session,
    *,
    actor: User,
    scope: str,
    target_type: str,
    target_id: str,
    reason: str,
    restaurant_id: str | None = None,
    case_id: str | None = None,
    expires_at: datetime | None = None,
    commit: bool = True,
) -> RiskHold:
    authz_service.ensure_permission(db, actor, "holds:manage", restaurant_id)
    if case_id:
        case = db.get(RiskCase, case_id)
        if case is None:
            raise ValueError("Case not found")
        if restaurant_id and case.restaurant_id and case.restaurant_id != restaurant_id:
            raise PermissionError("Case belongs to another restaurant")
    hold, _created = _apply_hold_core(
        db,
        scope=scope,
        target_type=target_type,
        target_id=target_id,
        reason=reason,
        actor=actor,
        restaurant_id=restaurant_id,
        case_id=case_id,
        expires_at=expires_at,
    )
    if case_id and restaurant_id is None:
        case = db.get(RiskCase, case_id)
        if case is not None:
            hold.restaurant_id = case.restaurant_id
    if commit:
        db.commit()
        db.refresh(hold)
    return hold


def release_hold(
    db: Session,
    hold_id: str,
    actor: User,
    reason: str,
    *,
    restaurant_id: str | None = None,
    commit: bool = True,
) -> RiskHold:
    authz_service.ensure_permission(db, actor, "holds:manage", restaurant_id)
    hold = db.get(RiskHold, hold_id)
    if hold is None:
        raise ValueError("Hold not found")
    if restaurant_id is not None and hold.restaurant_id is not None and hold.restaurant_id != restaurant_id:
        raise PermissionError("Hold belongs to another restaurant")
    if hold.status != RiskHoldStatus.ACTIVE:
        raise ValueError("Hold is already released")
    if not reason or len(reason.strip()) < 3:
        raise ValueError("Release reason is required")
    hold.status = RiskHoldStatus.RELEASED
    hold.released_by_user_id = actor.id
    hold.released_at = _utcnow()
    hold.release_reason = reason.strip()
    db.flush()
    if hold.case_id:
        db.add(CaseAction(
            case_id=hold.case_id,
            actor_user_id=actor.id,
            actor_role=authz_service.actor_principal_label(db, actor),
            action="HOLD_RELEASED",
            notes=reason.strip(),
            created_at=_utcnow(),
            metadata_json=_canonical({
                "hold_id": hold.id,
                "scope": hold.scope.value,
                "target_type": hold.target_type,
                "target_id": hold.target_id,
                "reversible": True,
            }),
        ))
    authz_service.record_audit(
        db,
        actor=actor,
        action="RISK_HOLD_RELEASED",
        target_type="risk_hold",
        target_id=hold.id,
        restaurant_id=hold.restaurant_id,
        metadata={"scope": hold.scope.value, "reason": reason.strip(), "case_id": hold.case_id},
    )
    if commit:
        db.commit()
        db.refresh(hold)
    return hold


# ---------------------------------------------------------------------------
# Signals and explainable decisions
# ---------------------------------------------------------------------------
def _create_decision_for_signal(
    db: Session, signal: FraudSignal, rule_row: RiskRuleVersion
) -> RiskDecision:
    config = _parse_json(rule_row.config_json, {})
    hold_scope = config.get("reversible_hold_scope") if rule_row.deterministic_guard else None
    applied_action = "NONE"
    recommendation = "MANUAL_REVIEW"
    rationale_parts = [
        f"Rule {rule_row.rule_code} v{rule_row.version} matched with score {signal.score}.",
    ]
    if signal.deterministic_guard:
        rationale_parts.append("Deterministic integrity guard triggered.")
    else:
        rationale_parts.append("Advisory signal only; no enforcement applied from score.")
    if hold_scope and (signal.restaurant_id or signal.diner_id):
        if hold_scope in ("PAYMENT_SETTLEMENT", "OFFER_PUBLISHING") or not signal.diner_id:
            target_type = "RESTAURANT" if signal.restaurant_id else "DINER"
            target_id = signal.restaurant_id or signal.diner_id
        else:
            target_type = "DINER"
            target_id = signal.diner_id
        try:
            _hold, created = _apply_hold_core(
                db,
                scope=hold_scope,
                target_type=target_type,
                target_id=target_id,
                reason=(
                    f"Reversible hold from deterministic integrity rule {rule_row.rule_code} "
                    f"v{rule_row.version}; human review required."
                ),
                restaurant_id=signal.restaurant_id,
                signal_id=signal.id,
            )
            applied_action = "REVERSIBLE_HOLD" if created else "REVERSIBLE_HOLD_EXISTING"
            recommendation = "APPLY_REVERSIBLE_HOLD"
            rationale_parts.append(
                f"Reversible {hold_scope} hold applied; no irreversible punishment and release/review available."
            )
        except Exception as exc:  # fail safe: never punish if hold cannot be recorded
            rationale_parts.append(f"Reversible hold could not be applied: {type(exc).__name__}.")
    else:
        rationale_parts.append("Human review required before any action; no automatic punishment.")

    decision = RiskDecision(
        decision_ref=_ref("RD"),
        subject_type="RESTAURANT" if signal.restaurant_id else ("DINER" if signal.diner_id else "SYSTEM"),
        subject_id=signal.restaurant_id or signal.diner_id or signal.source_id,
        restaurant_id=signal.restaurant_id,
        diner_id=signal.diner_id,
        risk_score=signal.score,
        signal_ids_json=_canonical([signal.id]),
        rule_versions_json=_canonical([
            {"rule_code": rule_row.rule_code, "version": rule_row.version, "rule_version_id": rule_row.id}
        ]),
        recommendation=recommendation,
        applied_action=applied_action,
        rationale=" ".join(rationale_parts),
        is_advisory=(applied_action == "NONE"),
        requires_human_review=True,
        decided_by_user_id=None,
    )
    db.add(decision)
    db.flush()
    return decision


def record_signal(
    db: Session,
    *,
    rule_code: str,
    source_type: str,
    source_id: str,
    evidence: dict,
    actor_user_id: str | None = None,
    restaurant_id: str | None = None,
    diner_id: str | None = None,
    dedupe: bool = False,
    commit: bool = False,
) -> tuple[FraudSignal, RiskDecision | None, bool]:
    if rule_code not in RULES and db.query(RiskRuleVersion).filter(RiskRuleVersion.rule_code == rule_code).first() is None:
        raise ValueError(f"Unknown risk rule code: {rule_code}")
    rule_row = active_rule_version(db, rule_code)
    config = _parse_json(rule_row.config_json, {})
    if dedupe or config.get("dedupe"):
        existing = (
            db.query(FraudSignal)
            .filter(
                FraudSignal.rule_code == rule_code,
                FraudSignal.source_type == source_type,
                FraudSignal.source_id == str(source_id),
            )
            .first()
        )
        if existing is not None:
            return existing, None, False

    now = _utcnow()
    score = max(0, min(100, int(rule_row.score)))
    provenance = {
        "rule_code": rule_row.rule_code,
        "rule_version": rule_row.version,
        "rule_version_id": rule_row.id,
        "rule_config": config,
        "deterministic_guard": rule_row.deterministic_guard,
        "evaluated_at": now.isoformat(),
        "source": "SERVER_RISK_ENGINE",
        "source_type": source_type,
        "source_id": str(source_id),
        "server_generated": True,
    }
    signal = FraudSignal(
        signal_ref=_ref("FS"),
        rule_code=rule_row.rule_code,
        rule_version=rule_row.version,
        rule_version_id=rule_row.id,
        threat_type=rule_row.threat_type,
        severity=rule_row.default_severity,
        score=score,
        status=RiskSignalStatus.OPEN,
        deterministic_guard=rule_row.deterministic_guard,
        restaurant_id=restaurant_id,
        diner_id=diner_id,
        actor_user_id=actor_user_id,
        source_type=source_type,
        source_id=str(source_id),
        evidence_json=_canonical(evidence),
        provenance_json=_canonical(provenance),
        detected_at=now,
    )
    db.add(signal)
    db.flush()
    authz_service.record_audit(
        db,
        actor=None,
        actor_role="SYSTEM",
        action="RISK_SIGNAL_CREATED",
        target_type="fraud_signal",
        target_id=signal.id,
        restaurant_id=restaurant_id,
        metadata={
            "rule_code": signal.rule_code,
            "rule_version": signal.rule_version,
            "score": signal.score,
            "source_type": source_type,
            "source_id": str(source_id),
            "deterministic_guard": signal.deterministic_guard,
            "advisory_only": not signal.deterministic_guard,
        },
    )
    decision = _create_decision_for_signal(db, signal, rule_row)
    if commit:
        db.commit()
        db.refresh(signal)
    return signal, decision, True


def record_attempt_signal(
    db: Session,
    *,
    rule_code: str,
    actor: User | None = None,
    restaurant_id: str | None,
    source_type: str,
    source_id: str,
    evidence: dict,
    diner_id: str | None = None,
    commit: bool = True,
) -> FraudSignal:
    signal, _decision, _created = record_signal(
        db,
        rule_code=rule_code,
        source_type=source_type,
        source_id=source_id,
        evidence=evidence,
        actor_user_id=actor.id if actor is not None else None,
        restaurant_id=restaurant_id,
        diner_id=diner_id,
        dedupe=True,
    )
    authz_service.record_audit(
        db,
        actor=actor,
        action="RISK_SIGNAL_RECORDED",
        target_type="fraud_signal",
        target_id=signal.id,
        restaurant_id=restaurant_id,
        metadata={
            "rule_code": signal.rule_code,
            "rule_version": signal.rule_version,
            "score": signal.score,
            "source_type": source_type,
            "source_id": str(source_id),
            "advisory_only": not signal.deterministic_guard,
        },
    )
    if commit:
        db.commit()
        db.refresh(signal)
    return signal


def review_signal(
    db: Session, signal_id: str, actor: User, status: str, notes: str | None = None
) -> FraudSignal:
    authz_service.ensure_permission(db, actor, "risk:manage")
    signal = db.get(FraudSignal, signal_id)
    if signal is None:
        raise ValueError("Risk signal not found")
    try:
        new_status = RiskSignalStatus(status)
    except ValueError as exc:
        raise ValueError("status must be REVIEWED, DISMISSED, ESCALATED or CASE_LINKED") from exc
    if new_status == RiskSignalStatus.OPEN:
        raise ValueError("Reviewed signal cannot be moved back to OPEN silently")
    before = signal.status.value
    signal.status = new_status
    signal.reviewed_by_user_id = actor.id
    signal.reviewed_at = _utcnow()
    signal.review_notes = notes
    authz_service.record_audit(
        db,
        actor=actor,
        action="RISK_SIGNAL_REVIEWED",
        target_type="fraud_signal",
        target_id=signal.id,
        restaurant_id=signal.restaurant_id,
        metadata={"before": before, "after": new_status.value, "notes": notes},
    )
    db.commit()
    db.refresh(signal)
    return signal


# ---------------------------------------------------------------------------
# Real-time risk evaluation hooks (advisory; never irreversible)
# ---------------------------------------------------------------------------
def evaluate_payment_event(
    db: Session,
    *,
    verified: VerifiedPayment,
    intent: PaymentIntent,
    transaction: Transaction | None,
    entitlement: RewardEntitlement | None = None,
) -> list[FraudSignal]:
    ensure_default_rules(db)
    signals: list[FraudSignal] = []
    at = _aware(verified.verified_at)
    day = _local_date(at)

    same_restaurant_payments = (
        db.query(VerifiedPayment)
        .filter(
            VerifiedPayment.restaurant_id == verified.restaurant_id,
            VerifiedPayment.diner_id == verified.diner_id,
        )
        .all()
    )
    same_day = [
        p for p in same_restaurant_payments
        if _local_date(p.verified_at) == day
    ]
    min_split = int(_parse_json(active_rule_version(db, "SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY").config_json, {}).get("min_payments", 2))
    if len(same_day) >= min_split:
        sig, _, created = record_signal(
            db,
            rule_code="SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY",
            source_type="verified_payment_group",
            source_id=f"split:{verified.restaurant_id}:{verified.diner_id}:{day.isoformat()}",
            evidence={
                "restaurant_id": verified.restaurant_id,
                "diner_id": verified.diner_id,
                "local_date": day.isoformat(),
                "payment_count": len(same_day),
                "verified_payment_ids": [p.id for p in same_day],
                "qualification_dedupe_note": "Only one qualifying visit per day is counted.",
            },
            restaurant_id=verified.restaurant_id,
            diner_id=verified.diner_id,
            dedupe=True,
        )
        if created:
            signals.append(sig)

    rule_small = active_rule_version(db, "COLLUSION_REPEATED_SMALL_BILLS")
    cfg_small = _parse_json(rule_small.config_json, {})
    window_hours = int(cfg_small.get("window_hours", 24))
    min_small = int(cfg_small.get("min_payments", 3))
    small_cap = int(cfg_small.get("small_bill_cents", 50000))
    start = at - timedelta(hours=window_hours)
    recent_small = [
        p for p in same_restaurant_payments
        if start <= _aware(p.verified_at) <= at and p.amount_cents <= small_cap
    ]
    if len(recent_small) >= min_small:
        sig, _, created = record_signal(
            db,
            rule_code="COLLUSION_REPEATED_SMALL_BILLS",
            source_type="verified_payment_group",
            source_id=f"small:{verified.restaurant_id}:{verified.diner_id}:{day.isoformat()}",
            evidence={
                "restaurant_id": verified.restaurant_id,
                "diner_id": verified.diner_id,
                "window_hours": window_hours,
                "small_bill_cents_threshold": small_cap,
                "payment_count": len(recent_small),
                "verified_payment_ids": [p.id for p in recent_small],
            },
            restaurant_id=verified.restaurant_id,
            diner_id=verified.diner_id,
            dedupe=True,
        )
        if created:
            signals.append(sig)

    diner = db.get(User, verified.diner_id)
    restaurant = db.get(Restaurant, verified.restaurant_id)
    if restaurant is not None and restaurant.owner_user_id == verified.diner_id:
        sig, _, created = record_signal(
            db,
            rule_code="FAKE_SALE_SELF_PAYMENT",
            source_type="verified_payment",
            source_id=verified.id,
            evidence={
                "verified_payment_id": verified.id,
                "restaurant_id": verified.restaurant_id,
                "diner_id": verified.diner_id,
                "reason": "Diner is the restaurant owner; self-payment is not eligible for rewards.",
            },
            restaurant_id=verified.restaurant_id,
            diner_id=verified.diner_id,
            dedupe=True,
        )
        if created:
            signals.append(sig)
    if diner and restaurant:
        matched_fields = []
        if diner.phone_number and restaurant.phone and diner.phone_number.strip().lower() == restaurant.phone.strip().lower():
            matched_fields.append("phone")
        if diner.email and restaurant.email and diner.email.strip().lower() == restaurant.email.strip().lower():
            matched_fields.append("email")
        if matched_fields:
            sig, _, created = record_signal(
                db,
                rule_code="COLLUSION_LINKED_IDENTITY",
                source_type="verified_payment",
                source_id=verified.id,
                evidence={
                    "restaurant_id": verified.restaurant_id,
                    "diner_id": verified.diner_id,
                    "matched_contact_fields": matched_fields,
                    "note": "Contact fields matched; human review required, not proof of collusion.",
                },
                restaurant_id=verified.restaurant_id,
                diner_id=verified.diner_id,
                dedupe=True,
            )
            if created:
                signals.append(sig)
    return signals


def evaluate_refund_event(
    db: Session,
    *,
    refund: Refund,
    intent: PaymentIntent,
    verified: VerifiedPayment,
    transaction: Transaction | None,
) -> list[FraudSignal]:
    ensure_default_rules(db)
    signals: list[FraudSignal] = []
    now = _aware(refund.created_at) if refund.created_at else _utcnow()
    day = _local_date(now)

    # Refund cluster for same restaurant/diner in window.
    rule_cluster = active_rule_version(db, "SUSPICIOUS_REFUND_CLUSTER")
    cfg_cluster = _parse_json(rule_cluster.config_json, {})
    min_refunds = int(cfg_cluster.get("min_refunds", 2))
    window_hours = int(cfg_cluster.get("window_hours", 24))
    intent_ids = [
        row[0] for row in db.query(PaymentIntent.id).filter(
            PaymentIntent.restaurant_id == intent.restaurant_id,
            PaymentIntent.diner_id == intent.diner_id,
        ).all()
    ]
    refunds = []
    if intent_ids:
        refunds = (
            db.query(Refund)
            .filter(
                Refund.payment_intent_id.in_(intent_ids),
                Refund.status == RefundStatus.COMPLETED,
            )
            .all()
        )
    recent = [
        r for r in refunds
        if _aware(r.created_at or now) >= now - timedelta(hours=window_hours)
        and _aware(r.created_at or now) <= now
    ]
    if len(recent) >= min_refunds:
        sig, _, created = record_signal(
            db,
            rule_code="SUSPICIOUS_REFUND_CLUSTER",
            source_type="refund_group",
            source_id=f"refund_cluster:{intent.restaurant_id}:{verified.diner_id}:{day.isoformat()}",
            evidence={
                "restaurant_id": intent.restaurant_id,
                "diner_id": verified.diner_id,
                "window_hours": window_hours,
                "refund_count": len(recent),
                "refund_ids": [r.id for r in recent],
                "total_refunded_cents": sum(r.amount_cents for r in recent),
            },
            restaurant_id=intent.restaurant_id,
            diner_id=verified.diner_id,
            dedupe=True,
        )
        if created:
            signals.append(sig)

    # Refund after a reward redemption at the same restaurant.
    redemptions = (
        db.query(RewardRedemption)
        .filter(
            RewardRedemption.restaurant_id == intent.restaurant_id,
            RewardRedemption.diner_id == verified.diner_id,
        )
        .all()
    )
    if redemptions:
        sig, _, created = record_signal(
            db,
            rule_code="SUSPICIOUS_REFUND_AFTER_REWARD_REDEMPTION",
            source_type="simulated_refund",
            source_id=refund.id,
            evidence={
                "restaurant_id": intent.restaurant_id,
                "diner_id": verified.diner_id,
                "refund_id": refund.id,
                "refund_amount_cents": refund.amount_cents,
                "reward_redemption_ids": [r.id for r in redemptions],
                "note": "Advisory only; reward/financial history is not altered automatically.",
            },
            restaurant_id=intent.restaurant_id,
            diner_id=verified.diner_id,
            dedupe=True,
        )
        if created:
            signals.append(sig)

    # Refund ratio for the restaurant.
    rule_ratio = active_rule_version(db, "SUSPICIOUS_REFUND_RATIO")
    cfg_ratio = _parse_json(rule_ratio.config_json, {})
    min_collected = int(cfg_ratio.get("min_collected_cents", 1))
    ratio_percent = int(cfg_ratio.get("ratio_percent", 50))
    restaurant_intent_ids = [
        row[0] for row in db.query(PaymentIntent.id).filter(
            PaymentIntent.restaurant_id == intent.restaurant_id
        ).all()
    ]
    collected = 0
    if restaurant_intent_ids:
        vp_rows = (
            db.query(VerifiedPayment)
            .filter(VerifiedPayment.payment_intent_id.in_(restaurant_intent_ids))
            .all()
        )
        collected = sum(v.amount_cents for v in vp_rows)
        refunded_total = sum(
            r.amount_cents
            for r in db.query(Refund).filter(
                Refund.payment_intent_id.in_(restaurant_intent_ids),
                Refund.status == RefundStatus.COMPLETED,
            ).all()
        )
        if collected >= min_collected and refunded_total * 100 >= collected * ratio_percent:
            sig, _, created = record_signal(
                db,
                rule_code="SUSPICIOUS_REFUND_RATIO",
                source_type="restaurant_refund_ratio",
                source_id=f"refund_ratio:{intent.restaurant_id}",
                evidence={
                    "restaurant_id": intent.restaurant_id,
                    "collected_cents": collected,
                    "refunded_cents": refunded_total,
                    "threshold_ratio_percent": ratio_percent,
                },
                restaurant_id=intent.restaurant_id,
                diner_id=None,
                dedupe=True,
            )
            if created:
                signals.append(sig)
    return signals


def evaluate_reward_redemption(
    db: Session, *, entitlement: RewardEntitlement, actor: User | None = None
) -> list[FraudSignal]:
    ensure_default_rules(db)
    signals: list[FraudSignal] = []
    if entitlement.redeemed_at is None:
        return signals
    day = _local_date(entitlement.redeemed_at)
    redemptions = (
        db.query(RewardRedemption)
        .filter(
            RewardRedemption.restaurant_id == entitlement.restaurant_id,
            RewardRedemption.diner_id == entitlement.diner_id,
        )
        .all()
    )
    same_day = [r for r in redemptions if _local_date(r.redeemed_at) == day]
    rule = active_rule_version(db, "REWARD_REDEMPTION_VELOCITY")
    min_redemptions = int(_parse_json(rule.config_json, {}).get("min_redemptions", 2))
    if len(same_day) >= min_redemptions:
        sig, _, created = record_signal(
            db,
            rule_code="REWARD_REDEMPTION_VELOCITY",
            source_type="reward_redemption_group",
            source_id=f"rewardvel:{entitlement.restaurant_id}:{entitlement.diner_id}:{day.isoformat()}",
            evidence={
                "restaurant_id": entitlement.restaurant_id,
                "diner_id": entitlement.diner_id,
                "local_date": day.isoformat(),
                "redemption_count": len(same_day),
                "reward_redemption_ids": [r.id for r in same_day],
            },
            restaurant_id=entitlement.restaurant_id,
            diner_id=entitlement.diner_id,
            actor_user_id=actor.id if actor else None,
            dedupe=True,
        )
        if created:
            signals.append(sig)
    return signals


def record_provider_event_replay(
    db: Session, payload: dict, intent: PaymentIntent
) -> FraudSignal:
    sig, _, _ = record_signal(
        db,
        rule_code="PROVIDER_EVENT_REPLAY",
        source_type="provider_event",
        source_id=str(payload.get("provider_event_id") or ""),
        evidence={
            "provider": payload.get("provider"),
            "provider_event_id": payload.get("provider_event_id"),
            "provider_intent_ref": payload.get("provider_intent_ref"),
            "intent_id": intent.id,
            "note": "Duplicate signed simulated provider event safely deduplicated.",
        },
        restaurant_id=intent.restaurant_id,
        diner_id=intent.diner_id,
        actor_user_id=intent.diner_id,
        dedupe=True,
    )
    return sig


def evaluate_complaint_signal(
    db: Session, *, complaint, risk_case: RiskCase
) -> FraudSignal | None:
    category = complaint.category.value if hasattr(complaint.category, "value") else str(complaint.category)
    if category not in {"BYPASS", "UNHONOURED_OFFER"}:
        return None
    ensure_default_rules(db)
    sig, _, created = record_signal(
        db,
        rule_code="OFF_PLATFORM_BYPASS_COMPLAINT",
        source_type="customer_complaint",
        source_id=complaint.id,
        evidence={
            "case_id": risk_case.id,
            "case_ref": risk_case.case_ref,
            "category": category,
            "restaurant_id": complaint.restaurant_id,
            "complainant_user_id": complaint.complainant_user_id,
            "note": "Complaint allegation only; not proof of bypass. Human investigation required.",
        },
        restaurant_id=complaint.restaurant_id,
        diner_id=complaint.complainant_user_id,
        actor_user_id=complaint.complainant_user_id,
        dedupe=True,
    )
    return sig if created else None


# ---------------------------------------------------------------------------
# Deterministic admin integrity scan (F01)
# ---------------------------------------------------------------------------
def run_integrity_scan(db: Session, actor: User) -> dict:
    authz_service.ensure_permission(db, actor, "risk:manage")
    ensure_default_rules(db)
    created_ids: list[str] = []
    checked: dict[str, int] = {}

    def _emit(rule_code: str, source_type: str, source_id: str, evidence: dict,
              *, restaurant_id=None, diner_id=None):
        sig, decision, created = record_signal(
            db,
            rule_code=rule_code,
            source_type=source_type,
            source_id=source_id,
            evidence=evidence,
            restaurant_id=restaurant_id,
            diner_id=diner_id,
            dedupe=True,
        )
        if created:
            created_ids.append(sig.id)
        return sig

    # 1. Duplicate transaction rows for the same verified payment.
    dup_txns = (
        db.query(Transaction.verified_payment_id, func.count(Transaction.id))
        .filter(Transaction.verified_payment_id.isnot(None))
        .group_by(Transaction.verified_payment_id)
        .having(func.count(Transaction.id) > 1)
        .all()
    )
    checked["duplicate_transactions"] = len(dup_txns)
    for vp_id, count in dup_txns:
        vp = db.get(VerifiedPayment, vp_id)
        tids = [
            t.id for t in db.query(Transaction).filter(Transaction.verified_payment_id == vp_id).all()
        ]
        _emit(
            "DUPLICATE_TRANSACTION_RECORD",
            "integrity_scan",
            f"dup-txn:{vp_id}",
            {"verified_payment_id": vp_id, "transaction_count": count, "transaction_ids": tids},
            restaurant_id=vp.restaurant_id if vp else None,
            diner_id=vp.diner_id if vp else None,
        )

    # 2. Self-payment historical scan.
    self_pay = []
    for vp in db.query(VerifiedPayment).all():
        restaurant = db.get(Restaurant, vp.restaurant_id)
        if restaurant and restaurant.owner_user_id == vp.diner_id:
            self_pay.append(vp)
            _emit(
                "FAKE_SALE_SELF_PAYMENT",
                "integrity_scan",
                f"self-pay:{vp.id}",
                {"verified_payment_id": vp.id, "restaurant_id": vp.restaurant_id, "diner_id": vp.diner_id},
                restaurant_id=vp.restaurant_id,
                diner_id=vp.diner_id,
            )
    checked["self_payments"] = len(self_pay)

    # 3. Split-bill and repeated-small-bill scans across historical payments.
    all_vps = db.query(VerifiedPayment).order_by(VerifiedPayment.verified_at.asc()).all()
    by_pair: dict[tuple[str, str], list[VerifiedPayment]] = {}
    for vp in all_vps:
        by_pair.setdefault((vp.restaurant_id, vp.diner_id), []).append(vp)
        diner = db.get(User, vp.diner_id)
        restaurant = db.get(Restaurant, vp.restaurant_id)
        if diner and restaurant:
            matched = []
            if diner.phone_number and restaurant.phone and diner.phone_number.strip().lower() == restaurant.phone.strip().lower():
                matched.append("phone")
            if diner.email and restaurant.email and diner.email.strip().lower() == restaurant.email.strip().lower():
                matched.append("email")
            if matched:
                _emit(
                    "COLLUSION_LINKED_IDENTITY",
                    "verified_payment",
                    vp.id,
                    {
                        "restaurant_id": vp.restaurant_id,
                        "diner_id": vp.diner_id,
                        "matched_contact_fields": matched,
                    },
                    restaurant_id=vp.restaurant_id,
                    diner_id=vp.diner_id,
                )

    split_groups = 0
    small_groups = 0
    rule_split = active_rule_version(db, "SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY")
    min_split = int(_parse_json(rule_split.config_json, {}).get("min_payments", 2))
    rule_small = active_rule_version(db, "COLLUSION_REPEATED_SMALL_BILLS")
    cfg_small = _parse_json(rule_small.config_json, {})
    small_cap = int(cfg_small.get("small_bill_cents", 50000))
    small_min = int(cfg_small.get("min_payments", 3))
    small_window_h = int(cfg_small.get("window_hours", 24))
    for (restaurant_id, diner_id), payments in by_pair.items():
        by_day: dict[date_type, list[VerifiedPayment]] = {}
        for p in payments:
            by_day.setdefault(_local_date(p.verified_at), []).append(p)
        for day, day_payments in by_day.items():
            if len(day_payments) >= min_split:
                split_groups += 1
                _emit(
                    "SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY",
                    "verified_payment_group",
                    f"split:{restaurant_id}:{diner_id}:{day.isoformat()}",
                    {
                        "restaurant_id": restaurant_id,
                        "diner_id": diner_id,
                        "local_date": day.isoformat(),
                        "payment_count": len(day_payments),
                        "verified_payment_ids": [p.id for p in day_payments],
                    },
                    restaurant_id=restaurant_id,
                    diner_id=diner_id,
                )
        for idx, anchor in enumerate(payments):
            anchor_at = _aware(anchor.verified_at)
            window = [
                p for p in payments
                if anchor_at - timedelta(hours=small_window_h) <= _aware(p.verified_at) <= anchor_at
                and p.amount_cents <= small_cap
            ]
            if len(window) >= small_min:
                small_groups += 1
                day = _local_date(anchor.verified_at)
                _emit(
                    "COLLUSION_REPEATED_SMALL_BILLS",
                    "verified_payment_group",
                    f"small:{restaurant_id}:{diner_id}:{day.isoformat()}",
                    {
                        "restaurant_id": restaurant_id,
                        "diner_id": diner_id,
                        "window_hours": small_window_h,
                        "payment_count": len(window),
                        "verified_payment_ids": [p.id for p in window],
                    },
                    restaurant_id=restaurant_id,
                    diner_id=diner_id,
                )
                break
    checked["split_bill_groups"] = split_groups
    checked["repeated_small_bill_groups"] = small_groups

    # 4. Fake booking validations: validator must be owner or active staff.
    fake_validations = 0
    validated = (
        db.query(OfferBooking)
        .filter(OfferBooking.status == BookingStatus.VALIDATED)
        .all()
    )
    for booking in validated:
        validator_id = booking.validated_by_user_id
        if validator_id is None:
            valid_scope = False
        else:
            restaurant = db.get(Restaurant, booking.restaurant_id)
            if restaurant and restaurant.owner_user_id == validator_id:
                valid_scope = True
            else:
                membership = (
                    db.query(MerchantStaff)
                    .filter(
                        MerchantStaff.user_id == validator_id,
                        MerchantStaff.restaurant_id == booking.restaurant_id,
                        MerchantStaff.is_active == True,  # noqa: E712
                    )
                    .first()
                )
                valid_scope = membership is not None
        if not valid_scope:
            fake_validations += 1
            _emit(
                "FAKE_BOOKING_VALIDATION",
                "integrity_scan",
                f"fake-booking:{booking.id}",
                {
                    "booking_id": booking.id,
                    "booking_ref": booking.booking_ref,
                    "restaurant_id": booking.restaurant_id,
                    "validated_by_user_id": validator_id,
                    "reason": "Validator is not the restaurant owner or active scoped staff.",
                },
                restaurant_id=booking.restaurant_id,
                diner_id=booking.diner_id,
            )
    checked["fake_booking_validations"] = fake_validations

    # 5. Refund cluster / ratio / after-reward-redemption historical scan.
    refunds = db.query(Refund).filter(Refund.status == RefundStatus.COMPLETED).all()
    refund_groups: dict[tuple[str, str, date_type], list[Refund]] = {}
    for refund in refunds:
        intent = db.get(PaymentIntent, refund.payment_intent_id)
        if not intent:
            continue
        key = (intent.restaurant_id, intent.diner_id, _local_date(refund.created_at))
        refund_groups.setdefault(key, []).append(refund)
    cluster_count = 0
    for (restaurant_id, diner_id, day), group in refund_groups.items():
        if len(group) >= 2:
            cluster_count += 1
            _emit(
                "SUSPICIOUS_REFUND_CLUSTER",
                "refund_group",
                f"refund_cluster:{restaurant_id}:{diner_id}:{day.isoformat()}",
                {
                    "restaurant_id": restaurant_id,
                    "diner_id": diner_id,
                    "local_date": day.isoformat(),
                    "refund_count": len(group),
                    "refund_ids": [r.id for r in group],
                },
                restaurant_id=restaurant_id,
                diner_id=diner_id,
            )
        redemptions = (
            db.query(RewardRedemption)
            .filter(
                RewardRedemption.restaurant_id == restaurant_id,
                RewardRedemption.diner_id == diner_id,
            )
            .all()
        )
        if redemptions:
            for refund in group:
                _emit(
                    "SUSPICIOUS_REFUND_AFTER_REWARD_REDEMPTION",
                    "simulated_refund",
                    refund.id,
                    {
                        "restaurant_id": restaurant_id,
                        "diner_id": diner_id,
                        "refund_id": refund.id,
                        "reward_redemption_ids": [r.id for r in redemptions],
                    },
                    restaurant_id=restaurant_id,
                    diner_id=diner_id,
                )
    checked["refund_clusters"] = cluster_count

    ratio_groups = 0
    for restaurant in db.query(Restaurant).all():
        vps = db.query(VerifiedPayment).filter(VerifiedPayment.restaurant_id == restaurant.id).all()
        collected = sum(v.amount_cents for v in vps)
        if collected <= 0:
            continue
        intent_ids = [
            r[0] for r in db.query(PaymentIntent.id).filter(PaymentIntent.restaurant_id == restaurant.id).all()
        ]
        refunded = 0
        if intent_ids:
            refunded = sum(
                r.amount_cents for r in db.query(Refund).filter(
                    Refund.payment_intent_id.in_(intent_ids),
                    Refund.status == RefundStatus.COMPLETED,
                ).all()
            )
        if refunded * 100 >= collected * 50:
            ratio_groups += 1
            _emit(
                "SUSPICIOUS_REFUND_RATIO",
                "restaurant_refund_ratio",
                f"refund_ratio:{restaurant.id}",
                {"restaurant_id": restaurant.id, "collected_cents": collected, "refunded_cents": refunded},
                restaurant_id=restaurant.id,
            )
    checked["refund_ratio_flags"] = ratio_groups

    # 6. Reward redemption velocity scan.
    reward_groups: dict[tuple[str, str, date_type], list[RewardRedemption]] = {}
    for red in db.query(RewardRedemption).all():
        key = (red.restaurant_id, red.diner_id, _local_date(red.redeemed_at))
        reward_groups.setdefault(key, []).append(red)
    reward_flags = 0
    for (restaurant_id, diner_id, day), group in reward_groups.items():
        if len(group) >= 2:
            reward_flags += 1
            _emit(
                "REWARD_REDEMPTION_VELOCITY",
                "reward_redemption_group",
                f"rewardvel:{restaurant_id}:{diner_id}:{day.isoformat()}",
                {
                    "restaurant_id": restaurant_id,
                    "diner_id": diner_id,
                    "local_date": day.isoformat(),
                    "redemption_count": len(group),
                    "reward_redemption_ids": [r.id for r in group],
                },
                restaurant_id=restaurant_id,
                diner_id=diner_id,
            )
    checked["reward_redemption_velocity"] = reward_flags

    authz_service.record_audit(
        db,
        actor=actor,
        action="INTEGRITY_SCAN_RUN",
        target_type="risk_engine",
        target_id="integrity_scan",
        metadata={"checked": checked, "signals_created": len(created_ids), "advisory_policy": "no_score_only_punishment"},
    )
    db.commit()
    signals = [db.get(FraudSignal, sid) for sid in created_ids]
    return {
        "scanned_at": _utcnow().isoformat(),
        "checked": checked,
        "signals_created": len(created_ids),
        "signal_ids": created_ids,
        "is_advisory_except_reversible_guards": True,
        "note": "Scores are advisory. Only deterministic rules may apply reversible holds; no irreversible punishment is automated.",
        "signals": [serialize_signal(s) for s in signals if s is not None],
    }


# ---------------------------------------------------------------------------
# Serialization and read helpers
# ---------------------------------------------------------------------------
def threat_register_payload() -> dict:
    return {
        "version": "1.0.0",
        "note": (
            "Threat-informed risk budget. No perfect fraud guarantee; risk scores are advisory "
            "except narrow deterministic, reversible integrity guards. No score-only punishment."
        ),
        "threats": THREAT_REGISTER,
    }


def serialize_rule_version(row: RiskRuleVersion) -> dict:
    return {
        "id": row.id,
        "rule_code": row.rule_code,
        "version": row.version,
        "name": row.name,
        "description": row.description,
        "threat_type": row.threat_type,
        "deterministic_guard": row.deterministic_guard,
        "default_severity": row.default_severity.value,
        "score": row.score,
        "config": _parse_json(row.config_json, {}),
        "is_active": row.is_active,
        "effective_from": row.effective_from,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
    }


def serialize_signal(sig: FraudSignal) -> dict:
    return {
        "id": sig.id,
        "signal_ref": sig.signal_ref,
        "rule_code": sig.rule_code,
        "rule_version": sig.rule_version,
        "rule_version_id": sig.rule_version_id,
        "threat_type": sig.threat_type,
        "severity": sig.severity.value,
        "score": sig.score,
        "status": sig.status.value,
        "deterministic_guard": sig.deterministic_guard,
        "restaurant_id": sig.restaurant_id,
        "diner_id": sig.diner_id,
        "actor_user_id": sig.actor_user_id,
        "source_type": sig.source_type,
        "source_id": sig.source_id,
        "evidence": _parse_json(sig.evidence_json, {}),
        "provenance": _parse_json(sig.provenance_json, {}),
        "detected_at": sig.detected_at,
        "created_at": sig.created_at,
        "reviewed_by_user_id": sig.reviewed_by_user_id,
        "reviewed_at": sig.reviewed_at,
        "review_notes": sig.review_notes,
    }


def serialize_decision(row: RiskDecision) -> dict:
    return {
        "id": row.id,
        "decision_ref": row.decision_ref,
        "subject_type": row.subject_type,
        "subject_id": row.subject_id,
        "restaurant_id": row.restaurant_id,
        "diner_id": row.diner_id,
        "risk_score": row.risk_score,
        "signal_ids": _parse_json(row.signal_ids_json, []),
        "rule_versions": _parse_json(row.rule_versions_json, []),
        "recommendation": row.recommendation,
        "applied_action": row.applied_action,
        "rationale": row.rationale,
        "is_advisory": row.is_advisory,
        "requires_human_review": row.requires_human_review,
        "decided_by_user_id": row.decided_by_user_id,
        "created_at": row.created_at,
    }


def serialize_hold(row: RiskHold) -> dict:
    return {
        "id": row.id,
        "hold_ref": row.hold_ref,
        "case_id": row.case_id,
        "signal_id": row.signal_id,
        "scope": row.scope.value,
        "target_type": row.target_type,
        "target_id": row.target_id,
        "restaurant_id": row.restaurant_id,
        "reason": row.reason,
        "status": row.status.value,
        "is_reversible": row.is_reversible,
        "expires_at": row.expires_at,
        "created_by_user_id": row.created_by_user_id,
        "released_by_user_id": row.released_by_user_id,
        "released_at": row.released_at,
        "release_reason": row.release_reason,
        "created_at": row.created_at,
    }


def list_signals_admin(
    db: Session, actor: User, *, restaurant_id: str | None = None,
    status: str | None = None, rule_code: str | None = None,
    limit: int = 200,
) -> list[FraudSignal]:
    authz_service.ensure_permission(db, actor, "risk:read")
    ensure_default_rules(db)
    q = db.query(FraudSignal)
    if restaurant_id:
        q = q.filter(FraudSignal.restaurant_id == restaurant_id)
    if status:
        try:
            q = q.filter(FraudSignal.status == RiskSignalStatus(status))
        except ValueError as exc:
            raise ValueError("Invalid signal status filter") from exc
    if rule_code:
        q = q.filter(FraudSignal.rule_code == rule_code)
    return q.order_by(FraudSignal.created_at.desc()).limit(min(max(limit, 1), 500)).all()


def list_decisions_admin(db: Session, actor: User, *, restaurant_id: str | None = None, limit: int = 200) -> list[RiskDecision]:
    authz_service.ensure_permission(db, actor, "risk:read")
    q = db.query(RiskDecision)
    if restaurant_id:
        q = q.filter(RiskDecision.restaurant_id == restaurant_id)
    return q.order_by(RiskDecision.created_at.desc()).limit(min(max(limit, 1), 500)).all()


def list_holds_admin(db: Session, actor: User, *, restaurant_id: str | None = None, status: str | None = None, limit: int = 200) -> list[RiskHold]:
    authz_service.ensure_permission(db, actor, "risk:read")
    q = db.query(RiskHold)
    if restaurant_id:
        q = q.filter(RiskHold.restaurant_id == restaurant_id)
    if status:
        try:
            q = q.filter(RiskHold.status == RiskHoldStatus(status))
        except ValueError as exc:
            raise ValueError("Invalid hold status filter") from exc
    return q.order_by(RiskHold.created_at.desc()).limit(min(max(limit, 1), 500)).all()
