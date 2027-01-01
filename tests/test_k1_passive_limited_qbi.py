"""QBI from a passive Schedule K-1 whose box 1 loss basis or the at-risk rules limit first (TODO 13.16): Regulations
section 1.199A-3(b)(1)(iv). The loss basis or the at-risk rules allow goes on to Form 8582; this year's part is QBI in
proportion to what Form 8582 allows, and earlier losses they free keep their QBI Loss Tracking Worksheet year, used
first (their QBI part on Form 8995 line 3). Worked by hand, 2025, single, wages 60,000, standard deduction 15,750;
K-1 "rent" gives 4,000 of passive rental real estate income and K-1 "active" 20,000 of nonpassive QBI.
"""
from irontax.carryforward import roll_forward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
RENT = {"partnership": "rent", "beginning_basis": 0, "material_participation": False, "trading_business": False,
        "all_at_risk": True, "box2": 4000, "active_participation": True}
ACTIVE = {"partnership": "active", "beginning_basis": 0, "material_participation": True, "trading_business": False,
          "all_at_risk": True, "box1": 20000, "qbi": {"amount": 20000}}


def k1(**kw):
    base = {"partnership": "loss", "material_participation": False, "trading_business": False, "all_at_risk": True}
    base.update(kw)
    return base


def case(loss):
    return {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [loss, dict(RENT), dict(ACTIVE)]}


def run(c):
    calc = resolve(c, KB).calculation
    assert not calc["missing_facts"] and not calc["abstained"], (calc["missing_facts"], calc["abstained"])
    return calc["values"]


def rows(k, key):
    return [(r["year"], r["amount"], r["qbi"]) for r in k[key]]


def test_basis_then_form_8582():
    # Basis 6,000 against a 10,000 box 1 loss (QBI -8,000): 6,000 allowed, QBI -8,000 x 6,000 / 10,000 = -4,800;
    # 4,000 suspended by basis (QBI 3,200). Form 8582: the 6,000 loss against 4,000 of rental income, 4,000 allowed:
    # QBI -4,800 x 4,000 / 6,000 = -3,200. QBI 20,000 - 3,200 = 16,800 x 20% = 3,360 (taxable income 80,000 - 15,750
    # = 64,250, 20% 12,850). 2,000 passive loss carries (QBI 1,600).
    c = case(k1(beginning_basis=6000, box1=-10000, qbi={"amount": -8000}))
    v = run(c)
    assert v["agi"] == 80000 and v["qbi_deduction_line"] == 3360
    nxt = {k["partnership"]: k for k in roll_forward(c, KB)["next_year"]["partnership_k1s"]}
    assert nxt["loss"]["prior_suspended"] == {"ordinary": 4000}
    assert rows(nxt["loss"], "prior_suspended_qbi") == [(2025, 4000, 3200)]
    assert nxt["loss"]["prior_passive"] == {"ordinary": 2000}
    assert rows(nxt["loss"], "prior_passive_qbi") == [(2025, 2000, 1600)]


def test_a_loss_basis_frees_goes_through_form_8582_with_its_year():
    # Basis 1,000; box 1 -2,000 (QBI -2,000) and 4,000 suspended from 2023 (QBI 3,000): 1,000 allowed, oldest first,
    # all from 2023 (QBI 750); this year's loss stays suspended. Form 8582 allows the 1,000 against the rental income,
    # so Form 8995 line 3 is -750: QBI 19,250 x 20% = 3,850. AGI 83,000 (taxable income 67,250).
    c = case(k1(beginning_basis=1000, box1=-2000, qbi={"amount": -2000}, prior_suspended={"ordinary": 4000},
                prior_suspended_qbi=[{"year": 2023, "amount": 4000, "qbi": 3000}]))
    v = run(c)
    assert v["agi"] == 83000 and v["qbi_deduction_line"] == 3850
    nxt = {k["partnership"]: k for k in roll_forward(c, KB)["next_year"]["partnership_k1s"]}
    assert nxt["loss"]["prior_suspended"] == {"ordinary": 5000}
    assert rows(nxt["loss"], "prior_suspended_qbi") == [(2023, 3000, 2250), (2025, 2000, 2000)]
    assert "prior_passive" not in nxt["loss"]


