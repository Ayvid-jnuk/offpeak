"""Complaint, risk case, evidence, merchant response and appeal workflow (F03).

Invariants:
- Every state change is validated by an explicit server-side state machine and
  recorded as an append-only CaseAction plus an AuditEvent.
- Evidence is append-only, hashed and chained per case; access is scoped by
  role and restaurant, and reads are logged.
- Holds are explicit and reversible. No automatic fines, fund seizure or
  unreviewable permanent bans are applied here.
- Notifications are in-app only and preserve a complete history; no external
  delivery is claimed.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.claim import OfferClaim
from app.models.foundation import MerchantStaff, OfferBooking, StaffRole
from app.models.offer import Offer
from app.models.restaurant import Restaurant
from app.models.reward import RewardEntitlement
from app.models.risk import (
    AppealStatus, CaseAction, CaseNotification, ComplaintCategory,
    CustomerComplaint, FraudSignal, MerchantAppeal, RiskCase, RiskCaseStatus,
    RiskCaseType, RiskEvidence, RiskEvidenceKind, RiskHold, RiskHoldStatus,
    RiskSignalStatus,
)
from app.models.transaction import Transaction
from app.models.user import User, UserRole
from app.services import authz_service, risk_service

CASE_STATUS = RiskCaseStatus


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ref(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def _canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _parse_json(raw: str | None, default):
    try:
        return json.loads(raw) if raw else default
    except Exception:
        return default


def _clean_text(value, *, field: str, required: bool = True, max_len: int = 5000) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    cleaned = value.replace("\x00", "").strip()
    if required and not cleaned:
        raise ValueError(f"{field} is required")
    if len(cleaned) > max_len:
        raise ValueError(f"{field} is too long (max {max_len} characters)")
    return cleaned


def _clean_reference(value: str | None) -> str | None:
    if value is None:
        return None
    ref = _clean_text(value, field="reference_ref", required=False, max_len=500)
    if not ref:
        return None
    lowered = ref.lower()
    if lowered.startswith(("javascript:", "data:", "vbscript:", "file:")):
        raise ValueError("Unsafe evidence reference scheme")
    return ref


# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------
ADMIN_TRANSITION_TARGETS = {
    RiskCaseStatus.TRIAGE,
    RiskCaseStatus.EVIDENCE_COLLECTION,
    RiskCaseStatus.MERCHANT_RESPONSE,
    RiskCaseStatus.DECISION,
}

ALLOWED_CASE_TRANSITIONS: dict[RiskCaseStatus, set[RiskCaseStatus]] = {
    RiskCaseStatus.OPEN: {RiskCaseStatus.TRIAGE},
    RiskCaseStatus.TRIAGE: {
        RiskCaseStatus.EVIDENCE_COLLECTION,
        RiskCaseStatus.MERCHANT_RESPONSE,
        RiskCaseStatus.DECISION,
    },
    RiskCaseStatus.EVIDENCE_COLLECTION: {
        RiskCaseStatus.MERCHANT_RESPONSE,
        RiskCaseStatus.DECISION,
    },
    RiskCaseStatus.MERCHANT_RESPONSE: {
        RiskCaseStatus.EVIDENCE_COLLECTION,
        RiskCaseStatus.DECISION,
    },
    RiskCaseStatus.DECISION: {
        RiskCaseStatus.ACTION,
        RiskCaseStatus.NO_ACTION,
        RiskCaseStatus.EVIDENCE_COLLECTION,
    },
    RiskCaseStatus.ACTION: {
        RiskCaseStatus.APPEAL,
        RiskCaseStatus.FINAL_REVIEW,
        RiskCaseStatus.CLOSED,
    },
    RiskCaseStatus.NO_ACTION: {
        RiskCaseStatus.APPEAL,
        RiskCaseStatus.FINAL_REVIEW,
        RiskCaseStatus.CLOSED,
    },
    RiskCaseStatus.APPEAL: {RiskCaseStatus.FINAL_REVIEW},
    RiskCaseStatus.FINAL_REVIEW: {RiskCaseStatus.CLOSED},
    RiskCaseStatus.CLOSED: set(),
}

ACTION_OUTCOMES = {
    "UPHELD",
    "WARNING",
    "CUSTOMER_REMEDY",
    "REVERSIBLE_HOLD",
}
NO_ACTION_OUTCOMES = {
    "DISMISSED",
    "NO_ACTION",
}
ALLOWED_DECISION_OUTCOMES = ACTION_OUTCOMES | NO_ACTION_OUTCOMES

DINER_EVIDENCE_KINDS = {
    RiskEvidenceKind.NOTE,
    RiskEvidenceKind.RECEIPT,
    RiskEvidenceKind.SCREENSHOT,
    RiskEvidenceKind.LINK,
    RiskEvidenceKind.CUSTOMER_STATEMENT,
}
MERCHANT_EVIDENCE_KINDS = {
    RiskEvidenceKind.NOTE,
    RiskEvidenceKind.RECEIPT,
    RiskEvidenceKind.SCREENSHOT,
    RiskEvidenceKind.LINK,
    RiskEvidenceKind.MERCHANT_STATEMENT,
}
VISIBILITIES = {"ALL_PARTIES", "ADMIN_ONLY", "MERCHANT_ONLY"}


def _actor_label(db: Session, actor: User) -> str:
    return authz_service.actor_principal_label(db, actor)


def _add_action(
    db: Session,
    case: RiskCase,
    *,
    actor: User | None,
    actor_role: str,
    action: str,
    from_status: str | None,
    to_status: str | None,
    notes: str | None = None,
    metadata: dict | None = None,
) -> CaseAction:
    row = CaseAction(
        case_id=case.id,
        actor_user_id=actor.id if actor else None,
        actor_role=actor_role,
        action=action,
        from_status=from_status,
        to_status=to_status,
        notes=notes,
        metadata_json=_canonical(metadata or {}),
        created_at=_utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def _merchant_recipient_ids(db: Session, restaurant_id: str | None) -> list[str]:
    if not restaurant_id:
        return []
    ids: list[str] = []
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant and restaurant.owner_user_id:
        ids.append(restaurant.owner_user_id)
    staff_rows = (
        db.query(MerchantStaff)
        .filter(
            MerchantStaff.restaurant_id == restaurant_id,
            MerchantStaff.is_active == True,  # noqa: E712
        )
        .all()
    )
    for row in staff_rows:
        if row.role == StaffRole.MANAGER and row.user_id not in ids:
            ids.append(row.user_id)
    return ids


def _admin_recipient_ids(db: Session) -> list[str]:
    rows = db.query(User).filter(
        User.role == UserRole.ADMIN,
        User.is_active == True,  # noqa: E712
    ).all()
    return [u.id for u in rows]


def _create_notification(
    db: Session,
    case: RiskCase,
    *,
    recipient_user_id: str | None,
    recipient_role: str,
    event_type: str,
    title: str,
    body: str,
) -> CaseNotification | None:
    if not recipient_user_id:
        return None
    row = CaseNotification(
        case_id=case.id,
        recipient_user_id=recipient_user_id,
        recipient_role=recipient_role,
        channel="IN_APP",
        event_type=event_type,
        title=title[:255],
        body=body,
        delivery_status="AVAILABLE_IN_APP",
        created_at=_utcnow(),
    )
    db.add(row)
    return row


def _notify_case(
    db: Session,
    case: RiskCase,
    *,
    event_type: str,
    title: str,
    body: str,
    include_diner: bool = True,
    include_merchant: bool = True,
    include_admins: bool = False,
    exclude_user_ids: list[str] | None = None,
) -> list[CaseNotification]:
    excluded = set(exclude_user_ids or [])
    recipients: list[tuple[str, str]] = []
    seen: set[str] = set()

    def _add(uid: str | None, role: str) -> None:
        if not uid or uid in seen or uid in excluded:
            return
        seen.add(uid)
        recipients.append((uid, role))

    if include_diner:
        # A complaint's reporter gets notifications; investigation cases notify
        # a subject diner only when an action/decision directly concerns them.
        diner_id = case.complainant_user_id or case.subject_diner_id
        _add(diner_id, "DINER")
    if include_merchant:
        for uid in _merchant_recipient_ids(db, case.restaurant_id):
            _add(uid, "MERCHANT")
    if include_admins:
        for uid in _admin_recipient_ids(db):
            _add(uid, "ADMIN")

    out: list[CaseNotification] = []
    for uid, role in recipients:
        row = _create_notification(
            db,
            case,
            recipient_user_id=uid,
            recipient_role=role,
            event_type=event_type,
            title=title,
            body=body,
        )
        if row is not None:
            out.append(row)
    db.flush()
    return out


def _get_case_or_404(db: Session, case_id: str) -> RiskCase:
    case = db.get(RiskCase, case_id)
    if case is None:
        raise ValueError("Case not found")
    return case


# ---------------------------------------------------------------------------
# Evidence chain
# ---------------------------------------------------------------------------
def _content_hash(
    *,
    case_id: str,
    evidence_type: str,
    title: str | None,
    content_text: str,
    reference_ref: str | None,
    submitted_by_user_id: str | None,
    submitted_role: str,
    visibility: str,
    metadata_json: str,
) -> str:
    payload = _canonical({
        "case_id": case_id,
        "evidence_type": evidence_type,
        "title": title or "",
        "content_text": content_text,
        "reference_ref": reference_ref or "",
        "submitted_by_user_id": submitted_by_user_id or "",
        "submitted_role": submitted_role,
        "visibility": visibility,
        "metadata_json": metadata_json,
    })
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _chain_hash(previous_hash: str | None, content_hash: str) -> str:
    return hashlib.sha256(f"{previous_hash or ''}:{content_hash}".encode("utf-8")).hexdigest()


def _append_evidence(
    db: Session,
    case: RiskCase,
    *,
    actor: User | None,
    submitted_role: str,
    evidence_type: RiskEvidenceKind,
    title: str | None,
    content_text: str,
    reference_ref: str | None,
    visibility: str,
    metadata: dict | None = None,
) -> RiskEvidence:
    if visibility not in VISIBILITIES:
        raise ValueError("visibility must be ALL_PARTIES, ADMIN_ONLY or MERCHANT_ONLY")
    previous = (
        db.query(RiskEvidence)
        .filter(RiskEvidence.case_id == case.id)
        .order_by(RiskEvidence.created_at.desc(), RiskEvidence.id.desc())
        .first()
    )
    previous_hash = previous.chain_hash if previous else None
    metadata_json = _canonical(metadata or {})
    c_hash = _content_hash(
        case_id=case.id,
        evidence_type=evidence_type.value,
        title=title,
        content_text=content_text,
        reference_ref=reference_ref,
        submitted_by_user_id=actor.id if actor else None,
        submitted_role=submitted_role,
        visibility=visibility,
        metadata_json=metadata_json,
    )
    row = RiskEvidence(
        case_id=case.id,
        submitted_by_user_id=actor.id if actor else None,
        submitted_role=submitted_role,
        evidence_type=evidence_type,
        title=title,
        content_text=content_text,
        reference_ref=reference_ref,
        content_hash=c_hash,
        previous_hash=previous_hash,
        chain_hash=_chain_hash(previous_hash, c_hash),
        visibility=visibility,
        metadata_json=metadata_json,
        created_at=_utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def verify_evidence_chain(db: Session, case_id: str) -> dict:
    case = _get_case_or_404(db, case_id)
    rows = (
        db.query(RiskEvidence)
        .filter(RiskEvidence.case_id == case.id)
        .order_by(RiskEvidence.created_at.asc(), RiskEvidence.id.asc())
        .all()
    )
    expected_previous: str | None = None
    for row in rows:
        recomputed = _content_hash(
            case_id=case.id,
            evidence_type=row.evidence_type.value,
            title=row.title,
            content_text=row.content_text,
            reference_ref=row.reference_ref,
            submitted_by_user_id=row.submitted_by_user_id,
            submitted_role=row.submitted_role,
            visibility=row.visibility,
            metadata_json=row.metadata_json,
        )
        expected_chain = _chain_hash(expected_previous, recomputed)
        if (
            row.previous_hash != expected_previous
            or row.content_hash != recomputed
            or row.chain_hash != expected_chain
        ):
            return {
                "case_id": case.id,
                "valid": False,
                "evidence_count": len(rows),
                "broken_at_evidence_id": row.id,
            }
        expected_previous = row.chain_hash
    return {
        "case_id": case.id,
        "valid": True,
        "evidence_count": len(rows),
        "broken_at_evidence_id": None,
    }


# ---------------------------------------------------------------------------
# Serialization and access checks
# ---------------------------------------------------------------------------
def _can_view(case: RiskCase, actor: User, db: Session) -> str:
    """Return viewer role label or raise PermissionError/ValueError."""
    if actor.role == UserRole.ADMIN:
        authz_service.ensure_permission(db, actor, "cases:read")
        return "ADMIN"
    if actor.role == UserRole.DINER:
        authz_service.ensure_permission(db, actor, "cases:read_own")
        if case.complainant_user_id != actor.id:
            raise PermissionError("Case is outside your scope")
        return "DINER"
    if actor.role in (UserRole.RESTAURANT, UserRole.STAFF):
        restaurant = authz_service.resolve_actor_restaurant(db, actor)
        if restaurant is None:
            raise PermissionError("No approved restaurant scope")
        authz_service.ensure_permission(db, actor, "cases:read_scoped", restaurant.id)
        if case.restaurant_id != restaurant.id:
            raise PermissionError("Case belongs to another restaurant")
        return "MERCHANT"
    raise PermissionError("Insufficient permissions")


def _serialize_summary(db: Session, case: RiskCase) -> dict:
    complaint = (
        db.query(CustomerComplaint)
        .filter(CustomerComplaint.case_id == case.id)
        .first()
    )
    restaurant = db.get(Restaurant, case.restaurant_id) if case.restaurant_id else None
    return {
        "id": case.id,
        "case_ref": case.case_ref,
        "case_type": case.case_type.value,
        "status": case.status.value,
        "restaurant_id": case.restaurant_id,
        "restaurant_name": restaurant.name if restaurant else None,
        "complainant_user_id": case.complainant_user_id,
        "subject_diner_id": case.subject_diner_id,
        "summary": case.summary,
        "priority": case.priority,
        "assigned_admin_id": case.assigned_admin_id,
        "related_type": case.related_type,
        "related_id": case.related_id,
        "resolution_outcome": case.resolution_outcome,
        "resolution_notes": case.resolution_notes,
        "decided_by_user_id": case.decided_by_user_id,
        "decided_at": case.decided_at,
        "closed_at": case.closed_at,
        "created_by_user_id": case.created_by_user_id,
        "created_at": case.created_at,
        "updated_at": case.updated_at,
        "version": case.version,
        "complaint": (
            {
                "id": complaint.id,
                "category": complaint.category.value,
                "description": complaint.description,
                "booking_id": complaint.booking_id,
                "claim_id": complaint.claim_id,
                "transaction_id": complaint.transaction_id,
                "offer_id": complaint.offer_id,
                "reward_entitlement_id": complaint.reward_entitlement_id,
                "status": complaint.status,
            }
            if complaint
            else None
        ),
    }


def _serialize_evidence_row(row: RiskEvidence) -> dict:
    return {
        "id": row.id,
        "case_id": row.case_id,
        "submitted_by_user_id": row.submitted_by_user_id,
        "submitted_role": row.submitted_role,
        "evidence_type": row.evidence_type.value,
        "title": row.title,
        "content_text": row.content_text,
        "reference_ref": row.reference_ref,
        "content_hash": row.content_hash,
        "previous_hash": row.previous_hash,
        "chain_hash": row.chain_hash,
        "visibility": row.visibility,
        "metadata": _parse_json(row.metadata_json, {}),
        "created_at": row.created_at,
    }


def _serialize_action(row: CaseAction) -> dict:
    return {
        "id": row.id,
        "case_id": row.case_id,
        "actor_user_id": row.actor_user_id,
        "actor_role": row.actor_role,
        "action": row.action,
        "from_status": row.from_status,
        "to_status": row.to_status,
        "notes": row.notes,
        "metadata": _parse_json(row.metadata_json, {}),
        "created_at": row.created_at,
    }


def _serialize_appeal(row: MerchantAppeal) -> dict:
    return {
        "id": row.id,
        "case_id": row.case_id,
        "appellant_user_id": row.appellant_user_id,
        "appellant_party": row.appellant_party,
        "reason": row.reason,
        "status": row.status.value,
        "decision_notes": row.decision_notes,
        "decided_by_user_id": row.decided_by_user_id,
        "decided_at": row.decided_at,
        "created_at": row.created_at,
    }


def _serialize_notification(row: CaseNotification) -> dict:
    return {
        "id": row.id,
        "case_id": row.case_id,
        "recipient_user_id": row.recipient_user_id,
        "recipient_role": row.recipient_role,
        "channel": row.channel,
        "event_type": row.event_type,
        "title": row.title,
        "body": row.body,
        "delivery_status": row.delivery_status,
        "created_at": row.created_at,
        "read_at": row.read_at,
    }


def _serialize_detail(db: Session, case: RiskCase, actor: User, viewer: str) -> dict:
    out = _serialize_summary(db, case)
    complaint = (
        db.query(CustomerComplaint)
        .filter(CustomerComplaint.case_id == case.id)
        .first()
    )
    evidence_rows = (
        db.query(RiskEvidence)
        .filter(RiskEvidence.case_id == case.id)
        .order_by(RiskEvidence.created_at.asc(), RiskEvidence.id.asc())
        .all()
    )
    if viewer == "ADMIN":
        visible_evidence = evidence_rows
    elif viewer == "MERCHANT":
        visible_evidence = [
            e for e in evidence_rows if e.visibility in ("ALL_PARTIES", "MERCHANT_ONLY")
        ]
    else:
        visible_evidence = [e for e in evidence_rows if e.visibility == "ALL_PARTIES"]

    actions = (
        db.query(CaseAction)
        .filter(CaseAction.case_id == case.id)
        .order_by(CaseAction.created_at.asc(), CaseAction.id.asc())
        .all()
    )
    appeals = (
        db.query(MerchantAppeal)
        .filter(MerchantAppeal.case_id == case.id)
        .order_by(MerchantAppeal.created_at.asc(), MerchantAppeal.id.asc())
        .all()
    )
    holds = (
        db.query(RiskHold)
        .filter(RiskHold.case_id == case.id)
        .order_by(RiskHold.created_at.asc(), RiskHold.id.asc())
        .all()
    )
    notifications = (
        db.query(CaseNotification)
        .filter(CaseNotification.case_id == case.id)
        .order_by(CaseNotification.created_at.asc(), CaseNotification.id.asc())
        .all()
    )
    if viewer == "ADMIN":
        visible_holds = holds
        visible_notifications = notifications
    elif viewer == "MERCHANT":
        restaurant = authz_service.resolve_actor_restaurant(db, actor)
        visible_holds = [
            h for h in holds
            if h.target_type == "RESTAURANT" and h.target_id == (restaurant.id if restaurant else None)
        ]
        visible_notifications = [n for n in notifications if n.recipient_user_id == actor.id]
    else:
        visible_holds = [
            h for h in holds if h.target_type == "DINER" and h.target_id == actor.id
        ]
        visible_notifications = [n for n in notifications if n.recipient_user_id == actor.id]

    out.update({
        "evidence": [_serialize_evidence_row(e) for e in visible_evidence],
        "evidence_chain": verify_evidence_chain(db, case.id),
        "actions": [_serialize_action(a) for a in actions],
        "appeals": [_serialize_appeal(a) for a in appeals],
        "holds": [risk_service.serialize_hold(h) for h in visible_holds],
        "notifications": [_serialize_notification(n) for n in visible_notifications],
    })
    if viewer == "ADMIN":
        signals: list[FraudSignal] = []
        seen_signal_ids: set[str] = set()
        if complaint is not None:
            for sig in (
                db.query(FraudSignal)
                .filter(
                    FraudSignal.source_type == "customer_complaint",
                    FraudSignal.source_id == complaint.id,
                )
                .all()
            ):
                if sig.id not in seen_signal_ids:
                    seen_signal_ids.add(sig.id)
                    signals.append(sig)
        if case.related_type == "fraud_signal" and case.related_id:
            sig = db.get(FraudSignal, case.related_id)
            if sig and sig.id not in seen_signal_ids:
                seen_signal_ids.add(sig.id)
                signals.append(sig)
        for action in actions:
            if action.action == "SIGNAL_LINKED":
                meta = _parse_json(action.metadata_json, {})
                sig = db.get(FraudSignal, meta.get("signal_id"))
                if sig and sig.id not in seen_signal_ids:
                    seen_signal_ids.add(sig.id)
                    signals.append(sig)
        out["signals"] = [risk_service.serialize_signal(s) for s in signals]
    return out


def get_case_detail(db: Session, case_id: str, actor: User) -> dict:
    case = _get_case_or_404(db, case_id)
    viewer = _can_view(case, actor, db)
    authz_service.record_audit(
        db,
        actor=actor,
        action="CASE_VIEWED",
        target_type="risk_case",
        target_id=case.id,
        restaurant_id=case.restaurant_id,
        metadata={"viewer_role": viewer},
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, viewer)


# ---------------------------------------------------------------------------
# Intake
# ---------------------------------------------------------------------------
def _validate_related_entities(
    db: Session, actor: User, restaurant_id: str, data: dict
) -> tuple[dict, str | None, str | None]:
    links = {
        "booking_id": None,
        "claim_id": None,
        "transaction_id": None,
        "offer_id": None,
        "reward_entitlement_id": None,
    }
    related_type = None
    related_id = None

    if data.get("booking_id"):
        booking = db.get(OfferBooking, data["booking_id"])
        if booking is None or booking.diner_id != actor.id or booking.restaurant_id != restaurant_id:
            raise ValueError("Booking does not match this diner and restaurant")
        links["booking_id"] = booking.id
        related_type, related_id = "offer_booking", booking.id
    if data.get("claim_id"):
        claim = db.get(OfferClaim, data["claim_id"])
        if claim is None or claim.diner_id != actor.id:
            raise ValueError("Claim does not match this diner")
        offer = db.get(Offer, claim.offer_id)
        if offer is None or offer.restaurant_id != restaurant_id:
            raise ValueError("Claim does not match this restaurant")
        links["claim_id"] = claim.id
        related_type, related_id = related_type or "offer_claim", related_id or claim.id
    if data.get("transaction_id"):
        txn = db.get(Transaction, data["transaction_id"])
        if txn is None or txn.diner_id != actor.id or txn.restaurant_id != restaurant_id:
            raise ValueError("Transaction does not match this diner and restaurant")
        links["transaction_id"] = txn.id
        related_type, related_id = related_type or "transaction", related_id or txn.id
    if data.get("offer_id"):
        offer = db.get(Offer, data["offer_id"])
        if offer is None or offer.restaurant_id != restaurant_id:
            raise ValueError("Offer does not match this restaurant")
        links["offer_id"] = offer.id
        related_type, related_id = related_type or "offer", related_id or offer.id
    if data.get("reward_entitlement_id"):
        ent = db.get(RewardEntitlement, data["reward_entitlement_id"])
        if ent is None or ent.diner_id != actor.id or ent.restaurant_id != restaurant_id:
            raise ValueError("Reward entitlement does not match this diner and restaurant")
        links["reward_entitlement_id"] = ent.id
        related_type, related_id = related_type or "reward_entitlement", related_id or ent.id
    return links, related_type, related_id


def create_complaint(db: Session, actor: User, data: dict) -> dict:
    authz_service.ensure_permission(db, actor, "complaints:create")
    restaurant_id = str(data.get("restaurant_id") or "").strip()
    if not restaurant_id:
        raise ValueError("restaurant_id is required")
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise ValueError("Restaurant not found")
    try:
        category = ComplaintCategory(str(data.get("category") or "").upper())
    except ValueError as exc:
        raise ValueError(
            "category must be BYPASS, UNHONOURED_OFFER, PAYMENT, REWARD, BOOKING or OTHER"
        ) from exc
    description = _clean_text(data.get("description"), field="description", max_len=5000)
    links, related_type, related_id = _validate_related_entities(
        db, actor, restaurant.id, data
    )
    priority = str(data.get("priority") or ("HIGH" if category == ComplaintCategory.BYPASS else "NORMAL")).upper()
    if priority not in {"LOW", "NORMAL", "HIGH", "URGENT"}:
        priority = "NORMAL"

    now = _utcnow()
    summary = f"[{category.value}] {description[:480]}"
    case = RiskCase(
        case_ref=_ref("CASE"),
        case_type=RiskCaseType.COMPLAINT,
        status=RiskCaseStatus.OPEN,
        restaurant_id=restaurant.id,
        complainant_user_id=actor.id,
        summary=summary,
        priority=priority,
        related_type=related_type,
        related_id=related_id,
        created_by_user_id=actor.id,
        created_at=now,
        updated_at=now,
        version=1,
    )
    db.add(case)
    db.flush()

    complaint = CustomerComplaint(
        case_id=case.id,
        complainant_user_id=actor.id,
        restaurant_id=restaurant.id,
        category=category,
        description=description,
        status=RiskCaseStatus.OPEN.value,
        created_at=now,
        updated_at=now,
        **links,
    )
    db.add(complaint)
    db.flush()

    _add_action(
        db,
        case,
        actor=actor,
        actor_role=authz_service.DINER,
        action="COMPLAINT_FILED",
        from_status=None,
        to_status=RiskCaseStatus.OPEN.value,
        notes=description[:1000],
        metadata={
            "complaint_id": complaint.id,
            "category": category.value,
            "restaurant_id": restaurant.id,
        },
    )
    # The complaint statement is preserved verbatim as hashed evidence.
    _append_evidence(
        db,
        case,
        actor=actor,
        submitted_role=authz_service.DINER,
        evidence_type=RiskEvidenceKind.CUSTOMER_STATEMENT,
        title="Customer complaint statement",
        content_text=description,
        reference_ref=None,
        visibility="ALL_PARTIES",
        metadata={"complaint_id": complaint.id, "category": category.value},
    )

    extra_evidence = data.get("evidence") or []
    if extra_evidence:
        if not isinstance(extra_evidence, list) or len(extra_evidence) > 5:
            raise ValueError("At most 5 evidence items can be submitted with a complaint")
        for raw in extra_evidence:
            if not isinstance(raw, dict):
                raise ValueError("Each evidence item must be an object")
            ev_type = _parse_evidence_kind(raw.get("evidence_type"), actor)
            ev_title = _clean_text(
                raw.get("title"), field="evidence title", required=False, max_len=255
            ) or ev_type.value.replace("_", " ").title()
            ev_content = _clean_text(
                raw.get("content_text"), field="evidence content_text", max_len=10000
            )
            ev_ref = _clean_reference(raw.get("reference_ref"))
            ev = _append_evidence(
                db,
                case,
                actor=actor,
                submitted_role=authz_service.DINER,
                evidence_type=ev_type,
                title=ev_title,
                content_text=ev_content,
                reference_ref=ev_ref,
                visibility="ALL_PARTIES",
                metadata={"submitted_with_complaint": True},
            )
            _add_action(
                db,
                case,
                actor=actor,
                actor_role=authz_service.DINER,
                action="EVIDENCE_ADDED",
                from_status=RiskCaseStatus.OPEN.value,
                to_status=RiskCaseStatus.OPEN.value,
                notes=ev_title,
                metadata={
                    "evidence_id": ev.id,
                    "evidence_type": ev_type.value,
                    "visibility": ev.visibility,
                    "content_hash": ev.content_hash,
                },
            )

    signal = risk_service.evaluate_complaint_signal(db, complaint=complaint, risk_case=case)
    if signal is not None:
        _add_action(
            db,
            case,
            actor=None,
            actor_role="SYSTEM",
            action="RISK_SIGNAL_LINKED",
            from_status=RiskCaseStatus.OPEN.value,
            to_status=RiskCaseStatus.OPEN.value,
            notes=f"Advisory signal {signal.signal_ref} recorded from complaint",
            metadata={
                "signal_id": signal.id,
                "rule_code": signal.rule_code,
                "rule_version": signal.rule_version,
                "score": signal.score,
                "advisory_only": not signal.deterministic_guard,
            },
        )

    _notify_case(
        db,
        case,
        event_type="COMPLAINT_FILED",
        title=f"Complaint received: {case.case_ref}",
        body=f"Your {category.value} complaint was received and is queued for review. Reference: {case.case_ref}.",
        include_diner=True,
        include_merchant=True,
        include_admins=True,
        exclude_user_ids=[actor.id],
    )
    # The diner always receives an acknowledgement in addition to merchant/admin alerts.
    _create_notification(
        db,
        case,
        recipient_user_id=actor.id,
        recipient_role="DINER",
        event_type="COMPLAINT_FILED",
        title=f"Complaint received: {case.case_ref}",
        body=f"Your {category.value} complaint was received and is queued for review.",
    )

    authz_service.record_audit(
        db,
        actor=actor,
        action="COMPLAINT_CREATED",
        target_type="risk_case",
        target_id=case.id,
        restaurant_id=restaurant.id,
        metadata={
            "case_ref": case.case_ref,
            "complaint_id": complaint.id,
            "category": category.value,
            "signal_id": signal.id if signal else None,
            "related_type": related_type,
            "related_id": related_id,
        },
        actor_role=authz_service.DINER,
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, "DINER")


def create_investigation_case(db: Session, actor: User, data: dict) -> dict:
    authz_service.ensure_permission(db, actor, "cases:manage")
    summary = _clean_text(data.get("summary"), field="summary", max_len=2000)
    priority = str(data.get("priority") or "NORMAL").upper()
    if priority not in {"LOW", "NORMAL", "HIGH", "URGENT"}:
        priority = "NORMAL"
    restaurant_id = data.get("restaurant_id")
    if restaurant_id and db.get(Restaurant, restaurant_id) is None:
        raise ValueError("Restaurant not found")
    subject_diner_id = data.get("subject_diner_id")
    if subject_diner_id and db.get(User, subject_diner_id) is None:
        raise ValueError("Subject diner not found")
    signal_id = data.get("signal_id")
    signal = None
    if signal_id:
        signal = db.get(FraudSignal, signal_id)
        if signal is None:
            raise ValueError("Risk signal not found")
        restaurant_id = restaurant_id or signal.restaurant_id
        subject_diner_id = subject_diner_id or signal.diner_id

    now = _utcnow()
    case = RiskCase(
        case_ref=_ref("CASE"),
        case_type=RiskCaseType.FRAUD_INVESTIGATION,
        status=RiskCaseStatus.OPEN,
        restaurant_id=restaurant_id,
        subject_diner_id=subject_diner_id,
        summary=summary,
        priority=priority,
        related_type="fraud_signal" if signal else None,
        related_id=signal.id if signal else None,
        created_by_user_id=actor.id,
        created_at=now,
        updated_at=now,
        version=1,
    )
    db.add(case)
    db.flush()
    _add_action(
        db,
        case,
        actor=actor,
        actor_role=authz_service.ADMIN,
        action="CASE_OPENED",
        from_status=None,
        to_status=RiskCaseStatus.OPEN.value,
        notes=summary,
        metadata={"case_type": RiskCaseType.FRAUD_INVESTIGATION.value},
    )
    if signal is not None:
        signal.status = RiskSignalStatus.CASE_LINKED
        _add_action(
            db,
            case,
            actor=actor,
            actor_role=authz_service.ADMIN,
            action="SIGNAL_LINKED",
            from_status=RiskCaseStatus.OPEN.value,
            to_status=RiskCaseStatus.OPEN.value,
            notes=f"Signal {signal.signal_ref} linked to investigation",
            metadata={
                "signal_id": signal.id,
                "rule_code": signal.rule_code,
                "rule_version": signal.rule_version,
                "score": signal.score,
                "deterministic_guard": signal.deterministic_guard,
            },
        )
    authz_service.record_audit(
        db,
        actor=actor,
        action="RISK_CASE_OPENED",
        target_type="risk_case",
        target_id=case.id,
        restaurant_id=restaurant_id,
        metadata={
            "case_ref": case.case_ref,
            "case_type": case.case_type.value,
            "signal_id": signal.id if signal else None,
        },
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, "ADMIN")


# ---------------------------------------------------------------------------
# Lists and notifications
# ---------------------------------------------------------------------------
def list_cases(
    db: Session,
    actor: User,
    *,
    status: str | None = None,
    case_type: str | None = None,
    restaurant_id: str | None = None,
    priority: str | None = None,
    limit: int = 200,
) -> list[dict]:
    q = db.query(RiskCase)
    if actor.role == UserRole.ADMIN:
        authz_service.ensure_permission(db, actor, "cases:read")
        if restaurant_id:
            q = q.filter(RiskCase.restaurant_id == restaurant_id)
    elif actor.role == UserRole.DINER:
        authz_service.ensure_permission(db, actor, "cases:read_own")
        q = q.filter(RiskCase.complainant_user_id == actor.id)
    elif actor.role in (UserRole.RESTAURANT, UserRole.STAFF):
        restaurant = authz_service.resolve_actor_restaurant(db, actor)
        if restaurant is None:
            raise PermissionError("No approved restaurant scope")
        authz_service.ensure_permission(db, actor, "cases:read_scoped", restaurant.id)
        if restaurant_id and restaurant_id != restaurant.id:
            raise PermissionError("Cases belong to another restaurant")
        q = q.filter(RiskCase.restaurant_id == restaurant.id)
    else:
        raise PermissionError("Insufficient permissions")

    if status:
        try:
            q = q.filter(RiskCase.status == RiskCaseStatus(status.upper()))
        except ValueError as exc:
            raise ValueError("Invalid case status filter") from exc
    if case_type:
        try:
            q = q.filter(RiskCase.case_type == RiskCaseType(case_type.upper()))
        except ValueError as exc:
            raise ValueError("Invalid case type filter") from exc
    if priority:
        q = q.filter(RiskCase.priority == priority.upper())
    rows = (
        q.order_by(RiskCase.created_at.desc())
        .limit(min(max(limit, 1), 500))
        .all()
    )
    return [_serialize_summary(db, c) for c in rows]


def _parse_evidence_kind(raw, actor: User) -> RiskEvidenceKind:
    try:
        kind = RiskEvidenceKind(str(raw or "NOTE").upper())
    except ValueError as exc:
        raise ValueError(
            "evidence_type must be NOTE, RECEIPT, SCREENSHOT, LINK, SYSTEM_RECORD, "
            "MERCHANT_STATEMENT, CUSTOMER_STATEMENT or ADMIN_NOTE"
        ) from exc
    if actor.role == UserRole.DINER and kind not in DINER_EVIDENCE_KINDS:
        raise ValueError("This evidence type is not allowed for diner submissions")
    if actor.role in (UserRole.RESTAURANT, UserRole.STAFF) and kind not in MERCHANT_EVIDENCE_KINDS:
        raise ValueError("This evidence type is not allowed for merchant submissions")
    return kind


# ---------------------------------------------------------------------------
# Evidence submission
# ---------------------------------------------------------------------------
def add_evidence(db: Session, case_id: str, actor: User, data: dict) -> dict:
    case = _get_case_or_404(db, case_id)
    viewer = _can_view(case, actor, db)
    if viewer == "DINER":
        authz_service.ensure_permission(db, actor, "cases:read_own")
        submitted_role = authz_service.DINER
    elif viewer == "MERCHANT":
        restaurant = authz_service.resolve_actor_restaurant(db, actor)
        if restaurant is None:
            raise PermissionError("No approved restaurant scope")
        authz_service.ensure_permission(db, actor, "cases:respond", restaurant.id)
        submitted_role = authz_service.actor_principal_label(db, actor)
    else:
        authz_service.ensure_permission(db, actor, "cases:manage")
        submitted_role = authz_service.ADMIN
    if case.status == RiskCaseStatus.CLOSED:
        raise ValueError("Case is closed; evidence can no longer be added")
    kind = _parse_evidence_kind(data.get("evidence_type"), actor)
    title = _clean_text(data.get("title"), field="title", required=False, max_len=255) or kind.value.replace("_", " ").title()
    content_text = _clean_text(
        data.get("content_text"), field="content_text", max_len=10000
    )
    reference_ref = _clean_reference(data.get("reference_ref"))
    visibility = str(data.get("visibility") or "ALL_PARTIES").upper()
    if viewer != "ADMIN" and visibility != "ALL_PARTIES":
        raise ValueError("Only admins can restrict evidence visibility")
    if visibility not in VISIBILITIES:
        raise ValueError("visibility must be ALL_PARTIES, ADMIN_ONLY or MERCHANT_ONLY")
    raw_metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    # Only keep small, non-sensitive structured metadata keys.
    metadata = {
        str(k)[:64]: (str(v)[:500] if not isinstance(v, (int, float, bool)) else v)
        for k, v in list(raw_metadata.items())[:20]
    }
    now = _utcnow()
    evidence = _append_evidence(
        db,
        case,
        actor=actor,
        submitted_role=submitted_role,
        evidence_type=kind,
        title=title,
        content_text=content_text,
        reference_ref=reference_ref,
        visibility=visibility,
        metadata=metadata,
    )
    _add_action(
        db,
        case,
        actor=actor,
        actor_role=submitted_role,
        action="EVIDENCE_ADDED",
        from_status=case.status.value,
        to_status=case.status.value,
        notes=title,
        metadata={
            "evidence_id": evidence.id,
            "evidence_type": kind.value,
            "visibility": visibility,
            "content_hash": evidence.content_hash,
        },
    )
    case.updated_at = now
    case.version += 1
    if visibility == "ALL_PARTIES":
        _notify_case(
            db,
            case,
            event_type="EVIDENCE_ADDED",
            title=f"New evidence on case {case.case_ref}",
            body=f"Evidence '{title}' was added to case {case.case_ref}.",
            include_diner=True,
            include_merchant=True,
            include_admins=True,
            exclude_user_ids=[actor.id],
        )
    authz_service.record_audit(
        db,
        actor=actor,
        action="CASE_EVIDENCE_ADDED",
        target_type="risk_evidence",
        target_id=evidence.id,
        restaurant_id=case.restaurant_id,
        metadata={
            "case_id": case.id,
            "evidence_type": kind.value,
            "visibility": visibility,
            "content_hash": evidence.content_hash,
            "chain_hash": evidence.chain_hash,
        },
        actor_role=submitted_role,
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, viewer)


# ---------------------------------------------------------------------------
# Merchant response
# ---------------------------------------------------------------------------
def merchant_respond(db: Session, case_id: str, actor: User, data: dict) -> dict:
    case = _get_case_or_404(db, case_id)
    if actor.role not in (UserRole.RESTAURANT, UserRole.STAFF):
        raise PermissionError("Only the merchant can submit a merchant response")
    restaurant = authz_service.resolve_actor_restaurant(db, actor)
    if restaurant is None:
        raise PermissionError("No approved restaurant scope")
    authz_service.ensure_permission(db, actor, "cases:respond", restaurant.id)
    if case.restaurant_id != restaurant.id:
        raise PermissionError("Case belongs to another restaurant")
    if case.status not in {
        RiskCaseStatus.OPEN,
        RiskCaseStatus.TRIAGE,
        RiskCaseStatus.EVIDENCE_COLLECTION,
        RiskCaseStatus.MERCHANT_RESPONSE,
    }:
        raise ValueError(
            f"Merchant response is not allowed in case status {case.status.value}"
        )
    message = _clean_text(data.get("message"), field="message", max_len=5000)
    now = _utcnow()
    previous_status = case.status
    evidence = _append_evidence(
        db,
        case,
        actor=actor,
        submitted_role=authz_service.actor_principal_label(db, actor),
        evidence_type=RiskEvidenceKind.MERCHANT_STATEMENT,
        title="Merchant response",
        content_text=message,
        reference_ref=_clean_reference(data.get("reference_ref")),
        visibility="ALL_PARTIES",
        metadata={"merchant_user_id": actor.id},
    )
    case.status = RiskCaseStatus.MERCHANT_RESPONSE
    case.updated_at = now
    case.version += 1
    _add_action(
        db,
        case,
        actor=actor,
        actor_role=authz_service.actor_principal_label(db, actor),
        action="MERCHANT_RESPONDED",
        from_status=previous_status.value,
        to_status=RiskCaseStatus.MERCHANT_RESPONSE.value,
        notes=message[:1000],
        metadata={"evidence_id": evidence.id, "content_hash": evidence.content_hash},
    )
    _notify_case(
        db,
        case,
        event_type="MERCHANT_RESPONDED",
        title=f"Merchant responded on case {case.case_ref}",
        body=f"The merchant submitted a response on case {case.case_ref}. It is available for review.",
        include_diner=True,
        include_merchant=False,
        include_admins=True,
        exclude_user_ids=[actor.id],
    )
    authz_service.record_audit(
        db,
        actor=actor,
        action="CASE_MERCHANT_RESPONDED",
        target_type="risk_case",
        target_id=case.id,
        restaurant_id=case.restaurant_id,
        metadata={
            "case_ref": case.case_ref,
            "from_status": previous_status.value,
            "to_status": case.status.value,
            "evidence_id": evidence.id,
        },
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, "MERCHANT")


# ---------------------------------------------------------------------------
# Admin transitions and decisions
# ---------------------------------------------------------------------------
def transition_case(db: Session, case_id: str, actor: User, data: dict) -> dict:
    authz_service.ensure_permission(db, actor, "cases:manage")
    case = _get_case_or_404(db, case_id)
    try:
        target = RiskCaseStatus(str(data.get("status") or "").upper())
    except ValueError as exc:
        raise ValueError("Invalid case status") from exc
    if target not in ADMIN_TRANSITION_TARGETS:
        raise ValueError(
            "Use the decision, appeal or close endpoints for DECISION results, appeals and closure"
        )
    previous = case.status
    if target not in ALLOWED_CASE_TRANSITIONS.get(previous, set()):
        raise ValueError(
            f"Invalid case transition: {previous.value} -> {target.value}"
        )
    notes = _clean_text(data.get("notes"), field="notes", required=False, max_len=5000)
    assigned_admin_id = data.get("assigned_admin_id")
    if assigned_admin_id:
        admin_user = db.get(User, assigned_admin_id)
        if admin_user is None or admin_user.role != UserRole.ADMIN:
            raise ValueError("assigned_admin_id must reference an admin user")
        case.assigned_admin_id = assigned_admin_id
    now = _utcnow()
    case.status = target
    case.updated_at = now
    case.version += 1
    _add_action(
        db,
        case,
        actor=actor,
        actor_role=authz_service.ADMIN,
        action="CASE_TRANSITIONED",
        from_status=previous.value,
        to_status=target.value,
        notes=notes or None,
        metadata={"assigned_admin_id": case.assigned_admin_id},
    )
    if target in {
        RiskCaseStatus.MERCHANT_RESPONSE,
        RiskCaseStatus.DECISION,
        RiskCaseStatus.EVIDENCE_COLLECTION,
    }:
        _notify_case(
            db,
            case,
            event_type="CASE_STATUS_CHANGED",
            title=f"Case {case.case_ref} updated",
            body=f"Case {case.case_ref} moved to {target.value}.",
            include_diner=True,
            include_merchant=True,
            include_admins=False,
            exclude_user_ids=[actor.id],
        )
    authz_service.record_audit(
        db,
        actor=actor,
        action="RISK_CASE_TRANSITIONED",
        target_type="risk_case",
        target_id=case.id,
        restaurant_id=case.restaurant_id,
        metadata={
            "case_ref": case.case_ref,
            "from_status": previous.value,
            "to_status": target.value,
            "notes": notes,
        },
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, "ADMIN")


def record_decision(db: Session, case_id: str, actor: User, data: dict) -> dict:
    authz_service.ensure_permission(db, actor, "cases:manage")
    case = _get_case_or_404(db, case_id)
    outcome = str(data.get("outcome") or "").strip().upper()
    if outcome not in ALLOWED_DECISION_OUTCOMES:
        raise ValueError(
            "outcome must be UPHELD, WARNING, CUSTOMER_REMEDY, REVERSIBLE_HOLD, DISMISSED or NO_ACTION"
        )
    notes = _clean_text(data.get("notes"), field="notes", max_len=5000)
    if case.status not in {
        RiskCaseStatus.TRIAGE,
        RiskCaseStatus.EVIDENCE_COLLECTION,
        RiskCaseStatus.MERCHANT_RESPONSE,
        RiskCaseStatus.DECISION,
    }:
        raise ValueError(
            f"A decision cannot be recorded in case status {case.status.value}"
        )
    previous = case.status
    now = _utcnow()
    final_status = (
        RiskCaseStatus.ACTION if outcome in ACTION_OUTCOMES else RiskCaseStatus.NO_ACTION
    )
    # Record the intermediate DECISION stage explicitly for a complete timeline.
    case.status = RiskCaseStatus.DECISION
    _add_action(
        db,
        case,
        actor=actor,
        actor_role=authz_service.ADMIN,
        action="DECISION_RECORDED",
        from_status=previous.value,
        to_status=RiskCaseStatus.DECISION.value,
        notes=notes[:1000],
        metadata={"outcome": outcome},
    )
    case.resolution_outcome = outcome
    case.resolution_notes = notes
    case.decided_by_user_id = actor.id
    case.decided_at = now
    case.status = final_status
    case.updated_at = now
    case.version += 1
    _add_action(
        db,
        case,
        actor=actor,
        actor_role=authz_service.ADMIN,
        action="CASE_DECISION_APPLIED",
        from_status=RiskCaseStatus.DECISION.value,
        to_status=final_status.value,
        notes=None,
        metadata={
            "outcome": outcome,
            "note": "No automatic fines, fund seizure or unreviewable permanent bans.",
        },
    )
    complaint = (
        db.query(CustomerComplaint)
        .filter(CustomerComplaint.case_id == case.id)
        .first()
    )
    if complaint is not None:
        complaint.status = final_status.value
        complaint.updated_at = now
    _notify_case(
        db,
        case,
        event_type="CASE_DECISION",
        title=f"Decision recorded on case {case.case_ref}",
        body=f"Outcome: {outcome}. {notes}",
        include_diner=True,
        include_merchant=True,
        include_admins=False,
        exclude_user_ids=[actor.id],
    )
    authz_service.record_audit(
        db,
        actor=actor,
        action="RISK_CASE_DECIDED",
        target_type="risk_case",
        target_id=case.id,
        restaurant_id=case.restaurant_id,
        metadata={
            "case_ref": case.case_ref,
            "from_status": previous.value,
            "to_status": final_status.value,
            "outcome": outcome,
            "notes": notes,
        },
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, "ADMIN")


# ---------------------------------------------------------------------------
# Holds
# ---------------------------------------------------------------------------
def apply_case_hold(db: Session, case_id: str, actor: User, data: dict) -> dict:
    authz_service.ensure_permission(db, actor, "holds:manage")
    case = _get_case_or_404(db, case_id)
    if case.status == RiskCaseStatus.CLOSED:
        raise ValueError("Cannot apply a hold to a closed case")
    reason = _clean_text(data.get("reason"), field="reason", max_len=2000)
    expires_at = data.get("expires_at")
    if isinstance(expires_at, str) and expires_at:
        try:
            expires_at = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("expires_at must be an ISO datetime") from exc
    elif expires_at is not None and not isinstance(expires_at, datetime):
        raise ValueError("expires_at must be an ISO datetime")
    hold = risk_service.apply_hold(
        db,
        actor=actor,
        scope=str(data.get("scope") or "").upper(),
        target_type=str(data.get("target_type") or "").upper(),
        target_id=str(data.get("target_id") or ""),
        reason=reason,
        restaurant_id=case.restaurant_id,
        case_id=case.id,
        expires_at=expires_at,
        commit=False,
    )
    case.updated_at = _utcnow()
    case.version += 1
    _notify_case(
        db,
        case,
        event_type="RISK_HOLD_APPLIED",
        title=f"Temporary hold applied on case {case.case_ref}",
        body=(
            f"A reversible {hold.scope.value} hold was applied ({hold.hold_ref}). "
            "You can respond or appeal; the hold can be released after review."
        ),
        include_diner=hold.target_type == "DINER",
        include_merchant=hold.target_type == "RESTAURANT",
        include_admins=True,
        exclude_user_ids=[actor.id],
    )
    authz_service.record_audit(
        db,
        actor=actor,
        action="CASE_HOLD_APPLIED",
        target_type="risk_hold",
        target_id=hold.id,
        restaurant_id=case.restaurant_id,
        metadata={
            "case_id": case.id,
            "scope": hold.scope.value,
            "target_type": hold.target_type,
            "target_id": hold.target_id,
            "reversible": True,
        },
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, "ADMIN")


def release_case_hold(
    db: Session, case_id: str, hold_id: str, actor: User, data: dict
) -> dict:
    authz_service.ensure_permission(db, actor, "holds:manage")
    case = _get_case_or_404(db, case_id)
    hold = db.get(RiskHold, hold_id)
    if hold is None or hold.case_id != case.id:
        raise ValueError("Hold not found on this case")
    reason = _clean_text(data.get("reason"), field="reason", max_len=2000)
    risk_service.release_hold(
        db, hold_id, actor, reason, restaurant_id=None, commit=False
    )
    case.updated_at = _utcnow()
    case.version += 1
    _notify_case(
        db,
        case,
        event_type="RISK_HOLD_RELEASED",
        title=f"Temporary hold released on case {case.case_ref}",
        body=f"The reversible {hold.scope.value} hold ({hold.hold_ref}) was released.",
        include_diner=hold.target_type == "DINER",
        include_merchant=hold.target_type == "RESTAURANT",
        include_admins=True,
        exclude_user_ids=[actor.id],
    )
    authz_service.record_audit(
        db,
        actor=actor,
        action="CASE_HOLD_RELEASED",
        target_type="risk_hold",
        target_id=hold.id,
        restaurant_id=case.restaurant_id,
        metadata={"case_id": case.id, "reason": reason},
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, "ADMIN")


# ---------------------------------------------------------------------------
# Appeals and closing
# ---------------------------------------------------------------------------
def file_appeal(db: Session, case_id: str, actor: User, data: dict) -> dict:
    case = _get_case_or_404(db, case_id)
    if actor.role == UserRole.DINER:
        authz_service.ensure_permission(db, actor, "appeals:create_own")
        if case.complainant_user_id != actor.id:
            raise PermissionError("Case is outside your scope")
        party = "DINER"
        viewer = "DINER"
    elif actor.role in (UserRole.RESTAURANT, UserRole.STAFF):
        restaurant = authz_service.resolve_actor_restaurant(db, actor)
        if restaurant is None:
            raise PermissionError("No approved restaurant scope")
        authz_service.ensure_permission(db, actor, "appeals:create_scoped", restaurant.id)
        if case.restaurant_id != restaurant.id:
            raise PermissionError("Case belongs to another restaurant")
        party = "MERCHANT"
        viewer = "MERCHANT"
    else:
        raise PermissionError("Admins decide appeals and cannot file them")
    if case.status not in {
        RiskCaseStatus.DECISION,
        RiskCaseStatus.ACTION,
        RiskCaseStatus.NO_ACTION,
    }:
        raise ValueError(
            f"Appeals can only be filed after a decision (current status: {case.status.value})"
        )
    pending = (
        db.query(MerchantAppeal)
        .filter(
            MerchantAppeal.case_id == case.id,
            MerchantAppeal.status.in_([AppealStatus.PENDING, AppealStatus.UNDER_REVIEW]),
        )
        .first()
    )
    if pending is not None:
        raise ValueError("An appeal is already pending on this case")
    prior_by_party = (
        db.query(MerchantAppeal)
        .filter(
            MerchantAppeal.case_id == case.id,
            MerchantAppeal.appellant_party == party,
        )
        .first()
    )
    if prior_by_party is not None:
        raise ValueError("This party has already appealed this case")
    reason = _clean_text(data.get("reason"), field="reason", max_len=5000)
    now = _utcnow()
    appeal = MerchantAppeal(
        case_id=case.id,
        appellant_user_id=actor.id,
        appellant_party=party,
        reason=reason,
        status=AppealStatus.PENDING,
        created_at=now,
    )
    db.add(appeal)
    db.flush()
    previous = case.status
    case.status = RiskCaseStatus.APPEAL
    case.updated_at = now
    case.version += 1
    _add_action(
        db,
        case,
        actor=actor,
        actor_role=authz_service.actor_principal_label(db, actor),
        action="APPEAL_FILED",
        from_status=previous.value,
        to_status=RiskCaseStatus.APPEAL.value,
        notes=reason[:1000],
        metadata={"appeal_id": appeal.id, "appellant_party": party},
    )
    _notify_case(
        db,
        case,
        event_type="APPEAL_FILED",
        title=f"Appeal filed on case {case.case_ref}",
        body=f"A {party} appeal was filed on case {case.case_ref}. A final review is pending.",
        include_diner=True,
        include_merchant=True,
        include_admins=True,
        exclude_user_ids=[actor.id],
    )
    authz_service.record_audit(
        db,
        actor=actor,
        action="CASE_APPEAL_FILED",
        target_type="merchant_appeal",
        target_id=appeal.id,
        restaurant_id=case.restaurant_id,
        metadata={
            "case_id": case.id,
            "case_ref": case.case_ref,
            "appellant_party": party,
            "from_status": previous.value,
            "to_status": RiskCaseStatus.APPEAL.value,
        },
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, viewer)


def decide_appeal(
    db: Session, case_id: str, appeal_id: str, actor: User, data: dict
) -> dict:
    authz_service.ensure_permission(db, actor, "cases:manage")
    case = _get_case_or_404(db, case_id)
    appeal = db.get(MerchantAppeal, appeal_id)
    if appeal is None or appeal.case_id != case.id:
        raise ValueError("Appeal not found on this case")
    if appeal.status not in (AppealStatus.PENDING, AppealStatus.UNDER_REVIEW):
        raise ValueError("Appeal has already been decided")
    if case.status != RiskCaseStatus.APPEAL:
        raise ValueError(
            f"Case must be in APPEAL status to decide an appeal (current: {case.status.value})"
        )
    accepted = data.get("accepted")
    if not isinstance(accepted, bool):
        raise ValueError("accepted must be true or false")
    notes = _clean_text(data.get("notes"), field="notes", max_len=5000)
    now = _utcnow()
    appeal.status = AppealStatus.ACCEPTED if accepted else AppealStatus.REJECTED
    appeal.decision_notes = notes
    appeal.decided_by_user_id = actor.id
    appeal.decided_at = now
    case.status = RiskCaseStatus.FINAL_REVIEW
    case.updated_at = now
    case.version += 1
    _add_action(
        db,
        case,
        actor=actor,
        actor_role=authz_service.ADMIN,
        action="APPEAL_DECIDED",
        from_status=RiskCaseStatus.APPEAL.value,
        to_status=RiskCaseStatus.FINAL_REVIEW.value,
        notes=notes[:1000],
        metadata={
            "appeal_id": appeal.id,
            "accepted": accepted,
            "appeal_status": appeal.status.value,
        },
    )
    released_holds: list[str] = []
    if accepted:
        active_holds = (
            db.query(RiskHold)
            .filter(
                RiskHold.case_id == case.id,
                RiskHold.status == RiskHoldStatus.ACTIVE,
            )
            .all()
        )
        for hold in active_holds:
            release_reason = f"Released because appeal {appeal.id} was accepted"
            risk_service.release_hold(
                db,
                hold.id,
                actor,
                release_reason,
                restaurant_id=None,
                commit=False,
            )
            authz_service.record_audit(
                db,
                actor=actor,
                action="CASE_HOLD_RELEASED",
                target_type="risk_hold",
                target_id=hold.id,
                restaurant_id=case.restaurant_id,
                metadata={
                    "case_id": case.id,
                    "appeal_id": appeal.id,
                    "reason": release_reason,
                },
            )
            released_holds.append(hold.id)
    _notify_case(
        db,
        case,
        event_type="APPEAL_DECIDED",
        title=f"Appeal {'accepted' if accepted else 'rejected'} on case {case.case_ref}",
        body=(
            f"The appeal was {'accepted' if accepted else 'rejected'}. {notes}"
            + (" Any active reversible holds were released." if accepted else "")
        ),
        include_diner=True,
        include_merchant=True,
        include_admins=False,
        exclude_user_ids=[actor.id],
    )
    authz_service.record_audit(
        db,
        actor=actor,
        action="CASE_APPEAL_DECIDED",
        target_type="merchant_appeal",
        target_id=appeal.id,
        restaurant_id=case.restaurant_id,
        metadata={
            "case_id": case.id,
            "accepted": accepted,
            "notes": notes,
            "released_hold_ids": released_holds,
        },
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, "ADMIN")


def close_case(db: Session, case_id: str, actor: User, data: dict) -> dict:
    authz_service.ensure_permission(db, actor, "cases:manage")
    case = _get_case_or_404(db, case_id)
    if case.status not in {
        RiskCaseStatus.ACTION,
        RiskCaseStatus.NO_ACTION,
        RiskCaseStatus.FINAL_REVIEW,
    }:
        raise ValueError(
            f"Case must be decided (ACTION, NO_ACTION or FINAL_REVIEW) before closing (current: {case.status.value})"
        )
    pending = (
        db.query(MerchantAppeal)
        .filter(
            MerchantAppeal.case_id == case.id,
            MerchantAppeal.status.in_([AppealStatus.PENDING, AppealStatus.UNDER_REVIEW]),
        )
        .first()
    )
    if pending is not None:
        raise ValueError("Decide the pending appeal before closing the case")
    notes = _clean_text(data.get("notes"), field="notes", required=False, max_len=5000)
    previous = case.status
    now = _utcnow()
    case.status = RiskCaseStatus.CLOSED
    case.closed_at = now
    case.updated_at = now
    case.version += 1
    complaint = (
        db.query(CustomerComplaint)
        .filter(CustomerComplaint.case_id == case.id)
        .first()
    )
    if complaint is not None:
        complaint.status = RiskCaseStatus.CLOSED.value
        complaint.updated_at = now
    _add_action(
        db,
        case,
        actor=actor,
        actor_role=authz_service.ADMIN,
        action="CASE_CLOSED",
        from_status=previous.value,
        to_status=RiskCaseStatus.CLOSED.value,
        notes=notes or None,
        metadata={"resolution_outcome": case.resolution_outcome},
    )
    _notify_case(
        db,
        case,
        event_type="CASE_CLOSED",
        title=f"Case {case.case_ref} closed",
        body=f"Case {case.case_ref} was closed. {notes}".strip(),
        include_diner=True,
        include_merchant=True,
        include_admins=False,
        exclude_user_ids=[actor.id],
    )
    authz_service.record_audit(
        db,
        actor=actor,
        action="RISK_CASE_CLOSED",
        target_type="risk_case",
        target_id=case.id,
        restaurant_id=case.restaurant_id,
        metadata={
            "case_ref": case.case_ref,
            "from_status": previous.value,
            "resolution_outcome": case.resolution_outcome,
            "notes": notes,
        },
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, "ADMIN")


def link_signal_to_case(db: Session, case_id: str, actor: User, signal_id: str) -> dict:
    authz_service.ensure_permission(db, actor, "cases:manage")
    case = _get_case_or_404(db, case_id)
    signal = db.get(FraudSignal, signal_id)
    if signal is None:
        raise ValueError("Risk signal not found")
    if case.restaurant_id and signal.restaurant_id and case.restaurant_id != signal.restaurant_id:
        raise PermissionError("Signal belongs to another restaurant")
    signal.status = RiskSignalStatus.CASE_LINKED
    _add_action(
        db,
        case,
        actor=actor,
        actor_role=authz_service.ADMIN,
        action="SIGNAL_LINKED",
        from_status=case.status.value,
        to_status=case.status.value,
        notes=f"Linked signal {signal.signal_ref} ({signal.rule_code} v{signal.rule_version})",
        metadata={
            "signal_id": signal.id,
            "rule_code": signal.rule_code,
            "rule_version": signal.rule_version,
            "score": signal.score,
            "threat_type": signal.threat_type,
        },
    )
    authz_service.record_audit(
        db,
        actor=actor,
        action="CASE_SIGNAL_LINKED",
        target_type="risk_case",
        target_id=case.id,
        restaurant_id=case.restaurant_id,
        metadata={"signal_id": signal.id, "rule_code": signal.rule_code},
    )
    db.commit()
    db.refresh(case)
    return _serialize_detail(db, case, actor, "ADMIN")


# ---------------------------------------------------------------------------
# Case notification history
# ---------------------------------------------------------------------------
def list_notifications(db: Session, actor: User, *, limit: int = 100) -> list[dict]:
    q = db.query(CaseNotification).filter(
        CaseNotification.recipient_user_id == actor.id
    )
    rows = (
        q.order_by(CaseNotification.created_at.desc())
        .limit(min(max(limit, 1), 500))
        .all()
    )
    return [_serialize_notification(r) for r in rows]


def mark_notification_read(db: Session, notification_id: str, actor: User) -> dict:
    row = db.get(CaseNotification, notification_id)
    if row is None or row.recipient_user_id != actor.id:
        raise ValueError("Notification not found")
    if row.read_at is None:
        row.read_at = _utcnow()
    db.commit()
    db.refresh(row)
    return _serialize_notification(row)
