"""Form 4684 Section C: theft loss from a Ponzi-type scheme under Revenue Procedure 2009-20 (TODO 13.15 part 15)."""
from decimal import Decimal

import pytest

from irontax import casualty
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


SCHEME = {"qualified_investor": True, "initial_investment": 100000, "subsequent_investments": 50000,
          "income_reported": 20000, "withdrawals": 30000, "third_party_recovery": False, "actual_recovery": 10000,
          "potential_recovery": 5000}


def event(**z):
    return [{"event": "Ponzi scheme discovered", "long_term": True, "ponzi_scheme": {**SCHEME, **z}}]


def test_section_c_lines(kb):
    r = casualty.prepare({"casualties": event()}, 2025, kb.registry)
    c = r["section_b"]["properties"][0]["section_c"]
    # 100,000 + 50,000 + 20,000 = 170,000; less 30,000 = 140,000; x 95% = 133,000; less 15,000 recovery = 118,000.
    assert (c["line43"], c["line45"], c["line47"], c["line50"], c["line51"]) == (170000, 140000, 133000, 15000, 118000)
    # an income-producing long-term loss with no gains: line 38b, to Schedule A as another itemized deduction
    assert r["section_b"]["line38b"] == 118000 and r["other_itemized_deductions"] == 118000


def test_third_party_recovery_uses_75_percent(kb):
    c = casualty.prepare({"casualties": event(third_party_recovery=True)}, 2025, kb.registry)
    assert c["section_b"]["properties"][0]["section_c"]["line47"] == 105000   # 140,000 x 75%


def test_ponzi_loss_is_an_itemized_deduction_on_the_return(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000}, "casualties": event()}, kb)
    # no 10% of AGI or $100 reduction: taxable income is 200,000 less the 118,000 itemized deduction
    assert Decimal(str(wp.calculation["values"]["taxable_income"])) == 82000


@pytest.mark.parametrize("z, message", [
    ({"qualified_investor": False}, "qualified investor"),
    ({"third_party_recovery": None}, "third_party_recovery"),
    ({"fees": 1}, "ponzi_scheme keys"),
])
def test_section_c_answers_are_checked(kb, z, message):
    with pytest.raises(ValueError, match=message):
        casualty.prepare({"casualties": event(**z)}, 2025, kb.registry)
