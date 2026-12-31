"""Retirement (TODO 12.10): Form 1040 lines 4a-5b and Form 5329 Parts I and IX.

Expected amounts are worked by hand from the stored Form 5329 and its instructions (irs-f5329-*, irs-i5329-*) and the
Tax Tables; the retirement benchmark cases carry the same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

T = ["retirement_taxable", "agi", "retirement_additional_tax", "total_tax"]


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, list(targets))


def test_distributions_enter_income_and_early_tax(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 30000, "ira_distributions": 10000, "ira_taxable_amount": 10000,
                       "early_distributions": 10000})
    assert r.values["agi"] == 40000 and r.values["retirement_additional_tax"] == 1000 and r.values["total_tax"] == 3675


def test_exceptions_and_simple_ira_rate(kb):
    r = run(kb, 2024, {"filing_status": "mfj", "wages": 50000, "pensions_annuities": 20000, "pensions_taxable_amount": 18000,
                       "early_distributions": 18000, "early_distribution_exceptions": 8000})
    assert r.values["retirement_additional_tax"] == 1000 and r.values["agi"] == 68000
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000, "ira_distributions": 5000, "ira_taxable_amount": 5000,
                       "early_distributions": 5000, "early_simple_ira_first_2_years": 2000})
    assert r.values["retirement_additional_tax"] == 800
    # the SIMPLE amount cannot exceed line 3
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000, "early_distributions": 1000,
                       "early_distribution_exceptions": 500, "early_simple_ira_first_2_years": 2000})
    assert r.values["retirement_additional_tax"] == 125


@pytest.mark.parametrize("facts,tax", [
    ({"rmd_required_corrected": 5000, "rmd_required_other": 10000, "rmd_distributed_other": 4000}, 2000),
    ({"rmd_required_corrected": 5000, "rmd_required_other": 10000, "rmd_distributed_other": 4000, "rmd_waiver_requested": 6000}, 1250),
    ({"rmd_required_other": 3000, "rmd_distributed_other": 3500}, 0),
    ({"rmd_required_other": 3000, "rmd_waiver_requested": 3000}, 0),
])
def test_excess_accumulation(kb, facts, tax):
    r = run(kb, 2026, {"filing_status": "single", "wages": 60000, **facts})
    assert r.values["retirement_additional_tax"] == tax


def test_taxable_amount_is_asked_and_form_8606_used_with_basis(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000, "ira_distributions": 5000})
    assert r.missing == ["ira_taxable_amount"]
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000, "ira_distributions": 5000, "ira_basis_form_8606": True})
    assert r.missing == ["f8606_line2", "f8606_line7"]  # Form 8606 is computed, not the stated taxable amount
    r = run(kb, 2026, {"filing_status": "single", "wages": 40000, "trump_account_excess": True})
    assert r.missing == ["f5329_line57"]  # Form 5329 Part X (2026) is computed


def test_no_retirement_facts_changes_nothing(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000})
    assert r.values["retirement_taxable"] == 0 and r.values["retirement_additional_tax"] == 0 and not r.missing


# IRA Deduction Worksheet (Schedule 1 line 20)

IRA = ["ira_deduction", "agi"]


@pytest.mark.parametrize("year,facts,deduction", [
    (2025, {"filing_status": "single", "wages": 50000, "ira_covered_you": False, "ira_age_50_you": False}, 7000),
    (2025, {"filing_status": "single", "wages": 80000, "ira_covered_you": True, "ira_age_50_you": False}, 6300),
    (2025, {"filing_status": "single", "wages": 89000, "ira_covered_you": True, "ira_age_50_you": False}, 0),
    (2025, {"filing_status": "single", "wages": 79000, "ira_covered_you": True, "ira_age_50_you": True}, 8000),
    (2024, {"filing_status": "hoh", "wages": 86000, "ira_covered_you": True, "ira_age_50_you": False}, 700),
    (2026, {"filing_status": "single", "wages": 90950, "ira_covered_you": True, "ira_age_50_you": True}, 200),
    (2026, {"filing_status": "qss", "wages": 139000, "ira_covered_you": True, "ira_age_50_you": False}, 3750),
    (2025, {"filing_status": "mfs", "wages": 5000, "ira_covered_you": False, "ira_covered_spouse": True,
            "mfs_lived_apart_all_year": False, "ira_age_50_you": False}, 3500),
    (2025, {"filing_status": "mfs", "wages": 50000, "ira_covered_you": False, "ira_covered_spouse": True,
            "mfs_lived_apart_all_year": True, "ira_age_50_you": False}, 7000),
    (2025, {"filing_status": "single", "wages": 3000, "ira_covered_you": False, "ira_age_50_you": False}, 3000),
])
def test_ira_worksheet(kb, year, facts, deduction):
    r = run(kb, year, {"ira_contributions_you": 9000 if facts.get("ira_age_50_you") else 7000, **facts}, IRA)
    assert r.values["ira_deduction"] == deduction


def test_joint_return_columns(kb):
    r = run(kb, 2024, {"filing_status": "mfj", "wages": 150000, "ira_contributions_you": 7000, "ira_contributions_spouse": 8000,
                       "ira_covered_you": True, "ira_covered_spouse": False, "ira_age_50_you": False,
                       "ira_age_50_spouse": True}, IRA)
    assert r.values["ira_deduction"] == 8000 and r.values["agi"] == 142000
    r = run(kb, 2026, {"filing_status": "mfj", "wages": 140000, "ira_contributions_you": 7500, "ira_covered_you": True,
                       "ira_covered_spouse": True, "ira_age_50_you": False}, IRA)
    assert r.values["ira_deduction"] == 3380


def test_ira_questions_and_pub_590a_cases(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 50000, "ira_contributions_you": 7000}, IRA)
    assert sorted(r.missing) == ["ira_age_50_you", "ira_covered_you"]
    base = {"wages": 100000, "ira_contributions_you": 7000, "ira_covered_you": True, "ira_covered_spouse": False,
            "ira_age_50_you": False}
    assert run(kb, 2026, {**base, "filing_status": "mfj", "ira_roth_contributions_too": True}, IRA).abstained
    assert run(kb, 2026, {**base, "filing_status": "single", "files_form_2555": True}, IRA).abstained  # 2026 Pub. 590-A not out
    r = run(kb, 2026, {**base, "filing_status": "mfj", "wages": 10000, "ira_age_50_spouse": False}, IRA)
    assert r.abstained  # line 10 under 14,000 on a joint return: 2026 Pub. 590-A not out
    assert run(kb, 2025, {"filing_status": "single", "wages": 50000}, IRA).values["ira_deduction"] == 0


# Self-employed SEP, SIMPLE and qualified plans (Schedule 1 line 16, Pub. 560)

SE = ["self_employed_plan_deduction", "agi", "qbi_deduction"]
P = {"filing_status": "single", "qbi_is_sstb": False}


@pytest.mark.parametrize("year,net,rate,contrib,expected", [
    (2024, 200000, 0.085, 20000, 14576),   # Pub. 560 (2024) filled-in worksheet
    (2025, 200000, 0.085, 20000, 14540),   # Pub. 560 (2025) filled-in worksheet
    (2025, 200000, 0.085, 10000, 10000),   # actual contribution below the maximum
    (2025, 50000, 0.105, 5000, 4414),      # Rate Worksheet, 3 places
    (2026, 300000, 0.25, 60000, 56909),
    (2025, 400000, 0.25, 90000, 70000),    # dollar limit (step 8)
    (2025, 300, 0.25, 1000, 60),           # no SE tax below $400: step 3 = 300, 20% = 60
])
def test_sep_and_profit_sharing(kb, year, net, rate, contrib, expected):
    r = run(kb, year, {**P, "schedule_c_net_profit": net, "se_plan_type": "sep", "se_plan_rate": rate,
                       "se_plan_employer_contributions": contrib}, SE)
    assert r.values["self_employed_plan_deduction"] == expected


def test_rate_table_whole_percentages(kb):
    # The engine's 6-place rate for a whole percentage reproduces every row of the stored Rate Table.
    import re
    text = kb.store.source_text("irs-p560-2025")
    rows = re.findall(r"^(\d+)\*? [. ]+(0\.\d{6})\*?$", text, re.M)
    assert len(rows) >= 25
    for pct, table in rows:
        r = Decimal(pct) / 100
        assert (r / (1 + r)).quantize(Decimal("0.000001"), "ROUND_HALF_UP") == Decimal(table)


def test_solo_401k_worksheet(kb):
    f = {**P, "schedule_c_net_profit": 100000, "se_plan_type": "profit_sharing_or_401k", "se_plan_rate": 0.25,
         "se_plan_employer_contributions": 20000, "se_plan_elective_deferrals": 23500, "se_plan_catch_up": 7500,
         "se_plan_roth": 5000}
    r = run(kb, 2025, f, SE)
    assert r.values["self_employed_plan_deduction"] == 44587
    assert r.values["agi"] == Decimal("48348.22") and r.values["qbi_deduction"] == Decimal("6519.64")
    # Catch-up above $7,500 needs the age 60-63 answer; without it the limit is $7,500.
    g = {**f, "se_plan_employer_contributions": 0, "se_plan_rate": 0, "se_plan_roth": 0, "se_plan_catch_up": 11250}
    assert run(kb, 2025, {**g, "se_plan_age_60_63": False}, SE).values["self_employed_plan_deduction"] == 31000
    assert run(kb, 2025, {**g, "se_plan_age_60_63": True}, SE).values["self_employed_plan_deduction"] == 34750
    assert run(kb, 2024, {**g, "se_plan_age_60_63": True}, SE).values["self_employed_plan_deduction"] == 30500


def test_simple_ira(kb):
    f = {**P, "schedule_c_net_profit": 60000, "se_plan_type": "simple_ira", "se_plan_employer_contributions": 2000,
         "se_plan_elective_deferrals": 17000, "se_plan_catch_up": 4000}
    assert run(kb, 2026, {**f, "se_plan_simple_nonelective": False}, SE).values["self_employed_plan_deduction"] == Decimal("22662.30")
    # 2% nonelective: 2% x 55,410 = 1,108.20
    assert run(kb, 2026, {**f, "se_plan_simple_nonelective": True}, SE).values["self_employed_plan_deduction"] == Decimal("22108.20")
    # 2025 limits: 16,500 + 3,500
    r = run(kb, 2025, {**f, "se_plan_employer_contributions": 0}, SE)
    assert r.missing == ["se_plan_age_60_63"]  # 4,000 is over the $3,500 SIMPLE catch-up limit
    assert run(kb, 2025, {**f, "se_plan_employer_contributions": 0, "se_plan_age_60_63": False}, SE).values[
        "self_employed_plan_deduction"] == 20000
    assert run(kb, 2025, {**f, "se_plan_employer_contributions": 0, "se_plan_age_60_63": True}, SE).values[
        "self_employed_plan_deduction"] == 20500


def test_questions_and_abstentions(kb):
    base = {**P, "schedule_c_net_profit": 50000}
    assert sorted(run(kb, 2025, {**base, "se_plan_type": "sep"}, SE).missing) == ["se_plan_employer_contributions", "se_plan_rate"]
    assert run(kb, 2025, {**base, "se_plan_type": "defined_benefit", "se_plan_employer_contributions": 1}, SE).abstained
    assert run(kb, 2025, {**base, "se_plan_type": "sep", "se_plan_rate": 0.3, "se_plan_employer_contributions": 1}, SE).abstained
    assert run(kb, 2025, {**base, "se_plan_type": "sep", "se_plan_rate": 0.1, "se_plan_employer_contributions": 1,
                          "se_plan_elective_deferrals": 1000}, SE).abstained
    assert run(kb, 2025, {**base, "se_plan_type": "simple_ira", "se_plan_employer_contributions": 0,
                          "se_plan_simple_higher_limits": True}, SE).abstained
    assert run(kb, 2025, base, SE).values["self_employed_plan_deduction"] == 0
