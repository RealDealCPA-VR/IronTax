"""Schedule K other deductions codes AB and AE (TODO 13.19): the penalty on early withdrawal of savings (Form 1065 line
13e and Form 1120-S line 12e, code AB) and a partnership's deductions related to portfolio income (Form 1065 line 13e,
code AE), split by share into each owner's box 13 or box 12 (Instructions for Form 1065 and Form 1120-S, 2024-2026).
The owner deducts code AB on Schedule 1 line 18; code AE is deducted nowhere by an individual. Worked by hand.
"""
from irontax import flowthrough
from irontax.knowledge import load_knowledge

KB = load_knowledge()
FLAGS = {"trading_business": False, "all_at_risk": True}


def partnership(**k):
    return {"tax_year": 2025, "return": "1065", "id": "Fund LP",
            "facts": {"pship_gross_receipts": 300000, "pship_cost_of_goods_sold": 100000, "pship_deductions": 50000,
                      "pship_k_interest": 20000, **k},
            "owners": [{"name": "Ann", "share": 60, "general_partner": True,
                        "k1": {"beginning_basis": 100000, "material_participation": True, **FLAGS},
                        "case": {"facts": {"filing_status": "single"}}},
                       {"name": "Bob", "share": 40, "general_partner": True,
                        "k1": {"beginning_basis": 60000, "material_participation": True, **FLAGS},
                        "case": {"facts": {"filing_status": "single"}}}]}


def agi(r, n):
    return r["owners"][n]["work_product"].calculation["values"]["agi"]


def test_partnership_codes_ab_and_ae():
    # Code AB 1,000: Ann 600, Bob 400, each off AGI. Code AE 2,000: Ann 1,200, Bob 800, AGI unchanged.
    base = flowthrough.simulate(partnership(), KB)
    r = flowthrough.simulate(partnership(pship_k_early_withdrawal_penalty=1000, pship_k_portfolio_deductions_section_67=2000), KB)
    ann, bob = r["owners"]
    assert (ann["k1"]["box13ab"], bob["k1"]["box13ab"]) == (600, 400)
    assert (ann["k1"]["box13ae"], bob["k1"]["box13ae"]) == (1200, 800)
    assert agi(base, 0) - agi(r, 0) == 600 and agi(base, 1) - agi(r, 1) == 400


def test_s_corporation_code_ab():
    # Code AB 800: Carol 75% 600, Dan 25% 200 off AGI.
    def case(**k):
        return {"tax_year": 2025, "return": "1120S", "entity_name": "Widget Inc",
                "facts": {"scorp_gross_receipts": 400000, "scorp_cost_of_goods_sold": 100000, "scorp_officer_compensation": 80000,
                          "scorp_deductions": 100000, **k},
                "owners": [{"name": "Carol", "share": 75,
                            "k1": {"beginning_stock_basis": 50000, "material_participation": True, "officer_services": True,
                                   "wages_from_corporation": 80000, **FLAGS},
                            "case": {"facts": {"filing_status": "single", "wages": 80000}}},
                           {"name": "Dan", "share": 25,
                            "k1": {"beginning_stock_basis": 20000, "material_participation": True, "officer_services": False, **FLAGS},
                            "case": {"facts": {"filing_status": "single"}}}]}
    base = flowthrough.simulate(case(), KB)
    r = flowthrough.simulate(case(scorp_k_early_withdrawal_penalty=800), KB)
    carol, dan = r["owners"]
    assert (carol["k1"]["box12ab"], dan["k1"]["box12ab"]) == (600, 200)
    assert agi(base, 0) - agi(r, 0) == 600 and agi(base, 1) - agi(r, 1) == 200
