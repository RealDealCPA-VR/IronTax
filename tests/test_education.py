"""Education credits (TODO 12.9): Form 8863 Parts I-II (fed.ind.form_8863) and Part III by student (irontax.form8863).

Expected amounts are worked by hand from the stored Forms 8863 and their instructions (irs-f8863-*, irs-i8863-*);
the education-* benchmark cases carry the same derivations.
"""
from decimal import Decimal

import pytest

from irontax import form8863
from irontax.engine import evaluate
from irontax.pipeline import resolve

T = ["refundable_aotc", "education_credit", "total_tax"]
OK = {"aotc_claimed_4_prior_years": False, "half_time_degree_program": True, "completed_first_4_years": False,
      "felony_drug_conviction": False}


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, list(targets))


@pytest.mark.parametrize("expenses,line30", [(0, 0), (1500, 1500), (2000, 2000), (3000, 2250), (4000, 2500), (9000, 2500)])
def test_part_iii_aotc_amount(expenses, line30):
    assert form8863.aotc_amount(Decimal(expenses)) == line30


def test_part_iii_choice_and_errors():
    p = form8863.prepare([{"name": "A", "qualified_expenses": 3000, **OK},
                          {"name": "B", "qualified_expenses": 3000, **{**OK, "aotc_claimed_4_prior_years": True}},
                          {"name": "C", "qualified_expenses": 500, "credit": "lifetime_learning"}], 2025)
    assert p["facts"] == {"aotc_line1": Decimal("2250.00"), "llc_line10": Decimal(3500)}
    with pytest.raises(ValueError, match="half_time_degree_program"):
        form8863.prepare([{"qualified_expenses": 1000, "aotc_claimed_4_prior_years": False}], 2025)
    with pytest.raises(ValueError, match="rules it out"):
        form8863.prepare([{"qualified_expenses": 1000, "credit": "american_opportunity",
                           **{**OK, "felony_drug_conviction": True}}], 2025)
    with pytest.raises(ValueError, match="valid_ssn"):
        form8863.prepare([{"qualified_expenses": 1000, **OK}], 2026)
    p = form8863.prepare([{"qualified_expenses": 1000, "valid_ssn": False, **OK}], 2026)
    assert p["facts"] == {"aotc_line1": 0, "llc_line10": 0}


def test_hand_worked(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000, "aotc_line1": 2500, "aotc_refundable_barred": False})
    assert (r.values["refundable_aotc"], r.values["education_credit"], r.values["total_tax"]) == (1000, 1500, 1175)
    r = run(kb, 2024, {"filing_status": "mfj", "wages": 170000, "aotc_line1": 2250, "aotc_refundable_barred": False})
    assert (r.values["refundable_aotc"], r.values["education_credit"]) == (450, 675)
    r = run(kb, 2026, {"filing_status": "single", "wages": 85000, "llc_line10": 12000, "education_valid_ssn": True})
    assert r.values["education_credit"] == 1000


@pytest.mark.parametrize("year,status,magi,ratio", [
    (2025, "single", 80000, "1"), (2025, "single", 83333, "0.667"), (2025, "single", 90000, "0"),
    (2024, "mfj", 160000, "1"), (2024, "mfj", 175000, "0.25"), (2024, "hoh", 89999, "0"),
])
def test_phaseout_ratio(kb, year, status, magi, ratio):
    r = run(kb, year, {"filing_status": status, "wages": magi, "llc_line10": 10000}, ["edu_clw3"])
    assert r.values["edu_clw3"] == (Decimal(2000) * Decimal(ratio)).quantize(Decimal("0.01"))


def test_who_cannot_claim(kb):
    base = {"wages": 40000, "aotc_line1": 2500, "aotc_refundable_barred": False}
    assert run(kb, 2025, {**base, "filing_status": "mfs"}).values["education_credit"] == 0
    assert run(kb, 2025, {**base, "filing_status": "single", "nonresident_alien": True}).values["refundable_aotc"] == 0
    r = run(kb, 2025, {**base, "filing_status": "single", "can_be_claimed_as_dependent": True})
    assert "claimed_as_dependent_by_another" in r.missing
    r = run(kb, 2025, {**base, "filing_status": "single", "can_be_claimed_as_dependent": True,
                       "claimed_as_dependent_by_another": False})
    assert r.values["refundable_aotc"] == 1000
    r = run(kb, 2026, {**base, "filing_status": "single", "education_valid_ssn": False})
    assert r.values["education_credit"] == 0 and r.values["refundable_aotc"] == 0


def test_refundable_part_barred_under_24(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 30000, "aotc_line1": 2500, "aotc_refundable_barred": True},
            T + ["edu_clw3", "regular_tax"])
    # all 2,500 is nonrefundable, limited to the tax: 14,250 taxable, Tax Table row 14,250-14,300 single = 1,475
    assert r.values["refundable_aotc"] == 0 and r.values["edu_clw3"] == 2500
    assert r.values["regular_tax"] == 1475 and r.values["education_credit"] == 1475 and r.values["total_tax"] == 0


def test_students_through_the_pipeline(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "mfj", "wages": 120000, "aotc_refundable_barred": False},
                  "students": [{"name": "A", "qualified_expenses": 5000, **OK},
                               {"name": "B", "qualified_expenses": 6000, **{**OK, "completed_first_4_years": True}}]}, kb)
    v = wp.calculation["values"]
    assert v["refundable_aotc"] == 1000 and v["education_credit"] == 2700 and v["total_tax"] == 7446
    assert [r["credit"] for r in wp.form_8863] == ["american_opportunity", "lifetime_learning"]
    assert "Form 8863 Part III" in wp.to_markdown()
