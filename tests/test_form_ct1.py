"""Form CT-1, employer's annual railroad retirement tax return (TODO 13.22 part 11)."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
BASE = {f"ct1_comp{n}": 100000 for n in (1, 2, 3, 4, 5, 7)}


def val(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


def ct1(year, **facts):
    return resolve({"tax_year": year, "return": "CT1", "facts": {**BASE, **facts}}, KB)


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_tier_1_and_tier_2_taxes(year):
    # 6,200 + 1,450 + 13,100 + 6,200 + 1,450 + 4,900 = 33,300; deposits 33,000: line 17 = 300.
    months = {f"ct1_month{i}": 2775 for i in range(1, 13)}
    wp = ct1(year, ct1_line16=33000, ct1_part2="monthly", **months)
    assert [val(wp, n) for n in ("ct1_line13", "ct1_line15", "ct1_line17", "ct1_line18a", "ct1_line_v")] == [33300, 33300, 300, 0, 33300]


def test_sick_pay_adjustments_and_overpayment():
    # Sick pay 10,000 on lines 8-11: 620 + 145 + 620 + 145 = 1,530; line 14 -0.02: line 15 = 34,829.98.
    wp = ct1(2024, ct1_comp8=10000, ct1_comp9=10000, ct1_comp10=10000, ct1_comp11=10000, ct1_line14=-0.02, ct1_line16=35000)
    assert val(wp, "ct1_line15") == Decimal("34829.98") and val(wp, "ct1_line18a") == Decimal("170.02")


def test_monthly_total_and_semiweekly_form_945a():
    wp = ct1(2025, ct1_line16=33300, ct1_part2="monthly", ct1_month1=33000)
    assert "must total line 15" in str(wp.calculation["abstained"].get("ct1_line_v"))
    months = {f"ct1_month{i}": 2775 for i in range(1, 13)}
    wp = ct1(2026, ct1_line16=33300, ct1_part2="semiweekly", **months)
    assert val(wp, "ct1_form_945a_line_m") == 33300 and val(wp, "ct1_line_v") == 0
