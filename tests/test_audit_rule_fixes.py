"""Regression tests for audited knowledge-base rule, guard, issue, and planning fixes.

All expected figures are hand-worked from stored official IRS/FTB/U.S.C. source snapshots in
src/irontax/knowledge/sources/ (never derived by running IronTax).
"""
from decimal import Decimal as D

import pytest

from irontax.engine import evaluate
from irontax.planner import load_actions, plan, validate_actions
from irontax.pipeline import resolve


def _trace(res):
    return {e.step: e.result for e in res.trace}


def _fired(res):
    return {g["rule"] for g in res.guards_fired}


# ------------------------------------------------------------------ 1. Form 1041 Schedule I, NIIT & docs
def test_form_1041_schedule_i_zero_distributions_muni_interest(kb):
    # irs-f1041si-2025.txt lines 35-42 & irs-i1041si-2025.txt line 39:
    # Line 9 = 120,000 cap gain; line 16 = 50,000 fees; line 17 = 70,000; $0 distributions.
    # Schedule I: line 23 = line 28 = 70,000; line 29 = 40,000; line 35 DNAMTI = max(0, 70,000 + 40,000 - 120,000) = 0.
    # With line 38 = 0 distributions, line 39 (tax-exempt income included on line 38) MUST be 0,
    # line 42 IDD = 0, line 27 AMTI = 70,000, and non-PAB muni interest adds $0 AMT.
    base = {
        "fid_entity": "complex_trust",
        "fid_capital_gain": 120000,
        "fid_sch_d_line18a_col2": 120000,
        "fid_sch_d_line19_col2": 120000,
        "fid_fiduciary_fees": 50000,
    }
    r_muni = evaluate(kb.registry, 2025, {**base, "fid_adjusted_tax_exempt_interest": 40000},
                      ["fid_amt", "fid_si_line27"])
    r_zero = evaluate(kb.registry, 2025, base, ["fid_amt", "fid_si_line27"])
    t = _trace(r_muni)
    assert t["fid_si_line35"] == 0
    assert t["fid_si_line38"] == 0
    assert t["fid_si_line39"] == 0
    assert t["fid_si_line42"] == 0
    assert r_muni.values["fid_si_line27"] == 70000
    assert r_muni.values["fid_amt"] == 0
    assert r_muni.values == r_zero.values


def test_form_1041_schedule_i_line39_capped_at_line38_and_line42_floored(kb):
    # Line 17 = 40,000 cap gain - 20,000 fees = 20,000; line 29 = 60,000 muni; line 35 DNAMTI = 20,000 + 60,000 - 40,000 = 40,000.
    # Line 38 = 10,000 < DNAMTI 40,000. Uncapped 60,000 * 10,000 / 40,000 = 15,000 > line 38;
    # line 39 cannot exceed line 38 (10,000) and line 42 must never go negative.
    facts = {
        "fid_entity": "complex_trust",
        "fid_capital_gain": 40000,
        "fid_fiduciary_fees": 20000,
        "fid_adjusted_tax_exempt_interest": 60000,
        "fid_other_distributions": 10000,
    }
    r = evaluate(kb.registry, 2025, facts, ["fid_si_line27", "fid_amt"])
    t = _trace(r)
    assert t["fid_si_line35"] == 40000
    assert t["fid_si_line39"] == 10000
    assert t["fid_si_line42"] == 0
    assert r.values["fid_si_line27"] == 20000


def test_form_1041_niit_screen_subtracts_section_67e_fees(kb):
    # irs-i1041-2025.txt Definitions, Adjusted gross income (AGI): subtract line 12/14 section 67(e) fees,
    # line 15b NOLD, line 18 IDD, and line 21 exemption from line 9 total income.
    # $30,000 interest - $20,000 fiduciary fees - $100 exemption = $9,900 <= $15,650 (2025 NIIT threshold).
    for fee_key in ("fid_fiduciary_fees", "fid_professional_fees", "fid_nol_deduction"):
        wp = resolve({"tax_year": 2025, "return": "1041",
                      "facts": {"fid_entity": "complex_trust", "fid_interest": 30000, fee_key: 20000}}, kb)
        assert not wp.calculation["missing_facts"]
        assert wp.calculation["values"]["fid_niit"] == 0
        assert wp.calculation["values"]["fid_line24"] > 0

    # Still demands Form 8960 lines when AGI upper bound exceeds threshold ($40k - $10k - $100 = $29,900 > $15,650).
    wp_high = resolve({"tax_year": 2025, "return": "1041",
                       "facts": {"fid_entity": "complex_trust", "fid_interest": 40000, "fid_fiduciary_fees": 10000}}, kb)
    assert {"fid_nii", "fid_nii_deductions", "fid_agi"} <= set(wp_high.calculation["missing_facts"])


