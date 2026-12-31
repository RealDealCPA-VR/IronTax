"""Form 941-X Part 3, lines 7-27 (TODO 13.22 part 9)."""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def val(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


def x(year, **facts):
    return resolve({"tax_year": year, "return": "941X", "facts": facts}, KB)


def test_instructions_examples():
    # Wages counted twice: line 8 -2,000 x 0.124 = -248; line 12 -2,000 x 0.029 = -58; line 27 = -306, a credit.
    wp = x(2026, f941x_line8=-2000, f941x_line12=-2000)
    assert (val(wp, "f941x_line8_tax"), val(wp, "f941x_line12_tax")) == (Decimal("-248"), Decimal("-58"))
    assert (val(wp, "f941x_line27"), val(wp, "f941x_credit"), val(wp, "f941x_amount_owed")) == (Decimal("-306"), 306, 0)
    # Xavier Black, a prior-year administrative error: 27,000 x 0.009 = 243 owed.
    wp = x(2025, f941x_line13=27000)
    assert val(wp, "f941x_line13_tax") == 243 and val(wp, "f941x_amount_owed") == 243
    # Sophie Rose, a prior-year nonadministrative error: the wages are corrected (20,000) and column 4 is left blank.
    wp = x(2025, f941x_line13=20000, f941x_line13_prior_year_nonadministrative=True)
    assert val(wp, "f941x_line13_tax") == 0 and val(wp, "f941x_amount_owed") == 0
    # Both: column 3 is 50,000 - 3,000 = 47,000, of which 20,000 is nonadministrative: 27,000 x 0.009 = 243.
    wp = x(2025, f941x_line13=47000, f941x_line13_nonadministrative=20000)
    assert val(wp, "f941x_line13_tax") == 243


def test_employer_share_only_and_copied_lines():
    wp = x(2024, f941x_line8=-2000, f941x_line12=-2000, f941x_employer_share_only=True)
    assert (val(wp, "f941x_line8_tax"), val(wp, "f941x_line12_tax")) == (Decimal("-124"), Decimal("-29"))
    wp = x(2024, f941x_line8=2000, f941x_employer_share_only=True)
    assert "decrease" in str(wp.calculation["abstained"].get("f941x_line8_tax"))
    # Line 7 copies column 3; line 16 (a larger research credit) reverses it: 1,400 - 500 = 900.
    assert val(x(2025, f941x_line7=1400, f941x_line16=500), "f941x_line23") == 900


def test_refusals_and_guard():
    wp = x(2025, f941x_line13=1000, f941x_line13_nonadministrative=-200)
    assert "same sign" in str(wp.calculation["abstained"].get("f941x_line13_tax"))
    wp = x(2026, f941x_line7=100, f941x_other_lines=True)
    assert any(g["rule"] == "fed.f941x.guard.other" for g in wp.unsupported)


def _s3509(ret, f, lines):
    # 10,000 of wages with the information returns filed and 5,000 without: income tax 150 + 150 = 300; social
    # security 744 + 434 = 1,178; Medicare 174 + 101.50 = 275.50; Additional Medicare Tax 18 + 18 = 36. Total 1,789.50.
    facts = {}
    for n in lines:
        facts[f"f{f}_line{n}_filed"] = 10000
        facts[f"f{f}_line{n}_unfiled"] = 5000
    wp = resolve({"tax_year": 2025, "return": ret, "facts": facts}, KB)
    assert [val(wp, f"f{f}_line{n}_tax") for n in lines] == [300, 1178, Decimal("275.50"), 36]
    assert val(wp, f"f{f}_amount_owed") == Decimal("1789.50")


def test_section_3509_rates_for_reclassified_workers_941x():
    _s3509("941X", "941x", (19, 20, 21, 22))


def test_section_3509_rates_for_reclassified_workers_944x():
    _s3509("944X", "944x", (18, 19, 20, 21))
