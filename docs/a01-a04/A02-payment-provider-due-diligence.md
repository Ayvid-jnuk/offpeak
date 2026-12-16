# A02 — Payment Provider Due Diligence and Legal Approval

**Priority:** P0  
**Backlog acceptance criteria:** Supported sandbox and written marketplace/settlement fit.  
**Gate status:** `BLOCKED` — no provider response, sandbox proof or legal approval.

## 1. Objective and guardrails

Verify **in writing** that a suitably authorised Nepal payment partner can
lawfully support Off-Peak's intended flow. Do not assume or claim any
capability before written provider confirmation and counsel review.

Hard rules from backlog §0 D-010 and §7:

- Payments/settlements via a suitably authorised Nepal payment partner.
- Never assume Off-Peak can hold client funds.
- Do not claim escrow, wallet balance, instant settlement or merchant splits
  without contractual confirmation.
- If splits are unsupported, choose a lawful invoiced commission model or
  postpone integrated collection. Never simulate settlement as real.
- Local timeout is `UNKNOWN/RECONCILE`, not failure of money movement.
- No provider capability may be recorded as `SUPPORTED` from a sales
  conversation alone.

## 2. Provider due-diligence questions

Send to each candidate provider; record verbatim written answers in
[`templates/A02-provider-response.md`](templates/A02-provider-response.md).

### A. Regulatory and entity
1. Legal entity name, registration, current Nepal Rastra Bank licence/authority
   (licence number and scope), and who holds customer funds.
2. Does Off-Peak need a separate licence/entity or registration to operate the
   marketplace model? What local entity/account is required?
3. Sanctions/AML/KYC obligations and merchant underwriting process for
   restaurants.

### B. Money flow and settlement fit
4. Which collection model is contractually supported: marketplace collection on
   behalf of merchants, merchant-of-record per merchant, payment facilitation,
   or direct merchant collection with verification only?
5. Is **merchant-level split settlement** supported? If yes, how are commission
   retention and merchant payout calculated and timed?
6. If splits are not supported, is an invoiced-commission model supported
   (merchant receives settlement; Off-Peak invoices commission)? What reports
   prove the base?
7. Who is the legal beneficiary of funds at each stage? Can Off-Peak ever hold
   client funds under the proposed contract?
8. Payout schedule and bank account verification (settlement destinations).
9. Treatment of failed payouts, bank outages and reconciliation adjustments.

### C. Transaction lifecycle
10. Supported payment methods (QR, wallet, card, bank, etc.), currencies
    (`NPR`) and whether partial capture/authorisation exists.
11. Full/partial refunds, reversals and chargeback/dispute handling: APIs,
    time limits, fees, liability and notification.
12. API semantics: idempotency keys, transaction references, finality states,
    timeout/unknown status, server status fetch, and whether webhook order is
    guaranteed.
13. Webhook signature mechanism, replay/retry policy, event ID uniqueness and
    recommended verification procedure (server-to-server).
14. Daily/periodic settlement statements and reconciliation APIs/files, including
    delayed success, missing callbacks, duplicate IDs and adjustment lines.

### D. Commercial, security and operations
15. Pricing: onboarding, per-transaction, settlement, refund, chargeback,
    payout and optional service fees; who bears each fee.
16. Sandbox availability, credentials, test cards/accounts, test scenarios and
    whether sandbox moves any real money.
17. Production go-live timeline, underwriting lead time and support/SLA.
18. Data security/compliance (PCI scope, encryption, data residency, PII
    handling), incident notification and uptime/maintenance commitments.
19. Contracting documents required: agreement, term sheet, data-processing
    terms, prohibited-business policy.

## 3. Unverified capability matrix

Complete only from written provider responses and counsel confirmation. Every
row starts `UNVERIFIED`; allowed values: `CONFIRMED_WRITTEN`,
`CONFIRMED_CONTRACT`, `NOT_SUPPORTED`, `UNVERIFIED`, `SANDBOX_PROVEN`.