def test_form_1041_grantor_docs_and_guard_provision_text(kb):
    ti_rule = kb.registry.rules["fed.fid.taxable_income"]
    assert "fid_partly_grantor_trust" in ti_rule.inputs["fid_wholly_grantor_trust"].description
    assert "fid_special_entity" not in ti_rule.inputs["fid_wholly_grantor_trust"].description
    guard = kb.registry.rules["fed.fid.guard.special_entities"]
    assert "Grantor trusts" not in guard.provision
    assert "QSSTs" not in guard.provision


# ------------------------------------------------------------------ 2. CA Form 540 & 540NR MFS deductions
def test_ca_540_and_540nr_mfs_allows_itemizing_without_spouse_flag(kb):
    # ftb-540-ca-2025.txt Line 30 & ftb-540-ca-instructions-2025.txt Line 30:
    # Enter the larger of line 29 (itemized) or standard deduction ($5,706); only if MFS and spouse itemizes
    # is line 29 forced even when smaller than standard.
    facts = {
        "filing_status": "mfs",
        "spouse_itemizes": False,
        "wages": 100000,
        "mortgage_interest_form_1098": 40000,
        "ca_resident": True,
        "ca_other_subtractions": 0,
        "ca_line16_additions": 0,
    }
    r = evaluate(kb.registry, 2025, facts, ["deduction", "ca_line18", "ca_line19", "ca_p_line21"])
    t = _trace(r)
    assert r.values["deduction"] == 40000
    assert r.values["ca_line18"] == 40000
    assert r.values["ca_line19"] == 60000
    assert t["ca_itemizing"] is True

    # When ca_spouse_itemizes=True, itemized is forced even when smaller than standard ($3,000 < $5,706).
    r_forced = evaluate(kb.registry, 2025, {
        "filing_status": "mfs", "wages": 60000, "ca_resident": True,
        "ca_other_subtractions": 0, "ca_line16_additions": 0,
        "ca_itemized_deductions": 3000, "ca_spouse_itemizes": True,
    }, ["ca_line18", "ca_p_line21"])
    assert r_forced.values["ca_line18"] == 3000
    assert _trace(r_forced)["ca_itemizing"] is True

    # Form 540NR inherits ca_line18 into ca_nr_line35 (100% CA ratio here -> 100,000 - 40,000 = 60,000).
    nr_facts = {
        "filing_status": "mfs",
        "wages": 100000,
        "mortgage_interest_form_1098": 40000,
        "ca_part_year_or_nonresident": True,
        "ca_other_subtractions": 0,
        "ca_line16_additions": 0,
        "ca_nr_ca_agi": 100000,
    }
    r_nr = evaluate(kb.registry, 2025, nr_facts, ["ca_line18", "ca_nr_line35"])
    assert r_nr.values["ca_line18"] == 40000
    assert r_nr.values["ca_nr_line35"] == 60000


# ------------------------------------------------------------------ 3. Schedule A SALT, 2026 charity, Form 7206, QBI tips
def test_salt_phasedown_includes_form_2555_and_magi_additions(kb):
    # irs-i1040sca-2025.txt Lines 3b-3c (Form 2555 lines 45 & 50) and 3a/3d (Puerto Rico / Form 4563).
    # 2025: wages 580k, Form 2555 line 45 = 130k -> AGI 450k, SALT MAGI = 580k -> 40k - 30% * 80k = 16k.
    r25 = evaluate(kb.registry, 2025, {
        "filing_status": "single", "wages": 580000, "files_form_2555": True,
        "form_2555_line45": 130000, "salt_income_or_sales_taxes": 40000,
    }, ["agi", "form_2555_exclusions", "salt_deduction_phased", "schedule_a_total"])
    assert r25.values["agi"] == 450000
    assert r25.values["form_2555_exclusions"] == 130000
    assert r25.values["salt_deduction_phased"] == 16000
    assert r25.values["schedule_a_total"] == 16000

    # 2026: threshold $505k, applicable limit $40,400; wages 585k, Form 2555 line 45 = 130k -> MAGI 585k -> 40,400 - 24,000 = 16,400.
    r26 = evaluate(kb.registry, 2026, {
        "filing_status": "single", "wages": 585000, "files_form_2555": True,
        "form_2555_line45": 130000, "salt_income_or_sales_taxes": 40400,
    }, ["salt_deduction_phased"])
    assert r26.values["salt_deduction_phased"] == 16400

    # magi_additions is honored in SALT MAGI (480k + 70k = 550k -> 40k - 15k = 25k).
    r_ma = evaluate(kb.registry, 2025, {
        "filing_status": "single", "wages": 480000, "magi_additions": 70000, "salt_income_or_sales_taxes": 50000,
    }, ["salt_deduction_phased"])
    assert r_ma.values["salt_deduction_phased"] == 25000

    # Conflicting magi_additions and excluded_territory_income abstains cleanly.
    r_conflict = evaluate(kb.registry, 2025, {
        "filing_status": "single", "wages": 480000, "magi_additions": 70000,
        "excluded_territory_income": 50000, "salt_income_or_sales_taxes": 50000,
    }, ["salt_deduction_phased"])
    assert "salt_deduction_phased" in r_conflict.abstained


