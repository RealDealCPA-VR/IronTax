"""Forms 941 and 944 Part 2, Schedule B (Form 941) and Form 945-A: the record of tax liability (TODO 13.22 parts 7 and 13)."""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
Q = {"f941_line2": 10000, "f941_line3": 1000, "f941_line5a": 10000, "f941_line5c": 10000, "f941_line13": 2530}
Y = {"f944_line1": 100000, "f944_line2": 12000, "f944_line4a": 50000, "f944_line4c": 50000, "f944_line10": 19650}


def val(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


def test_form_941_line_16_monthly_total_equals_line_12():
    # Line 12 = 1,000 + 10,000 x 0.124 + 10,000 x 0.029 = 2,530 = 800 + 900 + 830.
    wp = resolve({"tax_year": 2025, "return": "941", "facts": {**Q, "f941_part2": "monthly", "f941_month1": 800,
                                                               "f941_month2": 900, "f941_month3": 830}}, KB)
    assert val(wp, "f941_line12") == Decimal("2530") and val(wp, "f941_line16_total") == Decimal("2530")
    wp = resolve({"tax_year": 2025, "return": "941", "facts": {**Q, "f941_part2": "monthly", "f941_month1": 800}}, KB)
    assert "must total line 12" in str(wp.calculation["abstained"].get("f941_line16_total"))
    # Left to the preparer (the default) or under $2,500: no record is figured.
    assert val(resolve({"tax_year": 2025, "return": "941", "facts": Q}, KB), "f941_line16_total") == 0
    # A semiweekly schedule depositor: Schedule B's month totals add up to line 12.
    wp = resolve({"tax_year": 2026, "return": "941", "facts": {**Q, "f941_part2": "semiweekly", "f941_month1": 1265,
                                                               "f941_month3": 1265}}, KB)
    assert val(wp, "f941_schedule_b_total") == Decimal("2530") and val(wp, "f941_line16_total") == 0
    wp = resolve({"tax_year": 2026, "return": "941", "facts": {**Q, "f941_part2": "semiweekly", "f941_month2": 2000}}, KB)
    assert "must add up to the return" in str(wp.calculation["abstained"].get("f941_schedule_b_total"))


def test_form_944_line_13_monthly_total_equals_line_9():
    # Line 9 = 12,000 + 50,000 x 0.124 + 50,000 x 0.029 = 19,650 = 12 x 1,637.50.
    months = {f"f944_line13{c}": 1637.5 for c in "abcdefghijkl"}
    wp = resolve({"tax_year": 2024, "return": "944", "facts": {**Y, "f944_part2": "monthly", **months}}, KB)
    assert val(wp, "f944_line9") == Decimal("19650") and val(wp, "f944_line13m") == Decimal("19650")
    wp = resolve({"tax_year": 2024, "return": "944", "facts": {**Y, "f944_part2": "monthly", **months, "f944_line13l": 0}}, KB)
    assert "must total line 9" in str(wp.calculation["abstained"].get("f944_line13m"))
    wp = resolve({"tax_year": 2026, "return": "944", "facts": {**Y, "f944_part2": "semiweekly", **months}}, KB)
    assert val(wp, "f944_form_945a_line_m") == Decimal("19650") and val(wp, "f944_line13m") == 0
