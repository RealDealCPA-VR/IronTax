"""Form 943, employer's annual federal tax return for agricultural employees (TODO 13.22 part 8)."""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def val(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


def f943(year, **facts):
    return resolve({"tax_year": year, "return": "943", "facts": facts}, KB)


def test_balance_due_with_monthly_summary():
    # Line 3 = 120,000 x 0.124 = 14,880; line 5 = 120,000 x 0.029 = 3,480; line 9 = 14,880 + 3,480 + 9,000 = 27,360;
    # line 11 = 27,360 - 0.03 = 27,359.97 = line 13; deposits 27,000: line 15 = 359.97. Line 17m = 11 x 2,280 + 2,279.97.
    months = {f"f943_line17{c}": 2280 for c in "abcdefghijk"}
    wp = f943(2025, f943_line2=120000, f943_line4=120000, f943_line8=9000, f943_line10=-0.03, f943_line14=27000,
              f943_part2="monthly", f943_line17l=2279.97, **months)
    assert [val(wp, n) for n in ("f943_line9", "f943_line13", "f943_line15", "f943_line16a", "f943_line17m")] == [
        Decimal("27360"), Decimal("27359.97"), Decimal("359.97"), 0, Decimal("27359.97")]
    wp = f943(2025, f943_line2=120000, f943_line4=120000, f943_line8=9000, f943_line14=27000, f943_part2="monthly")
    assert "must total line 13" in str(wp.calculation["abstained"].get("f943_line17m"))


def test_small_return_overpayment_and_additional_medicare():
    # 2024: 1,240 + 290 + 500 = 2,030; deposits 2,100: line 16 = 70; under $2,500, no line 17.
    wp = f943(2024, f943_line2=10000, f943_line4=10000, f943_line8=500, f943_line14=2100, f943_part2="monthly")
    assert (val(wp, "f943_line16a"), val(wp, "f943_line15"), val(wp, "f943_line17m")) == (70, 0, 0)
    # 2026: line 5 = 250,000 x 0.029 = 7,250; line 7 = 50,000 x 0.009 = 450; line 9 = 7,700; a Form 8974 credit larger
    # than line 11 leaves line 13 at zero.
    wp = f943(2026, f943_line2=0, f943_line4=250000, f943_line6=50000, f943_line8=0, f943_line12=10000, f943_line14=0)
    assert val(wp, "f943_line9") == 7700 and val(wp, "f943_line13") == 0


def test_semiweekly_depositor_form_943a():
    # Line 13 = 100,000 x 0.153 = 15,300: Form 943-A lines A-L add up to it on line M.
    months = {f"f943_line17{c}": 1275 for c in "abcdefghijkl"}
    wp = f943(2026, f943_line2=100000, f943_line4=100000, f943_line8=0, f943_line14=15300, f943_part2="semiweekly", **months)
    assert val(wp, "f943_line13") == 15300 and val(wp, "f943_form_943a_line_m") == 15300
    wp = f943(2026, f943_line2=100000, f943_line4=100000, f943_line8=0, f943_line14=15300, f943_part2="semiweekly")
    assert "must add up to the return" in str(wp.calculation["abstained"].get("f943_form_943a_line_m"))