def test_2026_gifts_deduction_negative_agi_no_phantom_charity(kb):
    # irs-i1040sca-2026-draft.txt Charitable Contribution Limitation Worksheet:
    # Negative AGI (-100,000) with $0 gifts must give $0 gifts_deduction (not +$500).
    base = {"filing_status": "single", "wages": 10000, "schedule_c_net_profit": -110000,
            "salt_real_estate_taxes": 5000}
    r0 = evaluate(kb.registry, 2026, base, ["agi", "gifts_total", "schedule_a_before_overall_limit"])
    assert r0.values["agi"] == -100000
    assert r0.values["gifts_total"] == 0
    assert _trace(r0)["gifts_deduction"] == 0
    assert r0.values["schedule_a_before_overall_limit"] == 5000

    # Negative AGI with $2,000 gifts cannot exceed $2,000 gifts_total.
    r2 = evaluate(kb.registry, 2026, {**base, "gifts_by_cash_or_check": 2000},
                  ["gifts_total", "schedule_a_before_overall_limit"])
    assert _trace(r2)["gifts_deduction"] == 2000
    assert r2.values["schedule_a_before_overall_limit"] == 7000


def test_form_7206_excess_premiums_trigger_schedule_a_automatically(kb):
    # Wages 50,000 + Schedule C 2,000 -> SE tax = round(2,000 * 0.9235 * 0.153) = 282.59, half = 141.30.
    # f7206_line4 = 0 -> f7206_line14 = 0, f7206_to_schedule_a = 25,000.
    # AGI = 51,858.70; 7.5% floor = 3,889.40; medical deduction = 21,110.60 > $15,750 standard.
    facts = {
        "filing_status": "single", "wages": 50000, "ss_wages": 50000,
        "schedule_c_net_profit": 2000, "f7206_premiums": 25000,
        "f7206_line4": 0, "f7206_line5": 0,
    }
    r_auto = evaluate(kb.registry, 2025, facts, ["uses_itemized", "deduction", "total_tax"])
    r_with_med = evaluate(kb.registry, 2025, {**facts, "medical_dental_expenses": 0},
                          ["uses_itemized", "deduction", "total_tax"])
    assert r_auto.values["uses_itemized"] is True
    assert r_auto.values["deduction"] == D("21110.60")
    assert r_auto.values == r_with_med.values

    # Explicitly stated itemized_deductions is preserved rather than clobbered.
    r_stated = evaluate(kb.registry, 2025, {**facts, "itemized_deductions": 30000}, ["deduction"])
    assert r_stated.values["deduction"] == 30000


@pytest.mark.parametrize("year", [2025, 2026])
def test_qbi_qualified_tips_overlap_guard(kb, year):
    # irs-i8995-2025.txt & irs-i8995-2026.txt: section 224(a) deductible tips are excluded from QBI.
    base = {"filing_status": "single", "schedule_c_net_profit": 40000, "qualified_tips": 10000}
    r = evaluate(kb.registry, year, base, ["qbi_deduction_line", "tips_deduction", "taxable_income"])
    assert "fed.ind.guard.qbi_qualified_tips" in _fired(r)

    # Stating qbi_other_business_deductions clears the guard and reduces QBI accordingly.
    r_adj = evaluate(kb.registry, year, {**base, "qbi_other_business_deductions": 10000},
                     ["qualified_business_income", "qbi_deduction_line"])
    assert "fed.ind.guard.qbi_qualified_tips" not in _fired(r_adj)
    r_emp = evaluate(kb.registry, year, {**base, "wages": 20000, "ss_wages": 20000, "qbi_other_business_deductions": 0},
                     ["qualified_business_income"])
    assert "fed.ind.guard.qbi_qualified_tips" not in _fired(r_emp)
    assert r_emp.values["qualified_business_income"] - r_adj.values["qualified_business_income"] == 10000

    # Pure W-2 tipped employee with no business income does not trigger the guard.
    r_w2 = evaluate(kb.registry, year, {"filing_status": "single", "wages": 50000, "qualified_tips": 10000},
                    ["tips_deduction", "taxable_income"])
    assert "fed.ind.guard.qbi_qualified_tips" not in _fired(r_w2)


