"""Your spouse's Form 5329 Part VII on a joint return (TODO 12.25): Instructions for Form 5329 (2024-2026), "Joint
returns. If both you and your spouse are required to file Form 5329, complete a separate form for each of you", the
combined tax on Schedule 2. Lines 43, 44 and 47 come from your spouse's Form 8889. Worked by hand, 2025: both
covered by the family plan, so line 6 gives each spouse 4,275; you contribute 4,275 (no excess of your own).
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve

T = ["f8889_line13", "f5329_excess_contribution_tax", "f5329_spouse_line49", "total_tax"]
BASE = {"filing_status": "mfj", "wages": 100000, "hsa_coverage": "family", "hsa_age_55": False,
        "hsa_contributions": 4275, "hsa_spouse_has_hsa": True, "hsa_spouse_coverage": "self_only",
        "hsa_spouse_age_55": False, "f5329_spouse_hsa_value": 10000}


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def run(kb, facts):
    return evaluate(kb.registry, 2025, facts, T)


def test_your_spouses_excess_contributions(kb):
    # Your spouse contributes 5,000 against 4,275: line 47 725, 6% = 43.50 on the combined Schedule 2 line 8.
    plain = run(kb, BASE | {"hsa_spouse_contributions": 4275})
    r = run(kb, BASE | {"hsa_spouse_contributions": 5000})
    assert r.values["f8889_line13"] == Decimal("8550.00")
    assert r.values["f5329_spouse_line49"] == Decimal("43.50")
    assert r.values["f5329_excess_contribution_tax"] == Decimal("43.50")
    assert r.values["total_tax"] == plain.values["total_tax"] + Decimal("43.50")


def test_limited_by_the_value_of_your_spouses_hsas(kb):
    # The same 725, but your spouse's HSAs are worth 500 at year end: 6% of 500 = 30.00.
    r = run(kb, BASE | {"hsa_spouse_contributions": 5000, "f5329_spouse_hsa_value": 500})
    assert r.values["f5329_spouse_line49"] == Decimal("30.00")


def test_your_spouses_prior_year_excess(kb):
    # Your spouse's last Form 5329 shows 2,000 of excess; 3,000 contributed leaves line 43 1,275, which line 13 also
    # deducts (4,275 for your spouse, 8,550 in all); line 46 is 2,000 - 1,275 = 725, tax 43.50.
    r = run(kb, BASE | {"hsa_spouse_contributions": 3000, "f5329_spouse_line42": 2000})
    assert r.values["f8889_line13"] == Decimal("8550.00")
    assert r.values["f5329_spouse_line49"] == Decimal("43.50")


def test_withdrawn_by_the_due_date(kb):
    # The 725 withdrawn with its earnings by the due date: no tax, and the HSAs' value is not asked.
    facts = {k: v for k, v in BASE.items() if k != "f5329_spouse_hsa_value"}
    r = run(kb, facts | {"hsa_spouse_contributions": 5000, "hsa_spouse_excess_withdrawn": 725})
    assert not r.missing and r.values["f5329_spouse_line49"] == 0


def test_the_value_is_asked_and_the_guard_is_gone():
    facts = {k: v for k, v in BASE.items() if k != "f5329_spouse_hsa_value"} | {"hsa_spouse_contributions": 5000}
    wp = resolve({"tax_year": 2025, "facts": facts})
    assert "f5329_spouse_hsa_value" in wp.calculation["missing_facts"]
    rules = lambda wp: [g["rule"] for g in wp.calculation["guards_fired"] + wp.calculation["guards_undetermined"]]
    assert "fed.ind.guard.hsa_excess" not in rules(resolve({"tax_year": 2025,
                                                            "facts": BASE | {"hsa_spouse_contributions": 5000}}))
    # Excess employer contributions to your spouse's HSA may still be other income.
    wp = resolve({"tax_year": 2025, "facts": BASE | {"hsa_spouse_employer_contributions": 5000}})
    assert "fed.ind.guard.hsa_excess" in rules(wp)
