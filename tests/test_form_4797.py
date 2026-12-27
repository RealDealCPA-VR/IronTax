"""Form 4797: per-sale placement, section 1231 netting with the lookback, recapture and the return lines it feeds."""
from decimal import Decimal

import pytest

from irontax import form4797
from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def sale(**kw):
    base = {"description": "x", "property_type": "1245", "date_acquired": "2020-01-01", "date_sold": "2025-06-01",
            "gross_sales_price": 10000, "cost": 10000, "depreciation": 0, "net_investment_income": False}
    base.update(kw)
    return base


def test_section_1245_gain_is_recaptured_up_to_the_depreciation():
    r = form4797.prepare([sale(gross_sales_price=30000, cost=50000, depreciation=35000)], 2025)
    row = r["rows"][0]
    assert (row["part"], row["gain"], row["recapture"], row["section_1231"]) == ("III", 15000, 15000, 0)
    r = form4797.prepare([sale(gross_sales_price=60000, cost=50000, depreciation=35000)], 2025)
    assert (r["rows"][0]["recapture"], r["rows"][0]["section_1231"]) == (35000, 10000)


def test_section_1250_straight_line_has_no_recapture_but_unrecaptured_gain():
    r = form4797.prepare([sale(property_type="1250", macrs_real_property=True, gross_sales_price=400000,
                               cost=300000, depreciation=80000)], 2025)
    row = r["rows"][0]
    assert (row["recapture"], row["section_1231"], row["unrecaptured_1250"]) == (0, 180000, 80000)
    assert r["facts"]["f4797_unrecaptured_1250_property"] == 80000


def test_losses_land_and_short_term_sales_are_placed_by_the_instructions():
    r = form4797.prepare([sale(gross_sales_price=5000, cost=20000, depreciation=5000),
                          sale(property_type="nondepreciable", gross_sales_price=9000, cost=4000),
                          sale(date_acquired="2025-01-10", gross_sales_price=9000, cost=10000, depreciation=2000)], 2025)
    assert [x["part"] for x in r["rows"]] == ["I, line 2", "I, line 2", "II, line 10"]
    assert r["facts"]["f4797_section_1231"] == -10000 + 5000 and r["facts"]["f4797_ordinary"] == 1000
    r = form4797.prepare([sale(date_sold="2026-03-01", date_acquired="2025-12-01")], 2026)
    assert r["rows"][0]["part"] == "II, line 11"  # the 2026 form adds lines and renumbers Part II


def test_nonpassive_business_gains_go_on_form_8960_line_5b():
    r = form4797.prepare([sale(gross_sales_price=20000, cost=15000, net_investment_income=False),
                          sale(gross_sales_price=12000, cost=10000, net_investment_income=True)], 2025)
    assert r["facts"]["f8960_line5b"] == -5000


@pytest.mark.parametrize("bad, message", [
    ({"property_type": "car"}, "property_type"),
    ({"installment": True}, "installment"),
    ({"like_kind_exchange": True}, "like kind exchange"),
    ({"casualty": True}, "casualty"),
    ({"date_sold": "2024-12-31"}, "not 2025"),
    ({"property_type": "1250"}, "macrs_real_property"),
    ({"property_type": "nondepreciable", "depreciation": 10}, "no depreciation"),
    ({"net_investment_income": None}, "net_investment_income"),
    ({"cost": "abc"}, "not an amount"),
])
def test_unsupported_or_incomplete_sales_are_refused(bad, message):
    with pytest.raises(ValueError, match=message):
        form4797.prepare([sale(**bad)], 2025)


@pytest.mark.parametrize("net, lookback, capital, ordinary", [
    (2000, 700, 1300, 700),       # Pub. 544: 700 of the gain is ordinary, 1,300 long-term capital gain
    (2000, 2500, 0, 2000),        # line 9 zero: the whole line 7 gain goes to line 12
    (-4000, 1000, 0, -4000),      # a net loss is ordinary (line 11); the lookback does not apply
    (5000, 0, 5000, 0),
])
def test_section_1231_netting(kb, net, lookback, capital, ordinary):
    for year in (2024, 2025, 2026):
        r = evaluate(kb.registry, year, {"f4797_section_1231": net, "f4797_lookback": lookback},
                     ["form_4797_capital_gain", "form_4797_ordinary_gain"])
        assert (r.values["form_4797_capital_gain"], r.values["form_4797_ordinary_gain"]) == (capital, ordinary)


def test_unrecaptured_1250_gain_is_limited_by_the_net_gain_and_the_lookback(kb):
    def run(net, prop, lookback):
        return evaluate(kb.registry, 2025, {"f4797_section_1231": net, "f4797_unrecaptured_1250_property": prop,
                                            "f4797_lookback": lookback}, ["form_4797_unrecaptured_1250"]).values[
            "form_4797_unrecaptured_1250"]
    assert run(170000, 80000, 10000) == 70000   # worksheet lines 7-9
    assert run(30000, 80000, 0) == 30000        # line 7: the smaller of line 6 or the Form 4797 gain
    assert run(-5000, 80000, 0) == 0            # no Form 4797 gain: skip lines 1-9


def test_pipeline_feeds_schedule_d_schedule_1_and_the_worksheet(kb):
    sales = [sale(gross_sales_price=30000, cost=50000, depreciation=35000),
             sale(property_type="1250", macrs_real_property=True, gross_sales_price=400000, cost=300000,
                  depreciation=80000, net_investment_income=True),
             sale(property_type="nondepreciable", gross_sales_price=20000, cost=30000, net_investment_income=True)]
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000, "f4797_lookback": 10000},
                  "property_sales": sales}, kb)
    f = wp.facts["provided"]
    got = {k: Decimal(str(f[k]["value"])) for k in ("schedule_d_line11", "form_4797_other_gains",
                                                    "unrecaptured_1250_form_4797", "f8960_line5b")}
    assert got == {"schedule_d_line11": 160000, "form_4797_other_gains": 25000,
                   "unrecaptured_1250_form_4797": 70000, "f8960_line5b": -15000}
    concl = {c.name: c.value for c in wp.conclusions}
    assert concl["total_income"] == 235000


def test_stated_return_lines_win_over_the_prepared_ones_and_are_reported(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "schedule_d_line11": 1},
                  "property_sales": [sale(property_type="nondepreciable", gross_sales_price=20000, cost=10000)]}, kb)
    assert wp.facts["provided"]["schedule_d_line11"]["value"] in (1, "1", Decimal(1))
    assert "property-sales-and-return-lines" in {c["id"] for c in wp.conflicts}


def test_section_1250_additional_depreciation_is_recaptured():
    r = form4797.prepare([sale(property_type="1250", additional_depreciation=2262, gross_sales_price=28000,
                               cost=30000, depreciation=Decimal("10264.50"))], 2025)
    row = r["rows"][0]
    assert (row["recapture"], row["unrecaptured_1250"], row["section_1231"]) == (2262, Decimal("6002.50"),
                                                                                 Decimal("6002.50"))
    with pytest.raises(ValueError, match="additional_depreciation must be"):
        form4797.prepare([sale(property_type="1250", additional_depreciation=50000, cost=30000,
                               depreciation=10000)], 2025)


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_a_business_casualty_is_reported_not_left_out(kb, year):
    r = evaluate(kb.registry, year, {"filing_status": "single", "wages": 1000, "has_business_casualty_or_theft": True},
                 ["total_income"])
    assert "fed.ind.guard.business_casualty" in {g["rule"] for g in r.guards_fired}