# ------------------------------------------------------------------ 4. Form 1120 post-2017 corporate NOL
def test_form_1120_nol_post2017_section_250_capped_at_ti_after_special(kb):
    # irs-i1120-2025.txt line 29a: "do not enter more than the corporation's taxable income (after special deductions)".
    # Gross receipts 150,000, section 250 deduction 50,000 -> corp_ti_after_special = 100,000.
    # 80% * (100,000 + 50,000) = 120,000, but line 29a is capped at 100,000 so line 30 = 0 and carryover = 100,000.
    facts = {"corp_gross_receipts": 150000, "corp_f8993_section_250": 50000, "corp_nol_carryover_post2017": 200000}
    r = evaluate(kb.registry, 2025, facts, ["corp_line29a", "corp_line30", "corp_nol_carryover_out"])
    assert r.values["corp_line29a"] == 100000
    assert r.values["corp_line30"] == 0
    assert r.values["corp_nol_carryover_out"] == 100000


def test_form_1120_nol_post2017_section_382_uses_pre2018_used(kb):
    # Gross receipts 100,000; pre-2018 pre-change NOL 200,000 blocked by $0 section 382 limit (pre2018_used = 0).
    # Post-change post-2017 NOL 50,000 is allowed against 80% of (100,000 - 0) = 80,000 -> 50,000 used.
    # Taxable income 50,000 * 21% = 10,500.
    facts = {
        "corp_gross_receipts": 100000,
        "corp_nol_carryover_pre2018": 200000,
        "corp_nol_carryover_post2017": 50000,
        "corp_nol_all_pre_change": False,
        "corp_nol_post_change": 50000,
        "corp_section_382_ownership_change": True,
        "corp_section_382_old_loss_corp_value": 0,
        "corp_section_382_rate": 0,
    }
    r = evaluate(kb.registry, 2025, facts, ["corp_line29a", "corp_line30", "corp_line31", "corp_nol_carryover_out"])
    assert r.values["corp_line29a"] == 50000
    assert r.values["corp_line30"] == 50000
    assert r.values["corp_line31"] == 10500
    assert r.values["corp_nol_carryover_out"] == 200000


# ------------------------------------------------------------------ 5. Form 706 & Form 709 zero floors
def test_form_706_taxable_estate_floored_at_zero(kb):
    # Gross estate $10M, marital deduction $12M -> taxable estate (line 3c) is $0, not -$2M.
    # With $15M adjusted taxable gifts, line 5 = $15M; 2025 basic exclusion $13.99M -> 40% * $1.01M = $404,000 net tax.
    r_tax = evaluate(kb.registry, 2025, {
        "estate_sch_a": 10_000_000, "estate_marital": 12_000_000,
        "estate_adjusted_taxable_gifts": 15_000_000, "estate_gift_tax_payable": 0,
    }, ["estate_line3c", "estate_line5", "estate_net_tax"])
    assert r_tax.values["estate_line3c"] == 0
    assert r_tax.values["estate_line5"] == 15_000_000
    assert r_tax.values["estate_net_tax"] == 404000

    # With $5M adjusted taxable gifts and surviving spouse: portable DSUE = $13.99M - $5M = $8.99M (not $10.99M).
    r_dsue = evaluate(kb.registry, 2025, {
        "estate_sch_a": 10_000_000, "estate_marital": 12_000_000,
        "estate_adjusted_taxable_gifts": 5_000_000, "estate_gift_tax_payable": 0,
        "estate_surviving_spouse": True,
    }, ["estate_line3c", "estate_dsue_portable"])
    assert r_dsue.values["estate_line3c"] == 0
    assert r_dsue.values["estate_dsue_portable"] == 8_990_000


