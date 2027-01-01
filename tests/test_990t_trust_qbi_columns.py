"""Form 990-T line 9 for a trust over the threshold with several trades or businesses (TODO 13.24): Form 8995-A
columns (up to four), the Schedule C (Form 8995-A) netting of losses and the prior-year carryforward, and each
column's W-2 wage and UBIA limit. Worked by hand, 2025: taxable income 230,000, threshold 197,300, phase-in 65.4%.
"""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
BASE = {"eo_org_type": "trust", "eo_ubti_trades": 231000, "eo_gross_income": 231000, "eo_trust_qbi": 200000,
        "eo_trust_qbi_several_businesses": True, "eo_trust_qbi_business_count": 3,
        "eo_trust_qbi_b1_income": 150000, "eo_trust_qbi_b1_w2_wages": 40000, "eo_trust_qbi_b1_sstb": False,
        "eo_trust_qbi_b2_income": -20000, "eo_trust_qbi_b2_w2_wages": 5000, "eo_trust_qbi_b2_sstb": False,
        "eo_trust_qbi_b3_income": 70000, "eo_trust_qbi_b3_ubia": 400000, "eo_trust_qbi_b3_sstb": False}


def figure(**facts):
    c = resolve({"tax_year": 2025, "return": "990T", "facts": {**BASE, **facts}}, KB).calculation
    v = c["values"]
    return c, (Decimal(str(v["eo_trust_199a_figured"])) if "eo_trust_199a_figured" in v else None,
               Decimal(str(v["eo_trust_qbi_loss_carryforward_next_year"])) if "eo_trust_qbi_loss_carryforward_next_year" in v else None)


def test_three_businesses():
    # B's 20,000 loss netted 150 : 70: A 136,363.64 (line 3 27,272.73, line 10 20,000, line 12 27,272.73 - 7,272.73 x
    # 65.4% = 22,516.36), C 63,636.36 (line 3 12,727.27, line 10 10,000 (2.5% of 400,000), line 12 10,943.64). Line 16
    # 33,460.00, under 20% of 230,000.
    assert figure()[1] == (Decimal("33460.00"), 0)
    # A 30,000 carryforward: 50,000 netted: A 115,909.09 (21,100.91), C 54,090.91 (10,283.09): 31,384.00.
    assert figure(eo_trust_qbi_loss_carryforward=30000)[1] == (Decimal("31384.00"), 0)
    # Losses larger than the income: nothing deducted, the rest carried.
    assert figure(eo_trust_qbi=-10000, eo_trust_qbi_b1_income=10000, eo_trust_qbi_b3_income=0)[1] == (0, Decimal("10000"))


def test_refusals():
    for facts in ({"eo_trust_qbi_b3_income": 60000}, {"eo_trust_qbi_business_count": 5}):
        c, _ = figure(**facts)
        assert "eo_trust_199a_figured" in c["abstained"] or any("eo_trust_199a" in k for k in c["abstained"]), facts
