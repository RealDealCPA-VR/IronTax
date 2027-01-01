"""Form 8995-A with several trades or businesses from a case's Schedules K-1 (TODO 12.5): one column for each K-1's
section 199A information, and the return's own Schedule C business as a further column that takes the rest of the
QBI (qbi_own_column). Expected amounts are worked by hand from Form 8995-A, its Schedule C (loss netting) and
Schedule A, 2025 single.
"""
from decimal import Decimal

from irontax.pipeline import resolve


def k1(name, amount, w2=0, ubia=0, sstb=False, **kw):
    return {"partnership": name, "beginning_basis": 500000, "material_participation": True,
            "trading_business": False, "all_at_risk": True, "box1": amount,
            "qbi": {"amount": amount, "w2_wages": w2, "ubia": ubia, "sstb": sstb}, **kw}


K1S = [k1("A", 100000, w2=40000), k1("B", -30000, w2=10000), k1("C", 50000, ubia=200000),
       k1("D", 20000, w2=2000, sstb=True)]


def calc(facts, k1s=K1S):
    return resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 300000, "ss_wages": 300000,
                                                **facts}, "partnership_k1s": k1s}).calculation


def test_four_k1s_fill_the_columns():
    # Taxable income before the deduction 424,250: past the phase-in range, so D (a specified service business) is
    # out. Schedule C: B's 30,000 loss is netted against A and C in proportion (100,000 : 50,000): A 80,000, C 40,000.
    # A: line 3 16,000, line 10 20,000 (50% of 40,000) -> 16,000. C: line 3 8,000, line 10 5,000 (2.5% of 200,000)
    # -> 5,000. B's adjusted QBI is zero, so its wages don't count. Line 16 21,000.
    c = calc({})
    assert not c["missing_facts"] and c["values"]["qbi_deduction_line"] == 21000


def test_the_returns_own_schedule_c_is_one_more_column():
    # Schedule C 60,000: SE tax 1,606.89 (Medicare only, wages are over the base), deductible part 803.45, so its
    # QBI is 59,196.55 (qualified business income 199,196.55 less the K-1s' 140,000). Line 4 209,196.55; B's loss:
    # A 85,659.42 (line 3 17,131.88 under line 10 20,000), C 42,829.71 (line 10 5,000), own 50,707.42 with no W-2
    # wages or UBIA (0). Line 16 22,131.88.
    c = calc({"schedule_c_net_profit": 60000, "qbi_w2_wages": 0, "qbi_ubia": 0, "qbi_is_sstb": False})
    assert Decimal(str(c["values"]["qbi_deduction_line"])) == Decimal("22131.88")
    # Its SSTB status is the single-business fact, asked by name.
    c = calc({"schedule_c_net_profit": 60000})
    assert "qbi_is_sstb" in c["missing_facts"]


def test_left_to_the_user():
    # A general partner's K-1 with self-employment earnings (box 14): the deductible part of SE tax reduces that
    # partnership's QBI, and how to divide it among the columns is not given, so each column's QBI is asked.
    c = calc({}, [k1("A", 100000, w2=40000, box14a=100000), k1("C", 50000, ubia=200000)])
    assert {"qbi_b1_income", "qbi_b2_income"} <= set(c["missing_facts"])
    # Rental QBI: rental real estate enterprises are trades or businesses of their own, so the columns are asked.
    c = calc({"rental_qbi": 10000}, K1S[:2])
    assert "qbi_b1_income" in c["missing_facts"]
    # Columns stated by the user are kept.
    c = calc({"qbi_business_count": 2, "qbi_b1_income": 150000, "qbi_b1_w2_wages": 40000, "qbi_b1_ubia": 0,
              "qbi_b1_sstb": False, "qbi_b2_income": -30000, "qbi_b2_w2_wages": 0, "qbi_b2_ubia": 0,
              "qbi_b2_sstb": False}, K1S[:3])
    # 120,000 after netting, 24,000 on line 3, line 10 20,000: 20,000.
    assert c["values"]["qbi_deduction_line"] == 20000
