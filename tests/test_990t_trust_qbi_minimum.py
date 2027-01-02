"""The 2026 minimum QBI deduction on a trust's Form 990-T (TODO 13.24): Form 8995 line 16 is $400 "if your active
qualified business income is at least $1,000", active meaning a business in which the taxpayer materially participates
(section 469(h)), and line 17, the greater of lines 15 and 16, goes on "Form 990-T, line 9" (Instructions for Form 8995,
2026). Worked by hand: a trust with 1,500 of unrelated business income, all QBI; line 7 1,500 less the 1,000 specific
deduction leaves 500; line 15 is the smaller of 20% of 1,500 (300) and 20% of 500 (100): 100.
"""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
FACTS = {"eo_org_type": "trust", "eo_ubti_trades": 1500, "eo_gross_income": 1500, "eo_trust_qbi": 1500}


def figure(year=2026, **facts):
    return resolve({"tax_year": year, "return": "990T", "facts": {**FACTS, **facts}}, KB).calculation


def test_active_qbi_of_1000_gives_400():
    c = figure(eo_trust_qbi_active_income=1500)
    assert Decimal(str(c["values"]["eo_trust_199a_figured"])) == 400


def test_passive_qbi_keeps_the_figured_deduction():
    c = figure(eo_trust_qbi_active_income=0)
    assert Decimal(str(c["values"]["eo_trust_199a_figured"])) == 100


def test_active_qbi_is_asked():
    c = figure()
    assert "eo_trust_qbi_active_income" in [m if isinstance(m, str) else m.get("name") for m in c["missing_facts"]]


def test_no_minimum_in_2025():
    c = figure(year=2025)
    assert Decimal(str(c["values"]["eo_trust_199a_figured"])) == 100


def test_several_businesses_combined_zero_qbi_still_gets_minimum():
    # Above threshold (250,000 > 201,750): active business +1,500 and passive business -1,500 net to 0 on
    # Form 8995-A Schedule C, so line 39 is 0, but aggregate active QBI is 1,500 >= 1,000 -> line 40 = 400.
    c = figure(
        eo_ubti_trades=250000,
        eo_gross_income=250000,
        eo_trust_qbi=0,
        eo_trust_qbi_several_businesses=True,
        eo_trust_qbi_business_count=2,
        eo_trust_qbi_b1_income=1500,
        eo_trust_qbi_b1_w2_wages=0,
        eo_trust_qbi_b1_ubia=0,
        eo_trust_qbi_b1_sstb=False,
        eo_trust_qbi_b2_income=-1500,
        eo_trust_qbi_b2_w2_wages=0,
        eo_trust_qbi_b2_ubia=0,
        eo_trust_qbi_b2_sstb=False,
        eo_trust_qbi_active_income=1500,
    )
    assert Decimal(str(c["values"]["eo_trust_199a_figured"])) == 400


def test_several_businesses_combined_zero_qbi_asks_active_income():
    c = figure(
        eo_ubti_trades=250000,
        eo_gross_income=250000,
        eo_trust_qbi=0,
        eo_trust_qbi_several_businesses=True,
        eo_trust_qbi_business_count=2,
        eo_trust_qbi_b1_income=1500,
        eo_trust_qbi_b1_w2_wages=0,
        eo_trust_qbi_b1_ubia=0,
        eo_trust_qbi_b1_sstb=False,
        eo_trust_qbi_b2_income=-1500,
        eo_trust_qbi_b2_w2_wages=0,
        eo_trust_qbi_b2_ubia=0,
        eo_trust_qbi_b2_sstb=False,
    )
    assert "eo_trust_qbi_active_income" in [m if isinstance(m, str) else m.get("name") for m in c["missing_facts"]]


def test_below_threshold_supplied_active_income_when_net_qbi_under_1000():
    # Below threshold: +1,500 active and -1,000 passive -> net QBI 500 (line 15 = 100), active QBI 1,500 -> 400.
    c = figure(eo_trust_qbi=500, eo_trust_qbi_active_income=1500)
    assert Decimal(str(c["values"]["eo_trust_199a_figured"])) == 400
    # Combined net QBI 0 (+1,500 active, -1,500 passive) with active QBI explicitly supplied -> 400.
    c0 = figure(eo_trust_qbi=0, eo_trust_qbi_active_income=1500)
    assert Decimal(str(c0["values"]["eo_trust_199a_figured"])) == 400
    # Below threshold, single business net QBI 500 without active QBI supplied -> stays 100 (does not ask).
    c_no_ask = figure(eo_trust_qbi=500)
    assert Decimal(str(c_no_ask["values"]["eo_trust_199a_figured"])) == 100
    assert not c_no_ask["missing_facts"]

