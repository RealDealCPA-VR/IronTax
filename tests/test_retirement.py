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
