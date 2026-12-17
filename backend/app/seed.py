"""
Seed the database with realistic demo data so the app looks alive
immediately: 5 restaurants (approved) + 1 pending application, historical
occupancy data, active + expired offers, a diner with loyalty history and
past transactions, and documented demo accounts.

Run with: python -m app.seed
"""
import random
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models.claim import OfferClaim, ClaimStatus
from app.models.ledger import LedgerDirection
from app.models.loyalty import LoyaltyAccount, LoyaltyTransaction, LoyaltyTxnType
from app.models.metrics import RestaurantMetric
from app.models.offer import Offer, OfferStatus
from app.models.foundation import (
    MerchantVerification, VerificationKind, VerificationStatus,
)
from app.models.payment import PaymentIntent, PaymentIntentStatus, VerifiedPayment
from app.models.plan import MerchantPlanType
from app.models.restaurant import Restaurant, RestaurantApplication, ApplicationStatus
from app.models.transaction import Transaction, TransactionStatus
from app.models.user import User, UserRole
from app.services import (
    fee_service, ledger_service, loyalty_service, menu_service,
    offer_workflow_service, payment_service, restaurant_service, reward_service,
    staff_service,
)

random.seed(42)

RESTAURANTS = [
    dict(name="Luna Bistro", cuisine="Italian", seating_capacity=60,
         address="12 Flinders Ln, Melbourne VIC", phone="+61 3 9000 1111",
         email="luna@offpeak.app", opening_hours="Mon-Sun 11:00-22:00",
         description="Neighbourhood Italian spot known for handmade pasta and a cosy dining room.",
         image_url="https://images.unsplash.com/photo-1517248135467-4c7edcad34c4"),
    dict(name="Sakura House", cuisine="Japanese", seating_capacity=45,
         address="88 Bourke St, Melbourne VIC", phone="+61 3 9000 2222",
         email="sakura@offpeak.app", opening_hours="Tue-Sun 11:30-21:30",
         description="Modern Japanese izakaya with a sushi counter and seasonal small plates.",
         image_url="https://images.unsplash.com/photo-1579584425555-c3ce17fd4351"),
    dict(name="Momo Corner", cuisine="Nepalese", seating_capacity=35,
         address="203 Swanston St, Melbourne VIC", phone="+61 3 9000 3333",
         email="momo@offpeak.app", opening_hours="Mon-Sun 10:00-21:00",
         description="Family-run Nepalese kitchen famous for steamed and pan-fried momo.",
         image_url="https://images.unsplash.com/photo-1585032226651-759b368d7246"),
    dict(name="The Green Table", cuisine="Vegetarian", seating_capacity=50,
         address="45 Chapel St, Melbourne VIC", phone="+61 3 9000 4444",
         email="greentable@offpeak.app", opening_hours="Mon-Sun 08:00-20:00",
         description="Plant-forward all-day menu built around seasonal produce.",
         image_url="https://images.unsplash.com/photo-1467003909585-2f8a72700288"),
    dict(name="Northside Grill", cuisine="American", seating_capacity=70,
         address="9 Lygon St, Melbourne VIC", phone="+61 3 9000 5555",
         email="northside@offpeak.app", opening_hours="Mon-Sun 11:00-23:00",
         description="Wood-fired grill, smash burgers and a full bar.",
         image_url="https://images.unsplash.com/photo-1414235077428-338989a2e8c0"),
]

PENDING_APPLICATION = dict(
    name="Harbor & Vine", cuisine="Seafood", seating_capacity=40,
    address="17 Dock Rd, Melbourne VIC", phone="+61 3 9000 6666",
    email="harborvine@offpeak.app", opening_hours="Wed-Sun 17:00-22:00",
    description="Waterfront seafood restaurant applying to join OffPeak.",
    image_url="https://images.unsplash.com/photo-1559339352-11d035aa65de",
    legal_owner_name="Harbor & Vine Legal Owner",
    registration_ref="REG-PENDING-HV",
    branch_name="Dock Road Branch",
    settlement_beneficiary="Harbor & Vine Hospitality Pvt Ltd",
    settlement_account_ref="SETTLE-PENDING-HV",
    timezone="Asia/Kathmandu",
)


