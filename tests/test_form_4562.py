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
    ({"disposed": "2025-05-01"}, "disposition"),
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
