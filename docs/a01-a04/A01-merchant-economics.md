# A01 — Written Merchant Economics and Commission Definition

**Priority:** P0  
**Backlog acceptance criteria:** Signed examples for full, partial, refunded and reward-only bills.  
**Gate status:** `BLOCKED` — no signed examples and no resolved commission-base decisions.

## 1. Objective

Produce a single, unambiguous, merchant-signed definition of how Off-Peak
calculates:

- collected eligible payment,
- 15% performance commission (or annual-plan treatment),
- refunds/partial refunds and reversals,
- reward-only bills and reward costs,
- tax/VAT, tips, provider fees and rounding.

The output becomes the contract and implementation basis for plan-aware fee
calculation (D04) and the ledger. It must not be invented by engineering before
founder/merchant/counsel sign-off.

## 2. Non-negotiable rules inherited from the backlog

1. Monetary amounts use **integer minor units** with currency `NPR`; never
   floating point. Define the minor unit explicitly in every signed example
   (proposed: paisa, 100 paisa = NPR 1) and state the rounding policy.
2. **Performance plan:** zero annual fee; 15% on eligible completed paid
   transactions attributed to Off-Peak. No double charging. Provider processing
   charges are separate and contractually allocated.
3. **Annual plan:** fixed annual fee (TBD after research); no 15% transaction
   commission on covered sales. Verification remains necessary for loyalty,
   analytics and anti-fraud. Fair-use/volume boundaries must be specified
   **before sale**.
4. **Commission base:** actually collected eligible discounted payment,
   excluding refunded amounts and explicit non-commissionable components
   (D-009 provisional). Refunded amounts and reversals must never be retained in
   the commission base.
5. **Reward-only bill:** no commission on a genuinely free reward redemption,
   except on an additional eligible paid bill if the contract explicitly
   provides it.
6. A merchant may choose only one active plan per location; switching and
   payout adjustments must be explicit.
7. All illustrative numbers from the backlog are **unapproved examples**, not
   evidence of agreement.

## 3. Canonical term definitions to resolve (before signing)

Fill each field in [`templates/A01-decision-record.md`](templates/A01-decision-record.md):

| Term | Required definition | Backlog default/proposal | Status |
|---|---|---|---|
| Currency / minor unit | e.g. `NPR`, paisa (×100) | NPR; integer minor units | Unresolved format detail |
| Rounding policy | Half-up / half-even / truncate, applied per line or per transaction | TBD | `UNRESOLVED` |
| Eligible payment amount | Which collected components count | Provisional D-009 | `UNRESOLVED` |
| Discount treatment | Discount already reflected in collected amount; do not deduct twice | Backlog §3.2 warning | `UNRESOLVED` |
| VAT / taxes | Included or excluded in base; treatment on discount | Open decision #7 | `UNRESOLVED` |
| Tips / gratuity | In base or explicitly excluded | Open decision #7 | `UNRESOLVED` |
| Provider processing fee | Borne by merchant/Off-Peak; not part of commission base unless explicitly stated | Open decision #7 | `UNRESOLVED` |
| Refunds | Full/partial exclusion timing; commission reversal mechanism | D-009 | `UNRESOLVED` |
| Reward-only bill | Base = 0; reward cost reported separately | Backlog §3.1 | `UNRESOLVED` |
| Reward redemption on a paid bill | Discount applied before base; reward cost separate | Open decision #7 | `UNRESOLVED` |
| Cash / off-provider sales | Commissionable, verified, or excluded | Open decision #7 | `UNRESOLVED` |
| Annual-plan fair use / volume boundary | Limit definition and remedy | Backlog §3.1 | `UNRESOLVED` |
| Plan switch adjustments | Effective boundary and payout adjustment | Backlog §3.1 | `UNRESOLVED` |
| Commission on additional paid bill with free reward | Contract must explicitly provide or not | Backlog §3.1 | `UNRESOLVED` |

## 4. Required signed bill examples

Create one completed [`templates/A01-signed-example.md`](templates/A01-signed-example.md)
per row. Each must be signed/dated by founder and a merchant (or contain
verifiable written merchant agreement), with all inputs, formulas, integer
minor-unit results, and rounding shown.

| ID | Scenario | What must be shown |
|---|---|---|
| A01-S1 | Full bill, performance plan | Menu bill → valid discount → collected eligible payment → 15% commission → merchant share; provider fee and tax treatment lines explicitly shown or marked non-applicable per decision record |
| A01-S2 | Partial refund | Original payment and commission; partial refund amount; excluded refund portion; recalculated/compensated commission and merchant share; net totals balance |
| A01-S3 | Full refund / reversal | Full exclusion from commission base; compensating entry; net commission = 0; merchant and diner outcome stated |
| A01-S4 | Reward-only bill | Free reward redemption with no additional paid amount; commission = 0; reward cost recorded separately; conditions disclosed upfront |
| A01-S5 | Annual plan | Fixed annual fee; transaction commission = 0 on covered sales; verification still recorded; fair-use boundary stated |
| A01-S6 | Cash sale / non-integrated payment | Explicit contract treatment; if commissionable, verification route and evidence; if excluded, rationale |
| A01-S7 | Reward redemption plus additional paid bill | Contract treatment for additional eligible paid bill; no double discount; reward cost separate |

## 5. Illustrative calculation (NOT APPROVED — from backlog §3.1)

The backlog gives this example. It is included only to pin arithmetic and must
be re-signed under the resolved decisions:

- Menu bill: NPR 1,000.00 = 100,000 paisa
- Valid 15% discount: NPR 150.00 = 15,000 paisa
- Collected eligible amount: NPR 850.00 = 85,000 paisa
- Off-Peak gross commission at 15%: NPR 127.50 = 12,750 paisa
- Restaurant contractual share: NPR 722.50 = 72,250 paisa
- Check: 72,250 + 12,750 = 85,000 paisa
- Not included: provider fees, tax treatment, meal costs; this is gross
  revenue, not profit.

## 6. Validation checklist (A01)

- [ ] Commission-base decision record completed and approved by founder (and
      accountant/counsel where required).
- [ ] Minor unit, tax boundary and rounding policy explicitly stated in each
      example.
- [ ] Integer arithmetic only; totals reconcile to the paisa; no double
      deduction of discount.
- [ ] All seven scenarios (S1–S7) completed with real agreed terms.
- [ ] Partial refund shows both original and compensating net effect.
- [ ] Full refund leaves zero retained commission.
- [ ] Reward-only bill shows zero commission and separate reward cost.
- [ ] Annual plan shows no 15% commission and defines fair use before sale.
- [ ] Merchant plan exclusivity (one active plan per location) and switch
      treatment addressed.
- [ ] Every example has version/date, founder signature and merchant
      signature or verifiable written agreement.
- [ ] Evidence register rows A01-E01–A01-E08 updated with artifact references
      and checksums.

## 7. Evidence requirements

Required artifact per scenario: signed PDF/scan or verifiable written merchant
agreement stored in restricted storage, plus a repository-visible reference
in the evidence register (no personal data, no signatures copied into repo
unless approved). Engineering must not hard-code commission/tax rules until
A01-E01 and signed scenarios are marked `VERIFIED`.
