"""Form 990-T line 9 for a trust over the threshold with a qualified business net loss carryforward (TODO 13.24):
Schedule C (Form 8995-A) nets the carryforward against the one business's QBI (its applicable percentage for a
specified service business) before Form 8995-A line 2, and what is left carries to next year. Worked by hand, 2025:
taxable income 230,000 (231,000 less the 1,000 specific deduction), threshold 197,300, phase-in 65.4%.
"""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
BASE = {"eo_org_type": "trust", "eo_ubti_trades": 231000, "eo_gross_income": 231000, "eo_trust_qbi": 200000,
        "eo_trust_w2_wages": 40000, "eo_trust_qbi_sstb": False}


def figure(**facts):
    v = resolve({"tax_year": 2025, "return": "990T", "facts": {**BASE, **facts}}, KB).calculation["values"]
    return (Decimal(str(v["eo_trust_199a_figured"])), Decimal(str(v["eo_trust_qbi_loss_carryforward_next_year"])))


def test_carryforward_netted_against_the_business():
    # Adjusted QBI 150,000: line 3 30,000, line 10 20,000 (50% of wages), line 12 30,000 - 10,000 x 65.4% = 23,460.
    assert figure(eo_trust_qbi_loss_carryforward=50000) == (Decimal("23460"), 0)
    # A carryforward larger than the QBI: no deduction, 50,000 carried.
    assert figure(eo_trust_qbi_loss_carryforward=250000) == (0, Decimal("50000"))


def test_specified_service_business_nets_its_applicable_share():
    # 34.6% of 200,000 = 69,200, less 20,000 = 49,200: line 3 9,840; wages 13,840, line 10 6,920;
    # line 12 = 9,840 - 2,920 x 65.4% = 7,930.32.
    assert figure(eo_trust_qbi_sstb=True, eo_trust_qbi_loss_carryforward=20000) == (Decimal("7930.32"), 0)
    # 69,200 against 100,000: 30,800 carried.
    assert figure(eo_trust_qbi_sstb=True, eo_trust_qbi_loss_carryforward=100000) == (0, Decimal("30800"))
