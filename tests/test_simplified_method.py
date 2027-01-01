"""Simplified Method Worksheet (Form 1040 lines 5a and 5b): the tax-free part of a pension with after-tax contributions."""
from decimal import ROUND_HALF_UP, Decimal

import pytest

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase

BASE = {"filing_status": "single", "pensions_annuities": 30000, "pension_after_tax_contributions": True}
FIRST = {"pension_simplified_method": True, "sm_completed_last_year": False, "sm_cost": 36000, "sm_months": 12,
         "sm_recovered_after_1986": 0}


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def taxable(kb, facts, year=2025):
    return evaluate(kb.registry, year, facts, ["retirement_taxable"]).values.get("retirement_taxable")


@pytest.mark.parametrize("table, age, number", [
    ("table1_before_nov_19_1996", 55, 300), ("table1_before_nov_19_1996", 56, 260), ("table1_before_nov_19_1996", 65, 240),
    ("table1_before_nov_19_1996", 70, 170), ("table1_before_nov_19_1996", 71, 120),
    ("table1_after_nov_18_1996", 50, 360), ("table1_after_nov_18_1996", 60, 310), ("table1_after_nov_18_1996", 61, 260),
    ("table1_after_nov_18_1996", 66, 210), ("table1_after_nov_18_1996", 80, 160),
    ("table2_joint_after_1997", 110, 410), ("table2_joint_after_1997", 111, 360), ("table2_joint_after_1997", 130, 310),
    ("table2_joint_after_1997", 140, 260), ("table2_joint_after_1997", 141, 210),
])
def test_line3_tables(kb, table, age, number):
    # line 4 = cost / line 3 (to the cent); 12 months of payments are tax free at that rate
    facts = {**BASE, **FIRST, "sm_table": table, "sm_age": age}
    line4 = (Decimal(36000) / number).quantize(Decimal("0.01"), ROUND_HALF_UP)
    for year in (2024, 2025, 2026):
        assert taxable(kb, facts, year) == 30000 - line4 * 12


def test_cost_limits_the_tax_free_part(kb):
    facts = {**BASE, **FIRST, "sm_table": "table1_after_nov_18_1996", "sm_age": 55, "sm_recovered_after_1986": 35500}
    assert taxable(kb, facts) == 30000 - 500  # line 8 is the smaller of 1,200 and 36,000 - 35,500


def test_before_1987_skips_the_cost_limit(kb):
    facts = {**BASE, "pension_simplified_method": True, "sm_completed_last_year": True, "sm_prior_line4": 100,
             "sm_months": 12, "sm_start_before_1987": True}
    r = evaluate(kb.registry, 2025, facts, ["retirement_taxable"])
    assert r.values["retirement_taxable"] == 30000 - 1200 and not r.missing  # neither cost nor recovery asked


def test_asks_together_and_abstains_first_on_the_general_rule(kb):
    r = evaluate(kb.registry, 2025, {**BASE, "pension_simplified_method": True, "sm_completed_last_year": False},
                 ["retirement_taxable"])
    assert r.missing == ["sm_age", "sm_cost", "sm_months", "sm_recovered_after_1986", "sm_table"]
    r = evaluate(kb.registry, 2025, {**BASE, "pension_simplified_method": False}, ["retirement_taxable"])
    assert "General Rule" in str(r.abstained["retirement_taxable"]) and not r.missing


def test_other_payments_on_line_5a(kb):
    # Line 5a 30,000: this annuity paid 24,000 (worksheet line 1) and another plan 6,000. Line 4 36,000 / 360 = 100,
    # line 8 1,200, line 9 22,800; each taxable part is figured separately and the total goes on line 5b.
    f = {**BASE, **FIRST, "sm_table": "table1_after_nov_18_1996", "sm_age": 55, "pension_other_payments": True,
         "sm_annuity_payments": 24000}
    assert evaluate(kb.registry, 2025, f, ["retirement_taxable"]).missing == ["pension_other_taxable"]
    assert taxable(kb, {**f, "pension_other_taxable": 6000}) == 22800 + 6000
    assert taxable(kb, {**f, "pension_other_taxable": 0}, 2024) == 22800   # the other 6,000 was rolled over
    r = evaluate(kb.registry, 2025, {**f, "pension_other_taxable": 7000}, ["retirement_taxable"])
    assert "pension_other_taxable" in str(r.abstained["retirement_taxable"])


def test_without_after_tax_contributions_the_stated_amount_is_used(kb):
    facts = {"filing_status": "single", "pensions_annuities": 30000, "pensions_taxable_amount": 30000}
    r = evaluate(kb.registry, 2025, facts, ["retirement_taxable"])
    assert r.values["retirement_taxable"] == 30000 and not r.missing
    assert evaluate(kb.registry, 2025, {**BASE, **FIRST, "sm_table": "table1_after_nov_18_1996", "sm_age": 55},
                    ["retirement_taxable"]).missing == []  # pensions_taxable_amount is not asked


def test_two_annuities_with_after_tax_contributions(kb):
    # A second worksheet for the other 6,000: line 4 50 from last year, line 5 600, line 8 the smaller of 600 and the
    # 200 of cost left (10,000 - 9,800); line 9 5,800, line 10 10,000 (all the cost recovered). Line 5b 22,800 + 5,800.
    f = {**BASE, **FIRST, "sm_table": "table1_after_nov_18_1996", "sm_age": 55, "pension_other_payments": True,
         "sm_annuity_payments": 24000, "pension_other_partially_taxable": True, "pension_other_taxable": 0,
         "sm2_simplified_method": True, "sm2_annuity_payments": 6000, "sm2_completed_last_year": True,
         "sm2_prior_line4": 50, "sm2_months": 12, "sm2_start_before_1987": False, "sm2_cost": 10000,
         "sm2_recovered_after_1986": 9800}
    r = evaluate(kb.registry, 2025, f, ["retirement_taxable", "sm2_line10"])
    assert (r.values["retirement_taxable"], r.values["sm2_line10"]) == (28600, 10000)
    r = evaluate(kb.registry, 2025, {**f, "sm2_simplified_method": False}, ["retirement_taxable"])
    assert "General Rule" in str(r.abstained["retirement_taxable"])
    r = evaluate(kb.registry, 2025, {**f, "pension_more_than_two_partially_taxable": True}, ["retirement_taxable"])
    assert "More than two" in str(r.abstained["retirement_taxable"])
