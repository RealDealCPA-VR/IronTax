"""Form 8889, health savings accounts (TODO 12.25): Instructions for Form 8889 (2024-2026), Schedule CA (540)."""
from decimal import Decimal

import pytest

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve

T = ["f8889_line13", "f8889_excess", "f8889_income", "f8889_tax", "agi", "total_tax"]


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, targets)


def test_full_year_deduction(kb):
    # 2025 self-only all year: line 3 4,300; employer 1,000 (line 9): line 12 3,300; contributions 3,000 -> line 13 3,000.
    r = run(kb, 2025, {"filing_status": "single", "wages": 80000, "hsa_coverage": "self_only", "hsa_age_55": False,
                       "hsa_contributions": 3000, "hsa_employer_contributions": 1000})
    assert r.values["f8889_line13"] == 3000 and r.values["agi"] == Decimal("77000") and r.values["f8889_excess"] == 0
    # 2024 and 2026 amounts: self-only 4,150 and 4,400.
    for year, limit in ((2024, 4150), (2026, 4400)):
        r = run(kb, year, {"filing_status": "single", "wages": 80000, "hsa_coverage": "self_only", "hsa_age_55": False,
                           "hsa_contributions": 9000})
        assert r.values["f8889_line13"] == limit and r.values["f8889_excess"] == 9000 - limit


def test_married_family_coverage_at_55_uses_line_7(kb):
    # Joint, family all year, 55: line 3 8,550 (no $1,000 there), line 7 1,000, line 8 9,550; employer 2,000:
    # line 12 7,550; 8,000 contributed: deduction 7,550, excess 450 (Form 5329 Part VII, which asks the HSA's value).
    facts = {"filing_status": "mfj", "wages": 80000, "hsa_coverage": "family", "hsa_age_55": True,
             "hsa_contributions": 8000, "hsa_employer_contributions": 2000}
    r = run(kb, 2025, facts)
    assert r.values["f8889_line13"] == 7550 and r.values["f8889_excess"] == 450
    wp = resolve({"tax_year": 2025, "facts": facts})
    assert "f5329_hsa_value" in wp.calculation["missing_facts"]
    # Unmarried and 55: the $1,000 is on line 3 (family 9,550).
    r = run(kb, 2025, facts | {"filing_status": "single", "hsa_employer_contributions": 0, "hsa_contributions": 10000})
    assert r.values["f8889_line13"] == 9550


def test_line_3_limitation_chart_and_last_month_rule(kb):
    base = {"filing_status": "single", "wages": 80000, "hsa_full_year": False}
    # Six months self-only at 55: 6 x 5,300 / 12 = 2,650 (not eligible on December 1).
    r = run(kb, 2025, base | {"hsa_coverage": "self_only", "hsa_age_55": True, "hsa_months_self_only": 6,
                              "hsa_months_family": 0, "hsa_december_coverage": "none", "hsa_contributions": 4000})
    assert r.values["f8889_line13"] == Decimal("2650.00") and r.values["f8889_excess"] == Decimal("1350.00")
    # Family from October 1 (the last-month rule): the greater of 3 x 8,550 / 12 = 2,137.50 and 8,550.
    r = run(kb, 2025, base | {"hsa_coverage": "family", "hsa_age_55": False, "hsa_months_self_only": 0,
                              "hsa_months_family": 3, "hsa_december_coverage": "family", "hsa_contributions": 9000})
    assert r.values["f8889_line13"] == 8550
    # Married at 55 with both kinds of months: refused by name.
    r = run(kb, 2025, base | {"filing_status": "mfj", "hsa_coverage": "family", "hsa_age_55": True, "hsa_months_self_only": 4,
                              "hsa_months_family": 8, "hsa_december_coverage": "family", "hsa_contributions": 5000})
    assert "line 3 and line 7" in r.abstained["f8889_line13"]


def test_distributions_and_the_additional_taxes(kb):
    # 5,000 distributed, 3,000 of qualified medical expenses: line 16 2,000 (Schedule 1 line 8f), line 17b 400.
    facts = {"filing_status": "single", "wages": 50000, "hsa_distributions": 5000}
    assert run(kb, 2025, facts).missing == ["hsa_qualified_medical_expenses"]
    facts["hsa_qualified_medical_expenses"] = 3000
    r = run(kb, 2025, facts)
    plain = run(kb, 2025, {"filing_status": "single", "wages": 52000})
    assert r.values["f8889_income"] == 2000 and r.values["f8889_tax"] == 400
    assert r.values["agi"] == 52000 and r.values["total_tax"] == plain.values["total_tax"] + 400
    # 500 of it after turning 65: 20% of 1,500.
    assert run(kb, 2025, facts | {"hsa_distributions_excepted": 500}).values["f8889_tax"] == 300
    # Part III: a funding distribution included in income, 10% more.
    r = run(kb, 2025, {"filing_status": "single", "wages": 50000, "hsa_funding_distribution_income": 1000})
    assert r.values["f8889_income"] == 1000 and r.values["f8889_tax"] == 100
    # No HSA facts: nothing is asked and nothing changes.
    r = run(kb, 2025, {"filing_status": "single", "wages": 50000})
    assert not r.missing and r.values["f8889_line13"] == 0 and r.values["f8889_tax"] == 0


SPOUSES = {"filing_status": "mfj", "wages": 100000, "hsa_coverage": "family", "hsa_age_55": False, "hsa_contributions": 5000,
           "hsa_spouse_has_hsa": True, "hsa_spouse_coverage": "self_only", "hsa_spouse_age_55": False,
           "hsa_spouse_contributions": 3000}


