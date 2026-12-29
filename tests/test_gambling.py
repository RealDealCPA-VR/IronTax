"""Gambling winnings (Schedule 1 line 8b) and losses (Schedule A line 16; 2026 line 17a, 90%: P.L. 119-21 §70114)."""
import pytest

from irontax.engine import evaluate
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

BASE = {"filing_status": "single", "wages": 150000, "salt_real_estate_taxes": 9000}


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def loss(kb, year, winnings, losses):
    facts = {**BASE, "gambling_winnings": winnings, "gambling_losses": losses}
    total = evaluate(kb.registry, year, facts, ["schedule_a_before_overall_limit"]).values["schedule_a_before_overall_limit"]
    return total - 9000   # less the real estate taxes




@pytest.mark.parametrize("year", [2024, 2025])
def test_2024_and_2025_losses_up_to_winnings(kb, year):
    assert loss(kb, year, 10000, 8000) == 8000
    assert loss(kb, year, 10000, 12000) == 10000
    assert loss(kb, year, 0, 5000) == 0          # no winnings, no deduction


def test_2026_only_90_percent_of_the_losses(kb):
    assert loss(kb, 2026, 10000, 8000) == 7200   # the lesser of 90% of 8,000 or 10,000
    assert loss(kb, 2026, 10000, 12000) == 10000  # 90% of 12,000 is 10,800, held to the 10,000 winnings
    assert loss(kb, 2026, 10000, 11000) == 9900


def test_winnings_are_income_and_losses_itemized(kb):
    for year, deduction, tax in ((2025, 17000, 27167), (2026, 16200, 27110)):
        case = {"tax_year": year, "facts": {**BASE, "gambling_winnings": 10000, "gambling_losses": 8000}}
        v = resolve(case, kb).calculation["values"]
        assert (v["agi"], v["deduction"], v["total_tax"]) == (160000, deduction, tax)
    # Winnings alone: the standard deduction, and the winnings stay in income.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000, "gambling_winnings": 3000}}
    v = resolve(case, kb).calculation["values"]
    assert (v["agi"], v["deduction"]) == (53000, 15750)
