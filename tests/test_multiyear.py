"""Multiyear simulation: each year's case takes the state the year before leaves it."""
import json
from decimal import Decimal as D

import pytest

from irontax import multiyear
from irontax.bench import run_case
from irontax.cli import main
from irontax.knowledge import load_knowledge


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


F172 = {"f172_nonbusiness_capital_losses": 0, "f172_nonbusiness_capital_gains": 0, "f172_nonbusiness_deductions": 14600,
        "f172_nonbusiness_income": 2000, "f172_business_capital_losses": 0, "f172_business_capital_gains": 0,
        "amt_f172_nonbusiness_deductions": 0, "amt_f172_nonbusiness_income": 2000}
K1 = {"partnership": "Alpha LP", "material_participation": True, "trading_business": False, "all_at_risk": True}


def two_years():
    return {"years": [
        {"tax_year": 2024, "facts": {"filing_status": "single", "wages": 10000, "taxable_interest": 2000,
                                     "schedule_c_net_profit": -80000, **F172,
                                     "f172_nonbusiness_capital_gains": 12000},   # the land sale's 2024 gain
         "partnership_k1s": [{**K1, "box1": -30000, "beginning_basis": 10000}],
         "assets": [{"description": "truck", "property_class": "5", "cost": 30000, "placed_in_service": "2024-03-01",
                     "special_allowance": False}],
         "installment_sales": [{"description": "land", "property_type": "capital", "date_acquired": "2015-01-01",
                                "date_sold": "2024-06-01", "related_party": False, "selling_price": 100000,
                                "cost": 40000, "payments": 20000}]},
        {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 150000, "amt_atnold": 0},
         "partnership_k1s": [{**K1, "box1": 50000}],
         "installment_sales": [{"description": "land", "payments": 20000}]}]}


def test_two_years_carry_the_state(kb):
    # 2024 NOL: AGI 10,000 + 2,000 + 12,000 - 80,000 - 10,000 = -66,000; line 1 -80,600; line 9: 14,600 - (12,000
    # + 2,000) = 600; NOL 80,000 (the 90,000 of business losses less 10,000 of wages).
    r = multiyear.simulate_years(two_years(), kb)
    y1, y2 = r["years"]
    c2 = y2["case"]
    k1 = c2["partnership_k1s"][0]
    # The 2025 K-1 loss of 30,000 is limited to the 10,000 basis: 20,000 is suspended into 2025.
    assert (k1["beginning_basis"], k1["prior_suspended"]) == (0, {"ordinary": 20000})
    assert c2["facts"]["nol_carryover"] == D("80000.00")
    assert c2["assets"][0]["convention"] == "HY" and c2["installment_sales"][0]["prior_payments"] == 20000
    wp = y2["work_product"]
    # 2025 K-1: 50,000 of income less the 20,000 suspended loss now allowed.
    assert wp.facts["provided"]["k1_nonpassive_income"]["value"] == 30000
    # Total income 150,000 + 30,000 + 12,000 (the land, 60% of 20,000) - the 80,000 NOL, fully deducted.
    v = wp.calculation["values"]
    assert (v["total_income"], v["nol_deduction"], v["nol_carryover_next_year"]) == (112000, 80000, 0)


@pytest.mark.parametrize("change, message", [
    (lambda c: c["years"][1]["facts"].update(nol_carryover=1), "carries from 2024"),
    (lambda c: c["years"][1]["partnership_k1s"][0].update(beginning_basis=1), "beginning_basis carries"),
    (lambda c: c["years"][1].pop("partnership_k1s"), "give exactly one 2025 K-1"),
    (lambda c: c["years"][1].pop("installment_sales"), "installment sale 'land' carries"),
    (lambda c: c["years"][1].update(assets=[{"description": "truck", "placed_in_service": "2024-03-01", "cost": 1}]),
     "only to give its disposition"),
    (lambda c: c["years"][1].update(tax_year=2026), "consecutive"),
    (lambda c: c["years"][1].update({"return": "1120"}), "same return"),
])
def test_refused_by_name(kb, change, message):
    case = two_years()
    change(case)
    with pytest.raises(ValueError, match=message):
        multiyear.simulate_years(case, kb)


def test_a_carryover_not_figured_must_be_stated(kb):
    case = {"years": [{"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "nol_carryover": 90000,
                                                   "amt_atnold": 0, "schedule_d_short_term_transactions": -5000}},
                      {"tax_year": 2026, "facts": {"filing_status": "single", "wages": 100000, "amt_atnold": 0}}]}
    with pytest.raises(ValueError, match="state nol_carryover in the 2026 facts"):
        multiyear.simulate_years(case, kb)
    case["years"][1]["facts"]["nol_carryover"] = 20000
    r = multiyear.simulate_years(case, kb)
    assert r["years"][1]["case"]["facts"]["schedule_d_line6"] == D("2000.00")


def test_disposing_of_a_carried_asset(kb):
    case = two_years()
    case["years"][1]["assets"] = [{"description": "truck", "placed_in_service": "2024-03-01",
                                   "disposed": {"date": "2025-08-01", "gross_sales_price": 20000,
                                                "net_investment_income": False}}]
    r = multiyear.simulate_years(case, kb)
    assert r["years"][1]["finished"] == [{"kind": "asset", "description": "truck", "reason": "sold in 2025"}] or \
        any(f["description"] == "truck" for f in r["years"][1]["finished"])


def test_bench_runs_a_multiyear_case(kb):
    case = {"id": "t", **two_years(), "expect": {"years": {"2024": {"values": {"nol_generated": 80000}}}}}
    r = run_case(case, kb)
    assert r["ok"], r["checks"]


def test_cli_multiyear(tmp_path, capsys):
    path = tmp_path / "years.json"
    path.write_text(json.dumps(two_years()), encoding="utf-8")
    main(["multiyear", str(path), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert [y["tax_year"] for y in out["years"]] == [2024, 2025]
