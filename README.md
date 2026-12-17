# OffPeak

**Turn quiet tables into revenue.**

A restaurant revenue-intelligence platform and off-peak marketplace, built for
the hackathon brief. Restaurants apply and get approved by an admin, a
transparent (non-ML) recommendation engine finds each restaurant's quietest
historical window and suggests a discount, restaurants publish that
recommendation as a real offer in one click, diners discover and claim it,
restaurants redeem the claim, diners complete a staging-only **simulated**
checkout, and the platform records a provisional 15% performance-plan
commission in a balanced simulated ledger with the rest going to the
restaurant — plus simulated loyalty points and restaurant-specific
Silver/Gold/Platinum rewards. Amounts are integer NPR paisa; no real money,
settlement, payout or reward value moves.

> **Phase 0 (A01–A04) remains BLOCKED** with zero verified external evidence.
> The payment/reward loop is an isolated staging simulation behind a
> fail-closed guard (`ENV=production` or disabled simulation refuses all
> money movement). It does not make Phase 0 pass and must not be treated as
> a real provider integration or approved commercial terms.

The marketplace is the mechanism; the revenue intelligence is the
differentiator.

## Tech stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2 (service-layer
  architecture), PostgreSQL, Alembic migrations, JWT auth, pytest.
- **Frontend:** Next.js 16 (App Router), TypeScript, Tailwind CSS 4, one
  responsive web app with role-based routing (no separate apps per role).

## Project structure

```
offpeak/
  backend/
    app/
      main.py                 FastAPI app + router wiring
      core/                    config, security (JWT/password hashing)
      db/                      SQLAlchemy session/base
      models/                  ORM models (users, restaurants, offers, ...)
      schemas/                 Pydantic request/response models
      services/                business logic (one file per domain)
      api/routes/               thin route handlers calling into services
      tests/                   pytest suite (SQLite in-memory, isolated)
      seed.py                  demo data generator
    migrations/                Alembic
    requirements.txt
    .env.example
    e2e_test.sh                scripted full-journey smoke test (curl)
  frontend/
    app/
      page.tsx                 landing page
      login/, signup/          auth
      diner/                   mobile-first diner app (discover, bookings, claims, wallet, support/complaints, profile)
      restaurant/
        application/           public application form with onboarding details
        (app)/                 role-gated: dashboard, offers, menu, bookings, cases, team, analytics
      staff/
        validate/              staff-gated booking validation and one-time codes
      admin/
        (app)/                 role-gated: dashboard, applications/verification gates, restaurants, cases, risk & integrity, activity, audit log
    lib/                       API client, types, auth context
    components/ui.tsx          shared UI primitives
```

## Running it

### Backend

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate   # optional
pip install -r requirements.txt

# Postgres must be running and reachable at the DATABASE_URL in .env
# (see .env.example — copy it to .env and adjust if needed)
createdb offpeak   # if it doesn't exist yet

alembic upgrade head
python -m app.seed              # wipes and re-seeds demo data
uvicorn app.main:app --reload --port 8000
```

API docs: `http://localhost:8000/docs`

Run the test suite (fast, isolated, no Postgres needed):

```bash
pytest app/tests/ -v
```

Run the scripted end-to-end journey against a live server:

```bash
bash e2e_test.sh
```

### Frontend

```bash
cd frontend
npm install
cp .env.example .env.local   # points at http://localhost:8000/api/v1 by default
npm run dev                  # http://localhost:3000
```

## Demo accounts

| Role | Login | Password / code |
|---|---|---|
| Admin | admin@offpeak.app | demo1234 |
| Restaurant (Luna Bistro) | luna@offpeak.app | demo1234 |
| Restaurant (Sakura House) | sakura@offpeak.app | demo1234 |
| Staff manager (Luna Bistro) | luna-manager@offpeak.app | demo1234 |
| Staff cashier (Luna Bistro) | luna-cashier@offpeak.app | demo1234 |
| Diner | phone +61400000000 | OTP: `123456` (dev mode, shown in the UI) |

