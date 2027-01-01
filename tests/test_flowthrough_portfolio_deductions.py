"""Schedule K other deductions code L, deductions related to portfolio income (other) (TODO 13.19): Form 1065 line
13e and Form 1120-S line 12e (Instructions for Form 1065 and Form 1120-S, 2024-2026: "Enter any other deductions
related to portfolio income."), split by share into each owner's box 13 or box 12 code L. Worked by hand.
"""
from irontax import flowthrough
from irontax.knowledge import load_knowledge

KB = load_knowledge()
FLAGS = {"trading_business": False, "all_at_risk": True}


def test_partnership_code_l():
    # 5,000 of code L: Ann 60% 3,000, Bob 40% 2,000; box 1: 150,000 split 90,000 and 60,000.
    case = {"tax_year": 2025, "return": "1065", "id": "Fund LP",
            "facts": {"pship_gross_receipts": 300000, "pship_cost_of_goods_sold": 100000, "pship_deductions": 50000,
                      "pship_k_interest": 20000, "pship_k_portfolio_deductions": 5000},
            "owners": [{"name": "Ann", "share": 60, "general_partner": True,
                        "k1": {"beginning_basis": 100000, "material_participation": True, **FLAGS},
                        "case": {"facts": {"filing_status": "single"}}},
                       {"name": "Bob", "share": 40, "general_partner": True,
                        "k1": {"beginning_basis": 60000, "material_participation": True, **FLAGS},
                        "case": {"facts": {"filing_status": "single"}}}]}
    r = flowthrough.simulate(case, KB)
    assert r["entity"].calculation["values"]["pship_line23"] == 150000
    ann, bob = r["owners"]
    assert (ann["k1"]["box13l"], bob["k1"]["box13l"]) == (3000, 2000)
    assert (ann["k1"]["box5"], bob["k1"]["box5"]) == (12000, 8000)
    assert not ann["work_product"].calculation["missing_facts"]


def test_s_corporation_code_l():
    # 4,000 of code L: Carol 75% 3,000, Dan 25% 1,000.
    case = {"tax_year": 2025, "return": "1120S", "entity_name": "Widget Inc",
            "facts": {"scorp_gross_receipts": 400000, "scorp_cost_of_goods_sold": 100000, "scorp_officer_compensation": 80000,
                      "scorp_deductions": 100000, "scorp_k_interest": 10000, "scorp_k_portfolio_deductions": 4000},
            "owners": [{"name": "Carol", "share": 75,
                        "k1": {"beginning_stock_basis": 50000, "material_participation": True, "officer_services": True,
                               "wages_from_corporation": 80000, **FLAGS},
                        "case": {"facts": {"filing_status": "single", "wages": 80000}}},
                       {"name": "Dan", "share": 25,
                        "k1": {"beginning_stock_basis": 20000, "material_participation": True, "officer_services": False, **FLAGS},
                        "case": {"facts": {"filing_status": "single"}}}]}
    r = flowthrough.simulate(case, KB)
    carol, dan = r["owners"]
    assert (carol["k1"]["box12l"], dan["k1"]["box12l"]) == (3000, 1000)
    assert not dan["work_product"].calculation["missing_facts"]
