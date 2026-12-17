"""Phase 2 trust, fraud/risk and dispute models (F01-F03).

All records are append-only where they represent evidence, decisions,
actions or notifications. Holds are explicitly reversible and never delete or
overwrite financial/audit history.
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Integer, String,
    Text, UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RiskSeverity(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class RiskSignalStatus(str, enum.Enum):
    OPEN = "OPEN"
    REVIEWED = "REVIEWED"
    DISMISSED = "DISMISSED"
    ESCALATED = "ESCALATED"
    CASE_LINKED = "CASE_LINKED"


class RiskCaseStatus(str, enum.Enum):
    OPEN = "OPEN"
    TRIAGE = "TRIAGE"
    EVIDENCE_COLLECTION = "EVIDENCE_COLLECTION"
    MERCHANT_RESPONSE = "MERCHANT_RESPONSE"
    DECISION = "DECISION"
    ACTION = "ACTION"
    NO_ACTION = "NO_ACTION"
    APPEAL = "APPEAL"
    FINAL_REVIEW = "FINAL_REVIEW"
    CLOSED = "CLOSED"


class RiskCaseType(str, enum.Enum):
    COMPLAINT = "COMPLAINT"
    FRAUD_INVESTIGATION = "FRAUD_INVESTIGATION"


class ComplaintCategory(str, enum.Enum):
    BYPASS = "BYPASS"
    UNHONOURED_OFFER = "UNHONOURED_OFFER"
    PAYMENT = "PAYMENT"
    REWARD = "REWARD"
    BOOKING = "BOOKING"
    OTHER = "OTHER"


class RiskEvidenceKind(str, enum.Enum):
    NOTE = "NOTE"
    RECEIPT = "RECEIPT"
    SCREENSHOT = "SCREENSHOT"
    LINK = "LINK"
    SYSTEM_RECORD = "SYSTEM_RECORD"
    MERCHANT_STATEMENT = "MERCHANT_STATEMENT"
    CUSTOMER_STATEMENT = "CUSTOMER_STATEMENT"
    ADMIN_NOTE = "ADMIN_NOTE"


class AppealStatus(str, enum.Enum):
    PENDING = "PENDING"
    UNDER_REVIEW = "UNDER_REVIEW"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class RiskHoldStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    RELEASED = "RELEASED"


class RiskHoldScope(str, enum.Enum):
    REWARD_EARNING = "REWARD_EARNING"
    REWARD_REDEMPTION = "REWARD_REDEMPTION"
    PAYMENT_SETTLEMENT = "PAYMENT_SETTLEMENT"
    OFFER_PUBLISHING = "OFFER_PUBLISHING"


class RiskRuleVersion(Base):
    """Versioned, server-side risk rule definition. Immutable per (code, version)."""
    __tablename__ = "risk_rule_versions"
    __table_args__ = (
        UniqueConstraint("rule_code", "version", name="uq_risk_rule_code_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    rule_code: Mapped[str] = mapped_column(String(100), index=True)
    version: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    threat_type: Mapped[str] = mapped_column(String(64), index=True)
    deterministic_guard: Mapped[bool] = mapped_column(Boolean, default=False)
    default_severity: Mapped[RiskSeverity] = mapped_column(Enum(RiskSeverity), default=RiskSeverity.LOW)
    score: Mapped[int] = mapped_column(Integer, default=10)
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FraudSignal(Base):
    """Server-generated risk signal with rule version, provenance and evidence."""
    __tablename__ = "fraud_signals"
    __table_args__ = (
        CheckConstraint("score >= 0 AND score <= 100", name="ck_fraud_signal_score_range"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    signal_ref: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    rule_code: Mapped[str] = mapped_column(String(100), index=True)
    rule_version: Mapped[str] = mapped_column(String(32))
    rule_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("risk_rule_versions.id"), nullable=True, index=True
    )
    threat_type: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[RiskSeverity] = mapped_column(Enum(RiskSeverity), default=RiskSeverity.LOW, index=True)
    score: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[RiskSignalStatus] = mapped_column(
        Enum(RiskSignalStatus), default=RiskSignalStatus.OPEN, index=True
    )
    deterministic_guard: Mapped[bool] = mapped_column(Boolean, default=False)
    restaurant_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("restaurants.id"), nullable=True, index=True
    )
    diner_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True, index=True
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True, index=True
    )
    source_type: Mapped[str] = mapped_column(String(64), index=True)
    source_id: Mapped[str] = mapped_column(String(120), index=True)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}")
    provenance_json: Mapped[str] = mapped_column(Text, default="{}")
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class RiskDecision(Base):
    """Explainable risk decision. Advisory by default; no score-based punishments."""
    __tablename__ = "risk_decisions"
    __table_args__ = (
        CheckConstraint("risk_score >= 0 AND risk_score <= 100", name="ck_risk_decision_score_range"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    decision_ref: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    subject_type: Mapped[str] = mapped_column(String(32), index=True)
    subject_id: Mapped[str] = mapped_column(String(36), index=True)
    restaurant_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("restaurants.id"), nullable=True, index=True
    )
    diner_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True, index=True
    )
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    signal_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    rule_versions_json: Mapped[str] = mapped_column(Text, default="[]")
    recommendation: Mapped[str] = mapped_column(String(64), default="MANUAL_REVIEW")
    applied_action: Mapped[str] = mapped_column(String(64), default="NONE")
    rationale: Mapped[str] = mapped_column(Text)
    is_advisory: Mapped[bool] = mapped_column(Boolean, default=True)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=True)
    decided_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RiskCase(Base):
    __tablename__ = "risk_cases"
    __table_args__ = (
        CheckConstraint("version >= 1", name="ck_risk_case_version_positive"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_ref: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    case_type: Mapped[RiskCaseType] = mapped_column(Enum(RiskCaseType), default=RiskCaseType.COMPLAINT, index=True)
    status: Mapped[RiskCaseStatus] = mapped_column(
        Enum(RiskCaseStatus), default=RiskCaseStatus.OPEN, index=True
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("restaurants.id"), nullable=True, index=True
    )
    complainant_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True, index=True
    )
    subject_diner_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=True, index=True
    )
    summary: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(16), default="NORMAL")
    assigned_admin_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    related_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    related_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolution_outcome: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    version: Mapped[int] = mapped_column(Integer, default=1)


class CustomerComplaint(Base):
    __tablename__ = "customer_complaints"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id: Mapped[str] = mapped_column(String(36), ForeignKey("risk_cases.id"), unique=True, index=True)
    complainant_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(String(36), ForeignKey("restaurants.id"), index=True)
    category: Mapped[ComplaintCategory] = mapped_column(Enum(ComplaintCategory), index=True)
    description: Mapped[str] = mapped_column(Text)
    booking_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("offer_bookings.id"), nullable=True)
    claim_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("offer_claims.id"), nullable=True)
    transaction_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("transactions.id"), nullable=True)
    offer_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("offers.id"), nullable=True)
    reward_entitlement_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("reward_entitlements.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), default="OPEN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RiskEvidence(Base):
    """Append-only evidence record with content hash and hash chain per case."""
    __tablename__ = "risk_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id: Mapped[str] = mapped_column(String(36), ForeignKey("risk_cases.id"), index=True)
    submitted_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    submitted_role: Mapped[str] = mapped_column(String(32))
    evidence_type: Mapped[RiskEvidenceKind] = mapped_column(Enum(RiskEvidenceKind))
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_text: Mapped[str] = mapped_column(Text)
    reference_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(128))
    previous_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    chain_hash: Mapped[str] = mapped_column(String(128))
    visibility: Mapped[str] = mapped_column(String(32), default="ALL_PARTIES", index=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CaseAction(Base):
    __tablename__ = "case_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id: Mapped[str] = mapped_column(String(36), ForeignKey("risk_cases.id"), index=True)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(64), index=True)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MerchantAppeal(Base):
    """Appeal filed by either party against a case decision."""
    __tablename__ = "merchant_appeals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id: Mapped[str] = mapped_column(String(36), ForeignKey("risk_cases.id"), index=True)
    appellant_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    appellant_party: Mapped[str] = mapped_column(String(16))  # MERCHANT or DINER
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[AppealStatus] = mapped_column(Enum(AppealStatus), default=AppealStatus.PENDING, index=True)
    decision_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RiskHold(Base):
    """Explicitly reversible hold blocking a guarded future action until released."""
    __tablename__ = "risk_holds"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    hold_ref: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    case_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("risk_cases.id"), nullable=True, index=True)
    signal_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("fraud_signals.id"), nullable=True, index=True)
    scope: Mapped[RiskHoldScope] = mapped_column(Enum(RiskHoldScope), index=True)
    target_type: Mapped[str] = mapped_column(String(32), index=True)
    target_id: Mapped[str] = mapped_column(String(36), index=True)
    restaurant_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("restaurants.id"), nullable=True, index=True
    )
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[RiskHoldStatus] = mapped_column(
        Enum(RiskHoldStatus), default=RiskHoldStatus.ACTIVE, index=True
    )
    is_reversible: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    released_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    release_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CaseNotification(Base):
    """In-app case notification history. No external delivery is claimed."""
    __tablename__ = "case_notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id: Mapped[str] = mapped_column(String(36), ForeignKey("risk_cases.id"), index=True)
    recipient_user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    recipient_role: Mapped[str] = mapped_column(String(32))
    channel: Mapped[str] = mapped_column(String(32), default="IN_APP")
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    delivery_status: Mapped[str] = mapped_column(String(32), default="AVAILABLE_IN_APP")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
