"""Qualified business income deduction (TODO 12.5): Form 8995, Form 8995-A Parts II-IV for one trade or business
above the threshold, the Schedule A (Form 8995-A) applicable percentage for a specified service business, the
2026 $75,000 / $150,000 phase-in range and the $400 minimum deduction (Pub. L. 119-21 §70105).

Expected amounts are worked by hand from the stored forms and instructions (irs-f8995-*, irs-f8995a-*,
irs-f8995aa-*, irs-i8995-*); the benchmark cases qbi-* carry the same derivations line by line.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

T = ("qbi_deduction_line", "taxable_income", "qbi_loss_carryforward_next_year",
     "reit_ptp_loss_carryforward_next_year")


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, list(targets))


def fired(r):
    return {g["rule"].rsplit(".", 1)[1] for g in r.guards_fired}


@pytest.mark.parametrize("year,facts,qbi,ti", [
    (2024, {"filing_status": "single", "wages": 40000, "ss_wages": 40000, "schedule_c_net_profit": 30000},
     "5576.11", "47704.45"),
    # Form 8995-A Part III phased-in reduction, W-2 wage limit
    (2025, {"filing_status": "single", "wages": 150000, "ss_wages": 150000, "schedule_c_net_profit": 80000,
            "qbi_is_sstb": False, "qbi_w2_wages": 10000, "qbi_ubia": 0}, "12478.20", "199082.34"),
    # specified service business inside the range: Schedule A applicable percentage 68.24252%
    (2025, {"filing_status": "mfj", "wages": 300000, "ss_wages": 300000, "schedule_c_net_profit": 160000,
            "qbi_is_sstb": True, "qbi_w2_wages": 20000, "qbi_ubia": 100000}, "16870.18", "409487.30"),
    # income limitation binds: qualified dividends come off line 11 before the 20%
    (2026, {"filing_status": "single", "schedule_c_net_profit": 40000, "ordinary_dividends": 35000,
            "qualified_dividends": 30000, "qualified_reit_ptp_income": 5000}, "5214.82", "50859.27"),
    # 2026 phase-in range of $150,000 for a joint return
    (2026, {"filing_status": "mfj", "wages": 250000, "ss_wages": 250000, "schedule_c_net_profit": 300000,
            "qbi_is_sstb": False, "qbi_w2_wages": 40000, "qbi_ubia": 0}, "30378.52", "483404.25"),
    # specified service business above threshold + range: nothing
    (2026, {"filing_status": "mfj", "wages": 350000, "ss_wages": 350000, "schedule_c_net_profit": 300000,
            "qbi_is_sstb": True, "qbi_w2_wages": 40000, "qbi_ubia": 0}, "0", "613782.77"),
])
def test_hand_worked(kb, year, facts, qbi, ti):
    r = run(kb, year, facts)
    assert not r.missing and not r.abstained
    assert r.values["qbi_deduction_line"] == Decimal(qbi) and r.values["taxable_income"] == Decimal(ti)


def test_stated_deduction_is_used_as_given(kb):
    r = run(kb, 2024, {"filing_status": "single", "wages": 40000, "ss_wages": 40000,
                       "schedule_c_net_profit": 30000, "qbi_deduction": 6000})
    assert r.values["qbi_deduction_line"] == 6000 and r.values["taxable_income"] == Decimal("47280.56")


def test_above_threshold_asks_for_the_8995a_facts(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 180000, "ss_wages": 180000,
                       "schedule_c_net_profit": 100000})
    assert r.missing == ["qbi_is_sstb"]
    r = run(kb, 2025, {"filing_status": "single", "wages": 180000, "ss_wages": 180000,
                       "schedule_c_net_profit": 100000, "qbi_is_sstb": False})
    assert set(r.missing) == {"qbi_w2_wages", "qbi_ubia"}
    # below the threshold none of them is asked
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000, "ss_wages": 40000, "schedule_c_net_profit": 30000})
    assert not r.missing


@pytest.mark.parametrize("extra,why", [
    ({"qbi_multiple_businesses": True}, "more than one trade or business"),
    ({"qbi_cooperative_patron": True}, "cooperatives"),
    ({"qbi_loss_carryforward": 5000}, "loss netting"),
    ({"ptp_income_from_sstb": True, "qualified_reit_ptp_income": 3000}, "PTP income"),
])
def test_8995a_abstains_where_not_implemented(kb, extra, why):
    facts = {"filing_status": "single", "wages": 150000, "ss_wages": 150000, "schedule_c_net_profit": 80000,
             "qbi_is_sstb": False, "qbi_w2_wages": 10000, "qbi_ubia": 0, **extra}
    r = run(kb, 2025, facts, ["qbi_deduction_line"])
    assert "qbi_deduction_line" in r.abstained and why in r.abstained["qbi_deduction_line"]
    # below the threshold Form 8995 handles them (patron and several businesses aside, which 8995 also allows)
    r = run(kb, 2025, {**facts, "wages": 40000, "ss_wages": 40000}, ["qbi_deduction_line"])
    assert not r.abstained


def test_loss_carryforwards(kb):
    # a qualified business loss: no deduction, the loss carries forward (Form 8995 line 16)
    r = run(kb, 2025, {"filing_status": "single", "wages": 60000, "ss_wages": 60000, "schedule_c_net_profit": -5000})
    assert r.values["qbi_deduction_line"] == 0 and r.values["qbi_loss_carryforward_next_year"] == 5000
    # a prior-year loss reduces this year's QBI (line 3) and is used up
    r = run(kb, 2024, {"filing_status": "single", "wages": 40000, "ss_wages": 40000,
                       "schedule_c_net_profit": 30000, "qbi_loss_carryforward": 7880.56})
    assert r.values["qbi_deduction_line"] == 4000 and r.values["qbi_loss_carryforward_next_year"] == 0
    # REIT/PTP: a loss carryforward larger than this year's REIT dividends leaves a carryforward (line 17)
    r = run(kb, 2025, {"filing_status": "mfj", "wages": 100000, "qualified_reit_ptp_income": 2000,
                       "reit_ptp_loss_carryforward": 3500})
    assert r.values["qbi_deduction_line"] == 0 and r.values["reit_ptp_loss_carryforward_next_year"] == 1500


def test_reit_dividends_alone(kb):
    r = run(kb, 2025, {"filing_status": "mfj", "wages": 100000, "qualified_reit_ptp_income": 2000})
    assert r.values["qbi_deduction_line"] == 400 and r.values["taxable_income"] == 68100


def test_2026_minimum_deduction(kb):
    facts = {"filing_status": "single", "wages": 50000, "ss_wages": 50000, "schedule_c_net_profit": 1500}
    assert run(kb, 2026, facts).missing == ["qbi_material_participation"]
    r = run(kb, 2026, {**facts, "qbi_material_participation": True})
    assert r.values["qbi_deduction_line"] == 400 and r.values["taxable_income"] == Decimal("34894.03")
    # passive: no minimum
    assert run(kb, 2026, {**facts, "qbi_material_participation": False}).values["qbi_deduction_line"] == Decimal("278.81")
    # active QBI under $1,000: no minimum and no question
    r = run(kb, 2026, {**facts, "schedule_c_net_profit": 1000})
    assert not r.missing and r.values["qbi_deduction_line"] < 400
    # no minimum before 2026
    r = run(kb, 2025, facts)
    assert not r.missing and r.values["qbi_deduction_line"] == Decimal("278.81")


def test_2026_itemizing_guards(kb):
    base = {"filing_status": "mfj", "wages": 900000, "ss_wages": 900000, "schedule_c_net_profit": 100000,
            "qbi_is_sstb": False, "qbi_w2_wages": 100000, "qbi_ubia": 0}
    # Schedule A lines: itemizing wins only before the overall limitation, so the choice is flagged
    r = run(kb, 2026, {**base, "mortgage_interest_form_1098": 33000})
    assert "qbi_itemize_choice" in fired(r)
    # a stated total is already after the limitation: flagged as well
    r = run(kb, 2026, {**base, "itemized_deductions": 33000})
    assert "qbi_stated_itemized_total" in fired(r) and "qbi_itemize_choice" not in fired(r)
    # 2025 has no overall limitation: neither guard
    r = run(kb, 2025, {**base, "itemized_deductions": 33000})
    assert not {"qbi_itemize_choice", "qbi_stated_itemized_total"} & fired(r)