Restaurant accounts also exist for Momo Corner, The Green Table, and
Northside Grill (`momo@`, `greentable@`, `northside@offpeak.app`, same
password). A sixth restaurant, **Harbor & Vine**, is seeded as a **pending**
application with PENDING identity, branch and settlement verification gates
for the admin-approval step of the demo.

## What's genuinely functional

- Full auth: phone + simulated OTP for diners, email + password (bcrypt
  hashed) for restaurant/admin, JWT with role-based route guards.
- Restaurant application → admin review → approval/rejection, with an audit
  log (`admin_actions`).
- The revenue intelligence engine: buckets seeded hourly occupancy data by
  day-of-week/hour, finds the quietest statistically-meaningful window, maps
  occupancy to a discount band (0/12/20/28%), and estimates additional
  covers and incremental revenue from a documented, conservative demand-lift
  assumption. Every number in the "Today's Opportunity" card comes from this
  engine, not a placeholder.
- The recommendation → **"Create recommended offer"** button creates a real
  `Offer` row pre-filled from the recommendation, and the offer's
  `source_recommendation_id` lets analytics trace the connection.
- Offer creation/validation, discovery, claiming, redemption codes (with a
  QR code), redemption, simulated checkout with exact commission math
  (`Decimal`, integer cents — never floats), and an append-only loyalty
  ledger (`loyalty_accounts` + `loyalty_transactions`), including 500-point
  → $10 credit redemption.
- Enforced rules: no claiming an exhausted/expired offer, no duplicate
  active claim, no double redemption, no redeeming another restaurant's
  claim, no negative amounts/commission/payout, discount bounded to 0–100%,
  restaurant/diner data isolation.
- Restaurant analytics and an admin operations dashboard, both computed live
  from the same transaction/claim data the diner and restaurant flows
  produce (not a separate mocked page).
- **Phase 1 foundation (B01–B03, C01–C03):** server-enforced central
  permission matrix across guest/diner/merchant-owner/staff-manager/
  staff-cashier/admin with negative auth and cross-restaurant isolation;
  onboarding verification gates (identity/branch/settlement) required before
  approval; owner-managed staff accounts that cannot approve offers, edit
  prices/plans or touch financial journals; append-only versioned menu prices
  and offer versions with owner approval and timezone-aware schedules;
  HMAC-signed price-locked quotes with TTL; atomic slot-capacity booking and
  one-time booking validation; append-only audit events for privileged
  actions. Staff have a dedicated booking-validation UI; merchants get menu,
  team, bookings and offer draft/approval UIs; diners get quote/book and a
  bookings list. All money is integer NPR paisa and payments remain
  staging-only simulations.
- **Phase 2 trust, fraud & disputes (F01–F03):**
  - **F01 fraud threat register & integrity rules:** a versioned threat
    register covering bypass, fake/duplicate sales, collusion, split bills,
    replay, fake bookings, suspicious refunds/rewards, price inflation,
    ghost redemption, account farming, rate abuse and insider abuse, with
    inspectable server-side rule versions. Rules are advisory except narrow
    deterministic integrity guards (duplicate transaction records, fake
    self-payment, replay attempts); no score-only fines, fund seizure or
    permanent bans.
  - **F02 server risk signals & audit:** signals carry rule code/version,
    source provenance, evidence and timestamps; decisions record scores,
    rule versions, rationale and advisory/enforcement status. Hooks cover
    simulated payments, refunds, reward redemptions, replay attempts and
    provider-event replays; admin can run an idempotent integrity scan,
    review signals, inspect decisions and publish immutable rule versions
    that supersede prior active versions.
  - **F03 complaints, cases, merchant response & appeals:** diners file
    categorized complaints with optional evidence; admins triage through a
    validated state machine, collect append-only hash-chained evidence
    (with tamper verification), record decisions, apply only explicitly
    reversible holds (enforced on settlement, reward earning/redemption and
    offer publishing), and decide appeals; merchants get restaurant-scoped
    cases, responses, evidence and appeals. In-app notification history
    and audit events preserve the full timeline; closed cases are immutable
    to further evidence/holds. A01–A04 remain BLOCKED by design.

