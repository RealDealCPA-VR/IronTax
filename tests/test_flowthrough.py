"""Entity-level to owner-level flow-through: Form 1065 and Form 1120-S with each owner's K-1 and Form 1040."""
import json
from decimal import Decimal as D

import pytest

from irontax import flowthrough
from irontax.bench import run_case
from irontax.cli import main
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


OWNER_FLAGS = {"trading_business": False, "all_at_risk": True}


def partnership(**over):
    case = {"tax_year": 2025, "return": "1065", "id": "ABC LLC",
            "facts": {"pship_gross_receipts": 500000, "pship_cost_of_goods_sold": 200000, "pship_deductions": 100000,
                      "pship_k_interest": 3000, "pship_k_long_term": 10000},
            "owners": [{"name": "Ann", "share": 60, "general_partner": True, "guaranteed_payments_services": 40000,
                        "distributions": 50000,
                        "k1": {"beginning_basis": 100000, "material_participation": True, **OWNER_FLAGS},
                        "case": {"facts": {"filing_status": "single", "federal_withholding": 20000}}},
                       {"name": "Bob", "share": 40, "general_partner": False, "distributions": 20000,
                        "k1": {"beginning_basis": 60000, "material_participation": False, **OWNER_FLAGS},
                        "case": {"facts": {"filing_status": "single", "wages": 80000}}}]}
    case.update(over)
    return case


def s_corporation():
    return {"tax_year": 2026, "return": "1120S", "entity_name": "Widget Inc",
            "facts": {"scorp_gross_receipts": 400000, "scorp_cost_of_goods_sold": 100000, "scorp_officer_compensation": 80000,
                      "scorp_salaries": 50000, "scorp_deductions": 70000, "scorp_k_interest": 2000,
                      "scorp_k_distributions": 40000},
            "owners": [{"name": "Carol", "share": 75,
                        "k1": {"beginning_stock_basis": 50000, "material_participation": True, "officer_services": True,
                               "wages_from_corporation": 80000, **OWNER_FLAGS},
                        "case": {"facts": {"filing_status": "single", "wages": 80000}}},
                       {"name": "Dan", "share": 25,
                        "k1": {"beginning_stock_basis": 20000, "material_participation": False, "officer_services": False,
                               **OWNER_FLAGS},
                        "case": {"facts": {"filing_status": "single"}}}]}


def test_partnership_k1s_flow_to_each_partner(kb):
    r = flowthrough.simulate(partnership(), kb)
    assert r["entity"].calculation["values"]["pship_line23"] == 160000   # 300,000 - (40,000 + 100,000)
    ann, bob = r["owners"]
    assert (ann["k1"]["box1"], ann["k1"]["box4a"], ann["k1"]["box14a"], ann["k1"]["box19a"]) == (96000, 40000, 136000, 50000)
    assert "box14a" not in bob["k1"] and bob["k1"]["box1"] == 64000 and bob["k1"]["box9a"] == 4000
    a, b = (o["work_product"].calculation["values"] for o in r["owners"])
    assert a["total_income"] == 96000 + 40000 + 1800 + 6000 and a["se_tax"] > 0
    assert b["total_income"] == 80000 + 64000 + 1200 + 4000 and b.get("se_tax") is None
    assert "## Schedule K-1s to the owners" in flowthrough.render_markdown(r)


def test_s_corporation_pro_rata_shares_flow_to_each_shareholder(kb):
    r = flowthrough.simulate(s_corporation(), kb)
    assert r["entity"].calculation["values"]["scorp_line22"] == 100000
    carol, dan = r["owners"]
    assert (carol["k1"]["box1"], carol["k1"]["box4"], carol["k1"]["box16d"]) == (75000, 1500, 30000)
    assert (dan["k1"]["box1"], dan["k1"]["box4"], dan["k1"]["box16d"]) == (25000, 500, 10000)
    assert carol["k1"]["corporation"] == "Widget Inc"
    v = carol["work_product"].calculation["values"]
    assert v["total_income"] == 80000 + 75000 + 1500


def test_rounding_goes_to_the_largest_share():
    assert flowthrough.split(D(100), [D("33.33"), D("33.33"), D("33.34")]) == [D("33.33"), D("33.33"), D("33.34")]
    assert sum(flowthrough.split(D("1000.01"), [D(1), D(2), D(97)])) == D("1000.01")


@pytest.mark.parametrize("change, message", [
    (lambda c: c["owners"][1].update(share=30), "add up to 90"),
    (lambda c: c["owners"][1].pop("general_partner"), "general partner"),
    (lambda c: c["owners"][1].update(name="Ann"), "name of its own"),
    (lambda c: c["owners"][1].update(color="blue"), "unknown keys"),
    (lambda c: c["facts"].update(pship_guaranteed_payments=5), "on the owners"),
    (lambda c: c["owners"][0]["k1"].update(box1=5), "come from the entity"),
    (lambda c: c["owners"][0]["k1"].pop("beginning_basis"), "owner Ann: K-1 1"),
    (lambda c: c["owners"][0]["case"].update(tax_year=2024), "is for 2024"),
    (lambda c: c.update({"return": "1040"}), "partnership"),
])
def test_refused_by_name(kb, change, message):
    case = partnership()
    change(case)
    with pytest.raises(ValueError, match=message):
        flowthrough.simulate(case, kb)


def test_an_s_corporation_has_no_guaranteed_payments(kb):
    case = s_corporation()
    case["owners"][0]["guaranteed_payments_services"] = 1
    with pytest.raises(ValueError, match="for partnerships"):
        flowthrough.simulate(case, kb)


def test_missing_entity_facts_stop_before_the_owners(kb):
    case = partnership()
    case["facts"]["pship_has_other_items"] = True
    r = flowthrough.simulate(case, kb)
    assert [g["rule"] for g in r["entity"].calculation["guards_fired"]] == ["fed.pship.guard.other_items"]
    case = partnership()
    case["facts"]["pship_k_qualified_dividends"] = 5
    r = flowthrough.simulate(case, kb)
    assert r["missing"] == ["pship_line23", "pship_se_base"] and r["owners"] == []


def test_resolve_refuses_a_case_with_owners(kb):
    with pytest.raises(ValueError, match="simulate"):
        resolve(partnership(), kb)


def test_bench_runs_a_flowthrough_case(kb):
    case = {**partnership(), "expect": {"values": {"pship_line23": 160000},
                                        "owners": {"Ann": {"k1": {"box14a": 136000}, "values": {"total_income": 143800}},
                                                   "Bob": {"values": {"total_income": 149200}}}}}
    r = run_case(case, kb)
    assert r["ok"], r["checks"]


def test_cli_simulate(tmp_path, capsys):
    path = tmp_path / "case.json"
    path.write_text(json.dumps(partnership()), encoding="utf-8")
    code = main(["simulate", str(path), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert [o["name"] for o in out["owners"]] == ["Ann", "Bob"] and out["owners"][0]["k1"]["box14a"] == "136000.00"
    assert code in (0, 3)
