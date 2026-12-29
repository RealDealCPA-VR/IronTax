"""Form 1041: income, Schedules A and B (DNI and the distribution deduction), the exemption, Schedule G and Part V."""
from decimal import Decimal as D

import pytest

from irontax.engine import evaluate
from irontax.knowledge import load_knowledge
from irontax.pipeline import render_markdown, resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def calc(kb, year, facts, targets):
    return evaluate(kb.registry, year, facts, targets)


def fid(kb, year, facts):
    wp = resolve({"tax_year": year, "return": "1041", "facts": facts}, kb)
    return wp, {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


COMPLEX_2025 = {"fid_entity": "complex_trust", "fid_interest": 30000, "fid_fiduciary_fees": 2000,
                "fid_other_distributions": 10000, "fid_nii": 28000, "fid_nii_deductions": 10000, "fid_agi": 17900,
                "fid_estimated_payments": 5000}


def test_complex_trust_with_the_net_investment_income_tax(kb):
    _, v = fid(kb, 2025, COMPLEX_2025)
    # DNI 28,000; distributions 10,000; exemption 100; taxable income 17,900.
    assert (v["fid_sch_b_line7"], v["fid_sch_b_line15"], v["fid_line21"], v["fid_line23"]) == (28000, 10000, 100, 17900)
    assert v["fid_sch_g_line1a"] == D("4609.50")         # 3,777 + 37% x (17,900 - 15,650)
    assert v["fid_niit"] == D("85.50")                   # 3.8% x min(18,000, 17,900 - 15,650)
    assert (v["fid_line24"], v["fid_overpayment"], v["fid_amount_owed"]) == (4695, 305, 0)


def test_estate_with_qualified_dividends_and_capital_gain_uses_part_v(kb):
    facts = {"fid_entity": "estate", "fid_interest": 5000, "fid_ordinary_dividends": 10000,
             "fid_qualified_dividends_beneficiaries": 4000, "fid_qualified_dividends_estate": 4000,
             "fid_capital_gain": 20000, "fid_sch_d_line18a_col2": 20000, "fid_sch_d_line19_col2": 20000,
             "fid_professional_fees": 3000, "fid_other_distributions": 6000,
             "fid_nii": 32000, "fid_nii_deductions": 6000, "fid_agi": 25400, "fid_estimated_payments": 4000}
    _, v = fid(kb, 2024, facts)
    # DNI 32,000 - 20,000 gain = 12,000; deduction 6,000; exemption 600; taxable income 25,400.
    assert (v["fid_sch_b_line7"], v["fid_sch_b_line15"], v["fid_line23"]) == (12000, 6000, 25400)
    assert v["fid_sch_g_line1a"] == 3975             # Part V: 1,845 + 1,990 + 140
    assert v["fid_niit"] == D("387.60") and v["fid_amount_owed"] == D("362.60")


def test_tax_exempt_interest_reduces_the_distribution_deduction(kb):
    facts = {"fid_entity": "complex_trust", "fid_interest": 40000, "fid_adjusted_tax_exempt_interest": 10000,
             "fid_other_distributions": 25000, "fid_nii": 40000, "fid_nii_deductions": 20000, "fid_agi": 19900}
    _, v = fid(kb, 2026, facts)
    # DNI 50,000 > distributions 25,000: line 12 = 10,000 x 25,000 / 50,000 = 5,000; line 15 = 20,000.
    assert (v["fid_sch_b_line7"], v["fid_sch_b_line15"], v["fid_line23"]) == (50000, 20000, 19900)
    assert v["fid_sch_g_line1a"] == 5294 and v["fid_niit"] == D("148.20") and v["fid_amount_owed"] == D("5442.20")


def test_simple_trust_distributing_all_income_owes_nothing(kb):
    facts = {"fid_entity": "simple_trust", "fid_interest": 12000, "fid_adjusted_tax_exempt_interest": 7200,
             "fid_fiduciary_fees": 1200, "fid_income_required": 18000}
    _, v = fid(kb, 2026, facts)
    assert (v["fid_sch_b_line7"], v["fid_sch_b_line15"], v["fid_line21"]) == (18000, 10800, 300)
    assert v["fid_line23"] == -300 and v["fid_nol_generated"] == 0 and v["fid_line24"] == 0 and v["fid_niit"] == 0


@pytest.mark.parametrize("year, entity, required_all, exemption", [
    (2025, "estate", False, 600), (2025, "simple_trust", False, 300), (2025, "complex_trust", True, 300),
    (2025, "complex_trust", False, 100), (2024, "qualified_disability_trust", False, 5000),
    (2025, "qualified_disability_trust", False, 5100), (2026, "qualified_disability_trust", False, 5300)])
def test_exemption(kb, year, entity, required_all, exemption):
    r = calc(kb, year, {"fid_entity": entity, "fid_income_required_all": required_all}, ["fid_line21"])
    assert r.values["fid_line21"] == exemption


@pytest.mark.parametrize("line17, line4, expected", [(-5000, -2000, -2000), (-2000, -3000, -2000), (-5000, 1000, 0), (8000, -1000, 8000)])
def test_schedule_b_line_1_with_losses(kb, line17, line4, expected):
    facts = {"fid_entity": "complex_trust", "fid_capital_gain": line4, "fid_other_income": line17 - line4}
    r = calc(kb, 2025, facts, ["fid_sch_b_line7"])
    # DNI adds back the line 4 amount (line 6) to Schedule B line 1.
    assert r.values["fid_sch_b_line7"] == max(0, expected - line4)


def test_schedule_d_tax_worksheet(kb):
    # 2025 Instructions for Schedule D (Form 1041), Schedule D Tax Worksheet, worked by hand: taxable income 49,400
    # with 30,000 of net capital gain, 6,000 of it unrecaptured section 1250 gain (line 18b) and 4,000 28% rate gain
    # (line 18c): 4,000 + 1,500 + 1,120 + 5,164.50 (the tax on line 18, 19,400) = 11,784.50.
    facts = {"fid_entity": "estate", "fid_interest": 20000, "fid_capital_gain": 30000, "fid_sch_d_line18a_col2": 30000,
             "fid_sch_d_line19_col2": 30000, "fid_sch_d_28_or_1250_col2": 10000}
    assert calc(kb, 2025, facts, ["fid_sch_g_line1a"]).missing == ["fid_sch_d_line18c_col2"]
    r = calc(kb, 2025, {**facts, "fid_sch_d_line18c_col2": 4000}, ["fid_sch_g_line1a"])
    assert r.values["fid_sch_g_line1a"] == D("11784.50")
    # Form 4952 lines 4e and 4g: line 5 is 1,000, so 4,000 of the 5,000 qualified dividends and 8,000 of the 10,000 gain
    # stay at the capital gain rates; line 1 34,400, line 18 22,400: 2,400 + 6,274.50 = 8,674.50.
    facts = {"fid_entity": "estate", "fid_interest": 20000, "fid_ordinary_dividends": 5000,
             "fid_qualified_dividends_estate": 5000, "fid_capital_gain": 10000, "fid_sch_d_line18a_col2": 10000,
             "fid_sch_d_line19_col2": 10000, "fid_form4952_line4g": 3000}
    assert calc(kb, 2025, facts, ["fid_sch_g_line1a"]).missing == ["fid_form4952_line4e"]
    r = calc(kb, 2025, {**facts, "fid_form4952_line4e": 2000}, ["fid_sch_g_line1a"])
    assert r.values["fid_sch_g_line1a"] == D("8674.50")
    # The exception: with no net capital gain in column (2) the worksheet is not used (2024 Tax Rate Schedule).
    r = calc(kb, 2024, {"fid_entity": "estate", "fid_interest": 20000, "fid_sch_d_28_or_1250_col2": 100}, ["fid_sch_g_line1a"])
    assert "fid_sch_g_line1a" in r.values and r.missing == []


@pytest.mark.parametrize("year, facts, target, message", [
    (2025, {"fid_entity": "estate", "fid_capital_gain": -4000}, "fid_line9", "$3,000"),
    (2025, {"fid_entity": "simple_trust", "fid_charity_paid": 100}, "fid_sch_a_line7", "simple trust"),
    (2025, {"fid_entity": "simple_trust", "fid_other_distributions": 100}, "fid_sch_b_line11", "simple trust"),
    (2026, {"fid_entity": "estate", "fid_interest": 50000, "fid_capital_gain": 1000, "fid_sch_d_line18a_col2": 1000,
            "fid_sch_d_line19_col2": 1000, "fid_sch_d_28_or_1250_col2": 10, "fid_sch_d_line18c_col2": 0},
     "fid_sch_g_line1a", "Schedule D Tax Worksheet"),
    (2025, {"fid_entity": "estate", "fid_interest": 50000, "fid_capital_gain": 1000, "fid_sch_d_line18a_col2": 1000,
            "fid_sch_d_line19_col2": 1000, "fid_sch_d_28_or_1250_col2": 10, "fid_sch_d_line18c_col2": 20},
     "fid_sch_g_line1a", "cannot be more"),
    (2024, {"fid_entity": "estate", "fid_section_1062_first_installment": 5}, "fid_amount_owed", "before 2025"),
])
def test_what_is_refused_by_name(kb, year, facts, target, message):
    r = calc(kb, year, facts, [target])
    assert target in r.abstained and message in r.abstained[target]


def test_niit_needs_form_8960_lines_only_above_the_top_bracket(kb):
    wp, v = fid(kb, 2025, {"fid_entity": "complex_trust", "fid_interest": 10000})
    assert v["fid_niit"] == 0 and not wp.calculation["missing_facts"]
    wp, _ = fid(kb, 2025, {"fid_entity": "complex_trust", "fid_interest": 30000})
    assert {"fid_nii", "fid_nii_deductions", "fid_agi"} <= set(wp.calculation["missing_facts"])


def test_a_fiduciary_case_runs_only_its_own_issues_and_guards(kb):
    wp, v = fid(kb, 2025, {**COMPLEX_2025, "fid_special_entity": True, "corp_nol_limited_by_ownership_change": True})
    assert [g["rule"] for g in wp.calculation["guards_fired"]] == ["fed.fid.guard.special_entities"]
    assert "corp_line31" not in v and "total_income" not in v
    assert "(Form 1041)" in render_markdown(wp).splitlines()[0]
    wp, _ = fid(kb, 2025, {"fid_interest": 1000})
    assert "fid_entity" in wp.calculation["missing_facts"]


F172 = {"fid_f172_nonbusiness_capital_losses": 0, "fid_f172_nonbusiness_capital_gains": 0,
        "fid_f172_nonbusiness_income": 2000, "fid_f172_business_capital_losses": 0, "fid_f172_business_capital_gains": 0}


@pytest.mark.parametrize("fees, nol", [
    # Line 9: 2,000 - 10,000 = -8,000; Form 172 line 1 = line 17 = -8,000 - fees (no charitable deduction).
    # Fees 1,500 (nonbusiness): under the 2,000 of interest, so line 9 is 0 and the NOL is 9,500.
    (1500, 9500),
    # Fees 3,000: line 9 = 3,000 - 2,000 = 1,000 added back; -11,000 + 1,000: the NOL is 10,000, the business loss.
    (3000, 10000),
])
def test_an_estates_net_operating_loss(kb, fees, nol):
    facts = {"fid_entity": "estate", "fid_interest": 2000, "fid_business_income": -10000, "fid_fiduciary_fees": fees,
             "fid_f172_nonbusiness_deductions": fees, **F172}
    wp, v = fid(kb, 2025, facts)
    assert (v["fid_nol_generated"], v["fid_line24"]) == (nol, 0), wp.calculation["missing_facts"]


def test_a_loss_year_asks_for_the_form_172_amounts_and_a_capital_loss_is_added_back(kb):
    wp, _ = fid(kb, 2025, {"fid_entity": "estate", "fid_interest": 100, "fid_taxes": 500})
    assert set(wp.calculation["missing_facts"]) == set(F172) | {"fid_f172_nonbusiness_deductions"}
    # Schedule D net loss 5,000 (nonbusiness), 3,000 on line 4: line 4 of Form 172 = 5,000, line 19 = 3,000, line 22 =
    # 5,000 - 2,000 = 3,000 added back. Line 1: 100 - 3,000 - 500 = -3,400; line 9: 500 - 100 = 400; NOL 0.
    facts = {"fid_entity": "estate", "fid_interest": 100, "fid_taxes": 500, "fid_capital_gain": -3000, **F172,
             "fid_f172_nonbusiness_income": 100, "fid_f172_nonbusiness_deductions": 500,
             "fid_f172_nonbusiness_capital_losses": 5000, "fid_f172_schedule_d_loss": 5000}
    _, v = fid(kb, 2025, facts)
    assert v["fid_nol_generated"] == 0
