"""The entity's credits (TODO 13.19): Form 1065 Schedule K line 15 and Form 1120-S Schedule K line 13, given as
"k1_credits" by Schedule K-1 code and split by share ("Report in box 15 of Schedule K-1 each partner's distributive
share", Instructions for Form 1065, line 15a; "each shareholder's pro rata share", Instructions for Form 1120-S, line
13a). Worked by hand: a credit that tax fully absorbs lowers each owner's tax by the owner's share.
"""
import pytest

from irontax import flowthrough
from irontax.knowledge import load_knowledge

KB = load_knowledge()
FLAGS = {"trading_business": False, "all_at_risk": True, "credits_from_passive_activity": False}


def partnership(**over):
    case = {"tax_year": 2025, "return": "1065", "id": "Coop LLC",
            "facts": {"pship_gross_receipts": 300000, "pship_cost_of_goods_sold": 100000, "pship_deductions": 50000},
            "owners": [{"name": "Ann", "share": 60, "general_partner": True,
                        "k1": {"beginning_basis": 100000, "material_participation": True, **FLAGS},
                        "case": {"facts": {"filing_status": "single"}}},
                       {"name": "Bob", "share": 40, "general_partner": True,
                        "k1": {"beginning_basis": 60000, "material_participation": True, **FLAGS},
                        "case": {"facts": {"filing_status": "single"}}}]}
    case.update(over)
    return case


def tax(r, n):
    return r["owners"][n]["work_product"].calculation["values"]["total_tax"]


def test_partnership_box15_credit_by_share():
    # Box 15 code P, 1,000: Ann 60% 600, Bob 40% 400 (Form 3800 Part III line 1a, nonpassive).
    base = flowthrough.simulate(partnership(), KB)
    r = flowthrough.simulate(partnership(k1_credits={"box15p": 1000}), KB)
    ann, bob = r["owners"]
    assert (ann["k1"]["box15p"], bob["k1"]["box15p"]) == (600, 400)
    assert tax(base, 0) - tax(r, 0) == 600 and tax(base, 1) - tax(r, 1) == 400


def test_s_corporation_box13_credit_pro_rata():
    def case(**over):
        c = {"tax_year": 2025, "return": "1120S", "entity_name": "Widget Inc",
             "facts": {"scorp_gross_receipts": 400000, "scorp_cost_of_goods_sold": 100000, "scorp_officer_compensation": 80000,
                       "scorp_deductions": 100000},
             "owners": [{"name": "Carol", "share": 75,
                         "k1": {"beginning_stock_basis": 50000, "material_participation": True, "officer_services": True,
                                "wages_from_corporation": 80000, **FLAGS},
                         "case": {"facts": {"filing_status": "single", "wages": 80000}}},
                        {"name": "Dan", "share": 25,
                         "k1": {"beginning_stock_basis": 20000, "material_participation": True, "officer_services": False, **FLAGS},
                         "case": {"facts": {"filing_status": "single"}}}]}
        c.update(over)
        return c
    # Box 13 code P, 800: Carol 600, Dan 200.
    base = flowthrough.simulate(case(), KB)
    r = flowthrough.simulate(case(k1_credits={"box13p": 800}), KB)
    carol, dan = r["owners"]
    assert (carol["k1"]["box13p"], dan["k1"]["box13p"]) == (600, 200)
    assert tax(base, 0) - tax(r, 0) == 600 and tax(base, 1) - tax(r, 1) == 200


def test_refusals():
    with pytest.raises(ValueError, match="not box 15 codes"):
        flowthrough.simulate(partnership(k1_credits={"box13p": 100}), KB)
    with pytest.raises(ValueError, match="zero or more"):
        flowthrough.simulate(partnership(k1_credits={"box15p": -1}), KB)
