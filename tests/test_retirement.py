"""Retirement (TODO 12.10): Form 1040 lines 4a-5b and Form 5329 Parts I and IX.

Expected amounts are worked by hand from the stored Form 5329 and its instructions (irs-f5329-*, irs-i5329-*) and the
Tax Tables; the retirement benchmark cases carry the same derivations.
"""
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


def test_taxable_amount_is_asked_and_basis_is_flagged(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000, "ira_distributions": 5000})
    assert r.missing == ["ira_taxable_amount"]
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000, "ira_distributions": 5000, "ira_taxable_amount": 0,
                       "ira_basis_form_8606": True})
    assert "fed.ind.guard.retirement_basis" in {g["rule"] for g in r.guards_fired}
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000, "form_5329_other_parts": True})
    assert "fed.ind.guard.form_5329_other_parts" in {g["rule"] for g in r.guards_fired}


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
            "ira_mfs_lived_apart": False, "ira_age_50_you": False}, 3500),
    (2025, {"filing_status": "mfs", "wages": 50000, "ira_covered_you": False, "ira_covered_spouse": True,
            "ira_mfs_lived_apart": True, "ira_age_50_you": False}, 7000),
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
    assert run(kb, 2025, {**base, "filing_status": "mfj", "ira_roth_contributions_too": True}, IRA).abstained
    assert run(kb, 2025, {**base, "filing_status": "single", "files_form_2555": True}, IRA).abstained
    r = run(kb, 2025, {**base, "filing_status": "mfj", "wages": 10000, "ira_age_50_spouse": False}, IRA)
    assert r.abstained  # line 10 under 14,000 on a joint return
    assert run(kb, 2025, {"filing_status": "single", "wages": 50000}, IRA).values["ira_deduction"] == 0
