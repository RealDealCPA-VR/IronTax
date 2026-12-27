"""Selling a section 197 intangible (TODO 13.15 part 7)."""
from decimal import Decimal

import pytest

from irontax import form4562
from irontax.knowledge import KnowledgeBase


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def goodwill(price, **disposed):
    return {"description": "Customer list", "property_class": "197", "cost": 18000, "placed_in_service": "2023-07-01",
            "disposed": {"date": "2025-04-15", "gross_sales_price": price, "net_investment_income": False,
                         "amortization": 400, "retained_same_transaction": False, **disposed}}


def test_amortization_is_recaptured_as_section_1245(kb):
    r = form4562.prepare([goodwill(20000)], 2025, kb.registry)
    sale = r["sales"][0]
    # Prior amortization: 18 months (July 2023-December 2024) x 18,000 / 180 = 1,800; this year 400 (stated).
    assert (sale["property_type"], sale["depreciation"], sale["cost"]) == ("1245", Decimal("2200.00"), Decimal("18000.00"))
    assert r["lines"]["43"] == 400


def test_loss_with_retained_intangibles_is_refused(kb):
    with pytest.raises(ValueError, match="197\\(f\\)\\(1\\)"):
        form4562.prepare([goodwill(5000, retained_same_transaction=True)], 2025, kb.registry)
    assert form4562.prepare([goodwill(5000)], 2025, kb.registry)["sales"][0]["gross_sales_price"] == 5000


@pytest.mark.parametrize("bad, message", [
    ({"amortization": 2000}, "from 0 to"),
    ({"retained_same_transaction": None}, "retained_same_transaction"),
])
def test_197_answers_are_checked(kb, bad, message):
    a = goodwill(20000, **bad)
    if bad.get("retained_same_transaction", 0) is None:
        del a["disposed"]["retained_same_transaction"]
    with pytest.raises(ValueError, match=message):
        form4562.prepare([a], 2025, kb.registry)


def test_amortization_must_be_stated(kb):
    a = goodwill(20000)
    del a["disposed"]["amortization"]
    with pytest.raises(ValueError, match="disposed.amortization"):
        form4562.prepare([a], 2025, kb.registry)


def test_two_intangibles_sold_together_are_refused(kb):
    with pytest.raises(ValueError, match="single asset"):
        form4562.prepare([goodwill(20000), {**goodwill(1000), "description": "Trade name"}], 2025, kb.registry)
