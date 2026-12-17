from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# F01/F02: risk rules, signals, holds
# ---------------------------------------------------------------------------
class RuleVersionCreateRequest(BaseModel):
    rule_code: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=32)
    name: str | None = Field(default=None, max_length=255)
    description: str | None = None
    threat_type: str | None = Field(default=None, max_length=64)
    deterministic_guard: bool | None = None
    score: int = Field(ge=0, le=100)
    severity: str = "LOW"
    config: dict[str, Any] = Field(default_factory=dict)


class SignalReviewRequest(BaseModel):
    status: str
    notes: str | None = Field(default=None, max_length=2000)


class HoldCreateRequest(BaseModel):
    scope: str
    target_type: str
    target_id: str = Field(min_length=1, max_length=36)
    reason: str = Field(min_length=3, max_length=2000)
    restaurant_id: str | None = None
    case_id: str | None = None
    expires_at: datetime | None = None


class HoldReleaseRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


# ---------------------------------------------------------------------------
# F03: complaints, cases, evidence, responses, appeals
# ---------------------------------------------------------------------------
class EvidenceSubmitRequest(BaseModel):
    evidence_type: str = "NOTE"
    title: str | None = Field(default=None, max_length=255)
    content_text: str = Field(min_length=1, max_length=10000)
    reference_ref: str | None = Field(default=None, max_length=500)


class ComplaintCreateRequest(BaseModel):
    restaurant_id: str = Field(min_length=1, max_length=36)
    category: str
    description: str = Field(min_length=1, max_length=5000)
    booking_id: str | None = None
    claim_id: str | None = None
    transaction_id: str | None = None
    offer_id: str | None = None
    reward_entitlement_id: str | None = None
    priority: str | None = None
    evidence: list[EvidenceSubmitRequest] = Field(default_factory=list, max_length=5)


class InvestigationCaseCreateRequest(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)
    restaurant_id: str | None = None
    subject_diner_id: str | None = None
    signal_id: str | None = None
    priority: str | None = None


class CaseTransitionRequest(BaseModel):
    status: str
    notes: str | None = Field(default=None, max_length=5000)
    assigned_admin_id: str | None = None


class CaseEvidenceRequest(BaseModel):
    evidence_type: str = "NOTE"
    title: str | None = Field(default=None, max_length=255)
    content_text: str = Field(min_length=1, max_length=10000)
    reference_ref: str | None = Field(default=None, max_length=500)
    visibility: str | None = None
    metadata: dict[str, Any] | None = None


class MerchantResponseRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    reference_ref: str | None = Field(default=None, max_length=500)


class CaseDecisionRequest(BaseModel):
    outcome: str
    notes: str = Field(min_length=1, max_length=5000)


class AppealCreateRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=5000)


class AppealDecisionRequest(BaseModel):
    accepted: bool
    notes: str = Field(min_length=1, max_length=5000)


class CaseCloseRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=5000)


class SignalLinkRequest(BaseModel):
    signal_id: str = Field(min_length=1, max_length=36)
