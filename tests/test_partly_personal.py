"""Selling an asset used partly for personal purposes (Pub. 544): TODO 13.15 part 6."""
from decimal import Decimal

import pytest

from irontax import form4562
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def asset(price, **kw):
    return {"description": "Equipment used 60% in the business", "property_class": "5", "cost": 10000,
            "placed_in_service": "2023-01-01", "convention": "HY", "special_allowance_percent": 0, "business_use": 0.6,
            "disposed": {"date": "2025-05-01", "gross_sales_price": price, "net_investment_income": False}, **kw}


def test_business_part_goes_to_form_4797_and_personal_gain_to_schedule_d(kb):
    r = form4562.prepare([asset(12000)], 2025, kb.registry)
    sale = r["sales"][0]
    # Business part: price 7,200; basis 6,000 less 1,200 + 1,920 + 576 (half of 9.6%... 19.20% / 2) = 3,696.
    assert (sale["gross_sales_price"], sale["cost"], sale["depreciation"]) == (Decimal("7200.00"), Decimal("6000.00"),
                                                                              Decimal("3696.00"))
    assert r["personal"] == [{"description": "Equipment used 60% in the business", "proceeds": Decimal("4800.00"),
                              "basis": Decimal("4000.00"), "gain": Decimal("800.00"), "term": "long", "deductible": True}]


def test_personal_loss_is_not_deductible(kb):
    personal = form4562.prepare([asset(6000)], 2025, kb.registry)["personal"][0]
    assert personal["gain"] == -1600 and not personal["deductible"]


def test_on_the_return(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000}}
    gain = resolve({**case, "assets": [asset(12000)]}, kb)
    loss = resolve({**case, "assets": [asset(6000)]}, kb)
    v = lambda wp: Decimal(str(wp.calculation["values"]["agi"]))
    # Gain: 4,896 business gain (3,696 recapture + 1,200 section 1231) + 800 personal; loss: 1,296 recapture only.
    assert (v(gain), v(loss)) == (50000 + 4896 + 800, 50000 + 1296)


def test_listed_property_sale_is_split_too(kb):
    r = form4562.prepare([asset(12000, listed=True)], 2025, kb.registry)
    assert r["personal"][0]["gain"] == 800
