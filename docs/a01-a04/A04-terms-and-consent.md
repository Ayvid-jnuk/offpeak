# A04 — Versioned Merchant Terms and Diner Terms

**Priority:** P0  
**Backlog acceptance criteria:** Legal review, explicit consent, no hidden fees, dispute/remedy process.  
**Gate status:** `BLOCKED` — clause checklists and templates only; no legal review, no final terms, no consent evidence.

> **Not legal advice.** This file is an engineering/operations preparation
> checklist. Final terms must be drafted and reviewed by qualified Nepal
> counsel under the decided contracting entity (open decision #1).

## 1. Objective

Have versioned, counsel-reviewed merchant and diner terms that are consistent
with A01 economics and A02 payment structure, explicitly consented to, free of
hidden fees, and backed by a clear dispute and remedy process.

## 2. Versioning policy

- Every published terms document has an immutable version ID
  (e.g. `merchant-terms-2026-11-11-v1.0`, `diner-terms-2026-11-11-v1.0`) and
  effective date.
- Published versions are archived and never overwritten; any change creates a
  new version with a change log and re-consent requirement where material.
- Consent records pin the exact version accepted. Record consent separately
  from general account creation; no pre-ticked consent.
- Merchant contract versions are pinned per eligible charge (backlog §6.1).
- Existing accepted bookings/issued entitlements follow the version/terms in
  force when accepted/issued unless a compliant customer remedy applies.

## 3. Required clause checklist — Merchant terms

Mark each clause `PRESENT`, `MISSING`, `COUNSEL INPUT REQUIRED` after drafting.

### Plans and economics
- [ ] Plan choices: Performance (15% on eligible completed paid transactions,
      zero annual fee) and Annual (fixed fee TBD, no 15% on covered sales); one
      active plan per location, explicit switching rules.
- [ ] Exact commission base per A01 decision record: collected eligible
      discounted payment; excludes refunded amounts; explicit treatment of
      VAT/tax, tips, provider fees, reward redemptions, cash sales; no double
      deduction of discount.
- [ ] Integer minor-unit/rounding policy and statement/receipt availability.
- [ ] Annual-plan fair-use/volume boundaries specified before sale and remedy
      for exceeding; no silent term changes.
- [ ] No double charging; provider processing fees separately and clearly
      allocated.
- [ ] Settlement timing, payout destination verification, statements,
      reconciliation and adjustments tied to A02 provider contract.
- [ ] Invoiced commission fallback if no split settlement (if applicable).

### Offers, rewards and customer promises
- [ ] Merchant controls pricing, offer windows, capacity and budgets; approval
      of published offers/schedules.
- [ ] Merchant must honour valid accepted bookings/quotes and disclosed deal
      terms; customer remedy for unhonoured offers.
- [ ] Reward program optional; predeclared eligible items, stock, schedule,
      monthly budget and entitlements (D-004–D-007).
- [ ] Pause future earning rules and treatment of already-issued valid
      entitlements (open decision #6).
- [ ] No misleading reference prices/discounts; price history and audit.

### Risk, fraud, disputes and termination
- [ ] Merchant obligations re off-platform bypass, fake transactions, staff
      conduct; investigation process with notice, evidence and appeal.
- [ ] No automatic fines, fund seizure or unreviewable permanent bans;
      proportionate contract-based enforcement subject to legal advice.
- [ ] Complaint/customer dispute intake and merchant response timelines.
- [ ] Case/appeal process, evidence retention, reversible holds.
- [ ] Suspension/termination, wind-down, outstanding entitlements and final
      settlement treatment.
- [ ] Liability, indemnity, force majeure, insurance (as counsel advises).
- [ ] Data ownership/licence for menu, media and transaction data; privacy and
      consent; audit/access rights.
- [ ] Notices, governing law, jurisdiction, dispute resolution, amendment
      process, entire agreement.

## 4. Required clause checklist — Diner terms

### Eligibility, offers and pricing
- [ ] Free diner account/app; eligibility and age/capacity rules as required.
- [ ] Clear display of genuine standard price, current offer, conditions,
      validity window, location and exclusions before claim/payment.
- [ ] No hidden fees; total payable amount displayed before payment; payment
      method via licensed provider (no stored sensitive payment credentials).
- [ ] Quote/booking expiry, claim limits, merchant cancellation/honouring and
      customer remedy.
- [ ] Discount/discount stacking policy and minimum purchase disclosure.

### Rewards and loyalty
- [ ] Restaurant-specific Silver/Gold/Platinum rules, thresholds, qualifying
      periods, caps, expiry and maintenance/grace (open decision #5).
- [ ] Rewards merchant-funded and subject to availability/budget; exact
      conditions disclosed upfront; no hidden minimum purchase for promoted
      free meal.
- [ ] Effect of refunds, reversals, disputes or restaurant closure/pause on
      earned rewards and fair substitute/refund arrangement (open decision #6).

### Payments, refunds, privacy and disputes
- [ ] Payment confirmation only after verified provider state; receipt.
- [ ] Refund/partial refund/reversal/chargeback process and timelines;
      commission treatment reflected consistently with A01.
- [ ] Complaint/report path for unhonoured valid deal or reward; response and
      remedy timelines; escalation.
- [ ] Fraud/abuse rules with notice, evidence review and appeal; proportionate
      enforcement; no accusation solely from automated score.
- [ ] Privacy: data minimisation, consent for profiling/analytics/push,
      retention, deletion/access requests under applicable Nepal law.
- [ ] Reviews/media content rules and moderation.
- [ ] Governing law, jurisdiction, dispute resolution, changes to terms with
      notice and re-consent where required.

## 5. Explicit consent requirements

- [ ] Merchant accepts terms/contract during onboarding with version ID,
      timestamp, actor identity and audit record; commercial plan terms
      separately acknowledged.
- [ ] Diner accepts diner terms explicitly (separate action, not buried in
      signup, not pre-checked) with version ID, timestamp and account ID.
- [ ] Payment/checkout shows fees and terms version/link before confirmation.
- [ ] Consent records are retrievable and immutable; withdrawal/re-consent flow
      defined for material changes.
- [ ] Demonstration/test evidence of the consent flow captured (screenshots or
      payload logs without PII) once implemented. (Templates only now.)

## 6. Dispute and remedy process requirements

Document and publish:
- Intake channels (in-app, support contact), acknowledgement target, required
  details, evidence intake and data minimisation.
- Triage and investigation timeline; merchant response window; decision and
  reasoning communicated.
- Appeal route and final review; record retention.
- Customer remedy for unhonoured valid offer/reward (e.g. substitute/honour/
  refund as counsel approves); merchant remediation and proportionate
  enforcement.
- No automatic punitive fines or unreviewable bans.
- Metrics/audit trail expectations for operations.

## 7. Legal review and publication gate

Use [`templates/A04-legal-review-record.md`](templates/A04-legal-review-record.md)
and [`templates/A04-terms-version-manifest.md`](templates/A04-terms-version-manifest.md).

- [ ] Entity/jurisdiction decided (open decision #1).
- [ ] Merchant terms and diner terms drafted under counsel supervision.
- [ ] Counsel review record signed with version IDs, issues list and approval.
- [ ] Hidden-fee review confirms consistency with A01 and checkout displays.
- [ ] Dispute/remedy process documented and consistent with terms.
- [ ] Version manifest published with effective date, archive and change log.
- [ ] Consent capture evidence exists (or implementation task defined after
      legal text approval; no live acceptance before counsel approval).
- [ ] Evidence register A04-E01–A04-E09 updated.

## 8. Evidence requirements

Counsel-reviewed final terms documents with version IDs, signed legal review
record, version manifest, hidden-fee review sign-off, dispute/remedy process
document, pilot merchant acceptance records, and consent-flow evidence.
Restricted signed documents stay outside the repo; register references and
checksums only.
