"""QBI from a Schedule K-1 whose losses basis limits (TODO 13.16): Regulations section 1.199A-3(b)(1)(iv). The losses
allowed come first from those suspended in earlier years, oldest first by the QBI Loss Tracking Worksheet (their QBI
part on Form 8995 line 3); the rest is the year's loss, whose QBI counts in proportion. Worked by hand, 2025, single,
wages 60,000, standard deduction 15,750.
"""
from irontax.carryforward import roll_forward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
ACTIVE = {"partnership": "active", "beginning_basis": 0, "material_participation": True, "trading_business": False,
          "all_at_risk": True, "box1": 20000, "qbi": {"amount": 20000}}


def run(case):
    c = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000}, **case}, KB).calculation
    assert not c["missing_facts"] and not c["abstained"], (c["missing_facts"], c["abstained"])
    return c["values"]


def test_a_partnership_loss_half_allowed_by_basis():
    # Basis 5,000, box 1 -10,000 (QBI -10,000): 5,000 allowed, so QBI -5,000; with the other K-1's 20,000, QBI is
    # 15,000 x 20% = 3,000. AGI 60,000 + 20,000 - 5,000 = 75,000 (taxable income 59,250; 20% 11,850). Carried: 5,000
    # of ordinary loss, QBI 5,000 (2025).
    case = {"partnership_k1s": [{"partnership": "loss", "beginning_basis": 5000, "material_participation": True,
                                 "trading_business": False, "all_at_risk": True, "box1": -10000,
                                 "qbi": {"amount": -10000}}, dict(ACTIVE)]}
    v = run(case)
    assert v["agi"] == 75000 and v["qbi_deduction_line"] == 3000
    nxt = {k["partnership"]: k for k in roll_forward({"tax_year": 2025, "facts": {"filing_status": "single",
                                                                                   "wages": 60000}, **case},
                                                     KB)["next_year"]["partnership_k1s"]}
    assert nxt["loss"]["prior_suspended"] == {"ordinary": 5000}
    assert [(r["year"], r["amount"], r["qbi"]) for r in nxt["loss"]["prior_suspended_qbi"]] == [(2025, 5000, 5000)]


def test_a_suspended_partnership_loss_allowed():
    # Basis 0, box 1 8,000 (QBI 8,000), 5,000 suspended from 2023 (QBI 5,000): basis 8,000 allows it all. Form 8995
    # line 3 -5,000, QBI 3,000 x 20% = 600. AGI 60,000 + 8,000 - 5,000 = 63,000.
    v = run({"partnership_k1s": [{"partnership": "P", "beginning_basis": 0, "material_participation": True,
                                  "trading_business": False, "all_at_risk": True, "box1": 8000,
                                  "qbi": {"amount": 8000}, "prior_suspended": {"ordinary": 5000},
                                  "prior_suspended_qbi": [{"year": 2023, "amount": 5000, "qbi": 5000}]}]})
    assert v["agi"] == 63000 and v["qbi_deduction_line"] == 600


def test_an_s_corporation_loss_with_a_suspended_loss():
    # Stock basis 0 plus a 3,000 contribution; box 1 -4,000 (QBI -4,000) and 2,000 suspended from 2022 (QBI 1,000).
    # Form 7203: 3,000 of the 6,000 allowed; oldest first, the 2,000 suspended (QBI 1,000, Form 8995 line 3) and 1,000
    # of this year's loss: QBI -4,000 x 1,000 / 4,000 = -1,000. With the partnership's 20,000: 20,000 - 1,000 - 1,000 =
    # 18,000 x 20% = 3,600. AGI 60,000 + 20,000 - 3,000 = 77,000.
    v = run({"partnership_k1s": [dict(ACTIVE)],
             "s_corporation_k1s": [{"corporation": "S", "beginning_stock_basis": 0, "contributions": 3000,
                                    "material_participation": True, "trading_business": False, "all_at_risk": True,
                                    "box1": -4000, "qbi": {"amount": -4000}, "prior_suspended": {"ordinary": 2000},
                                    "prior_suspended_qbi": [{"year": 2022, "amount": 2000, "qbi": 1000}]}]})
    assert v["agi"] == 77000 and v["qbi_deduction_line"] == 3600
