"""QBI from a Schedule K-1 whose box 1 loss the at-risk rules limit (Form 6198; TODO 13.16): Regulations section
1.199A-3(b)(1)(iv). The losses allowed come first from the at-risk carryover, oldest first by the QBI Loss Tracking
Worksheet (their QBI part on Form 8995 line 3); the rest of the year's QBI loss counts in proportion. Worked by hand,
2025, single, wages 60,000, standard deduction 15,750.
"""
from irontax.carryforward import roll_forward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
ACTIVE = {"partnership": "active", "beginning_basis": 0, "material_participation": True, "trading_business": False,
          "all_at_risk": True, "box1": 20000, "qbi": {"amount": 20000}}


def case(k1s):
    return {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000}, "partnership_k1s": k1s}


def run(c):
    calc = resolve(c, KB).calculation
    assert not calc["missing_facts"] and not calc["abstained"], (calc["missing_facts"], calc["abstained"])
    return calc["values"]


def test_a_loss_the_at_risk_rules_limit():
    # Basis 10,000 + 8,000 of nonrecourse liabilities = 18,000, so basis allows the 15,000 loss; at risk (Form 6198
    # line 10b) is 10,000, so line 21 is -10,000 and 5,000 carries. QBI -15,000 x 10,000 / 15,000 = -10,000; with
    # 20,000 from the other K-1, 10,000 x 20% = 2,000. AGI 60,000 + 20,000 - 10,000 = 70,000 (taxable income 54,250).
    c = case([{"partnership": "risk", "beginning_basis": 10000, "material_participation": True,
               "trading_business": False, "all_at_risk": False, "liabilities_begin": 0, "liabilities_end": 8000,
               "at_risk": {"nonrecourse_begin": 0, "nonrecourse_end": 8000}, "box1": -15000,
               "qbi": {"amount": -15000}}, dict(ACTIVE)])
    v = run(c)
    assert v["agi"] == 70000 and v["qbi_deduction_line"] == 2000
    nxt = {k["partnership"]: k for k in roll_forward(c, KB)["next_year"]["partnership_k1s"]}
    assert nxt["risk"]["prior_at_risk"] == 5000
    assert [(r["year"], r["amount"], r["qbi"]) for r in nxt["risk"]["prior_at_risk_qbi"]] == [(2025, 5000, 5000)]


def test_an_at_risk_carryover_allowed():
    # Box 1 6,000 (QBI 6,000) and a 4,000 at-risk carryover from 2023 (QBI 4,000): line 1 is 2,000, nothing
    # disallowed. Form 8995 line 3 -4,000, QBI 2,000 x 20% = 400. AGI 62,000.
    v = run(case([{"partnership": "P", "beginning_basis": 10000, "material_participation": True,
                   "trading_business": False, "all_at_risk": False,
                   "at_risk": {"nonrecourse_begin": 0, "nonrecourse_end": 0}, "box1": 6000, "qbi": {"amount": 6000},
                   "prior_at_risk": 4000, "prior_at_risk_qbi": [{"year": 2023, "amount": 4000, "qbi": 4000}]}]))
    assert v["agi"] == 62000 and v["qbi_deduction_line"] == 400
