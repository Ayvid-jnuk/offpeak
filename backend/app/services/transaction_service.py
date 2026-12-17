"""Legacy pure fee helpers.

The staging checkout route now goes through `payment_service.simulate_checkout`,
which uses plan-aware fees (`fee_service`) and the double-entry ledger.
`compute_amounts` is kept for arithmetic unit tests/backwards compatibility.
"""
from decimal import Decimal, ROUND_HALF_UP

from app.core.config import settings


def _cents(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def compute_amounts(
    original_amount_cents: int,
    discount_percent: int,
    commission_rate: str | None = None,
) -> dict:
    """
    All money math done with Decimal, rounded half-up to integer minor units
    (NPR paisa) — never floating point. The provisional staging default is
    the 15% performance-plan rate; signed A01 terms remain BLOCKED.
    """
    if original_amount_cents <= 0:
        raise ValueError("original_amount_cents must be positive")
    if discount_percent < 0 or discount_percent > 100:
        raise ValueError("discount_percent must be between 0 and 100")

    original = Decimal(original_amount_cents)
    discount_pct = Decimal(discount_percent) / Decimal(100)
    rate = Decimal(
        commission_rate if commission_rate is not None else settings.PERFORMANCE_COMMISSION_RATE
    )
    if rate < 0 or rate > 1:
        raise ValueError("commission_rate must be between 0 and 1")

    discount_amount = _cents(original * discount_pct)
    final_amount = original_amount_cents - discount_amount
    if final_amount < 0:
        raise ValueError("Computed final amount cannot be negative")

    commission = _cents(Decimal(final_amount) * rate)
    if commission < 0:
        raise ValueError("Computed commission cannot be negative")

    restaurant_payout = final_amount - commission
    if restaurant_payout < 0:
        raise ValueError("Computed restaurant payout cannot be negative")

    return {
        "discount_amount_cents": discount_amount,
        "final_amount_cents": final_amount,
        "platform_commission_cents": commission,
        "restaurant_payout_cents": restaurant_payout,
    }
