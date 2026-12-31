"""Form 944-X Part 3, lines 7-27 (TODO 13.22 part 10)."""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def val(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


def x(year, **facts):
    return resolve({"tax_year": year, "return": "944X", "facts": facts}, KB)


def test_instructions_example_and_subtotal():
    # $200 of wages counted twice on a 2025 Form 944: -200 x 0.124 = -24.80; -200 x 0.029 = -5.80; line 27 = -30.60.
    wp = x(2025, f944x_line8=-200, f944x_line12=-200)
    assert (val(wp, "f944x_line8_tax"), val(wp, "f944x_line12_tax")) == (Decimal("-24.8"), Decimal("-5.8"))
    assert (val(wp, "f944x_line27"), val(wp, "f944x_credit")) == (Decimal("-30.6"), Decimal("30.6"))
    # Withholding up 1,400, tax adjustments down 100, research credit up 500: 1,400 - 100 - 500 = 800 owed.
    wp = x(2026, f944x_line7=1400, f944x_line14=-100, f944x_line15=500)
    assert val(wp, "f944x_line22") == 800 and val(wp, "f944x_amount_owed") == 800


def test_employer_share_only_refusals_and_guard():
    wp = x(2024, f944x_line12=-1000, f944x_employer_share_only=True)
    assert val(wp, "f944x_line12_tax") == Decimal("-14.5")
    wp = x(2024, f944x_line11=1000, f944x_employer_share_only=True)
    assert "decrease" in str(wp.calculation["abstained"].get("f944x_line11_tax"))
    wp = x(2025, f944x_line13=5000, f944x_line13_prior_year_nonadministrative=True)
    assert val(wp, "f944x_line13_tax") == 0
    wp = x(2025, f944x_line13=-5000, f944x_line13_nonadministrative=-1000)   # -4,000 x 0.009 = -36
    assert val(wp, "f944x_line13_tax") == -36
    assert any(g["rule"] == "fed.f944x.guard.other" for g in x(2026, f944x_other_lines=True).unsupported)