## What's simulated (and clearly so)

- **SMS delivery** — OTPs are generated server-side and returned directly in
  the API response in dev mode (`OTP_DEV_MODE=true`), shown in the login UI.
  No Twilio or paid SMS provider required. Swappable behind
  `app/services/auth_service.py`.
- **Payment settlement** — staging-only `SIMULATED` provider; HMAC-signed
  simulated provider events, payment intent state machine, admin-only
  simulated settlement and full/partial refunds with compensating journals.
  No Stripe/payment processor is wired up and no real money moves; see
  `app/services/payment_service.py` and `app/services/simulation_guard.py`.
- **Loyalty rewards** — restaurant-specific Silver/Gold/Platinum progression
  and budgeted single-use rewards are staged simulations. Provisional tier
  thresholds and reward defaults are unapproved test hypotheses; existing
  Phase 0 decisions remain BLOCKED.
- **Historical restaurant data** — the 6 weeks of hourly occupancy/revenue
  per restaurant used by the recommendation engine is seeded, not pulled
  from a real POS. The engine's logic operates on that data exactly as it
  would on real data.

## Tests

```
83 passed in app/tests/
```

Covering: exact integer-paisa Decimal commission math (including the
provisional 15% rate and rounding), no negative amounts across a
discount/amount sweep, loyalty earn/redeem/ledger integrity, the 500-point
redemption rule, offer validity/date bounds, claim exhaustion, expired-offer
claiming, duplicate active claims, double redemption, cross-restaurant
redemption isolation, recommendation engine behavior, plus the staging
simulated payment/reward loop: happy path balanced ledger and labels,
idempotent replays, duplicate-payment and key-reuse conflicts, failed/UNKNOWN
outcomes with no ledger/loyalty, UNKNOWN reconciliation, 100x signed provider
event replays, invalid signature/amount/currency/restaurant/claim fail-closed,
invalid transitions, simulation guard disabled/production fail-closed,
self-pay/unredeemed/expired rejection, authorization on intents/settlement/
refunds, annual-plan exclusivity and zero transaction commission, partial/full
refund compensating journals and loyalty/qualification reversal, tier
thresholds and one-visit-per-day dedupe, rolling windows/reversed events,
monthly unique reward issuance, atomic budget/stock limits, expiry/cancel
budget release, single-use claim/redeem authorization, and merchant catalog
pausing while honoring existing entitlements. Phase 1 adds tests for the
permission matrix and negative auth, cross-restaurant denial, onboarding
verification gates, staff restrictions and audit events, immutable menu price
versions, versioned offer approval and timezone boundaries, quote integrity
and expiry, concurrent capacity/claim double-spend protection, and one-time
booking validation replay rejection. Phase 2 adds tests for the F01–F03
backlog: threat register coverage and immutable rule versioning, advisory
score-only non-punishment, deterministic reversible holds and enforcement on
settlement/reward/publishing, replay and provider-event hooks, payment/refund/
reward-velocity signals, integrity scan dedupe and RBAC, complaint intake,
evidence hash chain/tamper detection, notification scoping, merchant
response, full case transition/decision/hold/appeal/close workflow, tenant and
role isolation, plus regression coverage of normal booking/payment/reward
flows.

## Phase 2 trust, fraud & disputes (F01–F03) manual verification

Automated checks:

```bash
cd backend && .venv/bin/python -m pytest app/tests/ -q
cd frontend && npm run lint && npm run build
```

Migration up/down/up is verified per the temporary PostgreSQL instructions
below (`a2e7c9d41b60` adds the Phase 2 risk/case tables). In the UI, after
seeding and starting the backend and frontend:

