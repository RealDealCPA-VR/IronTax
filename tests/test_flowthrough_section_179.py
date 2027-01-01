"""The entity's section 179 deduction (TODO 13.19): Form 1065 Schedule K line 12 and Form 1120-S Schedule K line 11
(Instructions for Form 1065 and Form 1120-S, 2024-2026: figured on the entity's Form 4562 Part I and passed through),
split by share into each owner's K-1 box 12 (partnership) or box 11 (S corporation). Worked by hand.
"""
from irontax import flowthrough
from irontax.knowledge import load_knowledge

KB = load_knowledge()
FLAGS = {"trading_business": False, "all_at_risk": True}


def owner_case():
    return {"facts": {"filing_status": "single", "f4562_business_income": 200000}}


def test_partnership_line12_to_box12():
    # line 23: 300,000 - 100,000 - 50,000 = 150,000; section 179 30,000: Ann 60% 18,000, Bob 40% 12,000.
    case = {"tax_year": 2025, "return": "1065", "id": "Shop LLC",
            "facts": {"pship_gross_receipts": 300000, "pship_cost_of_goods_sold": 100000, "pship_deductions": 50000,
                      "pship_k_section_179": 30000},
            "owners": [{"name": "Ann", "share": 60, "general_partner": True,
                        "k1": {"beginning_basis": 100000, "material_participation": True, **FLAGS}, "case": owner_case()},
                       {"name": "Bob", "share": 40, "general_partner": True,
                        "k1": {"beginning_basis": 60000, "material_participation": True, **FLAGS}, "case": owner_case()}]}
    r = flowthrough.simulate(case, KB)
    assert r["entity"].calculation["values"]["pship_line23"] == 150000   # not reduced by the section 179 deduction
    ann, bob = r["owners"]
    assert (ann["k1"]["box12"], bob["k1"]["box12"]) == (18000, 12000)
    assert ann["k1"]["box1"] == 90000 and ann["k1"]["box14a"] == 90000
    v = ann["work_product"].calculation["values"]
    # Schedule E: 90,000 box 1 less the 18,000 section 179 deduction.
    assert v["total_income"] == 72000


def test_s_corporation_line11_to_box11():
    # line 21: 400,000 - 100,000 - 80,000 - 100,000 = 120,000; section 179 20,000: Carol 75% 15,000, Dan 25% 5,000.
    case = {"tax_year": 2025, "return": "1120S", "entity_name": "Widget Inc",
            "facts": {"scorp_gross_receipts": 400000, "scorp_cost_of_goods_sold": 100000, "scorp_officer_compensation": 80000,
                      "scorp_deductions": 100000, "scorp_k_section_179": 20000},
            "owners": [{"name": "Carol", "share": 75,
                        "k1": {"beginning_stock_basis": 50000, "material_participation": True, "officer_services": True,
                               "wages_from_corporation": 80000, **FLAGS}, "case": {"facts": {"filing_status": "single", "wages": 80000, "f4562_business_income": 200000}}},
                       {"name": "Dan", "share": 25,
                        "k1": {"beginning_stock_basis": 20000, "material_participation": True, "officer_services": False, **FLAGS},
                        "case": owner_case()}]}
    r = flowthrough.simulate(case, KB)
    carol, dan = r["owners"]
    assert (carol["k1"]["box11"], dan["k1"]["box11"]) == (15000, 5000)
    assert (carol["k1"]["box1"], dan["k1"]["box1"]) == (90000, 30000)
    assert dan["work_product"].calculation["values"]["total_income"] == 25000
