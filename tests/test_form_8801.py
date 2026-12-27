"""Form 8801: the credit for prior year minimum tax, Parts I-III, and its carryforward (TODO 13.21)."""
import pytest

from irontax import carryforward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


# Last year (2024): single, taxable income 185,400 with the 14,600 standard deduction, no capital gain worksheet.
PRIOR = {"mtc_prior_filing_status": "single", "mtc_prior_6251_income": 185400, "mtc_prior_exclusion_items": 14600,
         "mtc_prior_tax_worksheet": "none"}


def case(year=2025, **facts):
    return {"tax_year": year, "facts": {"filing_status": "single", "wages": 200000, **facts}}


def values(wp, *names):
    v = wp.calculation["values"]
    return tuple(v.get(n) for n in names)


def test_credit_is_limited_to_regular_tax_over_tentative_minimum_tax(kb):
    # Part I: line 4 = 200,000; line 10 = 200,000 - 85,700 = 114,300; line 11 = 29,718 < line 14, so line 15 = 0.
    # 2025: regular tax on 184,250 = 37,067; tentative minimum tax (200,000 - 88,100) x 26% = 29,094; room 7,973.
    c = case(mtc_prior_amt=31813, mtc_prior_6251_line10=37539, **PRIOR)
    wp = resolve(c, kb)
    assert values(wp, "minimum_tax_credit", "mtc_carryforward_next_year", "total_tax") == (7973, 23840, 29094)
    r = carryforward.roll_forward(c, kb)
    assert r["next_year"]["facts"]["mtc_prior_carryforward"] == 23840
    assert any("Form 8801 next year" in x for x in r["review"])


def test_part_iii_and_a_negative_line_18_reduce_the_carryforward(kb):
    # Part III: line 32 = 94,300 x 26% = 24,518; line 45 = 20,000 x 15% = 3,000; line 55 = 27,518.
    # Line 15 = 27,518 - 25,000 = 2,518; line 21 = 20,000 - 2,518 + 5,000 = 22,482.
    prior = {**PRIOR, "mtc_prior_tax_worksheet": "qdcg", "mtc_prior_ws_line4": 20000, "mtc_prior_ws_line5": 165400,
             "mtc_prior_6251_line10": 25000}
    wp = resolve(case(mtc_prior_amt=20000, mtc_prior_carryforward=5000, **prior), kb)
    assert values(wp, "minimum_tax_credit", "mtc_carryforward_next_year") == (7973, 14509)
    # No AMT last year: line 18 = -2,518, so only 3,000 - 2,518 = 482 is left.
    wp = resolve(case(mtc_prior_carryforward=3000, **prior), kb)
    assert values(wp, "minimum_tax_credit", "mtc_carryforward_next_year") == (482, 0)


@pytest.mark.parametrize("year, base, line11", [(2024, 851150, 237515), (2025, 895950, 249940), (2026, 920350, 256707)])
def test_married_filing_separately_last_year_adds_to_line_4(kb, year, base, line11):
    # Line 4 + 25% of the excess over the threshold (+5,000); line 9 = 0; line 11 = 28% less the MFS subtraction.
    wp = resolve(case(year, mtc_prior_amt=1500, mtc_prior_filing_status="mfs", mtc_prior_6251_income=base - 5000,
                      mtc_prior_exclusion_items=5000, mtc_prior_tax_worksheet="none", mtc_prior_6251_line10=line11 - 1000), kb)
    assert values(wp, "minimum_tax_credit", "mtc_carryforward_next_year") == (500, 0)


def test_no_credit_in_a_year_with_amt_and_the_amt_rolls_forward(kb):
    # 2025 ISO adjustment 100,000: tentative minimum tax (300,000 - 88,100) x 26% = 55,094 > 37,067.
    c = case(amt_iso_adjustment=100000, mtc_prior_amt=31813, mtc_prior_6251_line10=37539, **PRIOR)
    wp = resolve(c, kb)
    assert values(wp, "amt", "minimum_tax_credit", "mtc_carryforward_next_year") == (18027, 0, 31813)
    facts = carryforward.roll_forward(c, kb)["next_year"]["facts"]
    assert (facts["mtc_prior_amt"], facts["mtc_prior_carryforward"]) == (18027, 31813)


def test_part_i_is_asked_only_when_there_is_a_credit(kb):
    wp = resolve(case(mtc_prior_carryforward=1000), kb)
    assert set(wp.calculation["missing_facts"]) >= {"mtc_prior_filing_status", "mtc_prior_6251_income"}
    assert resolve(case(), kb).calculation["missing_facts"] == []


@pytest.mark.parametrize("facts, message", [
    ({"mtc_prior_form_2555": True}, "Form 2555"),
    ({"foreign_tax_credit": 100}, "AMT foreign tax credit"),
])
def test_cases_not_figured_are_refused_by_name(kb, facts, message):
    wp = resolve(case(mtc_prior_amt=31813, mtc_prior_6251_line10=37539, **PRIOR, **facts), kb)
    assert message in str(wp.calculation["abstained"].get("minimum_tax_credit"))
