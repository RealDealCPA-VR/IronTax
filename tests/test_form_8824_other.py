"""Form 8824 lines 12-14: other (non-like-kind) property given up (TODO 13.15 part 5)."""
from decimal import Decimal

import pytest

from irontax import form8824


def ex(**kw):
    base = {"description": "x", "real_property": True, "property_use": "business", "related_party": False,
            "net_investment_income": True, "date_acquired": "2015-01-01", "date_transferred": "2025-03-01",
            "date_identified": "2025-03-20", "date_received": "2025-05-01", "depreciation": 0,
            "adjusted_basis": 100000, "like_kind_received_fmv": 250000, "cash_received": 40000,
            "liabilities_relieved": 80000, "liabilities_assumed": 150000}
    base.update(kw)
    return base


EQUIPMENT = {"description": "Equipment", "property_type": "1245", "date_acquired": "2020-01-01", "fmv": 10000,
             "cost": 30000, "depreciation": 25000, "net_investment_income": True}
STOCK = {"description": "Stock", "property_type": "capital", "date_acquired": "2020-01-01", "fmv": 20000, "cost": 12000}


def test_other_property_given_is_a_payment_and_a_sale():
    plain = form8824.prepare([ex()], 2025)["rows"][0]["lines"]
    r = form8824.prepare([ex(other_property_given=EQUIPMENT)], 2025)
    line = r["rows"][0]["lines"]
    assert (line[12], line[13], line[14]) == (10000, 5000, 5000)
    assert line[18] == plain[18] + 10000 and line[19] == plain[19] - 10000
    assert r["facts"]["f4797_ordinary"] - form8824.prepare([ex()], 2025)["facts"]["f4797_ordinary"] == 5000


def test_other_property_offsets_liabilities_relieved_on_line_15():
    line = form8824.prepare([ex(liabilities_assumed=0, cash_received=0, other_property_given=STOCK)], 2025)["rows"][0]["lines"]
    assert line[15] == 80000 - 20000


def test_capital_asset_given_up_goes_to_schedule_d():
    r = form8824.prepare([ex(other_property_given=STOCK)], 2025)
    assert r["rows"][0]["lines"][14] == 8000 and r["facts"]["f8824_schedule_d_long"] == 8000


@pytest.mark.parametrize("bad, message", [
    ({**STOCK, "depreciation": 5}, "no depreciation"),
    ({**STOCK, "colour": "red"}, "other_property_given keys"),
    ({**EQUIPMENT, "net_investment_income": None}, "net_investment_income"),
    ({k: v for k, v in STOCK.items() if k != "fmv"}, "fmv"),
])
def test_other_property_answers_are_checked(bad, message):
    with pytest.raises(ValueError, match=message):
        form8824.prepare([ex(other_property_given=bad)], 2025)


# ---- a later-year disposition after a related-party exchange (TODO 13.15 part 7)
FOLLOW = {"description": "Land exchanged with my sister in 2024", "related_party_disposition": True,
          "property_use": "investment", "date_acquired": "2015-01-01", "date_transferred": "2024-06-01",
          "deferred_gain": 75000}


def test_deferred_gain_is_reported_as_a_sale_when_the_related_party_disposes():
    r = form8824.prepare([FOLLOW], 2025)
    assert r["facts"]["f8824_schedule_d_long"] == 75000 and r["rows"][0]["to"] == "Schedule D line 11"


def test_business_property_deferred_gain_is_section_1231():
    r = form8824.prepare([{**FOLLOW, "property_use": "business", "net_investment_income": False}], 2025)
    assert r["facts"]["f4797_section_1231"] == 75000 and r["facts"]["f8960_line5b"] == -75000


def test_an_exception_reports_nothing():
    r = form8824.prepare([{**FOLLOW, "exception": "a"}], 2025)
    assert r["facts"]["f8824_schedule_d_long"] == 0


