"""Selling listed property depreciated under ADS and passenger automobiles (TODO 13.15 part 9)."""
from decimal import Decimal

import pytest

from irontax import form4562
from irontax.knowledge import KnowledgeBase


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def test_ads_listed_property_sale_takes_the_half_year(kb):
    a = {"description": "camera", "property_class": "5", "cost": 3000, "placed_in_service": "2023-05-01",
         "convention": "HY", "special_allowance_percent": 0, "listed": True, "business_use": 0.4, "ads_period": "5",
         "disposed": {"date": "2025-05-01", "gross_sales_price": 1000, "net_investment_income": False}}
    r = form4562.prepare([a], 2025, kb.registry)
    # Business basis 1,200; Table A-8 5-year: 10%, 20% and half of 20% = 120 + 240 + 120 = 480.
    assert r["rows"][0]["depreciation"] == 120
    sale = r["sales"][0]
    assert (sale["gross_sales_price"], sale["cost"], sale["depreciation"]) == (Decimal("400.00"), 1200, 480)
    # Personal part: 600 for a 1,800 basis, a loss that is not deductible.
    assert r["personal"][0]["gain"] == -1200 and not r["personal"][0]["deductible"]


CAR = {"description": "car", "property_class": "5", "cost": 200000, "placed_in_service": "2022-03-01",
       "convention": "HY", "special_allowance_percent": 0, "passenger_auto": True,
       "disposed": {"date": "2025-07-01", "gross_sales_price": 160000, "net_investment_income": False,
                    "prior_depreciation": 40000}}


def test_passenger_auto_sale_caps_the_reduced_amount(kb):
    r = form4562.prepare([CAR], 2025, kb.registry)
    # Year 4: 11.52% of 200,000 = 23,040, half = 11,520, reduced to the 2022 limit for later years, 6,460.
    assert r["rows"][0]["depreciation"] == 6460
    assert r["sales"][0]["depreciation"] == 46460


def test_passenger_auto_sale_needs_prior_depreciation(kb):
    car = {**CAR, "disposed": {k: v for k, v in CAR["disposed"].items() if k != "prior_depreciation"}}
    with pytest.raises(ValueError, match="prior_depreciation"):
        form4562.prepare([car], 2025, kb.registry)
