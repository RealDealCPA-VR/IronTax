"""Form 461, limitation on business losses (section 461(l)): Instructions for Form 461 (2024-2026) and the
Form 172 NOL Carryover with an Excess Business Loss Worksheet. Hand-worked from the form's lines."""
from decimal import Decimal

from irontax.engine import evaluate

T = ["f461_excess", "agi", "nol_carryover_next_year", "qualified_business_income"]
NONE = {"f461_line8": 0, "f461_nonbusiness_income": 0, "f461_nonbusiness_losses": 0}


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, targets)


def test_the_2026_instructions_example(kb):
    # "A single filer with $400,000 of business losses and $50,000 of business income in 2026": 400,000 - (50,000 +
    # 256,000) = 94,000 of excess business loss. Schedule 1 line 8p 94,000: AGI 600,000 - 400,000 + 50,000 + 94,000.
    facts = {"filing_status": "single", "wages": 600000, "schedule_c_net_profit": -400000, "form_4797_other_gains": 50000,
             "f461_qbi_disallowed": 94000} | NONE
    r = run(kb, 2026, facts)
    assert r.values["f461_excess"] == 94000 and r.values["agi"] == 344000
    # The excess is an NOL carried to next year (worksheet line 3), and the disallowed Schedule C loss is not QBI.
    assert r.values["nol_carryover_next_year"] == 94000 and r.values["qualified_business_income"] == -306000


def test_capital_gains_and_losses_are_taken_out(kb):
    # 2025, joint: a 700,000 partnership business loss and a 20,000 investment capital gain. Line 9 -680,000; line 10
    # 20,000 (no business capital gain net income); line 14 -700,000; line 16 -700,000 + 626,000 = -74,000.
    r = run(kb, 2025, {"filing_status": "mfj", "wages": 900000, "k1_business_losses": 700000,
                       "k1_nonpassive_income": -700000, "capital_gain_or_loss": 20000, "f461_capital_gain_business": 0,
                       "f461_qbi_disallowed": 0} | NONE)
    assert r.values["f461_excess"] == 74000 and r.values["agi"] == 294000
    # A capital loss on line 3 is added back on line 11: line 9 -403,000, line 14 -400,000, line 16 -87,000.
    r = run(kb, 2025, {"filing_status": "single", "wages": 600000, "schedule_c_net_profit": -400000,
                       "capital_gain_or_loss": -3000, "f461_qbi_disallowed": 87000} | NONE)
    assert r.values["f461_excess"] == 87000 and r.values["agi"] == 284000
    r = run(kb, 2025, {"filing_status": "single", "wages": 600000, "schedule_c_net_profit": -400000,
                       "f461_line8": -50000, "f461_nonbusiness_income": 0, "f461_nonbusiness_losses": 0,
                       "f461_qbi_disallowed": 0}, ["f461_excess"])
    # Line 8, another business loss reported elsewhere on the return: line 14 -450,000, line 16 -137,000.
    assert r.values["f461_excess"] == 137000


def test_under_the_threshold_nothing_is_asked(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 600000, "schedule_c_net_profit": -300000})
    assert not r.missing and r.values["f461_excess"] == 0 and r.values["agi"] == 300000
    # Over the screen, Form 461's questions are asked.
    r = run(kb, 2025, {"filing_status": "single", "wages": 600000, "schedule_c_net_profit": -400000})
    assert "f461_nonbusiness_income" in r.missing


def test_california_and_the_amt_carryover_are_flagged(kb):
    facts = {"filing_status": "single", "wages": 600000, "schedule_c_net_profit": -400000, "f461_qbi_disallowed": 87000,
             "capital_gain_or_loss": -3000} | NONE
    r = run(kb, 2025, facts, ["ca_line17"])
    assert "FTB 3461" in r.abstained["ca_line17"]
    r = run(kb, 2025, facts, ["total_tax"])
    assert "fed.ind.guard.excess_business_loss_amt" in [g["rule"] for g in r.guards_fired]
    r = run(kb, 2025, facts | {"f461_qbi_disallowed": 90000}, ["qualified_business_income"])
    assert "from 0 to the excess business loss" in r.abstained["qualified_business_income"]
