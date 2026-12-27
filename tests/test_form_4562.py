"""Form 4562: the Pub. 946 tables in the rule parameters, the per-asset preparer, Part I and line 22."""
import re
from decimal import Decimal
from pathlib import Path

import pytest

from irontax import form4562
from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve

SOURCES = Path(__file__).resolve().parents[1] / "src" / "irontax" / "knowledge" / "sources"


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def norm(text):
    return re.sub(r"\s+", " ", text)


@pytest.mark.parametrize("year", [2024, 2025])
def test_tables_total_100_percent_and_match_the_stored_publication(kb, year):
    t = kb.registry.rules["fed.ind.form_4562"].params["macrs_tables"].by_year[year]
    raw = norm((SOURCES / f"irs-p946-{year}.txt").read_text(encoding="utf-8"))
    for conv in ("HY", "MQ1", "MQ2", "MQ3", "MQ4"):
        assert list(t[conv]) == ["3", "5", "7", "10", "15", "20"]
        for col in t[conv].values():
            assert sum(Decimal(v) for v in col) == 100
            assert " ".join([col[0] + "%"] + col[1:]) in raw  # the column as printed in Appendix A
    for table, years in (("RR", 29), ("NR", 40)):
        assert len(t[table]) == 12
        for col in t[table].values():
            assert abs(sum(Decimal(v) for v in col) - 100) <= Decimal("0.005")
    assert t["HY"]["7"][:2] == ["14.29", "24.49"] and t["RR"]["1"][0] == "3.485" and t["NR"]["1"][0] == "2.461"
    assert t["ADS"]["5"] == ["10.0", "20.0", "20.0", "20.0", "20.0", "10.0"]


def prep(kb, assets, year=2025, **kw):
    return form4562.prepare(assets, year, kb.registry, **kw)


def test_special_allowance_rates_by_acquisition_date(kb):
    a = {"description": "x", "property_class": "5", "cost": 1000, "placed_in_service": "2025-03-01"}
    assert prep(kb, [{**a, "acquired": "2025-01-10"}])["rows"][0]["special_allowance"] == 400
    assert prep(kb, [{**a, "acquired": "2025-02-01"}])["rows"][0]["special_allowance"] == 1000
    assert prep(kb, [{**a, "acquired": "2025-02-01"}], elect_40_percent=True)["rows"][0]["special_allowance"] == 400
    row = prep(kb, [{**a, "placed_in_service": "2024-03-01"}], year=2024)["rows"][0]
    assert (row["special_allowance"], row["depreciation"]) == (600, 80)  # 60%, then 20% of 400
    with pytest.raises(ValueError, match="40% special allowance does not apply"):
        prep(kb, [a], year=2024, elect_40_percent=True)


def test_mid_quarter_convention_when_q4_bases_exceed_40_percent(kb):
    assets = [{"description": "a", "property_class": "7", "cost": 4000, "placed_in_service": "2025-03-01", "special_allowance": False},
              {"description": "b", "property_class": "7", "cost": 6000, "placed_in_service": "2025-11-01", "special_allowance": False}]
    r = prep(kb, assets)
    assert r["mid_quarter"] and [row["convention"] for row in r["rows"]] == ["MQ1", "MQ4"]
    assert [row["depreciation"] for row in r["rows"]] == [Decimal("1000.00"), Decimal("214.20")]  # 25.00%, 3.57%
    # section 179 reduces the bases in the test: 6,000 - 4,000 is not more than 40% of 6,000
    assets[1]["section_179"] = 4000
    assert not prep(kb, assets)["mid_quarter"]


def test_listed_property_at_or_below_half_business_use_uses_ads(kb):
    a = {"description": "computer", "property_class": "5", "cost": 3000, "placed_in_service": "2025-05-01",
         "listed": True, "business_use": 0.4, "ads_period": "5"}
    row = prep(kb, [a])["rows"][0]
    assert (row["special_allowance"], row["depreciation"]) == (0, Decimal("120.00"))  # 10% of 1,200
    with pytest.raises(ValueError, match="needs ads_period"):
        prep(kb, [{**a, "ads_period": None}])
    with pytest.raises(ValueError, match="section 179 applies only"):
        prep(kb, [{**a, "section_179": 100}])


def test_section_197_amortization(kb):
    a = {"description": "goodwill", "property_class": "197", "cost": 18000, "placed_in_service": "2024-07-01"}
    assert prep(kb, [a], year=2024)["lines"]["42"] == 600
    assert prep(kb, [a])["lines"]["43"] == 1200


