"""Schedule 3 nonrefundable credits IronTax computes (TODO 12.9): the saver's credit (Form 8880) so far.

Expected amounts are worked by hand from the stored Forms 8880 (irs-f8880-*), whose page 2 carries the
instructions and the Credit Limit Worksheet, and the stored Tax Tables; the savers-credit-* benchmark cases carry the
same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

T = ["saver_line10", "savers_credit", "total_tax"]


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, targets)


@pytest.mark.parametrize("year,status,agi,rate", [
    (2024, "single", 23000, "0.5"), (2024, "single", 23001, "0.2"), (2024, "single", 38250, "0.1"),
    (2024, "single", 38251, "0"), (2024, "hoh", 57375, "0.1"), (2024, "mfj", 46000, "0.5"),
    (2025, "single", 23750, "0.5"), (2025, "hoh", 35626, "0.2"), (2025, "mfj", 51001, "0.1"), (2025, "mfj", 79001, "0"),
    (2026, "single", 24250, "0.5"), (2026, "hoh", 39375, "0.2"), (2026, "mfj", 80500, "0.1"), (2026, "mfs", 26250, "0.2"),
])
def test_line_9_table(kb, year, status, agi, rate):
    r = run(kb, year, {"filing_status": status, "wages": agi, "saver_contributions_you": 2000}, ["saver_line10"])
    assert r.values["saver_line10"] == Decimal(rate) * 2000


def test_hand_worked(kb):
    r = run(kb, 2024, {"filing_status": "mfj", "wages": 45000, "saver_contributions_you": 3000,
                       "saver_contributions_spouse": 1000, "saver_distributions_spouse": 400})
    assert r.values["savers_credit"] == 1300 and r.values["total_tax"] == 283
    r = run(kb, 2025, {"filing_status": "single", "wages": 20000, "saver_contributions_you": 2000})
    assert r.values["saver_line10"] == 1000 and r.values["savers_credit"] == 428 and r.values["total_tax"] == 0


def test_eligibility_and_spouse_column(kb):
    base = {"filing_status": "single", "wages": 30000, "saver_contributions_you": 2000}
    assert run(kb, 2025, {**base, "saver_you_ineligible": True}).values["savers_credit"] == 0
    # column (b) only on a joint return
    r = run(kb, 2025, {**base, "saver_contributions_spouse": 2000})
    assert r.values["saver_line10"] == 200
    # distributions in the testing period reduce the contribution
    r = run(kb, 2025, {**base, "saver_distributions_you": 1500})
    assert r.values["saver_line10"] == 50


def test_order_guard(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 20000, "saver_contributions_you": 2000,
                       "schedule3_nonrefundable_credits": 100})
    assert r.values["savers_credit"] == 328
    assert "fed.ind.guard.schedule_3_credit_order" in {g["rule"] for g in r.guards_fired}


# Form 2441: child and dependent care credit and dependent care benefits


def dc(kb, year, facts, targets=("dc_line9c", "dependent_care_credit", "dc_line26", "agi", "total_tax")):
    return evaluate(kb.registry, year, facts, list(targets))


@pytest.mark.parametrize("year,status,agi,rate", [
    (2024, "single", 15000, "0.35"), (2024, "single", 15001, "0.34"), (2024, "single", 43000, "0.21"),
    (2024, "single", 43001, "0.20"), (2025, "mfj", 25000, "0.30"), (2025, "mfj", 200000, "0.20"),
    (2026, "single", 15000, "0.50"), (2026, "single", 17001, "0.48"), (2026, "single", 43001, "0.35"),
    (2026, "single", 75000, "0.35"), (2026, "single", 75001, "0.34"), (2026, "single", 103000, "0.21"),
    (2026, "single", 103001, "0.20"), (2026, "mfj", 150000, "0.35"), (2026, "mfj", 150001, "0.34"),
    (2026, "mfj", 206000, "0.21"), (2026, "mfj", 206001, "0.20"),
])
def test_line_8_tables(kb, year, status, agi, rate):
    facts = {"filing_status": status, "wages": agi, "dependent_care_expenses": 1000, "dependent_care_qualifying_persons": 1}
    if status == "mfj":
        facts["dependent_care_spouse_earned_income"] = agi / 2
    r = dc(kb, year, facts, ["dc_line9c"])
    assert r.values["dc_line9c"] == Decimal(rate) * 1000


def test_dependent_care_hand_worked(kb):
    r = dc(kb, 2024, {"filing_status": "mfj", "wages": 60000, "dependent_care_spouse_earned_income": 20000,
                      "dependent_care_expenses": 8000, "dependent_care_qualifying_persons": 2})
    assert r.values["dependent_care_credit"] == 1200 and r.values["total_tax"] == 2035
    r = dc(kb, 2025, {"filing_status": "single", "wages": 25000, "dependent_care_expenses": 4000,
                      "dependent_care_qualifying_persons": 1})
    assert r.values["dependent_care_credit"] == 900 and r.values["total_tax"] == 28


def test_low_earning_spouse_limits_the_credit(kb):
    r = dc(kb, 2025, {"filing_status": "mfj", "wages": 60000, "dependent_care_spouse_earned_income": 1000,
                      "dependent_care_expenses": 6000, "dependent_care_qualifying_persons": 2}, ["dc_line9c"])
    assert r.values["dc_line9c"] == 200  # line 6 = spouse's 1,000 x .20


def test_benefits_reduce_expenses_and_excess_is_taxable(kb):
    r = dc(kb, 2025, {"filing_status": "mfj", "wages": 90000, "dependent_care_spouse_earned_income": 30000,
                      "dependent_care_benefits": 5000, "dependent_care_expenses": 7000, "dependent_care_qualifying_persons": 2})
    assert r.values["dc_line26"] == 0 and r.values["dependent_care_credit"] == 200
    base = {"filing_status": "single", "wages": 50000, "dependent_care_benefits": 6000, "dependent_care_expenses": 6000,
            "dependent_care_qualifying_persons": 1}
    r = dc(kb, 2024, base)
    assert "dependent_care_taxable_benefits_in_wages" in r.missing
    r = dc(kb, 2024, {**base, "dependent_care_taxable_benefits_in_wages": False})
    assert r.values["dc_line26"] == 1000 and r.values["agi"] == 51000 and r.values["dependent_care_credit"] == 0
    r = dc(kb, 2024, {**base, "dependent_care_taxable_benefits_in_wages": True})
    assert r.values["agi"] == 50000
    # 2026 raises the exclusion to $7,500
    r = dc(kb, 2026, {**base, "dependent_care_taxable_benefits_in_wages": False})
    assert r.values["dc_line26"] == 0


def test_mfs_and_unsupported_part_iii(kb):
    r = dc(kb, 2025, {"filing_status": "mfs", "wages": 40000, "dependent_care_expenses": 3000,
                      "dependent_care_qualifying_persons": 1}, ["dc_line9c"])
    assert r.values["dc_line9c"] == 0
    r = dc(kb, 2025, {"filing_status": "mfs", "wages": 40000, "dependent_care_expenses": 3000,
                      "dependent_care_qualifying_persons": 1, "dependent_care_mfs_lived_apart": True}, ["dc_line9c"])
    assert r.values["dc_line9c"] == 660  # .22 (39,000-41,000) x 3,000
    r = dc(kb, 2025, {"filing_status": "single", "wages": 40000, "dependent_care_expenses": 3000,
                      "dependent_care_qualifying_persons": 1, "dependent_care_benefits": 1000,
                      "dependent_care_benefits_own_business": 1500}, ["dc_line9c"])
    assert "from 0 to Form 2441 lines 12 and 13" in str(r.abstained)


@pytest.mark.parametrize("benefits, own, line24, line25, line26, credit", [
    # TODO 12.9: Form 2441 (2025) Part III with line 22. Single, wages 50,000, two qualifying persons, expenses 9,000.
    # Benefits 4,000, all from your own sole proprietorship: line 20 4,000, line 21 5,000, line 24 = smallest of
    # 4,000, 5,000, 4,000 = 4,000; line 25 = 4,000 - 4,000 = 0; line 23 = 0, line 26 0. Line 28 4,000; line 29 =
    # 6,000 - 4,000 = 2,000; line 30 = 9,000 - 4,000 = 5,000; line 31 2,000 x 20% = 400.
    (4000, 4000, 4000, 0, 0, 400),
    # 1,500 of the 4,000 from the business: line 24 1,500, line 25 2,500, line 26 = (4,000 - 1,500) - 2,500 = 0.
    (4000, 1500, 1500, 2500, 0, 400),
    # Benefits 7,000, 3,000 from the business: line 20 7,000; line 24 = min(7,000, 5,000, 3,000) = 3,000; line 25 =
    # 5,000 - 3,000 = 2,000; line 23 4,000, line 26 2,000 taxable (AGI 52,000). Line 28 5,000; line 29 1,000; line 30
    # 4,000; credit 1,000 x 20% = 200.
    (7000, 3000, 3000, 2000, 2000, 200),
])
def test_benefits_from_your_own_business(kb, benefits, own, line24, line25, line26, credit):
    r = dc(kb, 2025, {"filing_status": "single", "wages": 50000, "dependent_care_expenses": 9000,
                      "dependent_care_qualifying_persons": 2, "dependent_care_benefits": benefits,
                      "dependent_care_benefits_own_business": own, "dependent_care_taxable_benefits_in_wages": False},
           ["dependent_care_credit", "dc_line24", "dc_line25", "dc_line26"])
    v = r.values
    assert (v["dc_line24"], v["dc_line25"], v["dc_line26"], v["dependent_care_credit"]) == (line24, line25, line26,
                                                                                             credit), (v, r.abstained)


@pytest.mark.parametrize("year, lived_apart, taxable, agi", [
    # Form 2441 Part III, married filing separately: benefits 5,000, expenses 6,000, your earned income 60,000. Without
    # the lived-apart exception line 19 is your spouse's earned income (40,000) and line 21 is $2,500 ($3,750 for
    # 2026): line 25 = 2,500, line 26 = 5,000 - 2,500 = 2,500 taxable (2026: 1,250). With the exception you are
    # considered unmarried: line 19 is your own 60,000, line 21 is $5,000, and nothing is taxable.
    (2025, False, 2500, 62500),
    (2026, False, 1250, 61250),
    (2025, True, 0, 60000),
])
def test_dependent_care_benefits_married_filing_separately(kb, year, lived_apart, taxable, agi):
    r = dc(kb, year, {"filing_status": "mfs", "wages": 60000, "dependent_care_benefits": 5000,
                      "dependent_care_expenses": 6000, "dependent_care_qualifying_persons": 1,
                      "dependent_care_spouse_earned_income": 40000, "dependent_care_taxable_benefits_in_wages": False,
                      "dependent_care_mfs_lived_apart": lived_apart})
    assert not r.abstained and r.values["dc_line26"] == taxable and r.values["agi"] == agi


def test_spouse_earned_income_limits_line_20_on_a_separate_return(kb):
    # Spouse's earned income 1,000 on line 19: line 20 = 1,000, line 25 = 1,000, and 4,000 of the 5,000 is taxable.
    r = dc(kb, 2025, {"filing_status": "mfs", "wages": 60000, "dependent_care_benefits": 5000,
                      "dependent_care_expenses": 6000, "dependent_care_qualifying_persons": 1,
                      "dependent_care_spouse_earned_income": 1000, "dependent_care_taxable_benefits_in_wages": False})
    assert r.values["dc_line26"] == 4000


def test_credits_share_the_tax_limit(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 20000, "saver_contributions_you": 2000,
                       "dependent_care_expenses": 3000, "dependent_care_qualifying_persons": 1})
    # tax 428; dependent care .32 x 3,000 = 960 limited to 428; saver's credit gets nothing left
    assert r.values["savers_credit"] == 0 and r.values["total_tax"] == 0
