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



def test_tax_exempt_income_other_than_interest_in_the_distributions(kb):
    # Instructions for Form 1041, Schedule B line 12: with tax-exempt income other than interest on line 11, line 12 is
    # the tax-exempt income included on line 11 (6,000) less the expenses allocable to it (500): 5,500. Line 15 is the
    # smaller of line 11 less line 12 (25,000 - 5,500 = 19,500) and DNI less line 2 (50,000 - 10,000 = 40,000).
    facts = {"fid_entity": "complex_trust", "fid_interest": 40000, "fid_adjusted_tax_exempt_interest": 10000,
             "fid_other_distributions": 25000, "fid_nii": 40000, "fid_nii_deductions": 19500, "fid_agi": 20400,
             "fid_other_tax_exempt_distributed": True, "fid_tax_exempt_in_distributions": 6000,
             "fid_tax_exempt_expenses_allocable": 500}
    _, v = fid(kb, 2025, facts)
    assert (v["fid_sch_b_line7"], v["fid_sch_b_line15"]) == (50000, 19500)
    assert v["fid_line23"] == 20400   # 40,000 - 19,500 - 100
    r = calc(kb, 2025, {**facts, "fid_tax_exempt_in_distributions": 30000}, ["fid_sch_b_line15"])
    assert "more than line 11" in r.abstained["fid_sch_b_line15"]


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


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_net_capital_loss_limited_to_3000(kb, year):
    # TODO 13.18 part 32: Schedule D (Form 1041) Part IV line 20, the smaller of the line 19 column (3) loss or $3,000, goes on
    # Form 1041 line 4. Estate: interest 10,000, net capital loss 8,000: line 4 (3,000), line 9 7,000, exemption 600,
    # line 23 6,400. A 2,000 loss is taken in full.
    r = calc(kb, year, {"fid_entity": "estate", "fid_interest": 10000, "fid_capital_gain": -8000},
             ["fid_line4", "fid_line9", "fid_line23"])
    assert (r.values["fid_line4"], r.values["fid_line9"], r.values["fid_line23"]) == (-3000, 7000, 6400)
    r = calc(kb, year, {"fid_entity": "estate", "fid_interest": 10000, "fid_capital_gain": -2000}, ["fid_line9"])
    assert r.values["fid_line9"] == 8000


