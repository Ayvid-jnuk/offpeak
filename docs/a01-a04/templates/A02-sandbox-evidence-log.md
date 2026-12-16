# A02 Sandbox Evidence Log — TEMPLATE

> **BLANK TEMPLATE — NOT EVIDENCE.** Complete only with real provider sandbox
> execution after credentials are issued. Never include secrets, full payment
> credentials/card data or unnecessary PII. Record redacted references and
> checksums of raw logs stored securely.

- Provider:
- Sandbox environment / base URL (non-secret):
- Sandbox credentials issued date:
- Confirmed no real money movement: yes/no/evidence
- Executor:
- Verifier:
- Run date/version:

## Test cases

| Case ID | Required scenario | Steps / command ref | Expected result | Observed result | Pass/Fail | Redacted log ref | SHA-256 |
|---|---|---|---|---|---|---|---|
| SB-01 | Happy path: intent → pending → signed callback + server status fetch; verify amount/currency/merchant/order/finality | | | | | | |
| SB-02 | Same callback replayed 100× → same result, no double posting | | | | | | |
| SB-03 | Delayed success after local timeout → resolved by server status/reconciliation, not fake failure | | | | | | |
| SB-04 | Invalid signature rejected, no state change | | | | | | |
| SB-05 | Wrong amount → fail closed + anomaly | | | | | | |
| SB-06 | Wrong currency → fail closed + anomaly | | | | | | |
| SB-07 | Wrong merchant/beneficiary → fail closed + anomaly | | | | | | |
| SB-08 | Reordered / out-of-order events handled correctly | | | | | | |
| SB-09 | Full refund API + statement line | | | | | | |
| SB-10 | Partial refund API + statement line | | | | | | |
| SB-11 | Chargeback/dispute notification, or written provider limitation | | | | | | |
| SB-12 | Reconciliation mismatch/missing/duplicate statement line flagged, fail closed | | | | | | |
| SB-13 | Provider outage/lost reply documented behaviour | | | | | | |

## Summary

- Cases passed / total:
- Blocking failures:
- Provider issues raised (ticket refs):
- Evidence register A02-E04/E05 updated: yes/no
- Signed/verified by / date:
