"""Plan-aware fee calculation for the staging simulation loop.

All arithmetic uses Decimal and integer paisa (NPR minor units), half-up
rounding per transaction. Commercial terms remain provisional/unapproved
because A01 is BLOCKED; these defaults only exist for irreducible staging tests.
"""
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.plan import MerchantPlanContract, MerchantPlanType


def _minor(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def get_active_plan_contract(db: Session, restaurant_id: str) -> MerchantPlanContract:
    contract = (
        db.query(MerchantPlanContract)
        .filter(
            MerchantPlanContract.restaurant_id == restaurant_id,
            MerchantPlanContract.is_active == True,  # noqa: E712
        )
        .order_by(MerchantPlanContract.effective_from.desc())
        .first()
    )
    if contract is None:
        # Existing restaurants from the earlier MVP need a pinned staging
        # contract. This is explicitly simulated, not an approved plan.
        contract = assign_plan_contract(
            db,
            restaurant_id,
            MerchantPlanType.PERFORMANCE,
            contract_version="SIM-PERF-2026-01",
            commission_rate=settings.PERFORMANCE_COMMISSION_RATE,
            annual_fee_cents=0,
        )
    return contract


def assign_plan_contract(
    db: Session,
    restaurant_id: str,
    plan_type: MerchantPlanType,
    contract_version: str,
    commission_rate: str | None = None,
    annual_fee_cents: int = 0,
) -> MerchantPlanContract:
    """Assign exactly one active plan per restaurant; switch is explicit.

    Existing active contracts are deactivated rather than mutated so the
    contract version pinned on historical charges stays auditable.
    """
    if not contract_version or len(contract_version) > 64:
        raise ValueError("contract_version is required and must be <= 64 chars")
    if not isinstance(plan_type, MerchantPlanType):
        plan_type = MerchantPlanType(plan_type)
    if annual_fee_cents < 0:
        raise ValueError("annual_fee_cents cannot be negative")

    if plan_type == MerchantPlanType.PERFORMANCE:
        rate = commission_rate if commission_rate is not None else settings.PERFORMANCE_COMMISSION_RATE
    else:
        if commission_rate is not None and Decimal(str(commission_rate)) != 0:
            raise ValueError("Annual plan cannot carry a transaction commission rate")
        rate = "0"

    rate_decimal = Decimal(str(rate))
    if rate_decimal < 0 or rate_decimal > 1:
        raise ValueError("commission_rate must be between 0 and 1")
    if plan_type == MerchantPlanType.ANNUAL and rate_decimal != 0:
        raise ValueError("Annual plan cannot carry a transaction commission rate")

    existing_same_version = (
        db.query(MerchantPlanContract)
        .filter(
            MerchantPlanContract.restaurant_id == restaurant_id,
            MerchantPlanContract.contract_version == contract_version,
        )
        .first()
    )
    if existing_same_version is not None:
        raise ValueError("A contract with this version already exists for this restaurant")

    active_contracts = (
        db.query(MerchantPlanContract)
        .filter(
            MerchantPlanContract.restaurant_id == restaurant_id,
            MerchantPlanContract.is_active == True,  # noqa: E712
        )
        .all()
    )
    for old in active_contracts:
        old.is_active = False
    db.flush()

    contract = MerchantPlanContract(
        restaurant_id=restaurant_id,
        plan_type=plan_type,
        contract_version=contract_version,
        commission_rate=str(rate_decimal.normalize()) if rate_decimal != 0 else "0",
        annual_fee_cents=annual_fee_cents,
        currency=settings.DEFAULT_CURRENCY,
        is_active=True,
        is_simulated=True,
    )
    db.add(contract)
    db.flush()
    return contract


def calculate_commission_for_collected_cents(
    collected_amount_cents: int, contract: MerchantPlanContract
) -> int:
    if collected_amount_cents < 0:
        raise ValueError("collected_amount_cents cannot be negative")
    if contract.plan_type == MerchantPlanType.ANNUAL:
        return 0
    rate = Decimal(str(contract.commission_rate))
    if rate < 0 or rate > 1:
        raise ValueError("Invalid contract commission_rate")
    return _minor(Decimal(collected_amount_cents) * rate)


def calculate_charge(
    original_amount_cents: int,
    discount_percent: int,
    contract: MerchantPlanContract,
    currency: str = "NPR",
) -> dict:
    if original_amount_cents <= 0:
        raise ValueError("original_amount_cents must be positive")
    if original_amount_cents > settings.MAX_SIMULATED_BILL_CENTS:
        raise ValueError("original_amount_cents exceeds the staging simulation limit")
    if discount_percent < 0 or discount_percent > 100:
        raise ValueError("discount_percent must be between 0 and 100")
    if currency != "NPR":
        raise ValueError("Only NPR is supported in the staging simulation loop")

    original = Decimal(original_amount_cents)
    discount_amount = _minor(original * Decimal(discount_percent) / Decimal(100))
    collected = original_amount_cents - discount_amount
    if collected < 0:
        raise ValueError("Computed collected amount cannot be negative")

    commission = calculate_commission_for_collected_cents(collected, contract)
    payable = collected - commission
    if commission < 0 or payable < 0:
        raise ValueError("Computed commission/payable cannot be negative")
    if commission + payable != collected:
        raise AssertionError("Fee invariant violated")

    return {
        "original_amount_cents": original_amount_cents,
        "discount_amount_cents": discount_amount,
        "collected_amount_cents": collected,
        "platform_commission_cents": commission,
        "merchant_payable_cents": payable,
        "currency": currency,
        "plan_type": contract.plan_type.value,
        "plan_contract_version": contract.contract_version,
    }
