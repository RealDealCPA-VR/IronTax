"""Form 945, annual return of withheld federal income tax (TODO 13.22 part 6)."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def val(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


def case(year=2025, **facts):
    return resolve({"tax_year": year, "return": "945", "facts": facts}, KB)


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_balance_due_and_monthly_summary(year):
    # Line 3 = 3,000 + 600 = 3,600; deposits 3,400: line 5 = 200, line 6a = 0; line 7m = 1,200 x 3 = 3,600 = line 3.
    wp = case(year, f945_line1=3000, f945_line2=600, f945_line4=3400, f945_line7a=1200, f945_line7e=1200, f945_line7j=1200)
    assert [val(wp, n) for n in ("f945_line3", "f945_line5", "f945_line6a", "f945_line7m")] == [3600, 200, 0, 3600]


def test_overpayment_and_small_return():
    wp = case(f945_line1=1000, f945_line4=1250)
    assert (val(wp, "f945_line5"), val(wp, "f945_line6a"), val(wp, "f945_line7m")) == (0, 250, 0)


def test_monthly_total_must_equal_line_3():
    wp = case(f945_line1=3000, f945_line4=3000, f945_line7a=1000)
    assert "must total line 3" in str(wp.calculation["abstained"].get("f945_line7m"))


def test_semiweekly_depositor_form_945a():
    wp = case(f945_line1=3000, f945_line4=3000, f945_depositor="semiweekly", f945_line7b=1000, f945_line7k=2000)
    assert val(wp, "f945_form_945a_line_m") == 3000 and val(wp, "f945_line7m") == 0
    assert val(wp, "f945_line3") == 3000