@pytest.mark.parametrize("asset, message", [
    ({"disposed": "2025-05-01"}, "disposed must give"),
    ({"disposed": {"date": "2025-05-01", "gross_sales_price": 1, "net_investment_income": False}}, "same year"),
    ({"placed_in_service": "2023-01-01", "convention": "HY", "special_allowance_percent": 0,
      "disposed": {"date": "2025-05-01", "gross_sales_price": 1}}, "net_investment_income"),
    ({"placed_in_service": "2023-01-01", "convention": "HY", "special_allowance_percent": 0, "listed": True,
      "disposed": {"date": "2025-05-01", "gross_sales_price": 1, "net_investment_income": False}}, "listed property"),
    ({"placed_in_service": "2023-01-01", "convention": "HY", "special_allowance_percent": 0,
      "disposed": {"date": "2024-05-01", "gross_sales_price": 1, "net_investment_income": False}}, "not 2025"),
    ({"property_class": "27.5", "section_179": 10}, "section 179 applies only"),
    ({"passenger_auto": True, "acquired": "2025-02-01"}, "100% special allowance"),
    ({"placed_in_service": "2024-01-01"}, "give the convention"),
    ({"acquired": "2017-01-01", "placed_in_service": "2025-01-05"}, "before September 28, 2017"),
])
def test_gaps_are_refused_not_guessed(kb, asset, message):
    a = {"description": "x", "property_class": "5", "cost": 1000, "placed_in_service": "2025-03-01", **asset}
    with pytest.raises(ValueError, match=message):
        prep(kb, [a])


def test_2026_waits_for_the_2026_publication(kb):
    with pytest.raises(ValueError, match="TODO 12.19"):
        prep(kb, [{"description": "x", "property_class": "5", "cost": 1, "placed_in_service": "2026-01-02"}], year=2026)
    r = evaluate(kb.registry, 2026, {"filing_status": "single", "form_4562_depreciation": True}, ["total_tax"])
    assert "fed.ind.guard.depreciation_2026" in {g["rule"] for g in r.guards_fired}


def test_part_i_limits(kb):
    def v(facts, year=2025):
        return evaluate(kb.registry, year, {"filing_status": "single", "wages": 0, **facts},
                        ["form_4562_line12", "form_4562_line13"]).values
    # phase-out: 4,100,000 of section 179 property cuts the 2,500,000 limit by 100,000
    assert v({"f4562_line2": 4100000, "f4562_line8": 2450000, "f4562_business_income": 9000000})["form_4562_line12"] == 2400000
    # married filing separately: half of the limit (2024: 1,220,000)
    r = evaluate(kb.registry, 2024, {"filing_status": "mfs", "wages": 0, "f4562_line8": 700000,
                                     "f4562_business_income": 900000}, ["form_4562_line12"])
    assert r.values["form_4562_line12"] == 610000
    # a prior-year carryover limited by business income (wages count) carries on
    out = v({"f4562_line10": 5000, "f4562_business_income": 1000, "wages": 2000})
    assert (out["form_4562_line12"], out["form_4562_line13"]) == (3000, 2000)
    # this year's election cut by the business income limit abstains (basis effect not settled)
    r = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 0, "f4562_line8": 5000,
                                     "f4562_business_income": 1000}, ["form_4562_line12"])
    assert "form_4562_line12" in r.abstained


def test_pipeline_sets_schedule_c_profit_and_flags_a_stated_conflict(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 0},
            "assets": [{"description": "desk", "property_class": "7", "cost": 5000, "placed_in_service": "2025-02-01",
                        "acquired": "2025-01-10"}],
            "depreciation": {"profit_before_depreciation": 20000}}
    wp = resolve(case, kb)
    assert Decimal(str(wp.facts["provided"]["schedule_c_net_profit"]["value"])) == Decimal("17571.30")
    case["facts"]["schedule_c_net_profit"] = 20000
    wp = resolve(case, kb)
    assert "assets-and-schedule-c" in {c["id"] for c in wp.conflicts}


def sold(kb, asset, year):
    r = prep(kb, [asset], year=year)
    return r["rows"][0], r["sales"]