def test_at_risk_then_form_8582():
    # Basis 10,000 + 8,000 of nonrecourse liabilities allows the 15,000 loss (QBI -12,000); at risk 10,000, so Form
    # 6198 allows 10,000 (QBI -8,000) and 5,000 carries (QBI 4,000). Form 8582 allows 4,000 of the 10,000: QBI -8,000 x
    # 4,000 / 10,000 = -3,200, so 16,800 x 20% = 3,360. AGI 80,000. 6,000 passive loss carries (QBI 4,800).
    c = case(k1(beginning_basis=10000, all_at_risk=False, liabilities_begin=0, liabilities_end=8000,
                at_risk={"nonrecourse_begin": 0, "nonrecourse_end": 8000}, box1=-15000, qbi={"amount": -12000}))
    v = run(c)
    assert v["agi"] == 80000 and v["qbi_deduction_line"] == 3360
    nxt = {k["partnership"]: k for k in roll_forward(c, KB)["next_year"]["partnership_k1s"]}
    assert nxt["loss"]["prior_at_risk"] == 5000 and rows(nxt["loss"], "prior_at_risk_qbi") == [(2025, 5000, 4000)]
    assert nxt["loss"]["prior_passive"] == {"ordinary": 6000}
    assert rows(nxt["loss"], "prior_passive_qbi") == [(2025, 6000, 4800)]


def test_box_1_income_absorbs_the_losses_basis_frees():
    # Basis 0 + box 1 income 3,000 (QBI 3,000) frees 3,000 of the 4,000 suspended in 2023 (QBI 2,000): the activity
    # nets to zero, so Form 8582 has no loss and the freed part, QBI 3,000 x 2,000 / 4,000 = 1,500, is on Form 8995
    # line 3. QBI 20,000 + 3,000 - 1,500 = 21,500 x 20% = 4,300. AGI 84,000 (taxable income 68,250, 20% 13,650).
    c = case(k1(beginning_basis=0, box1=3000, qbi={"amount": 3000}, prior_suspended={"ordinary": 4000},
                prior_suspended_qbi=[{"year": 2023, "amount": 4000, "qbi": 2000}]))
    v = run(c)
    assert v["agi"] == 84000 and v["qbi_deduction_line"] == 4300
    nxt = {k["partnership"]: k for k in roll_forward(c, KB)["next_year"]["partnership_k1s"]}
    assert nxt["loss"]["prior_suspended"] == {"ordinary": 1000}
    assert rows(nxt["loss"], "prior_suspended_qbi") == [(2023, 1000, 500)]


def test_box_1_income_smaller_than_the_losses_freed():
    # Basis 2,000 + box 1 income 1,000 (QBI 1,000) frees 3,000 of 4,000 suspended (2022 1,500, QBI 1,500; 2023 2,500,
    # QBI 2,000), oldest first: 1,500 of 2022 (QBI 1,500) and 1,500 of 2023 (QBI 1,200). The income absorbs the oldest
    # 1,000 (QBI 1,000); the other 2,000 is the activity's Form 8582 loss, all allowed against the rental income (QBI
    # 500 + 1,200). Form 8995 line 3 -2,700: QBI 21,000 - 2,700 = 18,300 x 20% = 3,660. AGI 82,000 (taxable income
    # 66,250). 1,000 of 2023's loss stays suspended (QBI 800).
    c = case(k1(beginning_basis=2000, box1=1000, qbi={"amount": 1000}, prior_suspended={"ordinary": 4000},
                prior_suspended_qbi=[{"year": 2022, "amount": 1500, "qbi": 1500},
                                     {"year": 2023, "amount": 2500, "qbi": 2000}]))
    v = run(c)
    assert v["agi"] == 82000 and v["qbi_deduction_line"] == 3660
    nxt = {k["partnership"]: k for k in roll_forward(c, KB)["next_year"]["partnership_k1s"]}
    assert nxt["loss"]["prior_suspended"] == {"ordinary": 1000}
    assert rows(nxt["loss"], "prior_suspended_qbi") == [(2023, 1000, 800)]
    assert "prior_passive" not in nxt["loss"]
