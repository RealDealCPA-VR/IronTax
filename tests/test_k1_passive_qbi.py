"""QBI from a Schedule K-1 whose passive loss Form 8582 limits (TODO 13.16): Regulations section 1.199A-3(b)(1)(iv).
Only the part of the year's loss allowed is QBI this year, in proportion; the prior passive losses allowed are QBI by
the QBI Loss Tracking Worksheet (Instructions for Form 8995), first-in, first-out. Worked by hand, 2025, single,
wages 60,000, standard deduction 15,750.
"""
from irontax.carryforward import roll_forward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def k1(**kw):
    base = {"partnership": "P", "beginning_basis": 20000, "material_participation": False, "trading_business": False,
            "all_at_risk": True}
    base.update(kw)
    return base


def run(k1s):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000}, "partnership_k1s": k1s}
    c = resolve(case, KB).calculation
    assert not c["missing_facts"] and not c["abstained"], (c["missing_facts"], c["abstained"])
    return case, c["values"]


def test_a_passive_loss_partly_allowed():
    # Passive K-1 "loss": box 1 -10,000 (QBI -10,000); passive rental real estate income 4,000 from "rent" (no QBI).
    # Form 8582 line 3 -6,000, so 4,000 of the loss is allowed: QBI -10,000 x 4,000 / 10,000 = -4,000. Nonpassive
    # K-1 "active": 20,000 of QBI. QBI 16,000 x 20% = 3,200; taxable income 60,000 + 20,000 + 4,000 - 4,000 - 15,750 =
    # 64,250 (20% is 12,850). The 6,000 unallowed carries with its QBI part, 6,000 (2025).
    k1s = [k1(partnership="loss", box1=-10000, qbi={"amount": -10000}),
           k1(partnership="rent", box2=4000, active_participation=True),
           k1(partnership="active", material_participation=True, box1=20000, qbi={"amount": 20000})]
    case, v = run(k1s)
    assert v["agi"] == 80000 and v["qbi_deduction_line"] == 3200
    nxt = {k["partnership"]: k for k in roll_forward(case, KB)["next_year"]["partnership_k1s"]}
    assert nxt["loss"]["prior_passive"] == {"ordinary": 6000}
    assert [(r["year"], r["amount"], r["qbi"]) for r in nxt["loss"]["prior_passive_qbi"]] == [(2025, 6000, 6000)]


def test_a_prior_passive_loss_all_allowed():
    # Box 1 9,000 (QBI 9,000) with a 6,000 prior loss (2021, all QBI): line 3 3,000, the prior loss allowed; Form 8995
    # line 3 -6,000, so QBI 3,000 x 20% = 600. AGI 63,000.
    case, v = run([k1(box1=9000, qbi={"amount": 9000}, prior_passive={"ordinary": 6000},
                      prior_passive_qbi=[{"year": 2021, "amount": 6000, "qbi": 6000}])])
    assert v["agi"] == 63000 and v["qbi_deduction_line"] == 600


def test_a_prior_passive_loss_partly_allowed():
    # Box 1 4,000 (QBI 4,000), prior 6,000 (2019 2,000 all QBI; 2021 4,000 all QBI): 4,000 allowed, oldest first
    # (2019's 2,000 and 2,000 of 2021's), so Form 8995 line 3 is -4,000 and QBI is 0. AGI 60,000. Carried: 2,000 of
    # 2021's loss.
    case, v = run([k1(box1=4000, qbi={"amount": 4000}, prior_passive={"ordinary": 6000},
                      prior_passive_qbi=[{"year": 2019, "amount": 2000, "qbi": 2000},
                                         {"year": 2021, "amount": 4000, "qbi": 4000}])])
    assert v["agi"] == 60000 and v["qbi_deduction_line"] == 0
    nxt = roll_forward(case, KB)["next_year"]["partnership_k1s"][0]
    assert nxt["prior_passive"] == {"ordinary": 2000}
    assert [(r["year"], r["amount"], r["qbi"]) for r in nxt["prior_passive_qbi"]] == [(2021, 2000, 2000)]