def test_form_709_taxable_gifts_floored_at_zero(kb):
    # Schedule A line 1 = 100k, line 2 = 19k -> line 3 = 81k; charitable 150k -> line 9 = 0 (not -69k).
    # With $15M prior taxable gifts, line 3 = $15M, line 6 (tax on current gifts) = $0 (not -$27,600).
    r = evaluate(kb.registry, 2025, {
        "gift_sch_a_line1": 100000, "gift_sch_a_line2": 19000, "gift_charitable": 150000,
        "gift_prior_taxable_gifts": 15_000_000, "gift_prior_credit": 5_541_800,
    }, ["gift_line1", "gift_line6", "gift_line15"])
    assert _trace(r)["gift_a_line9"] == 0
    assert r.values["gift_line1"] == 0
    assert r.values["gift_line6"] == 0
    assert r.values["gift_line15"] == 0


# ------------------------------------------------------------------ 6. Unhandled ExprError guards
def test_eic_alaska_pfd_zero_denominator_abstains_cleanly(kb):
    facts = {
        "filing_status": "single", "wages": 15000, "files_form_8814": True,
        "child_taxable_interest_8814": 0, "child_ordinary_dividends_8814": 2000,
        "child_qualified_dividends_8814": 2000, "child_alaska_pfd_8814": 1500,
        "eic_age_25_to_64": True, "eic_main_home_us": True,
        "eic_valid_ssn": True, "eic_qualifying_child_of_another": False,
    }
    r = evaluate(kb.registry, 2025, facts, ["earned_income_credit"])
    assert "earned_income_credit" in r.abstained
    assert "Worksheet 2" in r.abstained["earned_income_credit"]


def test_excise_invalid_enum_combinations_abstain_cleanly(kb):
    # Form 2290: category W with hv_suspended=False
    r2290 = evaluate(kb.registry, 2025, {
        "hv_category": "W", "hv_suspended": False, "hv_weight": 60000, "hv_first_used": "July",
    }, ["hv_tax"])
    assert "hv_tax" in r2290.abstained and "category W" in r2290.abstained["hv_tax"]

    # Form 720 Schedule C: sc_bus=True with line 1a
    r720 = evaluate(kb.registry, 2025, {"sc_line": "1a", "sc_gallons": 100, "sc_bus": True}, ["sc_rate", "sc_amount"])
    assert "sc_rate" in r720.abstained and "line 6" in r720.abstained["sc_rate"]

    # Form 8849 Schedule 1: s1_bus=True with line 1a
    r8849 = evaluate(kb.registry, 2025, {"s1_line": "1a", "s1_gallons": 100, "s1_bus": True}, ["s1_rate", "s1_amount"])
    assert "s1_rate" in r8849.abstained and "6a-6h and 7a" in r8849.abstained["s1_rate"]


# ------------------------------------------------------------------ 7. Harmful guards
def test_estimated_tax_penalty_guard_90pct_withholding_safe_harbor(kb):
    # 2025 Single, wages 200,000 -> total_tax = 37,067; 90% safe harbor = 33,360.30 (IRC 6654(d)(1)(B)(i)).
    # Withholding 35,500 (95.8%, balance due 1,567 >= 1,000): NO penalty possible -> guard must NOT fire.
    r_safe = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 200000, "federal_withholding": 35500},
                      ["total_tax", "amount_owed"])
    assert r_safe.values["total_tax"] == 37067 and r_safe.values["amount_owed"] == 1567
    assert "fed.ind.guard.estimated_tax_penalty" not in _fired(r_safe)

    # Withholding 33,000 (< 90% of 37,067) -> guard MUST fire.
    r_short = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 200000, "federal_withholding": 33000},
                       ["total_tax", "amount_owed"])
    assert "fed.ind.guard.estimated_tax_penalty" in _fired(r_short)


