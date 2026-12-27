"""Partnership distributions in excess of basis, worksheet line 11b (TODO 13.16 part 7)."""
from decimal import Decimal

import pytest

from irontax import schedule_k1
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def k1(**kw):
    base = {"partnership": "Gamma LP", "beginning_basis": 1000, "box19a": 5000, "material_participation": False,
            "interest_held_over_one_year": True, "unrealized_receivables_or_inventory": False, "all_at_risk": True}
    base.update(kw)
    return base


def run(kb, k1s, year=2025):
    wp = resolve({"tax_year": year, "facts": {"filing_status": "single", "wages": 80000}, "partnership_k1s": k1s}, kb)
    return wp, {k: Decimal(str(v)) for k, v in wp.calculation["values"].items()
                if isinstance(v, (int, float, str, Decimal)) and not isinstance(v, bool)}


def test_line_11b_is_the_excess_of_distributions_over_basis():
    w = schedule_k1.basis(k1())
    assert (w["line7"], w["line10"], w["line11a"], w["line11b"]) == (1000, 5000, 0, 4000)
    sale = schedule_k1.excess_distribution_sale(k1(), w, 2025, "K-1")
    assert (sale["proceeds"], sale["cost"], sale["term"], sale["reported_on"]) == ("4000", "0", "long", "none")


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_the_gain_is_a_long_term_capital_gain(kb, year):
    wp, v = run(kb, [k1()], year)
    assert v["agi"] == 84000


def test_a_short_term_interest_gives_a_short_term_gain():
    sale = schedule_k1.excess_distribution_sales([k1(interest_held_over_one_year=False)], 2025)[0]
    assert sale["term"] == "short"


def test_losses_are_suspended_when_distributions_use_up_basis(kb):
    r = schedule_k1.prepare([k1(box1=-2000)], 2025)
    assert r["rows"][0]["suspended"]["ordinary"] == 2000 and r["sales"][0]["proceeds"] == "4000"
    wp, v = run(kb, [k1(box1=-2000)])
    assert v["agi"] == 84000


def test_a_decrease_in_liabilities_counts_as_a_distribution():
    w = schedule_k1.basis(k1(box19a=0, liabilities_begin=3000, liabilities_end=0))
    assert (w["line9c"], w["line11b"]) == (3000, 2000)


def test_no_distribution_over_basis_no_sale():
    assert schedule_k1.excess_distribution_sales([k1(box19a=500)], 2025) == []


@pytest.mark.parametrize("kw, message", [
    ({"unrealized_receivables_or_inventory": True}, "section 751"),
    ({"material_participation": True}, "line 5c"),
    ({"interest_held_over_one_year": None}, "line 11b\\): give interest_held_over_one_year"),
])
def test_refusals_and_questions(kw, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1.prepare([{k: v for k, v in k1(**kw).items() if v is not None}], 2025)