def test_mid_month_disposition_matches_pub_946(kb):
    """Pub. 946 (2025): residential rental placed in service July 2, 2023, sold March 2, 2025: $757.50."""
    row, sales = sold(kb, {"description": "rental", "property_class": "27.5", "cost": 100000,
                           "placed_in_service": "2023-07-02", "disposed": {"date": "2025-03-02",
                           "gross_sales_price": 120000, "net_investment_income": True}}, 2025)
    assert row["depreciation"] == Decimal("757.50") and row["allowable_before"] == 1667 + 3636
    assert sales == [{"description": "rental", "property_type": "1250", "macrs_real_property": True,
                      "date_acquired": "2023-07-02", "date_sold": "2025-03-02", "gross_sales_price": 120000,
                      "cost": Decimal("100000.00"), "depreciation": Decimal("6060.50"), "net_investment_income": True}]


def test_half_year_and_mid_quarter_dispositions(kb):
    base = {"description": "m", "property_class": "5", "cost": 20000, "special_allowance_percent": 0}
    disp = {"gross_sales_price": 12000, "net_investment_income": False}
    row, _ = sold(kb, {**base, "placed_in_service": "2022-11-15", "convention": "MQ4",
                       "disposed": {**disp, "date": "2024-05-10"}}, 2024)
    assert (row["depreciation"], row["allowable_before"]) == (Decimal("1710.00"), 1000 + 7600)  # 4,560 x 37.5%
    row, _ = sold(kb, {**base, "placed_in_service": "2022-03-01", "convention": "HY",
                       "disposed": {**disp, "date": "2024-12-01"}}, 2024)
    assert (row["depreciation"], row["allowable_before"]) == (Decimal("1920.00"), 4000 + 6400)  # 3,840 / 2
    row, _ = sold(kb, {**base, "placed_in_service": "2019-03-01", "convention": "HY",
                       "disposed": {**disp, "date": "2024-12-01"}}, 2024)
    assert row["depreciation"] == Decimal("1152.00")   # the last recovery year: the table already has the half year


def test_bonus_and_section_179_count_in_the_depreciation_to_date(kb):
    row, sales = sold(kb, {"description": "m", "property_class": "5", "cost": 20000, "section_179": 5000,
                           "placed_in_service": "2023-03-01", "convention": "HY", "special_allowance_percent": 80,
                           "disposed": {"date": "2025-06-30", "gross_sales_price": 9000, "expense_of_sale": 500,
                                        "net_investment_income": False, "prior_depreciation": 18000}}, 2025)
    # 15,000 x 80% = 12,000 allowance; 3,000 left: 600 in 2023, 960 in 2024; 2025: 576 / 2 = 288
    assert row["allowable_before"] == 5000 + 12000 + 600 + 960 and row["depreciation"] == Decimal("288.00")
    assert sales[0]["depreciation"] == 18288 and sales[0]["cost"] == 20500   # the stated prior amount is used


def test_pipeline_sends_a_disposed_asset_to_form_4797(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
                  "assets": [{"description": "machine", "property_class": "7", "cost": 10000,
                              "placed_in_service": "2022-05-01", "convention": "HY", "special_allowance_percent": 0,
                              "disposed": {"date": "2025-08-01", "gross_sales_price": 6000,
                                           "net_investment_income": False}}],
                  "depreciation": {"profit_before_depreciation": 20000}}, kb)
    f = wp.facts["provided"]
    assert Decimal(str(f["form_4797_other_gains"]["value"])) == Decimal("2251.50")   # 6,000 - 3,748.50, all recapture
    assert Decimal(str(f["schedule_c_net_profit"]["value"])) == Decimal("19375.50")  # 20,000 - 624.50


def test_land_improvements_recapture_depreciation_over_straight_line(kb):
    a = {"description": "parking lot", "property_class": "15", "cost": 30000, "placed_in_service": "2021-04-01",
         "convention": "HY", "special_allowance_percent": 0,
         "disposed": {"date": "2025-06-01", "gross_sales_price": 28000, "net_investment_income": False}}
    with pytest.raises(ValueError, match="section_1245"):
        sold(kb, a, 2025)
    row, sales = sold(kb, {**a, "disposed": {**a["disposed"], "section_1245": False}}, 2025)
    # 150% DB: 1,500 + 2,850 + 2,565 + 2,310 + 2,079 / 2 = 10,264.50; Table A-8: 999 + 3 x 2,001 + 2,001 / 2 = 8,002.50
    assert row["depreciation_to_date"] == Decimal("10264.50") and sales[0]["additional_depreciation"] == 2262
    row, sales = sold(kb, {**a, "disposed": {**a["disposed"], "section_1245": True}}, 2025)
    assert sales[0]["property_type"] == "1245" and "additional_depreciation" not in sales[0]
