"""The pledge rule and interest on deferred tax (section 453A) for installment sales: TODO 13.15 part 4."""
from decimal import Decimal

import pytest

from irontax import form6252
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def sale(**kw):
    base = {"description": "Land", "property_type": "capital", "related_party": False, "date_acquired": "2015-01-01",
            "date_sold": "2025-03-01", "selling_price": 400000, "cost": 100000, "payments": 50000,
            "pledged": False, "section_453a_interest": False}
    base.update(kw)
    return base


def test_pledge_proceeds_are_a_payment():
    r = form6252.prepare([sale(pledged=True, pledge_proceeds=200000, payments_before_pledge=50000)], 2025)
    line = r["rows"][0]["lines"]
    assert (line[21], line[24]) == (250000, Decimal("187500.0000"))


def test_pledge_payment_is_capped_at_the_unpaid_contract_price():
    r = form6252.prepare([sale(pledged=True, pledge_proceeds=500000, payments_before_pledge=50000)], 2025)
    assert r["rows"][0]["pledge_payment"] == 350000


BIG = dict(selling_price=11000000, cost=2200000, payments=1000000, section_453a_interest=True)


def test_interest_on_deferred_tax_in_the_year_of_sale(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
                  "installment_sales": [sale(**BIG)]}, kb)
    other = wp.facts["provided"]["other_taxes"]
    # Aggregate 10,000,000 -> applicable percentage 0.5; unrecognized gain 10,000,000 x 0.8 = 8,000,000 x 20% =
    # 1,600,000 deferred tax x 0.5 x 7% (December 2025) = 56,000.
    assert Decimal(str(other["value"])) == 56000 and other["source"] == "computed"


def test_interest_in_a_later_year_uses_the_year_of_sale_percentage():
    r = form6252.prepare([sale(date_sold="2024-03-01", selling_price=8000000, cost=0, payments=1000000,
                               prior_payments=2000000, section_453a_interest=True, section_453a_percentage=0.5)], 2025)
    a = r["rows"][0]["section_453a"]
    assert (a["gain_capital"], a["applicable_pct"]) == (5000000, Decimal("0.5"))


def test_next_year_carries_the_percentage():
    s = sale(**BIG)
    carried, _ = form6252.next_year([s], form6252.prepare([s], 2025))
    assert carried[0]["section_453a_percentage"] == Decimal("0.500000") and carried[0]["prior_payments"] == 1000000


def test_unrecaptured_section_1250_gain_still_deferred_is_priced_at_25_percent(kb):
    # A building sold for 8,000,000 (basis 4,000,000 after 1,000,000 of straight-line depreciation): line 19 0.5. The
    # 1,000,000 payment reports 500,000, all unrecaptured section 1250 gain (reported first), so 500,000 of it is still
    # deferred. IRC 453A(c)(3) takes the section 1(h) rates: 500,000 x 25% + 3,000,000 x 20% = 725,000 deferred tax;
    # applicable percentage (7,000,000 - 5,000,000) / 7,000,000 = 0.285714; x 7% = 14,499.99.
    s = sale(description="Building", property_type="1250", macrs_real_property=True, net_investment_income=True,
             selling_price=8000000, cost=5000000, depreciation=1000000, payments=1000000, section_453a_interest=True)
    a = form6252.prepare([s], 2025)["rows"][0]["section_453a"]
    assert (a["gain_unrecaptured_1250"], a["gain_capital"]) == (500000, 3000000)
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000}, "installment_sales": [s]}, kb)
    assert Decimal(str(wp.facts["provided"]["other_taxes"]["value"])) == Decimal("14499.99")
    # Once the 1,000,000 of unrecaptured gain has been reported, the deferred gain is all at 20%.
    later = form6252.prepare([{**s, "date_sold": "2024-03-01", "prior_payments": 2000000,
                               "section_453a_percentage": 0.285714}], 2025)["rows"][0]["section_453a"]
    assert (later["gain_unrecaptured_1250"], later["gain_capital"]) == (0, 2500000)


def test_short_term_gain_is_priced_at_the_ordinary_rate():
    r = form6252.prepare([sale(date_acquired="2025-01-02", date_sold="2025-06-01", **BIG)], 2025)
    assert r["rows"][0]["section_453a"]["gain_ordinary"] == 8000000


@pytest.mark.parametrize("bad, message", [
    ({**BIG, "section_453a_interest": False}, "more than \\$5 million"),
    ({"section_453a_interest": True}, "not more than \\$5 million"),
    ({**BIG, "section_453a_exception": "farm"}, "don't apply"),
    ({**BIG, "section_453a_exception": "barn"}, "farm or personal_use"),
    ({"selling_price": 100000, "cost": 10000, "payments": 10000, "pledged": True}, "over \\$150,000"),
    ({"pledged": True}, "pledge_proceeds"),
    ({"pledged": True, "pledge_proceeds": 1, "payments_before_pledge": 60000}, "payments_before_pledge"),
    ({"date_sold": "2024-03-01", "section_453a_interest": True}, "section_453a_percentage"),
])
def test_pledge_and_interest_answers_are_checked(bad, message):
    with pytest.raises(ValueError, match=message):
        form6252.prepare([sale(**bad)], 2025)


def test_2026_interest_uses_the_december_2026_rate(kb):
    # IRC 453A(c): 8,000,000 unrecognized gain x 20% = 1,600,000 deferred tax x 0.5 x 7% (Rev. Rul. 2026-15) = 56,000.
    wp = resolve({"tax_year": 2026, "facts": {"filing_status": "single", "wages": 50000},
                  "installment_sales": [sale(date_sold="2026-03-01", **BIG)]}, kb)
    assert Decimal(str(wp.facts["provided"]["other_taxes"]["value"])) == 56000


def test_a_farm_sale_is_left_out_of_the_5_million():
    r = form6252.prepare([sale(selling_price=11000000, cost=2200000, payments=1000000, section_453a_exception="farm")], 2025)
    assert "section_453a" not in r["rows"][0]