@pytest.mark.parametrize("bad, message", [
    ({"date_transferred": "2022-06-01"}, "2 years after"),
    ({"date_transferred": "2025-06-01"}, "2 years after"),
    ({"property_use": "business", "net_investment_income": True, "depreciation": 10}, "realized_gain"),
    ({"property_use": "business"}, "net_investment_income"),
    ({"adjusted_basis": 5}, "related party disposition takes"),
    ({"exception": "z"}, "line 11 box"),
])
def test_later_year_dispositions_are_checked(bad, message):
    with pytest.raises(ValueError, match=message):
        form8824.prepare([{**FOLLOW, **bad}], 2025)


# ---- the deferred gain of depreciated property in the later year (TODO 13.15 part 10)
BUILDING = {**FOLLOW, "description": "Building exchanged with a sibling in 2024", "property_use": "business",
            "net_investment_income": False, "deferred_gain": 170000, "depreciation": 60000,
            "section_1245_depreciation": 20000, "realized_gain": 200000, "ordinary_reported": 5000,
            "unrecaptured_1250_reported": 25000}


def test_depreciated_deferred_gain_takes_the_recapture_a_sale_would_have_had():
    r = form8824.prepare([BUILDING], 2025)
    f = r["facts"]
    # As a sale: 20,000 section 1245 recapture (5,000 reported) and 60,000 unrecaptured section 1250 gain (25,000
    # reported): 15,000 ordinary now, 155,000 section 1231 gain of which 35,000 is unrecaptured section 1250 gain.
    assert (f["f4797_ordinary"], f["f4797_section_1231"], f["f8824_unrecaptured_1250"]) == (15000, 155000, 35000)
    assert f["f8960_line5b"] == -170000


def test_depreciated_deferred_gain_needs_the_exchange_year_figures():
    with pytest.raises(ValueError, match="realized_gain"):
        form8824.prepare([{k: v for k, v in BUILDING.items() if k != "realized_gain"}], 2025)
    with pytest.raises(ValueError, match="more than the realized gain"):
        form8824.prepare([{**BUILDING, "deferred_gain": 250000}], 2025)
    with pytest.raises(ValueError, match="business property"):
        form8824.prepare([{**BUILDING, "property_use": "investment"}], 2025)


# ---- several properties received (TODO 13.15 part 11, Regulations section 1.1031(j)-1)
MULTI = {"description": "Building for two buildings and equipment", "real_property": True, "property_use": "investment",
         "related_party": False, "date_acquired": "2015-01-01", "date_transferred": "2025-03-01",
         "date_identified": "2025-03-20", "date_received": "2025-05-01", "adjusted_basis": 300000,
         "received_properties": [{"description": "Building A", "fmv": 300000, "like_kind": True},
                                 {"description": "Building B", "fmv": 200000, "like_kind": True},
                                 {"description": "Furniture", "fmv": 20000, "like_kind": False}],
         "cash_received": 10000}


def test_several_properties_received_get_their_bases():
    r = form8824.prepare([MULTI], 2025)
    line, bases = r["rows"][0]["lines"], r["rows"][0]["received_bases"]
    # Line 15: 10,000 cash + 20,000 furniture = 30,000; line 17 530,000; line 19 230,000; line 20 30,000 recognized.
    # Line 25: 300,000 + 30,000 - 30,000 = 300,000, allocated 3:2 between the buildings; the furniture takes its FMV.
    assert (line[15], line[20], line[25]) == (30000, 30000, 300000)
    assert [b["basis"] for b in bases] == [Decimal("180000.00"), Decimal("120000.00"), Decimal("20000")]


@pytest.mark.parametrize("bad, message", [
    ({"like_kind_received_fmv": 1}, "not both"),
    ({"received_properties": [{"description": "x", "fmv": 1, "like_kind": False}]}, "this is a sale"),
    ({"received_properties": [{"description": "x", "fmv": 1}]}, "like_kind"),
    ({"received_properties": []}, "is a list"),
])
def test_received_properties_are_checked(bad, message):
    with pytest.raises(ValueError, match=message):
        form8824.prepare([{**MULTI, **bad}], 2025)
