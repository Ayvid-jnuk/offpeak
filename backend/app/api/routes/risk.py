from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.db.session import get_db
from app.models.user import User
from app.schemas.risk import (
    AppealCreateRequest, AppealDecisionRequest, CaseCloseRequest,
    CaseDecisionRequest, CaseEvidenceRequest, CaseTransitionRequest,
    ComplaintCreateRequest, EvidenceSubmitRequest, HoldCreateRequest,
    HoldReleaseRequest, InvestigationCaseCreateRequest, MerchantResponseRequest,
    RuleVersionCreateRequest, SignalLinkRequest, SignalReviewRequest,
)
from app.services import authz_service, case_service, risk_service

admin_router = APIRouter(prefix="/api/v1/admin", tags=["admin risk & cases"])
cases_router = APIRouter(prefix="/api/v1/cases", tags=["cases"])
complaints_router = APIRouter(prefix="/api/v1/complaints", tags=["complaints"])


def _handle(db: Session, exc: Exception):
    db.rollback()
    if isinstance(exc, PermissionError):
        raise HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, ValueError):
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(status_code=code, detail=msg)
    raise exc


# ---------------------------------------------------------------------------
# Admin: risk rules, signals, decisions, holds, integrity scan
# ---------------------------------------------------------------------------
@admin_router.get("/risk/threat-register")
def threat_register(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        authz_service.ensure_permission(db, admin, "risk:read")
    except PermissionError as exc:
        _handle(db, exc)
    return risk_service.threat_register_payload()


@admin_router.get("/risk/rules")
def list_risk_rules(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        rows = risk_service.list_rule_versions(db, admin)
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)
    return [risk_service.serialize_rule_version(r) for r in rows]


@admin_router.post("/risk/rules")
def create_risk_rule_version(
    payload: RuleVersionCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        row = risk_service.create_rule_version(
            db, admin, payload.model_dump(exclude_none=True)
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)
    return risk_service.serialize_rule_version(row)


@admin_router.get("/risk/signals")
def list_risk_signals(
    restaurant_id: str | None = None,
    status: str | None = None,
    rule_code: str | None = None,
    limit: int = 200,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        rows = risk_service.list_signals_admin(
            db,
            admin,
            restaurant_id=restaurant_id,
            status=status,
            rule_code=rule_code,
            limit=limit,
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)
    return [risk_service.serialize_signal(r) for r in rows]


@admin_router.post("/risk/signals/{signal_id}/review")
def review_risk_signal(
    signal_id: str,
    payload: SignalReviewRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        row = risk_service.review_signal(
            db, signal_id, admin, payload.status, notes=payload.notes
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)
    return risk_service.serialize_signal(row)


@admin_router.get("/risk/decisions")
def list_risk_decisions(
    restaurant_id: str | None = None,
    limit: int = 200,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        rows = risk_service.list_decisions_admin(
            db, admin, restaurant_id=restaurant_id, limit=limit
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)
    return [risk_service.serialize_decision(r) for r in rows]


@admin_router.post("/risk/integrity-scan")
def run_integrity_scan(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return risk_service.run_integrity_scan(db, admin)
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.get("/risk/holds")
def list_risk_holds(
    restaurant_id: str | None = None,
    status: str | None = None,
    limit: int = 200,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        rows = risk_service.list_holds_admin(
            db, admin, restaurant_id=restaurant_id, status=status, limit=limit
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)
    return [risk_service.serialize_hold(r) for r in rows]


@admin_router.post("/risk/holds")
def create_risk_hold(
    payload: HoldCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        hold = risk_service.apply_hold(
            db,
            actor=admin,
            scope=payload.scope,
            target_type=payload.target_type,
            target_id=payload.target_id,
            reason=payload.reason,
            restaurant_id=payload.restaurant_id,
            case_id=payload.case_id,
            expires_at=payload.expires_at,
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)
    return risk_service.serialize_hold(hold)


@admin_router.post("/risk/holds/{hold_id}/release")
def release_risk_hold(
    hold_id: str,
    payload: HoldReleaseRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        hold = risk_service.release_hold(
            db, hold_id, admin, payload.reason, restaurant_id=None
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)
    return risk_service.serialize_hold(hold)


# ---------------------------------------------------------------------------
# Admin: cases
# ---------------------------------------------------------------------------
@admin_router.get("/cases")
def admin_list_cases(
    status: str | None = None,
    case_type: str | None = None,
    restaurant_id: str | None = None,
    priority: str | None = None,
    limit: int = 200,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.list_cases(
            db,
            admin,
            status=status,
            case_type=case_type,
            restaurant_id=restaurant_id,
            priority=priority,
            limit=limit,
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.post("/cases")
def admin_create_investigation_case(
    payload: InvestigationCaseCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.create_investigation_case(
            db, admin, payload.model_dump()
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.get("/cases/{case_id}")
def admin_get_case(
    case_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.get_case_detail(db, case_id, admin)
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.post("/cases/{case_id}/transition")
def admin_transition_case(
    case_id: str,
    payload: CaseTransitionRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.transition_case(db, case_id, admin, payload.model_dump())
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.post("/cases/{case_id}/evidence")
def admin_add_case_evidence(
    case_id: str,
    payload: CaseEvidenceRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.add_evidence(db, case_id, admin, payload.model_dump())
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.post("/cases/{case_id}/decision")
def admin_record_case_decision(
    case_id: str,
    payload: CaseDecisionRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.record_decision(db, case_id, admin, payload.model_dump())
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.post("/cases/{case_id}/holds")
def admin_apply_case_hold(
    case_id: str,
    payload: HoldCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.apply_case_hold(db, case_id, admin, payload.model_dump())
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.post("/cases/{case_id}/holds/{hold_id}/release")
def admin_release_case_hold(
    case_id: str,
    hold_id: str,
    payload: HoldReleaseRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.release_case_hold(
            db, case_id, hold_id, admin, payload.model_dump()
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.post("/cases/{case_id}/appeals/{appeal_id}/decide")
def admin_decide_appeal(
    case_id: str,
    appeal_id: str,
    payload: AppealDecisionRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.decide_appeal(
            db, case_id, appeal_id, admin, payload.model_dump()
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.post("/cases/{case_id}/close")
def admin_close_case(
    case_id: str,
    payload: CaseCloseRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.close_case(db, case_id, admin, payload.model_dump())
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.post("/cases/{case_id}/signals")
def admin_link_signal(
    case_id: str,
    payload: SignalLinkRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.link_signal_to_case(
            db, case_id, admin, payload.signal_id
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@admin_router.get("/cases/{case_id}/evidence/verify")
def admin_verify_case_evidence(
    case_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        return case_service.verify_evidence_chain(db, case_id)
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


# ---------------------------------------------------------------------------
# Complaints intake (diner)
# ---------------------------------------------------------------------------
@complaints_router.post("")
def submit_complaint(
    payload: ComplaintCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return case_service.create_complaint(db, user, payload.model_dump())
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@complaints_router.get("/mine")
def my_complaints(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return case_service.list_cases(db, user)
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


# ---------------------------------------------------------------------------
# Scoped cases: diner, merchant and admin self-service
# ---------------------------------------------------------------------------
@cases_router.get("")
def list_my_cases(
    status: str | None = None,
    case_type: str | None = None,
    restaurant_id: str | None = None,
    priority: str | None = None,
    limit: int = 200,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return case_service.list_cases(
            db,
            user,
            status=status,
            case_type=case_type,
            restaurant_id=restaurant_id,
            priority=priority,
            limit=limit,
        )
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@cases_router.get("/notifications")
def my_case_notifications(
    limit: int = 100,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return case_service.list_notifications(db, user, limit=limit)
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@cases_router.post("/notifications/{notification_id}/read")
def read_case_notification(
    notification_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return case_service.mark_notification_read(db, notification_id, user)
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@cases_router.get("/{case_id}")
def get_my_case(
    case_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return case_service.get_case_detail(db, case_id, user)
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@cases_router.post("/{case_id}/evidence")
def add_case_evidence(
    case_id: str,
    payload: EvidenceSubmitRequest | CaseEvidenceRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        data = payload.model_dump()
        if isinstance(payload, EvidenceSubmitRequest):
            data["visibility"] = None
        return case_service.add_evidence(db, case_id, user, data)
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@cases_router.post("/{case_id}/respond")
def merchant_case_response(
    case_id: str,
    payload: MerchantResponseRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return case_service.merchant_respond(db, case_id, user, payload.model_dump())
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)


@cases_router.post("/{case_id}/appeal")
def file_case_appeal(
    case_id: str,
    payload: AppealCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return case_service.file_appeal(db, case_id, user, payload.model_dump())
    except (PermissionError, ValueError) as exc:
        _handle(db, exc)