def wipe_and_create_schema():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def seed_historical_metrics(db, restaurant: Restaurant, quiet_day: int, quiet_hours: range):
    """
    quiet_day: 0=Monday ... 6=Sunday. Generates 6 weeks of hourly snapshots
    for lunch (12-14) and dinner (18-21) service, with one deliberately
    quiet day/window so the recommendation engine has something to find.
    """
    service_hours = [12, 13, 18, 19, 20, 21]
    today = date.today()
    for week in range(6):
        for day_offset in range(7):
            d = today - timedelta(days=today.weekday()) - timedelta(weeks=week) + timedelta(days=day_offset)
            if d >= today:
                continue
            dow = d.weekday()
            for hour in service_hours:
                capacity = restaurant.seating_capacity
                if dow == quiet_day and hour in quiet_hours:
                    occupancy = random.uniform(0.15, 0.35)
                else:
                    occupancy = random.uniform(0.55, 0.95)
                covers = max(0, round(capacity * occupancy))
                avg_bill_cents = random.randint(2800, 5500)
                revenue_cents = covers * avg_bill_cents
                db.add(RestaurantMetric(
                    restaurant_id=restaurant.id, date=d, day_of_week=dow, hour=hour,
                    capacity=capacity, covers=covers, revenue_cents=revenue_cents,
                    average_bill_cents=avg_bill_cents,
                    weather_condition=random.choice(["clear", "rain", "cloudy"]),
                    event_flag=False,
                ))


def seed_reward_program(db, restaurant: Restaurant):
    fee_service.assign_plan_contract(
        db,
        restaurant.id,
        MerchantPlanType.PERFORMANCE,
        contract_version="SIM-2026-01",
        commission_rate=settings.PERFORMANCE_COMMISSION_RATE,
        annual_fee_cents=0,
    )
    reward_service.get_or_create_policy_version(db, restaurant.id)
    reward_service.update_reward_budget(db, restaurant.id, settings.LOYALTY_REWARD_DEFAULT_BUDGET_CENTS)
    defaults = [
        ("SILVER", "Simulated low-cost add-on", "One eligible side or drink (staging simulation).", 12000),
        ("GOLD", "Simulated 50% off selected item", "50% off one selected item within cap (staging simulation).", 30000),
        ("PLATINUM", "Simulated selected meal", "One selected meal within cost cap (staging simulation).", 60000),
    ]
    for tier, name, description, cost_cents in defaults:
        reward_service.create_catalog_item(
            db, restaurant.id, tier, name, description, cost_cents, stock_total=0
        )


def seed_verified_gates(db, application: RestaurantApplication, admin: User):
    for kind in (VerificationKind.IDENTITY, VerificationKind.BRANCH, VerificationKind.SETTLEMENT):
        db.add(MerchantVerification(
            application_id=application.id,
            kind=kind,
            status=VerificationStatus.VERIFIED,
            evidence_ref=f"SEED-{kind.value}",
            notes="Seeded verified gate",
            reviewed_by_admin_id=admin.id,
            reviewed_at=datetime.now(timezone.utc),
        ))
    db.flush()


def seed_luna_menu(db, restaurant: Restaurant, owner: User):
    pasta = menu_service.create_category(db, restaurant.id, owner, "Pasta", display_order=1)
    antipasti = menu_service.create_category(db, restaurant.id, owner, "Antipasti", display_order=2)
    dolci = menu_service.create_category(db, restaurant.id, owner, "Dolci", display_order=3)
    items = {}
    for category, name, price_cents, description in [
        (pasta, "Spaghetti Pomodoro", 85000, "San Marzano tomato, basil, parmesan"),
        (pasta, "Penne Arrabbiata", 78000, "Spicy tomato sauce and garlic"),
        (pasta, "Tagliatelle Funghi", 95000, "Wild mushrooms, cream, truffle oil"),
        (antipasti, "Bruschetta Classica", 45000, "Grilled sourdough, tomato, basil"),
        (dolci, "Tiramisu", 55000, "Noffo coffee mascarpone dessert"),
    ]:
        item = menu_service.create_item(db, restaurant.id, owner, name, category.id, description)
        menu_service.add_price_version(
            db, restaurant.id, owner, item.id, price_cents, note="Seeded launch price"
        )
        items[name] = item
    return items


