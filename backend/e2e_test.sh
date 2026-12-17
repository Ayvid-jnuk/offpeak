#!/bin/bash
set -euo pipefail
BASE="${BASE:-http://localhost:8000/api/v1}"

json_get() {
  python3 -c "import sys,json; d=json.load(sys.stdin); print($1)"
}

echo "== 1. Simulation status is labelled STAGING SIMULATION / Phase 0 BLOCKED =="
curl -sf "$BASE/simulation/status" | python3 -c "
import sys, json
d = json.load(sys.stdin)
assert d['is_simulated'] is True
assert d['real_money_movement'] is False
assert d['phase_0_status'] == 'BLOCKED'
assert 'SIMULATED' in d['simulation_label']
print('simulation status ok:', d['simulation_label'], '| Phase 0:', d['phase_0_status'])
"

echo "== 2. Admin login =="
ADMIN_TOKEN=$(curl -sf -X POST "$BASE/auth/login" -H "Content-Type: application/json" -d '{"email":"admin@offpeak.app","password":"demo1234"}' | json_get "d['access_token']")
echo "admin token ok"

echo "== 3. Admin sees pending application =="
APP_ID=$(curl -sf "$BASE/admin/applications" -H "Authorization: Bearer $ADMIN_TOKEN" | json_get "[a['id'] for a in d if a['status']=='PENDING'][0]")
echo "pending application id: $APP_ID"

echo "== 4. Admin approves application =="
curl -sf -X POST "$BASE/admin/applications/$APP_ID/approve" -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" -d '{"notes":"Looks good"}' > /dev/null
echo "approved"

echo "== 5. Restaurant (Luna Bistro) login =="
REST_TOKEN=$(curl -sf -X POST "$BASE/auth/login" -H "Content-Type: application/json" -d '{"email":"luna@offpeak.app","password":"demo1234"}' | json_get "d['access_token']")
echo "restaurant token ok"

echo "== 6. Restaurant generates revenue recommendation =="
REC=$(curl -sf -X POST "$BASE/restaurants/me/recommendations/generate" -H "Authorization: Bearer $REST_TOKEN")
REC_ID=$(echo "$REC" | json_get "d['id']")
echo "recommendation: $REC_ID"

echo "== 7. Restaurant creates offer FROM recommendation =="
curl -sf -X POST "$BASE/restaurants/me/recommendations/$REC_ID/create-offer" -H "Authorization: Bearer $REST_TOKEN" -H "Content-Type: application/json" -d '{"recommendation_id":"'"$REC_ID"'","max_redemptions":20}' > /dev/null
echo "offer created"

echo "== 8. Diner: send + verify OTP =="
curl -sf -X POST "$BASE/auth/send-otp" -H "Content-Type: application/json" -d '{"phone_number":"+61400000000"}' > /dev/null
DINER_TOKEN=$(curl -sf -X POST "$BASE/auth/verify-otp" -H "Content-Type: application/json" -d '{"phone_number":"+61400000000","code":"123456"}' | json_get "d['access_token']")
echo "diner token ok"

echo "== 9. Diner claims seeded active Luna offer =="
OFFER_ID=$(curl -sf "$BASE/offers" | json_get "[o['id'] for o in d if 'Pasta' in o['title']][0]")
CLAIM=$(curl -sf -X POST "$BASE/claims/offers/$OFFER_ID" -H "Authorization: Bearer $DINER_TOKEN")
CLAIM_ID=$(echo "$CLAIM" | json_get "d['id']")
REDEMPTION_CODE=$(echo "$CLAIM" | json_get "d['redemption_code']")
echo "claim: $CLAIM_ID ($REDEMPTION_CODE)"

echo "== 10. Restaurant redeems the claim =="
curl -sf -X POST "$BASE/claims/redeem" -H "Authorization: Bearer $REST_TOKEN" -H "Content-Type: application/json" -d '{"redemption_code":"'"$REDEMPTION_CODE"'"}' | json_get "d['status']"