1. **Admin risk & rules** — log in as `admin@offpeak.app` (`demo1234`) and
   open **Risk & integrity**. Confirm the 13-threat register, active built-in
   rule versions, and that publishing a new rule version marks the previous
   version superseded (reusing an existing code/version is rejected as
   immutable). Run **Run integrity scan**; repeat it and confirm no duplicate
   signals are created. Review/escalate/dismiss a signal and inspect its
   provenance/evidence; check decisions show advisory status and rationale.
2. **Diner complaint + evidence** — log in as the diner (`+61400000000`, OTP
   `123456`) and open **Support**. File a `BYPASS` or `UNHONOURED_OFFER`
   complaint with optional receipt evidence. Confirm the case opens with a
   reference, the complaint statement plus attachment form a valid evidence
   chain, and the notification history appears in-app. Open the case, add
   additional evidence, and confirm other diners/restaurants cannot access it
   and cashier staff are denied.
3. **Merchant response** — log in as `luna@offpeak.app` and open **Cases**.
   Open the case and submit a response with optional evidence; confirm it is
   appended to the case evidence and timeline. Confirm another restaurant's
   owner cannot see or respond to the case.
4. **Admin case workflow** — as admin open **Cases → case**. Transition
   `OPEN → TRIAGE → EVIDENCE_COLLECTION → MERCHANT_RESPONSE → DECISION`.
   Record a decision (e.g. `REVERSIBLE_HOLD` or `NO_ACTION`), add an
   admin-only or all-parties evidence item, verify the evidence chain, and
   apply a reversible hold. Confirm the hold blocks the affected action (for
   example, restaurant offer publishing / restaurant settlement / diner reward
   earning or redemption), then release it and confirm the action succeeds.
   A pure advisory signal with score 100 must not apply a hold or punishment.
5. **Appeal & close** — as the diner or merchant file an appeal; as admin
   accept it and confirm any active holds are released and audited. Close the
   case and confirm further evidence/holds are rejected. Verify the complete
   action timeline, notifications and audit log remain intact.
6. **Regression** — run a normal booking validation, simulated payment/
   refund and reward redemption to confirm existing flows still work.

## Staging simulated offer/payment/reward loop (Phase 0 BLOCKED)

Manual verification against a throwaway database (never run the seed against
data you want to keep, since it drops and recreates tables):

```bash
cd backend
export DATABASE_URL="sqlite:////tmp/offpeak_sim_staging.db"
alembic upgrade head            # or test the PostgreSQL migration on a temp DB
python -m app.seed
uvicorn app.main:app --port 8000
# in another terminal:
BASE=http://localhost:8000/api/v1 bash e2e_test.sh
```

The scripted journey checks: simulation status is labelled `SIMULATED` and
`phase_0_status: BLOCKED`; admin/restaurant/diner login; Diner claims and
restaurant redeems an offer; simulated checkout returns a labelled
`SETTLEMENT_PENDING` transaction with exact NPR paisa math and creates a
balanced simulated ledger journal; idempotent replay returns the same intent;
the seeded two prior Luna visits plus this checkout issue a simulated Silver
reward; diner claims it, Luna redeems it once (budget moves reserved →
consumed), and a replay is rejected; diner/unauthorised settlement is
rejected; admin simulated settlement marks the intent `SETTLED`. It also
verifies all three onboarding gates before approval, then runs the Phase 1
menu → price-locked quote → booking → idempotent replay → cashier one-time
validation flow and asserts staff plan edits receive 403.

In the web UI, every diner/restaurant/admin screen shows a persistent
`STAGING SIMULATION` banner. The claim page lets you choose a simulated
provider outcome (`SUCCESS`, `FAILURE`, `UNKNOWN`) and displays unmistakable
simulation labels; Wallet shows restaurant tier progress and sim rewards;
Restaurant Dashboard shows the simulated reward budget/catalog and lets staff
redeem a reward code. Test migration up/down/up on a temporary PostgreSQL DB:

