# A01–A04 Evidence Register

**Status:** 0 artifacts verified. All rows are `NOT STARTED` or `BLOCKED` until
primary artifacts exist.

**Rules**
- One row per required artifact. Update status only with a linked artifact
  reference and verifier initials.
- Allowed statuses: `NOT STARTED`, `IN PROGRESS`, `RECEIVED`, `VERIFIED`,
  `REJECTED`, `BLOCKED`.
- Restricted artifacts (signed contracts, personal data, credentials) are stored
  outside this repo. Record storage label and SHA-256 only.
- No row may be marked `VERIFIED` by the person who created the artifact alone;
  require a second verifier (founder + counsel/provider/merchant as applicable).

## A01 — Merchant economics and commission definition

| Evidence ID | Required artifact | Source / owner | Acceptance check | Repo-visible reference | Restricted storage label | SHA-256 | Status | Verifier |
|---|---|---|---|---|---|---|---|---|
| A01-E01 | Resolved commission-base decision record | Founder + accountant/counsel | Answers backlog §0 items 3, 7: VAT/tax, tips, provider fees, refunds/partial refunds, reward redemption, cash sales, rounding, plan switching | `templates/A01-decision-record.md` (blank) | — | — | `NOT STARTED` | — |
| A01-E02 | Signed full-bill example | Founder + merchant | Uses approved commission base, integer minor units, explicit rounding, signature and date | `templates/A01-signed-example.md` (blank) | — | — | `NOT STARTED` | — |
| A01-E03 | Signed partial-refund example | Founder + merchant | Refund adjustment and commission reversal calculated on the approved base; balances | `templates/A01-signed-example.md` (blank) | — | — | `NOT STARTED` | — |
| A01-E04 | Signed full-refund example | Founder + merchant | Refunded amount excluded from commission base; compensating entries shown | `templates/A01-signed-example.md` (blank) | — | — | `NOT STARTED` | — |
| A01-E05 | Signed reward-only bill example | Founder + merchant | No commission on genuinely free reward redemption (unless contract explicitly provides for an additional paid bill); reward cost shown separately | `templates/A01-signed-example.md` (blank) | — | — | `NOT STARTED` | — |
| A01-E06 | Signed annual-plan example | Founder + merchant | Fixed annual fee, no 15% transaction commission on covered sales; verification still required; fair-use boundary stated | `templates/A01-signed-example.md` (blank) | — | — | `NOT STARTED` | — |
| A01-E07 | Signed cash-sale / non-integrated-payment treatment example | Founder + merchant | Explicit treatment: commissionable or not, verification route, or excluded with rationale | `templates/A01-signed-example.md` (blank) | — | — | `NOT STARTED` | — |
| A01-E08 | Reward benefit terms (D-005–D-007) | Founder + merchant | Gold/Platinum/Silver caps, qualifying spend/periods, exclusions and grace/dispute notes recorded | `templates/open-decisions.md` (blank) | — | — | `NOT STARTED` | — |

## A02 — Payment provider due diligence and legal approval

| Evidence ID | Required artifact | Source / owner | Acceptance check | Repo-visible reference | Restricted storage label | SHA-256 | Status | Verifier |
|---|---|---|---|---|---|---|---|---|
| A02-E01 | Provider long-list / short-list record | Founder | Candidate licensed providers identified; no capability assumed before written response | `templates/A02-provider-response.md` (blank) | — | — | `NOT STARTED` | — |
| A02-E02 | Written provider capability response(s) | Payment provider | Signed/written answers on licensing, marketplace collection, split settlement, payouts, refunds, chargebacks, APIs, webhooks, reconciliation, fees, data security | `templates/A02-provider-response.md` (blank) | — | — | `NOT STARTED` | — |
| A02-E03 | Provider commercial term sheet / draft agreement | Founder + provider | Fees, settlement timing, liability, reversal/chargeback handling, data processing, sandbox/production terms | — | — | — | `NOT STARTED` | — |
| A02-E04 | Sandbox access confirmation | Payment provider | Sandbox credentials issued; environment separated from production; no real money | — | — | — | `NOT STARTED` | — |
| A02-E05 | Sandbox verification test evidence | Founder / engineering | Redacted logs/results for signature validation, amount/currency/reference checks, duplicate callback replay, unknown/timeout, refund, reconciliation mismatch | `templates/A02-sandbox-evidence-log.md` (blank) | — | — | `NOT STARTED` | — |
| A02-E06 | Written legal review of payment structure | Nepal counsel | Entity, licensing, client-funds custody, marketplace/settlement model, consumer, tax and privacy review in writing | `templates/A04-legal-review-record.md` (blank) | — | — | `NOT STARTED` | — |
| A02-E07 | Selected payment model decision | Founder + counsel | Written decision: integrated split-settlement / invoiced commission / postpone, with rationale and fallback | `templates/open-decisions.md` (blank) | — | — | `NOT STARTED` | — |
| A02-E08 | Provider regulatory status verification | Founder + counsel | Current licence/authorisation checked with primary NRB source and dated | — | — | — | `NOT STARTED` | — |

## A03 — Merchant interviews and willingness-to-pay

