# A01 Signed Bill Example — TEMPLATE

> **BLANK TEMPLATE — NOT EVIDENCE.** One completed copy per scenario
> (S1–S7 in `A01-merchant-economics.md`). Delete only the unused scenario rows
> when completing; keep the blank original in the repo.

- Example ID: `A01-S_` (S1/S2/S3/S4/S5/S6/S7)
- Example version / date:
- Location / merchant reference (use ID, no unnecessary PII):
- Plan: `PERFORMANCE` / `ANNUAL`
- Commission decision record version (`A01-DR-___`):

## Inputs (integer minor units)

| Input | Value in minor units | Display (NPR) | Source/notes |
|---|---|---|---|
| Menu bill (standard price) | | | |
| Offer / discount type & value | | | |
| Discount amount | | | |
| Additional eligible paid bill (reward scenario) | | | |
| Tips | | | |
| VAT/tax amount and treatment | | | |
| Provider fee and who bears it | | | |
| Reward cost (actual incremental, if applicable) | | | |
| Refund amount (full/partial) | | | |
| Other (specify) | | | |

## Calculation (show formula and arithmetic)

1. Collected eligible payment = __________
2. Commissionable base per `A01-DR-___` = __________
3. Commission = rate × base = __________
4. Merchant contractual share = collected eligible payment − commission = __________
5. Reward cost (separate, if any) = __________
6. Refund adjustment / compensating entry = __________
7. Net commission after refund = __________
8. Net merchant share after refund = __________

## Reconciliation check

- Commission + merchant share = collected eligible payment: `____ + ____ = ____`
- After refund: net commission = expected (`0` for full refund): `____`
- No double deduction of discount: verified yes/no
- Rounding applied per decision record: verified yes/no

## Scenario-specific statements

- **S1 Full bill:** collected paid amount, 15% commission, merchant share, fee/tax
  lines shown.
- **S2 Partial refund:** refund portion excluded; commission reversed on
  refunded portion; balanced net result.
- **S3 Full refund:** commission base excludes full refunded amount; net
  commission zero; compensating record referenced.
- **S4 Reward-only:** genuinely free reward; commission = 0; conditions disclosed
  upfront; reward cost reported separately.
- **S5 Annual:** annual fee stated (per approved terms); commission = 0 on
  covered sales; verification still required; fair-use boundary stated.
- **S6 Cash/non-integrated:** explicit treatment and verification route or
  exclusion rationale.
- **S7 Reward + paid bill:** additional eligible paid bill treatment per contract;
  reward cost separate; no double discount.

## Disclosure confirmation

- No hidden fees: all charges and who bears them shown above: yes/no/notes
- Diner-facing price/terms consistent with this example: yes/no/notes

## Sign-off

| Party | Name | Role | Signature / verifiable written agreement ref | Date |
|---|---|---|---|---|
| Founder / Off-Peak | | | | |
| Merchant (authorised) | | | | |
| Witness (if required by counsel) | | | | |

**Signed artifact stored at (restricted):** ________  **SHA-256:** ________
**Evidence register row:** A01-E0__