echo "== 11. Diner completes SIMULATED checkout (NPR 1,200 bill) =="
CHECKOUT=$(curl -sf -X POST "$BASE/transactions" -H "Authorization: Bearer $DINER_TOKEN" -H "Content-Type: application/json" -d '{"claim_id":"'"$CLAIM_ID"'","original_amount_cents":120000,"merchant_idempotency_key":"e2e-sim-checkout-1","simulated_outcome":"SUCCESS"}')
echo "$CHECKOUT" | python3 -c "
import sys, json
d = json.load(sys.stdin)
assert d['is_simulated'] is True and 'SIMULATED' in d['simulation_label']
assert d['payment_status'] == 'SETTLEMENT_PENDING'
t = d['transaction']
assert t and t['currency'] == 'NPR'
assert t['final_amount_cents'] == 96000
assert t['platform_commission_cents'] == 14400
assert t['restaurant_payout_cents'] == 81600
assert 'SIMULATED' in t['simulation_label']
r = d['reward_entitlement']
assert r and r['tier'] == 'SILVER' and r['status'] == 'ISSUED' and r['is_simulated'] is True
print('simulated checkout ok | intent', d['payment_intent_id'], '| reward', r['id'])
"
INTENT_ID=$(echo "$CHECKOUT" | json_get "d['payment_intent_id']")
REWARD_ID=$(echo "$CHECKOUT" | json_get "d['reward_entitlement']['id']")

echo "== 12. Idempotent checkout replay =="
curl -sf -X POST "$BASE/transactions" -H "Authorization: Bearer $DINER_TOKEN" -H "Content-Type: application/json" -d '{"claim_id":"'"$CLAIM_ID"'","original_amount_cents":120000,"merchant_idempotency_key":"e2e-sim-checkout-1","simulated_outcome":"SUCCESS"}' | python3 -c "
import sys, json
d = json.load(sys.stdin)
assert d['replayed'] is True
print('idempotent replay ok')
"

echo "== 13. Diner wallet, rewards overview, and reward claim =="
curl -sf "$BASE/loyalty" -H "Authorization: Bearer $DINER_TOKEN" | json_get "'points:', d['points_balance']"
CLAIMED_REWARD=$(curl -sf -X POST "$BASE/loyalty/rewards/$REWARD_ID/claim" -H "Authorization: Bearer $DINER_TOKEN")
REWARD_CODE=$(echo "$CLAIMED_REWARD" | json_get "d['redemption_code']")
echo "simulated reward claimed: $REWARD_CODE"

echo "== 14. Restaurant redeems simulated reward once =="
curl -sf -X POST "$BASE/loyalty/rewards/redeem" -H "Authorization: Bearer $REST_TOKEN" -H "Content-Type: application/json" -d '{"redemption_code":"'"$REWARD_CODE"'"}' | python3 -c "
import sys, json
d = json.load(sys.stdin)
assert d['status'] == 'REDEEMED' and d['is_simulated'] is True
print('simulated reward redeemed once ok')
"
HTTP_CODE=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/loyalty/rewards/redeem" -H "Authorization: Bearer $REST_TOKEN" -H "Content-Type: application/json" -d '{"redemption_code":"'"$REWARD_CODE"'"}')
test "$HTTP_CODE" = "400"
echo "duplicate reward redemption rejected (400)"

echo "== 15. Admin-only SIMULATED settlement =="
curl -sf -X POST "$BASE/payments/intents/$INTENT_ID/settle" -H "Authorization: Bearer $ADMIN_TOKEN" | python3 -c "
import sys, json
d = json.load(sys.stdin)
assert d['status'] == 'SETTLED' and d['is_simulated'] is True
print('simulated settlement ok:', d['status'])
"

echo "== 16. Restaurant analytics + simulated reward budget =="
curl -sf "$BASE/restaurants/me/analytics" -H "Authorization: Bearer $REST_TOKEN" > /dev/null
curl -sf "$BASE/restaurants/me/rewards" -H "Authorization: Bearer $REST_TOKEN" | python3 -c "
import sys, json
d = json.load(sys.stdin)
assert d['is_simulated'] is True
assert d['budget']['consumed_cents'] > 0
assert d['budget']['reserved_cents'] == 0
print('reward budget ok | consumed', d['budget']['consumed_cents'])
"

echo "== 17. Admin dashboard =="
curl -sf "$BASE/admin/dashboard" -H "Authorization: Bearer $ADMIN_TOKEN" | json_get "'transactions:', d['transactions']"

echo "== ALL STEPS COMPLETE (STAGING SIMULATION — NO REAL MONEY MOVED) =="