| Evidence ID | Required artifact | Source / owner | Acceptance check | Repo-visible reference | Restricted storage label | SHA-256 | Status | Verifier |
|---|---|---|---|---|---|---|---|---|
| A03-E01 | Interview plan and target cluster decision | Founder | One dense walkable cluster selected and verified on the ground (candidate Jhamsikhel–Pulchowk, subject to validation) | `templates/A03-recruitment-tracker.md` (blank) | — | — | `NOT STARTED` | — |
| A03-E02 | 20 completed interview records | Founder / interviewer | 20 distinct qualifying merchant owner/operator interviews; structured records; no fabricated entries | `templates/A03-interview-record.md` (blank) | — | — | `NOT STARTED` | — |
| A03-E03 | Consent and recording records | Founder / interviewee | Consent captured per interview; PII stored separately; anonymised repository notes | — | — | — | `NOT STARTED` | — |
| A03-E04 | Willingness-to-pay evidence and analysis | Founder | Per-merchant plan preference at tested 15% commission / annual option; pass criterion (≥5 willing paid pilots with clear economics) assessed | `templates/A03-interview-record.md` (blank) | — | — | `NOT STARTED` | — |
| A03-E05 | 5 credible paid-pilot commitments | Founder + merchants | Written commitments naming pilot terms/plan, location, contact, conditions and signatures or verifiable written confirmation | `templates/A03-pilot-commitment.md` (blank) | — | — | `NOT STARTED` | — |
| A03-E06 | Reward willingness-to-pay evidence | Founder | Per-merchant reward budget opt-in / projected unit economics for at least 3 merchants (backlog §1.4 hypothesis) | — | — | — | `NOT STARTED` | — |
| A03-E07 | Interview findings summary | Founder | Negative and positive findings reported; no unsupported market-size claims; open risks listed | — | — | — | `NOT STARTED` | — |

## A04 — Versioned merchant terms, diner terms and consent

| Evidence ID | Required artifact | Source / owner | Acceptance check | Repo-visible reference | Restricted storage label | SHA-256 | Status | Verifier |
|---|---|---|---|---|---|---|---|---|
| A04-E01 | Legal entity and jurisdiction decision | Founder + counsel | Contracting entity, ownership and Nepal jurisdiction recorded | `templates/open-decisions.md` (blank) | — | — | `NOT STARTED` | — |
| A04-E02 | Merchant terms v1.0 draft | Founder + counsel | Covers all required clauses: plans (15% vs annual, no double charge), commission base, rewards, fraud/appeal, settlement, fees, termination, dispute/remedy, privacy, audit rights, fair use | `templates/A04-terms-version-manifest.md` (blank) | — | — | `NOT STARTED` | — |
| A04-E03 | Diner terms v1.0 draft | Founder + counsel | Covers eligibility, genuine offer terms, no hidden fees, payment/refund, reward expiry/availability, complaints/remedy, privacy/consent, dispute process | `templates/A04-terms-version-manifest.md` (blank) | — | — | `NOT STARTED` | — |
| A04-E04 | Counsel review and approval record | Nepal counsel | Written review with reviewer, date, version, issues resolved and approval scope | `templates/A04-legal-review-record.md` (blank) | — | — | `NOT STARTED` | — |
| A04-E05 | Terms version manifest and publication record | Founder | Immutable version IDs, effective dates, change log, publication location and archive | `templates/A04-terms-version-manifest.md` (blank) | — | — | `NOT STARTED` | — |
| A04-E06 | Explicit consent capture evidence | Founder / engineering | Flow records user/merchant identity, terms version ID, timestamp, action; consent is separate from general signup; audit trail demonstrated | — | — | — | `NOT STARTED` | — |
| A04-E07 | Hidden-fee review | Founder + counsel | Fee disclosure matrix matches A01 economics; no fee undisclosed in terms or checkout; reviewed and signed | `templates/A04-legal-review-record.md` (blank) | — | — | `NOT STARTED` | — |
| A04-E08 | Dispute and remedy process document | Founder + counsel | Timelines, channels, escalation, merchant response, appeal, customer remedy and records retention defined | — | — | — | `NOT STARTED` | — |
| A04-E09 | Terms acceptance records for pilot merchants | Founder | Each of the 5 pilot merchants accepted a specific terms version | — | — | — | `NOT STARTED` | — |

## Open executive decisions (backlog §0) — prerequisite tracking

| # | Decision | Status | Blocker for |
|---|---|---|---|
| 1 | Legal contracting entity, ownership and jurisdiction; Nepal counsel review | `NOT STARTED` | A02, A04 |
| 2 | Licensed provider and marketplace/split settlement/API capability | `NOT STARTED` | A02, payments build |
| 3 | Annual plan price and service/volume terms | `NOT STARTED` | A01, A03, A04 |
| 4 | Whether annual-plan payments must be processed or merely verified | `NOT STARTED` | A01, A02 |
| 5 | Gold/Platinum qualifying spend, frequency, grace period, caps by category | `NOT STARTED` | A01, A04, loyalty build |
| 6 | Treatment of earned rewards on pause/leave/stock-out/closure | `NOT STARTED` | A01, A04 |
| 7 | Commission treatment for VAT/tax, tips, provider fees, refunds, partial refunds, reward redemptions, cash sales | `NOT STARTED` | A01 |
| 8 | Reliable demand/occupancy data merchants can supply in pilot | `NOT STARTED` | A03, intelligence build |
