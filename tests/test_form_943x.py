"""Form 943-X Part 3, lines 6-25 (TODO 13.28 part 5), from the Instructions for Form 943-X (Rev. February 2026)."""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def val(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


def x(year, **facts):
    return resolve({"tax_year": year, "return": "943X", "facts": facts}, KB)


def test_instructions_examples():
    # Social security wages counted twice: line 6 -2,000 x 0.124 = -248; Medicare wages: line 9 -2,000 x 0.029 =
    # -58; line 25 = -306, a credit.
    wp = x(2025, f943x_line6=-2000, f943x_line9=-2000)
    assert (val(wp, "f943x_line6_tax"), val(wp, "f943x_line9_tax")) == (Decimal("-248"), Decimal("-58"))
    assert (val(wp, "f943x_line25"), val(wp, "f943x_credit"), val(wp, "f943x_amount_owed")) == (Decimal("-306"), 306, 0)
    # Nathan Black, a prior-year administrative error: 27,000 x 0.009 = 243 owed.
    wp = x(2025, f943x_line10=27000)
    assert val(wp, "f943x_line10_tax") == 243 and val(wp, "f943x_amount_owed") == 243
    # Third-party sick pay underreported: line 12 copies column 3, -2,700, a credit.
    assert val(x(2025, f943x_line12=-2700), "f943x_credit") == 2700


def test_employer_share_only_and_copied_lines():
    wp = x(2024, f943x_line6=-2000, f943x_line9=-2000, f943x_employer_share_only=True)
    assert (val(wp, "f943x_line6_tax"), val(wp, "f943x_line9_tax")) == (Decimal("-124"), Decimal("-29"))
    wp = x(2024, f943x_line6=2000, f943x_employer_share_only=True)
    assert "decrease" in str(wp.calculation["abstained"].get("f943x_line6_tax"))
    # Line 11 copies column 3; line 13 (a larger research credit) reverses it: 1,400 - 500 = 900.
    assert val(x(2026, f943x_line11=1400, f943x_line13=500), "f943x_line20") == 900


def test_section_3509_rates_for_reclassified_workers():
    # 10,000 of wages with the information returns filed and 5,000 without: income tax 150 + 150 = 300; social
    # security 744 + 434 = 1,178; Medicare 174 + 101.50 = 275.50; Additional Medicare Tax 18 + 18 = 36.
    facts = {f"f943x_line{n}_{k}": v for n in (16, 17, 18, 19) for k, v in (("filed", 10000), ("unfiled", 5000))}
    wp = x(2025, **facts)
    assert [val(wp, f"f943x_line{n}_tax") for n in (16, 17, 18, 19)] == [300, 1178, Decimal("275.50"), 36]
    assert val(wp, "f943x_amount_owed") == Decimal("1789.50")


def test_refusals_and_guards():
    wp = x(2025, f943x_line10=1000, f943x_line10_prior_year_nonadministrative=True)
    assert val(wp, "f943x_line10_tax") == 0
    wp = x(2025, f943x_line10=1000, f943x_line10_nonadministrative=400)   # 600 x 0.009 = 5.40
    assert val(wp, "f943x_line10_tax") == Decimal("5.40")
    wp = x(2025, f943x_line10=1000, f943x_line10_nonadministrative=1200)
    assert "not larger" in str(wp.calculation["abstained"].get("f943x_line10_tax"))
    wp = x(2026, f943x_line11=100, f943x_other_lines=True)
    assert any(g["rule"] == "fed.f943x.guard.other" for g in wp.unsupported)
    # A Form 943 return with corrections points to Form 943-X; the Form 943-X guard does not run on Form 943.
    wp = resolve({"tax_year": 2025, "return": "943", "facts": {"f943_other_situation": True, "f943x_other_lines": True}}, KB)
    rules = [g["rule"] for g in wp.unsupported]
    assert "fed.f943.guard.other" in rules and "fed.f943x.guard.other" not in rules
