# Phase 0 — A01–A04 Execution Pack

**Source of truth:** [`productbacklog.md`](../../productbacklog.md) (v1.0, 11 Nov 2026)  
**Scope:** EPIC A items A01–A04 only. No new roadmap, no product feature work.  
**Pack status:** PREPARED / EXTERNAL EVIDENCE OUTSTANDING — **NOT PASSED**

> **Status rule (backlog §19):** If evidence is missing, the status is `BLOCKED`, never
> silently `PASS`. Nothing in this repository is a signed agreement, provider
> commitment, merchant validation, or legal approval. Every external-evidence
> cell starts blank and must be filled only from the primary source.

## 1. What this pack is

Preparation material for executing the four P0 validation deliverables in
Phase 0 (backlog §12, §13):

| ID | Deliverable | Backlog acceptance criteria | Current gate status |
|---|---|---|---|
| A01 | Written merchant economics and commission definition | Signed examples for full, partial, refunded and reward-only bills | **BLOCKED** — templates only; no signed examples |
| A02 | Payment provider due diligence and legal approval | Supported sandbox and written marketplace/settlement fit | **BLOCKED** — questionnaires only; no provider or counsel response |
| A03 | Merchant interviews / willingness-to-pay | 20 interviews; 5 credible paid-pilot commitments | **BLOCKED** — 0/20 interviews, 0/5 commitments |
| A04 | Versioned merchant terms and diner terms | Legal review, explicit consent, no hidden fees, dispute/remedy process | **BLOCKED** — clause checklists and version templates only; no counsel approval |

Phase 0 exit requires all four gates evidenced. Only then does the next
development milestone start: the **staging-only simulated
offer/payment/reward loop** described in the backlog (§4.3, §4.4, §7.2–7.5,
§12 EPIC D/E, §13).

## 2. Prepared technically vs requires external input

### Can be prepared now (in this repo)

- Canonical definitions, calculation rules and sign-off templates for A01.
- Provider due-diligence questionnaire, unverified capability matrix, sandbox
  evidence log and legal-review checklist for A02.
- Interview guide, recruitment tracker, consent script, pilot-commitment
  template and WTP scoring rubric for A03.
- Versioning policy, clause checklists, consent-evidence checklist and legal
  review record template for A04.
- Evidence register, per-item validation checklists and the Phase 0 exit gate.

### Requires external input (cannot be fabricated here)

| Owner / source | Required output |
|---|---|
| Founder / product owner | Commercial terms to test: annual-plan price/coverage, reward caps (D-005–D-007), plan switching rules, complaint SLA, contracting entity details |
| Nepal legal counsel | Entity/jurisdiction review, merchant and diner terms review, payment/consumer/tax/privacy review, sign-off record |
| Payment provider(s) | Written capability confirmation, regulatory status, contract/term sheet, sandbox credentials, sandbox test results |
| Merchants (prospective pilot) | 20 interviews with records, 5 credible paid-pilot commitments, signed economic examples |
| Provider sandbox + counsel | Executed sandbox transaction evidence and written marketplace/settlement-fit confirmation |
| Founder / diner representative | Explicit consent flow evidence (terms version, timestamp, actor, audit trail) and legal-approved terms text |
| Founder / accountant | Resolution of open commission-base questions: VAT/tax, tips, provider fees, refunds, partial refunds, reward-only bills, cash sales |

The backlog's open executive decisions (backlog §0, items 1–8) must be resolved
before implementation freeze. They are tracked in
[`templates/open-decisions.md`](templates/open-decisions.md).

## 3. Evidence handling rules

1. **No fabricated or placeholder evidence.** A template with blank fields is
   `NOT STARTED`, not evidence. Never write `SIGNED`, `APPROVED`, `SUPPORTED`,
   or `PASS` in a status field without the primary artifact.
2. **Signed contracts, personal data, interview recordings and provider
   credentials are not committed to this repository.** Store them in a
   restricted-access location controlled by the founder. Record only:
   artifact type, owner, date, version/reference, SHA-256 checksum, storage
   location label and verifier in the evidence register.
3. **Personal data minimisation.** Interview notes use participant IDs, not
   names, in repository-visible files. Consent records are retained separately.