def test_qbi_stated_itemized_total_guard_uses_filing_status_37pct_bracket(kb):
    # 2026 Rev. Proc. 2025-32 37% bracket starts: MFJ/QSS 768,700; Single/HOH 640,600; MFS 384,350.
    mfj_below = {
        "filing_status": "mfj", "wages": 350000, "ss_wages": 184500, "schedule_c_net_profit": 100000,
        "qbi_is_sstb": False, "qbi_w2_wages": 50000, "qbi_ubia": 0, "itemized_deductions": 40000,
    }
    assert "fed.ind.guard.qbi_stated_itemized_total" not in _fired(
        evaluate(kb.registry, 2026, mfj_below, ["qbi_deduction_line", "taxable_income"]))

    # Single below 640,600 -> does not fire; above 640,600 -> fires.
    single_base = {
        "filing_status": "single", "ss_wages": 184500, "schedule_c_net_profit": 100000,
        "qbi_is_sstb": False, "qbi_w2_wages": 50000, "qbi_ubia": 0, "itemized_deductions": 40000,
    }
    assert "fed.ind.guard.qbi_stated_itemized_total" not in _fired(
        evaluate(kb.registry, 2026, {**single_base, "wages": 450000}, ["qbi_deduction_line", "taxable_income"]))
    assert "fed.ind.guard.qbi_stated_itemized_total" in _fired(
        evaluate(kb.registry, 2026, {**single_base, "wages": 600000}, ["qbi_deduction_line", "taxable_income"]))

    # MFS above 384,350 -> fires.
    assert "fed.ind.guard.qbi_stated_itemized_total" in _fired(
        evaluate(kb.registry, 2026, {**single_base, "filing_status": "mfs", "wages": 350000},
                 ["qbi_deduction_line", "taxable_income"]))


def test_excess_business_loss_amt_guard_downgrades_work_product(kb):
    wp = resolve({"tax_year": 2025, "facts": {
        "filing_status": "single", "wages": 600000, "schedule_c_net_profit": -400000,
        "f461_line8": 0, "f461_nonbusiness_income": 0, "f461_nonbusiness_losses": 0,
        "f461_qbi_disallowed": 87000, "federal_withholding": 100000,
    }}, kb)
    assert "fed.ind.guard.excess_business_loss_amt" in [g["rule"] for g in wp.calculation["guards_fired"]]
    assert wp.classification == "uncertain"
    assert wp.releasable is False


# ------------------------------------------------------------------ 8. Planning catalog & issues
def test_spousal_ira_plan_respects_combined_compensation_limit(kb):
    # MFJ with $10,000 combined compensation (wages=10,000, spouse comp=0) and $40,000 interest.
    # IRC 219(c): combined traditional IRA contributions cannot exceed $10,000 (not $7,000 + $7,000 = $14,000).
    case = {
        "tax_year": 2025,
        "facts": {
            "filing_status": "mfj",
            "wages": 10000,
            "taxable_interest": 40000,
            "ira_covered_you": False,
            "ira_covered_spouse": False,
            "ira_age_50_you": False,
            "ira_age_50_spouse": False,
            "ira_compensation_spouse": 0,
        },
        "calendar": {"return_due_date": "2026-04-15", "return_due_date_with_extension": "2026-10-15"},
    }
    res = plan(case, kb, max_actions=2)
    for row in res.ranked:
        merged = {}
        for act in row["actions"]:
            merged.update(act.get("sets") or {})
        total_ira = D(str(merged.get("ira_contributions_you", 0))) + D(str(merged.get("ira_contributions_spouse", 0)))
        assert total_ira <= 10000, f"Excess IRA contribution proposed: {merged}"
    combo = next(c for c in res.ranked
                 if {a["id"] for a in c["actions"]} == {"contribute-traditional-ira", "contribute-spousal-ira"})
    sets = {k: v for a in combo["actions"] for k, v in a["sets"].items()}
    assert sets == {"ira_contributions_you": 7000.0, "ira_contributions_spouse": 3000.0}


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_extended_planning_actions_available_through_2026(kb, year):
    actions, _ = load_actions(kb.root / "planning")
    assert validate_actions(actions, kb) == []
    by_id = {a.id: a for a in actions}
    for aid in ("elect-itemize", "elect-standard", "decline-actc", "file-separately", "elect-eic-combat-pay"):
        assert by_id[aid].years == (2024, 2026)

    # Verify elect-itemize works in 2024, 2025, and 2026 when baseline elected standard.
    case = {
        "tax_year": year,
        "facts": {"filing_status": "single", "wages": 100000, "itemized_deductions": 40000,
                  "deduction_method": "standard"},
        "calendar": {"return_due_date_with_extension": f"{year + 1}-10-15"},
    }
    res = plan(case, kb, max_actions=1)
    assert any([a["id"] for a in c["actions"]] == ["elect-itemize"] and c["change"] < 0 for c in res.ranked)


def test_form_4562_issue_scoped_to_2024_2025(kb):
    issue = next(i for i in kb.issues.issues if i.id == "fed.ind.form_4562")
    assert issue.years == (2024, 2025)
    assert issue.covers(2024) and issue.covers(2025) and not issue.covers(2026)
