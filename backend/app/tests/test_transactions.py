import pytest

from app.services.transaction_service import compute_amounts


def test_120_bill_25_percent_discount_matches_staging_15_percent_rate():
    """120.00 bill, 25% discount -> 90.00 paid, 15% provisional commission = 13.50."""
    result = compute_amounts(original_amount_cents=12000, discount_percent=25)
    assert result["discount_amount_cents"] == 3000
    assert result["final_amount_cents"] == 9000
    assert result["platform_commission_cents"] == 1350
    assert result["restaurant_payout_cents"] == 7650


def test_backlog_illustrative_npr_example_1000_bill_15_percent_discount():
    """Backlog §3.1: NPR 1,000 bill, 15% discount -> 850 collected, 127.50 commission, 722.50 payout."""
    result = compute_amounts(original_amount_cents=100000, discount_percent=15)
    assert result["discount_amount_cents"] == 15000
    assert result["final_amount_cents"] == 85000
    assert result["platform_commission_cents"] == 12750
    assert result["restaurant_payout_cents"] == 72250


def test_commission_and_payout_sum_to_final_amount():
    result = compute_amounts(original_amount_cents=15050, discount_percent=17)
    assert result["platform_commission_cents"] + result["restaurant_payout_cents"] == result["final_amount_cents"]


def test_rejects_discount_over_100_percent():
    with pytest.raises(ValueError):
        compute_amounts(original_amount_cents=10000, discount_percent=150)


def test_rejects_negative_original_amount():
    with pytest.raises(ValueError):
        compute_amounts(original_amount_cents=-500, discount_percent=10)


def test_zero_discount_is_allowed():
    result = compute_amounts(original_amount_cents=10000, discount_percent=0)
    assert result["discount_amount_cents"] == 0
    assert result["final_amount_cents"] == 10000
    assert result["platform_commission_cents"] == 1500
    assert result["restaurant_payout_cents"] == 8500


def test_annual_zero_commission_rate_and_rounding_half_up():
    result = compute_amounts(original_amount_cents=10000, discount_percent=0, commission_rate="0")
    assert result["platform_commission_cents"] == 0
    assert result["restaurant_payout_cents"] == 10000
    # 333 * 0.15 = 49.95 -> rounds half-up to 50
    rounded = compute_amounts(original_amount_cents=333, discount_percent=0)
    assert rounded["platform_commission_cents"] == 50
    assert rounded["restaurant_payout_cents"] == 283


def test_no_negative_commission_or_payout_across_range():
    for amount in [100, 999, 12345, 500000]:
        for discount in [0, 1, 25, 50, 99, 100]:
            result = compute_amounts(amount, discount)
            assert result["platform_commission_cents"] >= 0
            assert result["restaurant_payout_cents"] >= 0
            assert result["final_amount_cents"] >= 0