@pytest.mark.parametrize("year, facts, target, message", [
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
    wp, v = fid(kb, 2025, {**COMPLEX_2025, "fid_special_entity": True, "corp_consolidated_or_special": True})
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


AMT_2025 = {"fid_entity": "complex_trust", "fid_interest": 300000, "fid_taxes": 20000, "fid_si_taxes": 20000,
            "fid_si_iso": 200000, "fid_nii": 280000, "fid_nii_deductions": 0, "fid_agi": 280000}


def test_schedule_i_alternative_minimum_tax(kb):
    # Line 17 = 300,000 - 20,000 = 280,000; taxable income 279,900; Schedule G line 1a = 3,777 + 37% x (279,900 -
    # 15,650) = 101,549.50. Schedule I: line 23 = 280,000 + 20,000 (line 3) + 200,000 (line 9) = 500,000; no
    # distributions, so line 27 = 500,000; the exemption phases out entirely (30,700 - 25% x 397,500 < 0); line 50 =
    # 28% x 500,000 - 4,782 = 135,218; line 54 = 135,218 - 101,549.50 = 33,668.50.
    r = calc(kb, 2025, AMT_2025, ["fid_sch_g_line1a", "fid_amt"])
    assert (r.values["fid_sch_g_line1a"], r.values["fid_amt"]) == (D("101549.50"), D("33668.50"))
    _, v = fid(kb, 2025, AMT_2025)
    assert v["fid_line24"] == D("145263.30")              # 101,549.50 + 33,668.50 + NIIT 3.8% x 264,350 = 10,045.30


def test_schedule_i_part_ii_and_the_exemption(kb):
    # Interest 200,000, taxes 10,000 (added back on line 3), income required 100,000. Line 23 = 200,000 = line 28 =
    # DNAMTI (line 35); line 42 = min(100,000, 200,000) = 100,000; line 27 = 100,000, under the 102,500 phase-out, so
    # the exemption is 30,700; line 50 = 26% x 69,300 = 18,018, less than the regular tax (3,777 + 37% x (89,900 -
    # 15,650) = 31,249.50): no AMT.
    facts = {"fid_entity": "complex_trust", "fid_interest": 200000, "fid_taxes": 10000, "fid_si_taxes": 10000,
             "fid_income_required": 100000, "fid_nii": 190000, "fid_nii_deductions": 100000, "fid_agi": 90000}
    r = calc(kb, 2025, facts, ["fid_amt"])
    t = {e.step: e.result for e in r.trace}
    assert (t["fid_si_line42"], t["fid_si_line27"], t["fid_si_line48"]) == (100000, 100000, 30700)
    assert (t["fid_si_line52"], r.values["fid_amt"]) == (18018, 0)
    # 2026: the exemption (31,400) phases out at 50% above 104,800: line 27 = 110,000 gives 31,400 - 2,600 = 28,800
    # and line 50 = 26% x 81,200 = 21,112.
    # A 100 foreign tax credit: line 53 = 31,249.50 - 100 = 31,149.50 is more than line 50 (18,018), so no AMT and no
    # AMT Form 1116 is needed (Instructions for Schedule I, line 51).
    r = calc(kb, 2025, {**facts, "fid_foreign_tax_credit": 100, "fid_credits": 100}, ["fid_amt"])
    assert r.values["fid_amt"] == 0 and {e.step: e.result for e in r.trace}["fid_si_line53"] == D("31149.50")
    r = calc(kb, 2026, {**facts, "fid_si_other_adjustments": 10000}, ["fid_amt"])
    assert {e.step: e.result for e in r.trace}["fid_si_line52"] == 21112


# TODO 13.18 part 31: Instructions for Schedule I (Form 1041) (2025), line 22. AMTI without the ATNOLD (line 21 total) is
# 500,000. ATNOL 480,000, 50,000 of it from qualified disaster losses: (1) the smaller of 430,000 or 450,000, plus
# (2) the smaller of 50,000 or 500,000 - 430,000: 480,000, so line 23 is 20,000 (with the 90% limit alone, 50,000).
# ATNOL 520,000 with 60,000 special: 450,000 + the smaller of 60,000 or 50,000 = 500,000, line 23 0.
@pytest.mark.parametrize("carry, special, line23", [(480000, 50000, 20000), (520000, 60000, 0)])
def test_schedule_i_atnold_with_disaster_losses(kb, carry, special, line23):
    r = calc(kb, 2025, {**AMT_2025, "fid_si_atnol_carryovers": carry, "fid_si_atnol_disaster": True,
                        "fid_si_atnol_disaster_amount": special}, ["fid_amt"])
    assert {e.step: e.result for e in r.trace}["fid_si_line23"] == line23


@pytest.mark.parametrize("extra, message", [
    ({"fid_qualified_dividends_estate": 1000, "fid_ordinary_dividends": 1000, "fid_si_capital_gains_differ": True},
     "AMT Schedule D"),
    ({"fid_si_atnol_carryovers": 5000, "fid_si_atnol_disaster": True, "fid_si_atnol_disaster_amount": 6000},
     "from 0 to fid_si_atnol_carryovers"),
    ({"fid_foreign_tax_credit": 100, "fid_credits": 100}, "AMT foreign tax credit"),
    ({"fid_foreign_tax_credit": 100}, "part of fid_credits"),
])
def test_schedule_i_refusals(kb, extra, message):
    r = calc(kb, 2025, {**AMT_2025, **extra}, ["fid_amt"])
    assert "fid_amt" in r.abstained and message in r.abstained["fid_amt"], r.abstained


def test_schedule_i_part_iv_with_qualified_dividends(kb):
    # 2025. Interest 100,000, qualified dividends 50,000, ISO adjustment 300,000. Regular tax (Schedule D Part V):
    # line 21 = 149,900, line 26 = 50,000, line 27 = 99,900, all 50,000 at 20% = 10,000, plus the tax on 99,900
    # (3,777 + 37% x 84,250 = 34,949.50) = 44,949.50. Schedule I: line 27 = line 49 = 450,000 (the exemption phases
    # out); Part IV: line 60 = 400,000, line 61 = 28% x 400,000 - 4,782 = 107,218; lines 64 and 72 are zero (line 63
    # and line 70 = 99,900), so line 76 = 50,000 at 20% = 10,000; line 81 = 117,218 < line 82 (121,218).
    facts = {"fid_entity": "complex_trust", "fid_interest": 100000, "fid_ordinary_dividends": 50000,
             "fid_qualified_dividends_estate": 50000, "fid_si_iso": 300000}
    r = calc(kb, 2025, facts, ["fid_sch_g_line1a", "fid_amt"])
    assert (r.values["fid_sch_g_line1a"], r.values["fid_amt"]) == (D("44949.50"), D("72268.50"))


def test_schedule_i_part_iv_zero_and_fifteen_percent_bands(kb):
    # 2025. Qualified dividends 10,000, ISO adjustment 40,000. Regular tax: Part V line 21 = 9,900, line 27 = 0;
    # 3,250 at 0% and 6,650 at 15% = 997.50. Schedule I line 27 = 50,000, exemption 30,700 (below the phase-out),
    # line 49 = 19,300; line 60 = 9,300 at 26% = 2,418; line 66 = 3,250 at 0%; line 73 = 6,750 at 15% = 1,012.50;
    # line 76 = 0; line 81 = 3,430.50 < line 82 (5,018). AMT = 3,430.50 - 997.50 = 2,433.
    facts = {"fid_entity": "complex_trust", "fid_ordinary_dividends": 10000, "fid_qualified_dividends_estate": 10000,
             "fid_si_iso": 40000}
    r = calc(kb, 2025, facts, ["fid_sch_g_line1a", "fid_amt"])
    t = {e.step: e.result for e in r.trace}
    assert (t["fid_si_line66"], t["fid_si_line73"], t["fid_si_line50"]) == (3250, 6750, D("3430.50"))
    assert (r.values["fid_sch_g_line1a"], r.values["fid_amt"]) == (D("997.50"), 2433)


def test_schedule_i_part_iv_with_unrecaptured_section_1250_gain(kb):
    # 2025. Interest 30,000 and a 20,000 long-term gain, all unrecaptured section 1250 gain (Schedule D lines 18a, 19
    # and 18b, column (2)); ISO adjustment 100,000. Regular tax (Schedule D Tax Worksheet): line 13 = 0, line 14 =
    # 49,900, line 18 = 29,900; 20,000 at 25% = 5,000 plus the tax on 29,900 (3,777 + 37% x 14,250 = 9,049.50) =
    # 14,049.50. Schedule I line 27 = 150,000; exemption 30,700 - 25% x 47,500 = 18,825; line 49 = 131,175. Part IV:
    # line 56 = 0, line 57 = 20,000, line 58 = min(20,000, worksheet line 10 = 20,000); line 60 = 111,175 at 26% =
    # 28,905.50; line 79 = 20,000 at 25% = 5,000; line 81 = 33,905.50 < line 82 (34,105.50). AMT = 19,856.
    facts = {"fid_entity": "complex_trust", "fid_interest": 30000, "fid_capital_gain": 20000,
             "fid_sch_d_line18a_col2": 20000, "fid_sch_d_line19_col2": 20000, "fid_sch_d_28_or_1250_col2": 20000,
             "fid_sch_d_line18c_col2": 0, "fid_si_iso": 100000}
    r = calc(kb, 2025, facts, ["fid_sch_g_line1a", "fid_amt"])
    t = {e.step: e.result for e in r.trace}
    assert (t["fid_si_line58"], t["fid_si_line79"], t["fid_si_line50"]) == (20000, 20000, D("33905.50"))
    assert (r.values["fid_sch_g_line1a"], r.values["fid_amt"]) == (D("14049.50"), 19856)


def test_schedule_i_atnold_and_its_90_percent_limit(kb):
    # 2025, the AMT_2025 trust: lines 1-21 combine to 500,000. An ATNOL carryover of 600,000 is limited to 90% =
    # 450,000, so line 23 = line 27 = 50,000; exemption 30,700, line 49 = 19,300, line 50 = 26% = 5,018, less than
    # the regular tax: no AMT. A carryover of 100,000 is used in full: line 27 = 400,000, the exemption phases out,
    # line 50 = 28% x 400,000 - 4,782 = 107,218; AMT = 107,218 - 101,549.50 = 5,668.50.
    r = calc(kb, 2025, {**AMT_2025, "fid_si_atnol_carryovers": 600000}, ["fid_amt"])
    t = {e.step: e.result for e in r.trace}
    assert (t["fid_si_line21_total"], t["fid_si_line23"], t["fid_si_line52"], r.values["fid_amt"]) == (500000, 50000, 5018, 0)
    r = calc(kb, 2025, {**AMT_2025, "fid_si_atnol_carryovers": 100000}, ["fid_amt"])
    assert r.values["fid_amt"] == D("5668.50")


ESBT_2025 = {"fid_entity": "complex_trust", "fid_interest": 10000, "fid_esbt": True, "esbt_line1": 100000,
             "esbt_line7": 2000, "esbt_line8": 3000, "fid_nii": 0, "fid_nii_deductions": 0, "fid_agi": 10000,
             "esbt_s_agi": 95000, "esbt_s_undistributed_nii": 0}


def test_esbt_s_portion(kb):
    # 2025. Non-S portion: interest 10,000, exemption 100, taxable income 9,900: 315 + 24% x 6,750 = 1,935.
    # S portion (ESBT Tax Worksheet): 100,000 - 2,000 - 3,000 = 95,000 at 37% = 35,150 on Schedule G line 4.
    _, v = fid(kb, 2025, ESBT_2025)
    assert (v["fid_sch_g_line1a"], v["fid_line24"]) == (1935, 37085)
    # A capital loss in the S portion is not allowed beyond capital gains: line 3 counts as zero.
    r = calc(kb, 2025, {**ESBT_2025, "esbt_line1": 10000, "esbt_line7": 0, "esbt_line8": 0, "esbt_line3": -5000},
             ["fid_esbt_tax"])
    assert r.values["fid_esbt_tax"] == 3700


# TODO 13.18 part 30: Form 8960 for an ESBT (Instructions for Form 8960, 2025). Non-S portion: interest 10,000 (NII
# 10,000), AGI 10,000. The S portion's net income 95,000 goes on line 19a (105,000; less 15,650 = 89,350) and its
# undistributed NII 20,000 on line 7 (30,000): 3.8% x 30,000 = 1,140. With S portion net income of 10,000 instead,
# line 19a is 20,000, over by 4,350: 3.8% x 4,350 = 165.30. Below the threshold (S portion 5,000: 15,000) nothing.
@pytest.mark.parametrize("s_agi, niit", [(95000, "1140"), (10000, "165.30"), (5000, "0")])
def test_esbt_net_investment_income_tax(kb, s_agi, niit):
    facts = {**ESBT_2025, "fid_nii": 10000, "esbt_s_agi": s_agi, "esbt_s_undistributed_nii": 20000}
    r = calc(kb, 2025, facts, ["fid_niit"])
    assert not r.missing and r.values["fid_niit"] == D(niit)
    assert "esbt_s_undistributed_nii" in calc(kb, 2025, {k: v for k, v in facts.items() if k != "esbt_s_undistributed_nii"},
                                              ["fid_niit"]).missing or s_agi == 5000


@pytest.mark.parametrize("extra, message", [
    ({"esbt_line2a": 100, "esbt_line2b": 100}, "maximum tax"),
])
def test_esbt_refusals(kb, extra, message):
    r = calc(kb, 2025, {**ESBT_2025, **extra}, ["fid_esbt_tax"])
    assert "fid_esbt_tax" in r.abstained and message in r.abstained["fid_esbt_tax"], r.abstained
