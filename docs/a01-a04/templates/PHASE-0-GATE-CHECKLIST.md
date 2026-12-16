# Phase 0 Exit Gate — A01–A04 Checklist

**Current status:** `BLOCKED` — do not start the staging simulated
offer/payment/reward loop development milestone until every gate below is
`VERIFIED` with primary evidence.

**Evidence rule:** no self-attestation. Each item needs artifact reference,
owner, date, verifier and checksum recorded in `01-evidence-register.md`.

## A01 — Merchant economics

- [ ] A01-E01 decision record approved (commission base, VAT/tax, tips, fees,
      refunds, partial refunds, rewards, cash, rounding, plan switch).
- [ ] A01-E02 signed full-bill example.
- [ ] A01-E03 signed partial-refund example.
- [ ] A01-E04 signed full-refund example.
- [ ] A01-E05 signed reward-only bill example.
- [ ] A01-E06 signed annual-plan example.
- [ ] A01-E07 signed cash/non-integrated treatment example.
- [ ] A01-E08 reward benefit terms recorded (D-005–D-007).
- [ ] Integer minor-unit arithmetic reconciles in every example.
- [ ] No double deduction of discount; no commission on full refund or free
      reward-only bill.

## A02 — Payment provider and legal approval

- [ ] A02-E01 candidate provider record.
- [ ] A02-E02 written provider capability response.
- [ ] A02-E03 commercial term sheet/draft agreement.
- [ ] A02-E04 sandbox access confirmed (no real money).
- [ ] A02-E05 sandbox evidence log passed required cases (or written
      limitation recorded).
- [ ] A02-E06 written Nepal counsel review of payment structure.
- [ ] A02-E07 selected lawful payment/settlement model decided.
- [ ] A02-E08 regulatory status verified with dated primary source.
- [ ] No unverified capability claimed; fail-closed unknown-state rules accepted.

## A03 — Merchant validation

- [ ] A03-E01 cluster verified and recruitment plan.
- [ ] A03-E02 20 qualifying interviews completed.
- [ ] A03-E03 consent records present; PII minimised.
- [ ] A03-E04 WTP analysis complete and pass criterion assessed.
- [ ] A03-E05 5 credible paid-pilot commitments with written evidence.
- [ ] A03-E06 ≥3 merchants willing to fund rewards with projected unit
      economics (separate hypothesis; report if not met).
- [ ] A03-E07 findings summary including negative evidence.

## A04 — Terms and consent

- [ ] A04-E01 contracting entity/jurisdiction decided.
- [ ] A04-E02 merchant terms v1.0 drafted and complete against clause checklist.
- [ ] A04-E03 diner terms v1.0 drafted and complete against clause checklist.
- [ ] A04-E04 counsel review record approved (scope/version recorded).
- [ ] A04-E05 version manifest published with change log.
- [ ] A04-E06 explicit consent capture evidence demonstrated.
- [ ] A04-E07 hidden-fee review signed and consistent with A01.
- [ ] A04-E08 dispute/remedy process documented.
- [ ] A04-E09 pilot merchant acceptance of specific terms version.

## Cross-cutting

- [ ] Backlog §0 open decisions 1–8 resolved with evidence.
- [ ] No critical/high unresolved legal or payment blocker.
- [ ] Evidence register has no `VERIFIED` row lacking artifact/checksum/verifier.
- [ ] Founder go/no-go review recorded.

## Sign-off to proceed to staging-only simulated loop

| Role | Name | Decision | Date | Signature/ref |
|---|---|---|---|---|
| Founder / product owner | | | | |
| Legal counsel (payment/terms) | | | | |

**If any box is unchecked: status remains `BLOCKED`.** When all gates pass,
record the evidence package summary and proceed to build the staging-only
simulated offer/payment/reward loop with explicit simulated labelling and no
real money movement.
