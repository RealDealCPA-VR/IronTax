"""The straight-line comparison for section 1250 property without a stored Table A-8 column (TODO 13.15 part 8)."""
from decimal import Decimal

import pytest

from irontax import form4562
from irontax.knowledge import KnowledgeBase


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def sale(kb, cls, cost, placed, convention, sold_on):
    a = {"description": "farm building", "property_class": cls, "cost": cost, "placed_in_service": placed,
         "convention": convention, "special_allowance_percent": 0,
         "disposed": {"date": sold_on, "gross_sales_price": cost, "net_investment_income": False, "section_1245": False}}
    return form4562.prepare([a], 2025, kb.registry)["sales"][0]


def test_20_year_half_year(kb):
    s = sale(kb, "20", 40000, "2021-04-01", "HY", "2025-06-01")
    # Table A-1 20-year: 3.750, 7.219, 6.677, 6.177 and half of 5.713 = 10,671.80.
    # Straight line: 2,000 a year; half a year in 2021 and 2025: 1,000 + 3 x 2,000 + 1,000 = 8,000.
    assert (s["depreciation"], s["additional_depreciation"]) == (Decimal("10671.80"), Decimal("2671.80"))


def test_15_year_mid_quarter(kb):
    s = sale(kb, "15", 30000, "2021-11-01", "MQ4", "2025-06-01")
    # Table A-5 15-year: 1.25, 9.88, 8.89, 8.00 and 37.5% of 7.20 (sold in the second quarter) = 9,216.
    # Straight line: 2,000 a year; 12.5% in 2021 (fourth quarter), 37.5% in 2025: 250 + 6,000 + 750 = 7,000.
    assert (s["depreciation"], s["additional_depreciation"]) == (Decimal("9216.00"), Decimal("2216.00"))


def test_straight_line_helper_stops_at_the_basis():
    p = {"placed_quarter_percent": {"1": "87.5", "2": "62.5", "3": "37.5", "4": "12.5"},
         "disposition_quarter_percent": {"1": "12.5", "2": "37.5", "3": "62.5", "4": "87.5"}}
    from datetime import date
    assert form4562._straight_line(Decimal(1500), 15, "HY", 17, date(2040, 3, 1), p) == 1500