| Capability required by backlog | Provider A | Provider B | Evidence ref | Status |
|---|---|---|---|---|
| Licensed/authorised Nepal PSP/PSO status verified with primary source | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Lawful collection model without Off-Peak holding client funds | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Merchant-level split settlement (if claimed) | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Fallback invoiced-commission model supported (if no split) | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| NPR currency and required payment methods | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Server-to-server status verification and signed webhooks | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Idempotency/dedupe and duplicate callback replay handling | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Explicit unknown/timeout resolution via status fetch | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Full/partial refunds and reversal APIs | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Chargeback/dispute notification and evidence | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Settlement payout destination verification | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Settlement statements and reconciliation API/files | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Fee schedule and fee allocation | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Sandbox access without real money movement | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Contractual settlement timing and SLA | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |
| Data protection, residency and security commitments | UNVERIFIED | UNVERIFIED | — | `UNVERIFIED` |

## 4. Sandbox proof plan (execution later, with provider access)

Record execution evidence in [`templates/A02-sandbox-evidence-log.md`](templates/A02-sandbox-evidence-log.md).
Do not build production payment integration until Phase 0 gate passes; this
plan defines what must be demonstrated in the provider's sandbox.

Required test cases (mirroring backlog §7.5):
1. Happy path: create intent → provider pending → success via signed callback
   + server status fetch; verify amount, currency, merchant, order ID, finality.
2. Duplicate callback replayed 100× → same result, no double posting.
3. Delayed success after local timeout → resolved by status fetch / reconciliation,
   never fake failure or fake success.
4. Invalid signature → rejected and logged without state change.
5. Wrong amount / wrong currency / wrong merchant → fail closed and anomaly
   queue.
6. Reordered/out-of-order events.
7. Full refund and partial refund + resulting settlement statement lines.
8. Chargeback/dispute notification (if sandbox supports) or written limitation.
9. Settlement statement reconciliation including mismatch/duplicate/missing line.
10. Provider outage / lost reply behaviour documented.

For each case record: case ID, timestamp, environment, redacted request/response
reference, provider event ID (redacted), expected vs observed state, pass/fail,
evidence checksum, executor and verifier. No real card/customer data.

## 5. Nepal legal review checklist (counsel input required)

- [ ] Contracting entity, ownership, jurisdiction and local registrations.
- [ ] NRB licensing/authorisation position for Off-Peak and chosen provider.
- [ ] Whether Off-Peak may ever hold client funds under the chosen flow.
- [ ] Marketplace/split settlement or invoiced-commission model lawful; draft
      merchant settlement clause reviewed.
- [ ] Merchant onboarding/KYC/AML duties and consumer protection obligations.
- [ ] VAT/tax treatment of commission, discounts and provider fees (with
      accountant).
- [ ] Refund, reversal, dispute and customer remedy obligations.
- [ ] Privacy/data protection and payment data handling.
- [ ] Written approval or list of blocking issues recorded in
      [`templates/A04-legal-review-record.md`](templates/A04-legal-review-record.md).

## 6. Validation checklist (A02)

- [ ] Written provider responses received for at least one candidate and
      cross-checked against public/primary regulatory records.
- [ ] Capability matrix completed only with written/contract/sandbox evidence.
- [ ] Chosen money-flow model documented and lawful per counsel.
- [ ] Sandbox access confirmed; no real money movement.
- [ ] Sandbox test evidence recorded for required cases with pass/fail.
- [ ] Fee allocation and settlement timing stated contractually.
- [ ] Fail-closed and unknown-state rules accepted in writing.
- [ ] Legal review record signed; critical blockers resolved or gate remains
      `BLOCKED`.
- [ ] Evidence register rows A02-E01–A02-E08 updated.

## 7. Evidence requirements

Written provider responses, term sheet/draft contract, sandbox access record,
redacted sandbox logs, regulatory verification with date/source, and counsel's
written review. Store contracts/credentials outside the repo; keep checksums
and references in the evidence register.
