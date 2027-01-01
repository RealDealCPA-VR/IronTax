"""QBI from a Schedule K-1 whose box 1 loss both basis (section 704(d)) and the at-risk rules (section 465, Form 6198)
limit (TODO 13.16): Regulations section 1.199A-3(b)(1)(iv). Form 6198 takes the loss basis allows; each limit uses
its carried losses oldest first by the QBI Loss Tracking Worksheet, and earlier losses basis frees keep their year
among the at-risk carryover's. Worked by hand, 2025, single, wages 60,000, standard deduction 15,750; K-1 "active"
gives 20,000 of nonpassive QBI.
"""
from irontax.carryforward import roll_forward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
ACTIVE = {"partnership": "active", "beginning_basis": 0, "material_participation": True, "trading_business": False,
          "all_at_risk": True, "box1": 20000, "qbi": {"amount": 20000}}


def case(k1):
    base = {"partnership": "both", "material_participation": True, "trading_business": False, "all_at_risk": False}
    return {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [{**base, **k1}, dict(ACTIVE)]}


def run(c):
    calc = resolve(c, KB).calculation
    assert not calc["missing_facts"] and not calc["abstained"], (calc["missing_facts"], calc["abstained"])
    return calc["values"]


def rows(k, key):
    return [(r["year"], r["amount"], r["qbi"]) for r in k[key]]


def test_basis_then_the_at_risk_rules():
    # Basis 6,000 + 4,000 of new nonrecourse liabilities = 10,000 against a 15,000 box 1 loss (QBI -12,000): basis
    # allows 10,000, QBI -8,000; 5,000 suspended (QBI 4,000). At risk (Form 6198 line 10b) 6,000: line 21 -6,000, QBI
    # -8,000 x 6,000 / 10,000 = -4,800; 4,000 carries (QBI 3,200). QBI 15,200 x 20% = 3,040. AGI 74,000 (taxable
    # income 58,250, 20% 11,650).
    c = case({"beginning_basis": 6000, "liabilities_begin": 0, "liabilities_end": 4000,
              "at_risk": {"nonrecourse_begin": 0, "nonrecourse_end": 4000}, "box1": -15000, "qbi": {"amount": -12000}})
    v = run(c)
    assert v["agi"] == 74000 and v["qbi_deduction_line"] == 3040
    nxt = {k["partnership"]: k for k in roll_forward(c, KB)["next_year"]["partnership_k1s"]}
    assert nxt["both"]["prior_suspended"] == {"ordinary": 5000}
    assert rows(nxt["both"], "prior_suspended_qbi") == [(2025, 5000, 4000)]
    assert nxt["both"]["prior_at_risk"] == 4000 and rows(nxt["both"], "prior_at_risk_qbi") == [(2025, 4000, 3200)]


def test_losses_basis_frees_join_the_at_risk_carryover():
    # Basis 3,000; box 1 -2,000 (QBI -2,000), 5,000 suspended by basis from 2024 (QBI 4,000) and a 4,000 at-risk
    # carryover from 2023 (QBI 3,200). Basis allows 3,000, all from 2024 (QBI 2,400). Form 6198: line 1 -3,000 -
    # 4,000 = -7,000, at risk 3,000, so 3,000 allowed, oldest first: 3,000 of 2023's (QBI 2,400) on Form 8995 line 3.
    # QBI 17,600 x 20% = 3,520. AGI 77,000.
    c = case({"beginning_basis": 3000, "at_risk": {"nonrecourse_begin": 0, "nonrecourse_end": 0}, "box1": -2000,
              "qbi": {"amount": -2000}, "prior_suspended": {"ordinary": 5000},
              "prior_suspended_qbi": [{"year": 2024, "amount": 5000, "qbi": 4000}], "prior_at_risk": 4000,
              "prior_at_risk_qbi": [{"year": 2023, "amount": 4000, "qbi": 3200}]})
    v = run(c)
    assert v["agi"] == 77000 and v["qbi_deduction_line"] == 3520
    nxt = {k["partnership"]: k for k in roll_forward(c, KB)["next_year"]["partnership_k1s"]}
    assert nxt["both"]["prior_suspended"] == {"ordinary": 4000}
    assert rows(nxt["both"], "prior_suspended_qbi") == [(2024, 2000, 1600), (2025, 2000, 2000)]
    assert nxt["both"]["prior_at_risk"] == 4000
    assert rows(nxt["both"], "prior_at_risk_qbi") == [(2023, 1000, 800), (2024, 3000, 2400)]


def test_box_1_income_with_both_carryovers():
    # Basis 0 + box 1 income 3,000 (QBI 3,000) frees 3,000 of 5,000 suspended by basis in 2024 (QBI 4,000): 2,400 of
    # QBI. Form 6198: line 1 0 - 2,000 (the 2023 at-risk carryover, QBI 2,000) = -2,000, nothing at risk, so line 21 is
    # 0 and 2,000 carries: of the 5,000 of losses 3,000 are allowed (the income absorbs them), oldest first: 2023's
    # 2,000 and 1,000 of 2024's (QBI 800). Form 8995 line 3 -2,800: QBI 23,000 - 2,800 = 20,200 x 20% = 4,040. AGI
    # 80,000 (taxable income 64,250).
    c = case({"beginning_basis": 0, "at_risk": {"nonrecourse_begin": 0, "nonrecourse_end": 0}, "box1": 3000,
              "qbi": {"amount": 3000}, "prior_suspended": {"ordinary": 5000},
              "prior_suspended_qbi": [{"year": 2024, "amount": 5000, "qbi": 4000}], "prior_at_risk": 2000,
              "prior_at_risk_qbi": [{"year": 2023, "amount": 2000, "qbi": 2000}]})
    v = run(c)
    assert v["agi"] == 80000 and v["qbi_deduction_line"] == 4040
    nxt = {k["partnership"]: k for k in roll_forward(c, KB)["next_year"]["partnership_k1s"]}
    assert nxt["both"]["prior_suspended"] == {"ordinary": 2000}
    assert rows(nxt["both"], "prior_suspended_qbi") == [(2024, 2000, 1600)]
    assert nxt["both"]["prior_at_risk"] == 2000 and rows(nxt["both"], "prior_at_risk_qbi") == [(2024, 2000, 1600)]