def test_both_spouses_with_hsas(kb):
    # Both eligible, one with family coverage: both use only the family plan (8,550); line 6 splits line 5 equally:
    # 4,275 each. You 5,000 (deduct 4,275, 725 excess), your spouse 3,000: Schedule 1 line 13 7,275.
    r = run(kb, 2025, SPOUSES)
    assert r.values["f8889_line13"] == Decimal("7275.00") and r.values["f8889_excess"] == Decimal("725.00")
    # Both 55: line 7 adds 1,000 to each form (5,275 each).
    r = run(kb, 2025, SPOUSES | {"hsa_age_55": True, "hsa_spouse_age_55": True, "hsa_contributions": 6000,
                                 "hsa_spouse_contributions": 6000})
    assert r.values["f8889_line13"] == Decimal("10550.00")
    # Both self-only: nothing shared; married with self-only at 55, the $1,000 is on line 3 (5,300 each).
    r = run(kb, 2025, SPOUSES | {"hsa_coverage": "self_only", "hsa_age_55": True, "hsa_spouse_age_55": True,
                                 "hsa_contributions": 6000, "hsa_spouse_contributions": 6000})
    assert r.values["f8889_line13"] == 10600
    # An agreed allocation of the whole family limit to you: 8,550 for you, none for your spouse.
    r = run(kb, 2025, SPOUSES | {"hsa_family_limit_equal": False, "hsa_family_limit_you": 8550, "hsa_contributions": 9000})
    assert r.values["f8889_line13"] == 8550 and r.values["f8889_excess"] == 450 + 3000
    # Filing separately: only your form, with your half of the shared family limit.
    r = run(kb, 2025, SPOUSES | {"filing_status": "mfs", "hsa_spouse_coverage": "family"})
    assert r.values["f8889_line13"] == Decimal("4275.00")
    # Your spouse's distributions: 1,000 not for medical expenses, 1,000 income and 200 of additional tax.
    r = run(kb, 2025, {"filing_status": "mfj", "wages": 100000, "hsa_spouse_has_hsa": True, "hsa_spouse_coverage": "none",
                       "hsa_spouse_distributions": 1000, "hsa_spouse_qualified_medical_expenses": 0})
    assert r.values["f8889_income"] == 1000 and r.values["f8889_tax"] == 200
    # Shared family coverage for part of the year (line 6 steps 1-4) is refused by name.
    r = run(kb, 2025, SPOUSES | {"hsa_spouse_full_year": False})
    assert "line 6 for spouses" in r.abstained["f8889_line13"]


def test_california_adds_the_deduction_back_and_takes_the_distributions_out():
    # Schedule CA (540) line 13 column B (the deduction) and line 8f column B (taxable distributions).
    facts = {"filing_status": "single", "ca_resident": True, "ca_other_subtractions": 0, "ca_line16_additions": 0,
             "wages": 80000, "hsa_coverage": "self_only", "hsa_age_55": False, "hsa_contributions": 3000,
             "hsa_distributions": 1000, "hsa_qualified_medical_expenses": 0}
    wp = resolve({"tax_year": 2025, "facts": facts})
    v = wp.calculation["values"]
    assert Decimal(str(v["agi"])) == 80000 - 3000 + 1000
    assert Decimal(str(v["ca_line14"])) == 1000 - 3000 and Decimal(str(v["ca_line17"])) == 80000


def test_form_5329_part_vii_from_form_8889(kb):
    # Form 5329 lines 43, 44 and 47 come from Form 8889; 6% of the excess, up to the HSA's value.
    t = ["f8889_line13", "f5329_excess_contribution_tax", "total_tax", "f8889_employer_excess"]
    base = {"filing_status": "single", "wages": 80000, "hsa_coverage": "self_only", "hsa_age_55": False,
            "f5329_hsa_value": 10000}
    plain = run(kb, 2025, base | {"hsa_contributions": 4300}, t)
    # 5,000 contributed against 4,300: line 47 700, tax 42.00.
    r = run(kb, 2025, base | {"hsa_contributions": 5000}, t)
    assert r.values["f5329_excess_contribution_tax"] == Decimal("42.00")
    assert r.values["total_tax"] == plain.values["total_tax"] + 42
    # Withdrawn by the due date: no excess, and the HSA's value is not asked.
    r = run(kb, 2025, {k: v for k, v in base.items() if k != "f5329_hsa_value"} | {"hsa_contributions": 5000,
                                                                                  "hsa_excess_withdrawn": 700}, t)
    assert not r.missing and r.values["f5329_excess_contribution_tax"] == 0
    # Last year's excess 1,000 with 3,000 contributed (line 43 1,300): 1,000 more on line 13, no tax.
    r = run(kb, 2025, base | {"hsa_contributions": 3000, "f5329_part7": True, "f5329_line42": 1000}, t)
    assert r.values["f8889_line13"] == 4000 and r.values["f5329_excess_contribution_tax"] == 0
    # Last year's 2,000 with 4,000 contributed (line 43 300): 300 deducted, line 46 1,700, tax 102.00.
    r = run(kb, 2025, base | {"hsa_contributions": 4000, "f5329_part7": True, "f5329_line42": 2000}, t)
    assert r.values["f8889_line13"] == 4300 and r.values["f5329_excess_contribution_tax"] == Decimal("102.00")
    # Employer contributions of 5,000: 700 excess on line 47 (42.00), and flagged as possible other income.
    r = run(kb, 2025, base | {"hsa_employer_contributions": 5000}, t)
    assert r.values["f5329_excess_contribution_tax"] == Decimal("42.00") and r.values["f8889_employer_excess"] == 700
