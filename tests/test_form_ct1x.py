"""Form CT-1 X Part 3, lines 6-26 (TODO 13.28 part 6), from the Instructions for Form CT-1 X (Rev. April 2025)."""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def val(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


def x(year, **facts):
    return resolve({"tax_year": year, "return": "CT1X", "facts": facts}, KB)


def test_instructions_examples_2024():
    # $2,000 of compensation counted twice on the 2024 Form CT-1: line 6 -2,000 x 0.062 = -124; line 7 x 0.0145 =
    # -29; line 8 at the 2024 line 3 rate 13.1% = -262; line 12 at the line 7 rate 4.9% = -98. Line 26 -513, a credit.
    wp = x(2024, ct1x_line6=-2000, ct1x_line7=-2000, ct1x_line8=-2000, ct1x_line12=-2000)
    assert [val(wp, f"ct1x_line{n}_tax") for n in (6, 7, 8, 12)] == [-124, -29, -262, -98]
    assert (val(wp, "ct1x_line26"), val(wp, "ct1x_credit"), val(wp, "ct1x_amount_owed")) == (-513, 513, 0)
    # Sick pay overlooked: line 13 1,000 x 0.062 = 62 owed.
    wp = x(2024, ct1x_line13=1000)
    assert val(wp, "ct1x_line13_tax") == 62 and val(wp, "ct1x_amount_owed") == 62


def test_other_rates_and_copied_line():
    wp = x(2026, ct1x_line9=1000, ct1x_line10=1000, ct1x_line11=1000, ct1x_line14=1000, ct1x_line15=1000,
           ct1x_line16=1000, ct1x_line17=1000, ct1x_line18=-40)
    assert [val(wp, f"ct1x_line{n}_tax") for n in (9, 10, 11, 14, 15, 16, 17)] == [62, Decimal("14.50"), 9, Decimal("14.50"), 62, Decimal("14.50"), 9]
    # 62 + 14.50 + 9 + 14.50 + 62 + 14.50 + 9 - 40 = 145.50.
    assert val(wp, "ct1x_line21") == Decimal("145.50") and val(wp, "ct1x_amount_owed") == Decimal("145.50")


def test_refusals_and_guards():
    for n in (11, 17):
        wp = x(2025, **{f"ct1x_line{n}": 1000, f"ct1x_line{n}_prior_year_nonadministrative": True})
        assert val(wp, f"ct1x_line{n}_tax") == 0
        wp = x(2025, **{f"ct1x_line{n}": 47000, f"ct1x_line{n}_nonadministrative": 20000})   # 27,000 x 0.009
        assert val(wp, f"ct1x_line{n}_tax") == 243
    wp = x(2025, ct1x_line6=100, ct1x_other_lines=True)
    assert any(g["rule"] == "fed.ct1x.guard.other" for g in wp.unsupported)
    # The Form CT-1 X guard does not run on a Form CT-1 return.
    wp = resolve({"tax_year": 2025, "return": "CT1", "facts": {"ct1x_other_lines": True}}, KB)
    assert not any(g["rule"] == "fed.ct1x.guard.other" for g in wp.unsupported)
