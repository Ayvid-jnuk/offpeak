# A01 Decision Record — Commission Base, Taxes, Fees and Rounding

**Status:** TEMPLATE — UNRESOLVED. Do not implement fee logic from this file
until every field is decided and approved.

- Record ID: `A01-DR-____`
- Date:
- Decision owner(s):
- Approvers (founder / accountant / counsel / merchant representative):
- Related open decisions: #3, #4, #5, #6, #7

## 1. Currency and arithmetic

| Field | Decision (fill) |
|---|---|
| Currency code | |
| Minor unit (e.g. paisa, 100 = NPR 1) | |
| Storage/transport type (integer minor units) | |
| Rounding rule (half-up / half-even / truncate) | |
| Rounding applied at (line / transaction / commission) | |
| Negative/zero amount handling | |

## 2. Commission base definition (Performance plan)

Write the exact contractual formula in words and symbols:

- Collected eligible payment =
- Discount already reflected in collection? (must not deduct twice) =
- Explicit exclusions (VAT/tax, tips, provider fees, etc.) =
- Commission rate / calculation =
- Merchant contractual share =
- Commission on extra paid bill with free reward (explicit yes/no + conditions) =

## 3. Component treatment matrix

Mark `INCLUDED`, `EXCLUDED`, or `CONDITIONAL` with exact condition.

| Component | Included in commission base? | Conditions / basis | Notes |
|---|---|---|---|
| Menu bill before discount | | | |
| Discount amount | | | |
| Collected eligible discounted amount | | | |
| VAT / taxes | | | |
| Tips / gratuity | | | |
| Provider processing fee | | | |
| Refunded amount (full) | | | |
| Refunded amount (partial) | | | |
| Reward redemption discount | | | |
| Reward cost (merchant-funded) | | | |
| Additional paid bill alongside reward | | | |
| Cash / off-provider sale | | | |

## 4. Refund and reversal rules

- Full refund: commission treatment, timing, who initiates, evidence required.
- Partial refund: allocation method (pro-rata? specified components?), rounding,
  minimum/negative handling.
- Refund after settlement / after payout: compensating entry and payout offset
  rules.
- Chargeback/dispute: temporary vs final treatment.
- Immutability: reversals via separate compensating records only.

## 5. Plan rules

### Performance
- 15% of eligible completed paid transactions; zero annual fee; no double
  charging; provider fees separate.

### Annual
- Fixed annual fee (decision #3, not yet approved):
- Covered sales / fair-use volume boundary defined before sale:
- Verification requirement even with no commission:
- Switch boundary (mid-cycle? proration? payout adjustment?):
- One active plan per location confirmed: yes/no

## 6. Reward economics linkage

- Reward-only bill base = 0; reward cost = actual incremental cost (not menu
  retail price) recorded separately.
- Reserved/prospective budget constraints per backlog §3.4 remain authoritative.
- Existing-entitlement treatment on pause/exit per decision #6.

## 7. Sign-off

| Role | Name | Signature / verifiable approval ref | Date |
|---|---|---|---|
| Founder / product owner | | | |
| Accountant / tax adviser (if required) | | | |
| Nepal counsel (if required) | | | |

**Artifact stored at:** ________  **SHA-256:** ________  **Evidence register:** A01-E01