```bash
createdb offpeak_migration_test
DATABASE_URL="postgresql+psycopg2://USER@localhost:5432/offpeak_migration_test" alembic upgrade head
DATABASE_URL="postgresql+psycopg2://USER@localhost:5432/offpeak_migration_test" alembic downgrade -1
DATABASE_URL="postgresql+psycopg2://USER@localhost:5432/offpeak_migration_test" alembic upgrade head
```

Provisional staging defaults (not approved terms): `DEFAULT_CURRENCY=NPR`,
`PERFORMANCE_COMMISSION_RATE=0.15`, annual plan transaction commission `0`
with annual fee TBD, `SIMULATED_WEBHOOK_SECRET`, and
`LOYALTY_REWARD_DEFAULT_BUDGET_CENTS`. All payment/reward records carry
`is_simulated` and `simulation_label`. `GET /api/v1/simulation/status`
reports the guard state and always reports `real_money_movement: false`.

## The 3-minute demo flow

1. **0:00** — "Restaurants lose money when tables sit empty." Show the
   landing page.
2. **0:20** — Log in as admin, approve the pending Harbor & Vine
   application.
3. **0:40** — Log in as Luna Bistro. Dashboard shows **Today's
   Opportunity**: Monday 13:00–15:00, 27% historical occupancy, 28%
   recommended discount, estimated additional covers and revenue.
4. **1:20** — Click **Create recommended offer** — it publishes
   immediately, pre-filled from the recommendation.
5. **1:30** — Switch to the diner app (phone `+61400000000`, OTP
   `123456`). Discover shows Luna Bistro's live offer.
6. **1:45** — Claim it — get a redemption code + QR.
7. **2:00** — Back in the restaurant view, redeem the code.
8. **2:15** — Diner completes simulated checkout: enter an NPR 1,200 bill
   (20% demo offer discount). Clearly labelled simulated — no real charge.
9. **2:25** — Show the staged breakdown: **-NPR 240 discount → NPR 960
   collected → NPR 144 simulated commission (15%) → NPR 816 simulated
   restaurant payable → simulated points + Silver reward issued** (from the
   seeded prior visits). Claim the reward in Wallet and redeem the code once
   on the restaurant Dashboard.
10. **2:40** — Restaurant analytics and simulated reward budget summary:
    redemption rate, unused capacity, best window, reserved/consumed reward
    budget.
11. **2:50** — "We don't just help restaurants discount empty tables. We
    help them turn unused capacity into predictable revenue."
12. **3:00** — Note the staging banner: Phase 0 (A01–A04) remains BLOCKED;
    real payment/settlement/reward flows require verified external evidence.

## Next 3 highest-value improvements

1. **Real-time demand signals** — blend live weather/event data into the
   recommendation engine (the schema already carries `weather_condition`
   and `event_flag` per metric row; today only occupancy is used).
2. **Multi-window recommendations** — currently one quietest window per
   run; ranking the top 2–3 windows would let a restaurant run a small
   portfolio of off-peak offers instead of just one.
3. **Real payment + SMS integration** — after Phase 0 A01–A04 evidence and
   gates are actually satisfied, replace the simulated provider seam
   (`payment_service` / `simulation_guard`) and `auth_service.send_otp` with a
   licensed provider and real SMS provider. Do not enable simulated flows in
   production.

## Known limitations

- The recommendation engine requires at least 2 historical samples per
  hour-bucket to consider it meaningful (`MIN_SAMPLES` in
  `recommendation_service.py`); a brand-new restaurant with no metrics
  yet will see "not enough historical data."
- No pagination on list endpoints — fine at hackathon seed-data scale, not
  meant for production volume.
- The frontend restaurant offer detail/edit page (viewing a single offer)
  isn't built; offers can be created, listed, and activated/deactivated,
  which covers the required journey.
