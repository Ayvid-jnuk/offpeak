"""Versioned fraud threat register and server-side integrity rule catalog (F01/F02).

Every rule is deterministic and inspectable. Scores are advisory; only a
narrow deterministic integrity guard may apply an explicitly reversible hold,
and every decision records its rule versions, provenance and evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class RuleDefinition:
    rule_code: str
    version: str
    name: str
    description: str
    threat_type: str
    deterministic_guard: bool
    default_severity: str
    score: int
    config: dict[str, Any] = field(default_factory=dict)


# The threat register maps every backlog §8.1 threat to prevention, detection
# and proportionate enforcement. Enforcement is always advisory/human reviewed
# except for narrow deterministic, reversible integrity guards.
THREAT_REGISTER: list[dict[str, Any]] = [
    {
        "threat_type": "BYPASS",
        "title": "Merchant offers same discount off-platform / unhonoured deal",
        "prevention": "Clear merchant agreement; verified payments for benefits; server-issued quotes.",
        "detection": "Customer complaints and controlled investigation; offer-claim conversion is not treated as proof of fraud.",
        "enforcement": "Human review, warning or proportionate contractual remedy only after evidence; appeal available.",
        "rule_codes": ["OFF_PLATFORM_BYPASS_COMPLAINT"],
    },
    {
        "threat_type": "FAKE_SALES",
        "title": "Fake or duplicate restaurant-paid transactions",
        "prevention": "Signed simulated provider verification, one verified payment per claim/intent, immutable double-entry journal.",
        "detection": "Duplicate transaction scan, self-payment/linked-identity checks, refund clusters and provenance snapshots.",
        "enforcement": "Advisory signals; deterministic duplicate guards; reversible holds with appeal, never score-only punishment.",
        "rule_codes": [
            "DUPLICATE_TRANSACTION_RECORD",
            "FAKE_SALE_SELF_PAYMENT",
            "FAKE_SALE_LINKED_IDENTITY",
        ],
    },
    {
        "threat_type": "COLLUSION",
        "title": "Merchant/customer collusion for rewards",
        "prevention": "Unique dining occasion, one qualifying visit per day, tier caps, self-pay rejection.",
        "detection": "Repeated small bills, linked contact identity, refund-after-reward-redemption patterns.",
        "enforcement": "Reverse ineligible earning only through reviewed case/hold with notice and appeal; never model-score bans.",
        "rule_codes": [
            "COLLUSION_REPEATED_SMALL_BILLS",
            "COLLUSION_LINKED_IDENTITY",
            "SUSPICIOUS_REFUND_AFTER_REWARD_REDEMPTION",
        ],
    },
    {
        "threat_type": "SPLIT_BILL",
        "title": "Split bills to farm loyalty",
        "prevention": "One qualifying check-in per restaurant/diner/day; one qualifying occasion per calendar day.",
        "detection": "Adjacent same-day payments for the same diner/restaurant; merged into one qualification, never double counted.",
        "enforcement": "Eligibility dedupe only; additional signals are advisory for human review to avoid false positives.",
        "rule_codes": ["SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY"],
    },
    {
        "threat_type": "REPLAY",
        "title": "QR/token/booking/webhook replay",
        "prevention": "Short-lived signed quotes, one-time booking validation and redemption, provider event dedup.",
        "detection": "Repeated booking validation, claim/reward redemption or provider-event traces with provenance.",
        "enforcement": "Deterministic denial of the replayed action; audit evidence retained for review.",
        "rule_codes": [
            "BOOKING_VALIDATION_REPLAY",
            "CLAIM_REDEMPTION_REPLAY",
            "REWARD_REDEMPTION_REPLAY",
            "PROVIDER_EVENT_REPLAY",
        ],
    },
    {
        "threat_type": "FAKE_BOOKING",
        "title": "Fake bookings or out-of-scope validations",
        "prevention": "Server-signed quotes, atomic capacity, restaurant-scoped RBAC for validation.",
        "detection": "Scan for validated bookings whose validator is not scoped to the booking's restaurant; replay attempts.",
        "enforcement": "Deterministic validation denial and reversibility investigation; evidence preserved.",
        "rule_codes": ["FAKE_BOOKING_VALIDATION", "BOOKING_VALIDATION_REPLAY"],
    },
    {
        "threat_type": "SUSPICIOUS_REFUND",
        "title": "Suspicious refund clusters or refund-after-reward",
        "prevention": "Admin-only refund simulation, idempotency, compensating journals, loyalty/qualification reversal.",
        "detection": "Refund clusters in a short window, refund after reward consumption, excessive refund ratio.",
        "enforcement": "Advisory escalation and reversible holds only; never automatic fund seizure or permanent ban.",
        "rule_codes": [
            "SUSPICIOUS_REFUND_CLUSTER",
            "SUSPICIOUS_REFUND_AFTER_REWARD_REDEMPTION",
            "SUSPICIOUS_REFUND_RATIO",
        ],
    },
    {
        "threat_type": "SUSPICIOUS_REWARD",
        "title": "Suspicious reward issuance/redemption",
        "prevention": "Budgeted single-use entitlements, one-time codes, restaurant-bound redemption.",
        "detection": "Reward redemption velocity and replay attempts; refunded-payment reward scans.",
        "enforcement": "Advisory review and reversible REWARD_EARNING/REWARD_REDEMPTION holds with appeal.",
        "rule_codes": ["REWARD_REDEMPTION_VELOCITY", "REWARD_REDEMPTION_REPLAY"],
    },
    {
        "threat_type": "PRICE_INFLATION",
        "title": "Price inflation / fake discounts",
        "prevention": "Immutable versioned menu price history and baseline snapshots in signed quotes.",
        "detection": "Complaint evidence and versioned price snapshots for investigation.",
        "enforcement": "Human review, offer remediation and customer remedy; no automatic penalty from one signal.",
        "rule_codes": ["OFF_PLATFORM_BYPASS_COMPLAINT"],
    },
    {
        "threat_type": "GHOST_REDEMPTION",
        "title": "Staff granting ghost redemptions",
        "prevention": "Staff-specific RBAC, restaurant scoping, immutable audit events and one-time codes.",
        "detection": "Replay attempts, fake validation scans and audit trail review.",
        "enforcement": "Evidence-based review; revoke staff permissions proportionately with appeal and audit.",
        "rule_codes": ["CLAIM_REDEMPTION_REPLAY", "FAKE_BOOKING_VALIDATION"],
    },
    {
        "threat_type": "ACCOUNT_FARMING",
        "title": "Account farming and abnormal qualification velocity",
        "prevention": "Phone verification, one visit per day, tier windows and caps.",
        "detection": "Repeated small bills and linked identity signals; privacy-aware, no sensitive-trait scoring.",
        "enforcement": "Step-up/verification or reversible hold after review, with appeal; never blanket device bans.",
        "rule_codes": ["COLLUSION_REPEATED_SMALL_BILLS", "SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY"],
    },
    {
        "threat_type": "RATE_ABUSE",
        "title": "Bot scraping / coupon abuse",
        "prevention": "Authentication, signed claims/quotes and server validation.",
        "detection": "Abuse signals and replay traces; human triage.",
        "enforcement": "Challenge/throttle/deny invalid action; reversible and auditable.",
        "rule_codes": ["BOOKING_VALIDATION_REPLAY", "CLAIM_REDEMPTION_REPLAY"],
    },
    {
        "threat_type": "INSIDER",
        "title": "Insider financial manipulation",
        "prevention": "Separation of duties, immutable ledger and audit events, owner-only approvals.",
        "detection": "Audit log review, scoped-validator scans and admin action history.",
        "enforcement": "Incident protocol and external review; no unilateral fund seizure.",
        "rule_codes": ["FAKE_BOOKING_VALIDATION", "DUPLICATE_TRANSACTION_RECORD"],
    },
]


RULES: dict[str, RuleDefinition] = {
    "BOOKING_VALIDATION_REPLAY": RuleDefinition(
        rule_code="BOOKING_VALIDATION_REPLAY",
        version="1.0.0",
        name="Booking validation replay",
        description="A previously validated booking code was presented again.",
        threat_type="REPLAY",
        deterministic_guard=True,
        default_severity="MEDIUM",
        score=35,
        config={"reversible_hold_scope": None},
    ),
    "CLAIM_REDEMPTION_REPLAY": RuleDefinition(
        rule_code="CLAIM_REDEMPTION_REPLAY",
        version="1.0.0",
        name="Claim redemption replay",
        description="A redeemed or cancelled claim code was presented again.",
        threat_type="REPLAY",
        deterministic_guard=True,
        default_severity="MEDIUM",
        score=35,
        config={"reversible_hold_scope": None},
    ),
    "REWARD_REDEMPTION_REPLAY": RuleDefinition(
        rule_code="REWARD_REDEMPTION_REPLAY",
        version="1.0.0",
        name="Reward redemption replay",
        description="A redeemed reward code was presented again.",
        threat_type="REPLAY",
        deterministic_guard=True,
        default_severity="MEDIUM",
        score=35,
        config={"reversible_hold_scope": None},
    ),
    "PROVIDER_EVENT_REPLAY": RuleDefinition(
        rule_code="PROVIDER_EVENT_REPLAY",
        version="1.0.0",
        name="Simulated provider event replay observed",
        description="A duplicate signed simulated provider event was safely deduplicated.",
        threat_type="REPLAY",
        deterministic_guard=False,
        default_severity="LOW",
        score=10,
        config={"dedupe": True},
    ),
    "DUPLICATE_TRANSACTION_RECORD": RuleDefinition(
        rule_code="DUPLICATE_TRANSACTION_RECORD",
        version="1.0.0",
        name="Duplicate transaction record for one verified payment",
        description="More than one transaction row references the same verified simulated payment.",
        threat_type="FAKE_SALES",
        deterministic_guard=True,
        default_severity="HIGH",
        score=85,
        config={"reversible_hold_scope": "REWARD_EARNING"},
    ),
    "FAKE_SALE_SELF_PAYMENT": RuleDefinition(
        rule_code="FAKE_SALE_SELF_PAYMENT",
        version="1.0.0",
        name="Self-payment linked to restaurant owner",
        description="A verified simulated payment has the restaurant owner as diner.",
        threat_type="FAKE_SALES",
        deterministic_guard=True,
        default_severity="CRITICAL",
        score=95,
        config={"reversible_hold_scope": "REWARD_EARNING"},
    ),
    "FAKE_SALE_LINKED_IDENTITY": RuleDefinition(
        rule_code="FAKE_SALE_LINKED_IDENTITY",
        version="1.0.0",
        name="Diner identity matches restaurant contact",
        description="Diner phone or email matches the restaurant contact identity.",
        threat_type="FAKE_SALES",
        deterministic_guard=False,
        default_severity="MEDIUM",
        score=45,
        config={"reversible_hold_scope": None},
    ),
    "FAKE_BOOKING_VALIDATION": RuleDefinition(
        rule_code="FAKE_BOOKING_VALIDATION",
        version="1.0.0",
        name="Booking validated by out-of-scope user",
        description="A validated booking's validator is not the restaurant owner or active staff.",
        threat_type="FAKE_BOOKING",
        deterministic_guard=True,
        default_severity="HIGH",
        score=75,
        config={"reversible_hold_scope": None},
    ),
    "SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY": RuleDefinition(
        rule_code="SPLIT_BILL_MULTIPLE_PAYMENTS_SAME_DAY",
        version="1.0.0",
        name="Multiple same-day payments for same diner and restaurant",
        description="More than one verified simulated payment occurred for the same diner/restaurant/day; only one visit qualifies.",
        threat_type="SPLIT_BILL",
        deterministic_guard=False,
        default_severity="MEDIUM",
        score=35,
        config={"min_payments": 2, "reversible_hold_scope": None},
    ),
    "COLLUSION_REPEATED_SMALL_BILLS": RuleDefinition(
        rule_code="COLLUSION_REPEATED_SMALL_BILLS",
        version="1.0.0",
        name="Repeated small bills in short window",
        description="Three or more verified payments for the same diner/restaurant in 24 hours with small collected amounts.",
        threat_type="COLLUSION",
        deterministic_guard=False,
        default_severity="MEDIUM",
        score=50,
        config={"min_payments": 3, "window_hours": 24, "small_bill_cents": 50000},
    ),
    "COLLUSION_LINKED_IDENTITY": RuleDefinition(
        rule_code="COLLUSION_LINKED_IDENTITY",
        version="1.0.0",
        name="Linked diner/restaurant contact identity",
        description="Diner and restaurant share a contact phone or email and may be colluding.",
        threat_type="COLLUSION",
        deterministic_guard=False,
        default_severity="MEDIUM",
        score=45,
        config={"reversible_hold_scope": None},
    ),
    "SUSPICIOUS_REFUND_CLUSTER": RuleDefinition(
        rule_code="SUSPICIOUS_REFUND_CLUSTER",
        version="1.0.0",
        name="Refund cluster",
        description="Two or more completed simulated refunds for the same restaurant/diner within 24 hours.",
        threat_type="SUSPICIOUS_REFUND",
        deterministic_guard=False,
        default_severity="MEDIUM",
        score=50,
        config={"min_refunds": 2, "window_hours": 24},
    ),
    "SUSPICIOUS_REFUND_RATIO": RuleDefinition(
        rule_code="SUSPICIOUS_REFUND_RATIO",
        version="1.0.0",
        name="High refund ratio",
        description="Simulated refunded amount is at least the configured share of collected simulated amount.",
        threat_type="SUSPICIOUS_REFUND",
        deterministic_guard=False,
        default_severity="MEDIUM",
        score=45,
        config={"min_collected_cents": 1, "ratio_percent": 50},
    ),
    "SUSPICIOUS_REFUND_AFTER_REWARD_REDEMPTION": RuleDefinition(
        rule_code="SUSPICIOUS_REFUND_AFTER_REWARD_REDEMPTION",
        version="1.0.0",
        name="Refund after reward redemption",
        description="A refund occurred after this diner redeemed a reward at the same restaurant.",
        threat_type="COLLUSION",
        deterministic_guard=False,
        default_severity="HIGH",
        score=60,
        config={"reversible_hold_scope": None},
    ),
    "REWARD_REDEMPTION_VELOCITY": RuleDefinition(
        rule_code="REWARD_REDEMPTION_VELOCITY",
        version="1.0.0",
        name="Reward redemption velocity",
        description="Multiple reward redemptions by the same diner at the same restaurant on one day.",
        threat_type="SUSPICIOUS_REWARD",
        deterministic_guard=False,
        default_severity="MEDIUM",
        score=40,
        config={"min_redemptions": 2, "reversible_hold_scope": None},
    ),
    "OFF_PLATFORM_BYPASS_COMPLAINT": RuleDefinition(
        rule_code="OFF_PLATFORM_BYPASS_COMPLAINT",
        version="1.0.0",
        name="Off-platform bypass complaint",
        description="A customer complaint reports a possible bypass or unhonoured offer; investigation required, not proof.",
        threat_type="BYPASS",
        deterministic_guard=False,
        default_severity="LOW",
        score=30,
        config={"reversible_hold_scope": None},
    ),
}