def seed_historical_simulated_visits(db, restaurant: Restaurant, diner: User, today: date):
    """Seed two prior verified simulated visits so one new checkout crosses Silver."""
    contract = fee_service.get_active_plan_contract(db, restaurant.id)
    offer = Offer(
        restaurant_id=restaurant.id,
        title=f"{restaurant.name}: Seeded simulated history",
        description="Seeded historical simulated payments — no real money.",
        discount_percent=15,
        start_date=today - timedelta(days=20),
        end_date=today - timedelta(days=3),
        start_time=time(12, 0),
        end_time=time(15, 0),
        max_redemptions=2,
        redemptions_used=2,
        status=OfferStatus.EXPIRED,
    )
    db.add(offer)
    db.flush()

    for idx, days_ago in enumerate((10, 5), start=1):
        qdate = today - timedelta(days=days_ago)
        verified_at = datetime.combine(qdate, time(13, 0), tzinfo=timezone.utc)
        claim = OfferClaim(
            offer_id=offer.id,
            diner_id=diner.id,
            redemption_code=f"OFFPEAK-HIST{idx:02d}",
            status=ClaimStatus.REDEEMED,
            redeemed_at=verified_at,
        )
        db.add(claim)
        db.flush()
        amounts = fee_service.calculate_charge(100000, offer.discount_percent, contract)
        intent = PaymentIntent(
            claim_id=claim.id,
            offer_id=offer.id,
            diner_id=diner.id,
            restaurant_id=restaurant.id,
            plan_contract_id=contract.id,
            provider="SIMULATED",
            provider_intent_ref=f"SIM-INTENT-SEED-{idx}",
            merchant_idempotency_key=f"seed-history-{idx}",
            amount_original_cents=amounts["original_amount_cents"],
            discount_percent=offer.discount_percent,
            discount_amount_cents=amounts["discount_amount_cents"],
            collected_amount_cents=amounts["collected_amount_cents"],
            platform_commission_cents=amounts["platform_commission_cents"],
            merchant_payable_cents=amounts["merchant_payable_cents"],
            currency="NPR",
            plan_type=amounts["plan_type"],
            plan_contract_version=amounts["plan_contract_version"],
            status=PaymentIntentStatus.SETTLEMENT_PENDING,
            refunded_amount_cents=0,
            is_simulated=True,
            simulation_label=settings.SIMULATION_LABEL,
            completed_at=verified_at,
        )
        db.add(intent)
        db.flush()
        verified = VerifiedPayment(
            payment_intent_id=intent.id,
            claim_id=claim.id,
            offer_id=offer.id,
            diner_id=diner.id,
            restaurant_id=restaurant.id,
            provider="SIMULATED",
            provider_transaction_ref=f"SIM-TXN-SEED-{idx}",
            amount_cents=intent.collected_amount_cents,
            currency="NPR",
            plan_type=intent.plan_type,
            plan_contract_version=intent.plan_contract_version,
            commission_cents=intent.platform_commission_cents,
            payable_cents=intent.merchant_payable_cents,
            refunded_amount_cents=0,
            is_simulated=True,
            simulation_label=settings.SIMULATION_LABEL,
            verified_at=verified_at,
        )
        db.add(verified)
        db.flush()
        ledger_service.post_journal(
            db,
            journal_key=f"payment:{verified.id}",
            source_type="simulated_payment",
            source_id=verified.id,
            description=f"SEEDED SIMULATED payment for claim {claim.id}",
            postings=[
                (ledger_service.ACCOUNT_PROVIDER_CLEARING, LedgerDirection.DEBIT, intent.collected_amount_cents),
                (ledger_service.ACCOUNT_MERCHANT_PAYABLE, LedgerDirection.CREDIT, intent.merchant_payable_cents),
                (ledger_service.ACCOUNT_COMMISSION_REVENUE, LedgerDirection.CREDIT, intent.platform_commission_cents),
            ],
            currency="NPR",
        )
        txn = Transaction(
            claim_id=claim.id,
            offer_id=offer.id,
            diner_id=diner.id,
            restaurant_id=restaurant.id,
            original_amount_cents=intent.amount_original_cents,
            discount_amount_cents=intent.discount_amount_cents,
            final_amount_cents=intent.collected_amount_cents,
            platform_commission_cents=intent.platform_commission_cents,
            restaurant_payout_cents=intent.merchant_payable_cents,
            currency="NPR",
            status=TransactionStatus.COMPLETED,
            payment_intent_id=intent.id,
            verified_payment_id=verified.id,
            plan_type=intent.plan_type,
            plan_contract_version=intent.plan_contract_version,
            is_simulated=True,
            simulation_label=settings.SIMULATION_LABEL,
        )
        db.add(txn)
        db.flush()
        points = (intent.collected_amount_cents // 100) * settings.LOYALTY_POINTS_PER_DOLLAR
        if points > 0:
            loyalty_service.earn_points(
                db, diner.id, points,
                reason=f"SIMULATED seeded purchase at offer {offer.title} — no real money moved",
                transaction_id=txn.id,
            )
        reward_service.record_payment_qualification(db, verified, qualifying_date=qdate)


def seed():
    wipe_and_create_schema()
    db = SessionLocal()
    try:
        ledger_service.ensure_chart_of_accounts(db)
        # --- Admin ---
        admin = User(email="admin@offpeak.app", hashed_password=hash_password("demo1234"),
                     full_name="OffPeak Admin", role=UserRole.ADMIN)
        db.add(admin)
        db.flush()

        # --- Demo diner (phone-based, pre-verified for convenience) ---
        diner = User(phone_number="+61400000000", email="demo@offpeak.app",
                     full_name="Demo Diner", role=UserRole.DINER, is_phone_verified=True)
        db.add(diner)
        db.flush()
        loyalty = LoyaltyAccount(diner_id=diner.id, points_balance=340, lifetime_points_earned=340)
        db.add(loyalty)
        db.flush()
        db.add(LoyaltyTransaction(loyalty_account_id=loyalty.id, type=LoyaltyTxnType.EARNED,
                                   points=340, reason="Seeded historical purchases"))

        # --- Restaurants (approved) ---
        restaurants = []
        owners = []
        for i, r in enumerate(RESTAURANTS):
            owner = User(email=r["email"], hashed_password=hash_password("demo1234"),
                         full_name=f"{r['name']} Owner", role=UserRole.RESTAURANT)
            db.add(owner)
            db.flush()

            application = RestaurantApplication(
                applicant_user_id=owner.id, name=r["name"], cuisine=r["cuisine"],
                address=r["address"], description=r["description"], phone=r["phone"],
                email=r["email"], opening_hours=r["opening_hours"],
                seating_capacity=r["seating_capacity"], image_url=r["image_url"],
                legal_owner_name=f"{r['name']} Legal Owner",
                registration_ref=f"REG-SEED-{i + 1:03d}",
                branch_name="Main Branch",
                settlement_beneficiary=f"{r['name']} Hospitality Pvt Ltd",
                settlement_account_ref=f"SETTLE-SEED-{i + 1:03d}",
                timezone="Asia/Kathmandu",
                status=ApplicationStatus.APPROVED,
                reviewed_by_admin_id=admin.id, reviewed_at=datetime.now(timezone.utc),
            )
            db.add(application)
            db.flush()
            seed_verified_gates(db, application, admin)

            restaurant = Restaurant(
                application_id=application.id, owner_user_id=owner.id,
                name=r["name"], cuisine=r["cuisine"], address=r["address"],
                description=r["description"], phone=r["phone"], email=r["email"],
                opening_hours=r["opening_hours"], seating_capacity=r["seating_capacity"],
                image_url=r["image_url"], rating=round(random.uniform(4.2, 4.9), 1),
                timezone="Asia/Kathmandu",
            )
            db.add(restaurant)
            db.flush()
            restaurants.append(restaurant)
            owners.append(owner)

            quiet_day = i  # each restaurant gets a different quiet day, Mon..Fri
            seed_historical_metrics(db, restaurant, quiet_day=quiet_day % 5, quiet_hours=range(13, 16))
            seed_reward_program(db, restaurant)

        db.flush()

        # --- Pending application (Harbor & Vine) ---
        pending_owner = User(email=PENDING_APPLICATION["email"], hashed_password=hash_password("demo1234"),
                              full_name="Harbor & Vine Owner", role=UserRole.RESTAURANT)
        db.add(pending_owner)
        db.flush()
        pending_app = RestaurantApplication(
            applicant_user_id=pending_owner.id, status=ApplicationStatus.PENDING,
            **PENDING_APPLICATION,
        )
        db.add(pending_app)
        db.flush()
        restaurant_service.ensure_verification_gates(db, pending_app)

        # --- Luna Bistro: versioned menu, demo staff and an approved offer
        #     with schedule/capacity for the Phase 1 quote/book flow ---
        luna = restaurants[0]
        luna_owner = owners[0]
        luna_items = seed_luna_menu(db, luna, luna_owner)
        staff_service.create_staff(
            db, restaurant_id=luna.id, actor=luna_owner,
            email="luna-manager@offpeak.app", password="demo1234",
            full_name="Luna Manager", role="MANAGER",
        )
        staff_service.create_staff(
            db, restaurant_id=luna.id, actor=luna_owner,
            email="luna-cashier@offpeak.app", password="demo1234",
            full_name="Luna Cashier", role="CASHIER",
        )
        pasta_ids = [
            luna_items[name].id
            for name in ("Spaghetti Pomodoro", "Penne Arrabbiata", "Tagliatelle Funghi")
        ]
        today_local = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Kathmandu")).date()
        luna_offer = offer_workflow_service.create_offer_draft(
            db, luna.id, luna_owner,
            {
                "title": "Luna Bistro: Afternoon Pasta Special",
                "description": "20% off all pasta dishes during our quiet afternoon window.",
                "discount_percent": 20,
                "discount_type": "PERCENT",
                "min_purchase_cents": 0,
                "eligible_item_ids": pasta_ids,
                "baseline_price_source": "MENU_PRICE_VERSION",
                "stacking_policy": "NO_STACKING",
                "timezone": "Asia/Kathmandu",
                "schedules": [{
                    "day_of_week": None,
                    "start_time": time(14, 0),
                    "end_time": time(16, 30),
                    "valid_from": today_local,
                    "valid_to": today_local + timedelta(days=7),
                    "capacity_per_slot": 30,
                    "booking_limit_per_diner": 2,
                    "timezone": "Asia/Kathmandu",
                }],
            },
        )
        offer_workflow_service.submit_offer_for_approval(db, luna_offer, luna_owner)
        offer_workflow_service.approve_offer(db, luna_offer, luna_owner)
        db.refresh(luna_offer)
        active_offer = luna_offer

        sakura = restaurants[1]
        expired_offer = Offer(
            restaurant_id=sakura.id, title="Sakura House: Early Bird Set Menu",
            description="15% off the set menu before 6pm.",
            discount_percent=15, start_date=date.today() - timedelta(days=20),
            end_date=date.today() - timedelta(days=5),
            start_time=time(17, 0), end_time=time(18, 0), max_redemptions=15, redemptions_used=15,
            status=OfferStatus.EXPIRED,
        )
        db.add(expired_offer)
        db.flush()

        # --- Sample claim + transaction history for the demo diner ---
        past_claim = OfferClaim(
            offer_id=expired_offer.id, diner_id=diner.id, redemption_code="OFFPEAK-DEMO01",
            status=ClaimStatus.REDEEMED, redeemed_at=datetime.now(timezone.utc) - timedelta(days=6),
        )
        db.add(past_claim)
        db.flush()

        txn = Transaction(
            claim_id=past_claim.id, offer_id=expired_offer.id, diner_id=diner.id,
            restaurant_id=sakura.id, original_amount_cents=90000, discount_amount_cents=13500,
            final_amount_cents=76500, platform_commission_cents=11475, restaurant_payout_cents=65025,
            currency="NPR", status=TransactionStatus.COMPLETED,
            plan_type="PERFORMANCE", plan_contract_version="SIM-2026-01",
            is_simulated=True, simulation_label=settings.SIMULATION_LABEL,
        )
        db.add(txn)

        # Two prior simulated visits at Luna so one new checkout reaches Silver
        # and demonstrates budget reservation + reward issuance in staging.
        seed_historical_simulated_visits(
            db, luna, diner, reward_service.local_date_of()
        )

        db.commit()
        print("Seed complete.")
        print(f"  Restaurants: {len(restaurants)} approved, 1 pending (Harbor & Vine)")
        print(f"  Active offer: {active_offer.title} ({active_offer.id})")
        print(f"  Demo diner phone: +61400000000  |  static OTP: 123456")
        print("  Demo staff: luna-manager@offpeak.app / luna-cashier@offpeak.app (demo1234)")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