4. **Primary source required.** Provider capabilities need written provider
   confirmation (and sandbox proof where relevant); legal approval needs a
   counsel review record; merchant economics needs merchant/founder signatures
   on the priced examples.
5. **Version pinning.** Terms and financial examples carry a version or date;
   changes create a new version instead of overwriting historical signatures.

## 4. Pack contents

| File | Purpose |
|---|---|
| [`01-evidence-register.md`](01-evidence-register.md) | Central register of required artifacts, owners, acceptance criteria and status |
| [`A01-merchant-economics.md`](A01-merchant-economics.md) | Definitions, calculation rules, scenario matrix, validation checklist |
| [`A02-payment-provider-due-diligence.md`](A02-payment-provider-due-diligence.md) | Provider questions, capability matrix, sandbox + legal checklists |
| [`A03-merchant-discovery.md`](A03-merchant-discovery.md) | Interview plan, recruitment, WTP evidence and commitment criteria |
| [`A04-terms-and-consent.md`](A04-terms-and-consent.md) | Terms versioning, clause checklists, consent evidence, legal review gate |
| [`templates/open-decisions.md`](templates/open-decisions.md) | Backlog §0 executive decision resolution log |
| [`templates/A01-signed-example.md`](templates/A01-signed-example.md) | Per-scenario signed economics worksheet (one per scenario) |
| [`templates/A01-decision-record.md`](templates/A01-decision-record.md) | Commission-base and rounding decision record |
| [`templates/A02-provider-response.md`](templates/A02-provider-response.md) | Provider due-diligence response log |
| [`templates/A02-sandbox-evidence-log.md`](templates/A02-sandbox-evidence-log.md) | Sandbox test-case evidence log |
| [`templates/A03-recruitment-tracker.md`](templates/A03-recruitment-tracker.md) | 20-interview recruitment tracker (participant IDs only) |
| [`templates/A03-interview-record.md`](templates/A03-interview-record.md) | Structured interview record and WTP capture |
| [`templates/A03-pilot-commitment.md`](templates/A03-pilot-commitment.md) | Credible paid-pilot commitment evidence template |
| [`templates/A04-legal-review-record.md`](templates/A04-legal-review-record.md) | Counsel review and approval record |
| [`templates/A04-terms-version-manifest.md`](templates/A04-terms-version-manifest.md) | Terms version, publication and consent evidence manifest |
| [`templates/PHASE-0-GATE-CHECKLIST.md`](templates/PHASE-0-GATE-CHECKLIST.md) | Exit gate checklist and handoff conditions to staging simulation |

## 5. Phase 0 exit gate (summary)

A01–A04 are complete **only when**:

- [ ] A01: Founder-approved decision records and merchant-signed economic
      examples exist for every required bill scenario (full, partial refund,
      full refund, reward-only, plus annual-plan and cash-sale treatment).
- [ ] A02: At least one licensed Nepal payment partner has confirmed in
      writing a lawful marketplace/settlement model and sandbox access, and
      Nepal counsel has approved the payment/legal structure.
- [ ] A03: 20 completed interviews are recorded, 5 credible paid-pilot
      commitments are documented with commercial terms, and the WTP pass
      criterion is assessed.
- [ ] A04: Merchant terms and diner terms have a version ID, counsel review
      record, explicit consent capture evidence, no hidden fees, and a
      documented dispute/remedy process.
- [ ] Evidence register entries are `VERIFIED` with artifact references and
      checksums; no critical open item remains.

If any item is unchecked, status remains **BLOCKED** and the simulated loop
build does not start.

## 6. Handoff to the next milestone (after Phase 0 passes)

Once Phase 0 evidence is verified, the next development milestone is the
**staging-only simulated offer/payment/reward loop** from the backlog. It must
carry these Phase 0 inputs as constraints:

- A01 commission base, rounding rules and plan-aware fee rules.
- A02 chosen provider contract model and fail-closed/unknown-state rules.
- A03 verified pilot merchant assumptions and explicit non-guarantees.
- A04 approved terms version IDs and consent records.
- Explicit `SIMULATED`/sandbox labelling; no real money movement and no
  production claims.
