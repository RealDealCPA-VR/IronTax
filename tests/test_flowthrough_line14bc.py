"""Form 1065 Schedule K lines 14b and 14c (TODO 13.19): Instructions for Form 1065 (2024-2026): the partnership's
gross farming or fishing income and gross nonfarm income from self-employment; "each individual partner's
distributive share in box 14 of Schedule K-1 using code B" (code C for line 14c). Worked by hand.
"""
import pytest

from irontax import flowthrough
from irontax.knowledge import load_knowledge

KB = load_knowledge()
FLAGS = {"trading_business": False, "all_at_risk": True, "se_optional_method": False}


def partnership(bob_general=True, bob_type=None):
    bob = {"name": "Bob", "share": 40, "general_partner": bob_general,
           "k1": {"beginning_basis": 60000, "material_participation": True, **FLAGS},
           "case": {"facts": {"filing_status": "single", "farmer_or_fisherman_2210f": False}}}
    if bob_type:
        bob = {"name": "Bob Corp", "share": 40, "owner_type": bob_type, "k1": {"beginning_basis": 60000}}
    return {"tax_year": 2025, "return": "1065", "id": "Farm LLC",
            "facts": {"pship_gross_receipts": 300000, "pship_cost_of_goods_sold": 100000, "pship_deductions": 50000,
                      "pship_k_gross_farming": 20000, "pship_k_gross_nonfarm": 10000},
            "owners": [{"name": "Ann", "share": 60, "general_partner": True,
                        "k1": {"beginning_basis": 100000, "material_participation": True, **FLAGS},
                        "case": {"facts": {"filing_status": "single", "farmer_or_fisherman_2210f": False}}}, bob]}


def test_each_individual_partners_share():
    # 60% and 40% of 20,000 and 10,000: Ann codes B 12,000 and C 6,000; Bob 8,000 and 4,000.
    r = flowthrough.simulate(partnership(), KB)
    ann, bob = r["owners"]
    assert (ann["k1"]["box14b"], ann["k1"]["box14c"]) == (12000, 6000)
    assert (bob["k1"]["box14b"], bob["k1"]["box14c"]) == (8000, 4000)
    assert not ann["work_product"].calculation["missing_facts"]


def test_not_for_a_corporate_partner():
    r = flowthrough.simulate(partnership(bob_type="corporation"), KB)
    ann, corp = r["owners"]
    assert ann["k1"]["box14b"] == 12000 and "box14b" not in corp["k1"] and "box14c" not in corp["k1"]


def test_a_limited_partner_is_refused():
    with pytest.raises(ValueError, match="limited partner"):
        flowthrough.simulate(partnership(bob_general=False), KB)
