"""Excess employer HSA contributions (TODO 12.25): Instructions for Form 8889 (2024-2026), Excess Employer
Contributions: "If the excess was not included in income on Form W-2, you must report it as 'Other income'", unless
withdrawn by the due date, when they are treated as not contributed; Form 5329 line 47 includes the excess. Worked by
hand, 2025, single, wages 80,000, self-only all year (line 8 4,300), employer contributions 5,000: 700 excess.
"""
from decimal import Decimal

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve

KB = KnowledgeBase.load()

BASE = {"filing_status": "single", "wages": 80000, "hsa_coverage": "self_only", "hsa_age_55": False,
        "hsa_employer_contributions": 5000, "f5329_hsa_value": 10000}


def run(facts):
    r = evaluate(KB.registry, 2025, facts, ["agi", "f5329_excess_contribution_tax"])
    return {"missing_facts": r.missing}, r.values


def test_not_on_form_w2_it_is_other_income():
    # Schedule 1 line 8z 700: AGI 80,700; Form 5329 line 47 700, 6% = 42.00.
    c, v = run(BASE | {"hsa_employer_excess_in_wages": False})
    assert not c["missing_facts"], c["missing_facts"]
    assert v["agi"] == Decimal("80700") and v["f5329_excess_contribution_tax"] == Decimal("42.00")


def test_already_on_form_w2():
    c, v = run(BASE | {"hsa_employer_excess_in_wages": True})
    assert v["agi"] == Decimal("80000") and v["f5329_excess_contribution_tax"] == Decimal("42.00")


def test_withdrawn_by_the_due_date():
    # Treated as not contributed: no other income, no Form 5329 tax, and neither question is asked.
    c, v = run({k: x for k, x in BASE.items() if k != "f5329_hsa_value"} | {"hsa_employer_excess_withdrawn": 700})
    assert not c["missing_facts"], c["missing_facts"]
    assert v["agi"] == Decimal("80000") and v["f5329_excess_contribution_tax"] == 0


def test_asked_when_not_withdrawn():
    c, _ = run(BASE)
    assert "hsa_employer_excess_in_wages" in c["missing_facts"]


def test_california_with_the_excess_in_other_income_is_refused():
    c = resolve({"tax_year": 2025, "facts": BASE | {"hsa_employer_excess_in_wages": False, "ca_resident": True, "ca_other_subtractions": 0,
                       "ca_line16_additions": 0, "ca_employer_hsa_contributions": 5000}}).calculation
    assert any("line 1h column C" in str(x) for x in c["abstained"].values()), c["abstained"]
