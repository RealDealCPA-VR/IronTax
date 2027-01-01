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
    ({"qbi_multiple_businesses": True, "qbi_business_count": 9}, "more than eight"),
    ({"qbi_cooperative_patron": True, "qbi_is_sstb": True, "qbi_coop_qbi": 0, "qbi_coop_w2_wages": 0},
     "patron whose trade or business is a specified service"),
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
    # not active in every business: the aggregate active QBI is asked; none active, no minimum
    assert run(kb, 2026, {**facts, "qbi_material_participation": False}).missing == ["qbi_active_income"]
    r = run(kb, 2026, {**facts, "qbi_material_participation": False, "qbi_active_income": 0})
    assert r.values["qbi_deduction_line"] == Decimal("278.81")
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


MULTI = {"filing_status": "single", "wages": 300000, "k1_qbi": 150000, "qbi_multiple_businesses": True,
         "qbi_b1_income": 200000, "qbi_b1_w2_wages": 40000, "qbi_b1_ubia": 0, "qbi_b1_sstb": False,
         "qbi_b2_income": -50000, "qbi_b2_w2_wages": 30000, "qbi_b2_ubia": 0, "qbi_b2_sstb": False}


def test_8995a_several_businesses_and_loss_netting(kb):
    # 2025, taxable income 284,250 is past the phase-in range. Schedule C (Form 8995-A): line 3 (50,000), line 4
    # 200,000, line 5 (50,000) all netted against business A: adjusted QBI 150,000, line 3 30,000; W-2 wages 40,000:
    # line 10 20,000, line 15 20,000. Business B's adjusted QBI is zero, so its 30,000 of wages don't count.
    r = run(kb, 2025, MULTI)
    assert (r.values["qbi_deduction_line"], r.values["qbi_loss_carryforward_next_year"]) == (20000, 0)
    r = run(kb, 2025, {**MULTI, "qbi_b2_income": -40000}, ["qbi_deduction_line"])
    assert "must add up" in r.abstained["qbi_deduction_line"]
    # A specified service business in the phase-in range (Schedule A): taxable income 214,250, fraction 0.339,
    # applicable percentage 0.661. A: QBI 66,100, line 3 13,220, wages 13,220 -> line 10 6,610, line 12
    # 13,220 - 6,610 x 0.339 = 10,979.21. B: line 3 10,000, no wages, line 12 6,610. Line 16 17,589.21.
    r = run(kb, 2025, {**MULTI, "wages": 230000, "qbi_b1_income": 100000, "qbi_b1_w2_wages": 20000,
                       "qbi_b1_sstb": True, "qbi_b2_income": 50000, "qbi_b2_w2_wages": 0})
    assert r.values["qbi_deduction_line"] == Decimal("17589.21")


@pytest.mark.parametrize("carryforward,deduction,next_year", [(30000, 14000, 0), (150000, 0, 50000)])
def test_8995a_loss_carryforward_above_the_threshold(kb, carryforward, deduction, next_year):
    # One business with QBI 100,000 and 50,000 of wages. Schedule C line 2 nets the carryforward: 30,000 leaves
    # 70,000 (line 3 14,000, line 10 25,000); 150,000 takes all 100,000 and 50,000 goes to next year (line 6).
    r = run(kb, 2025, {"filing_status": "single", "wages": 300000, "k1_qbi": 100000, "qbi_w2_wages": 50000,
                       "qbi_ubia": 0, "qbi_is_sstb": False, "qbi_loss_carryforward": carryforward})
    assert (r.values["qbi_deduction_line"], r.values["qbi_loss_carryforward_next_year"]) == (deduction, next_year)


@pytest.mark.parametrize("wages,deduction", [(230000, "1593.20"), (300000, "800.00"), (100000, "2000.00")])
def test_ptp_income_from_a_specified_service_business(kb, wages, deduction):
    # Schedule A (Form 8995-A) Part II, 2025 single: 10,000 of qualified PTP income, 6,000 of it SSTB income.
    # Taxable income 214,250: line 22 0.339, line 23 66.1%, line 24 3,966, so line 28 is 7,966 and line 31 1,593.20.
    # Past the phase-in range the 6,000 drops out (800); below the threshold Form 8995 takes all 10,000 (2,000).
    r = run(kb, 2025, {"filing_status": "single", "wages": wages, "qualified_reit_ptp_income": 10000,
                       "ptp_income_from_sstb": True, "ptp_sstb_income": 6000}, ["qbi_deduction_line"])
    assert r.values["qbi_deduction_line"] == Decimal(deduction)


PATRON = {"filing_status": "single", "wages": 150000, "k1_qbi": 80000, "qbi_cooperative_patron": True,
          "qbi_coop_qbi": 60000, "qbi_coop_w2_wages": 10000}


def test_cooperative_patron_schedule_d_and_dpad(kb):
    # 2025 single. Schedule D: 9% of 60,000 = 5,400; 50% of 10,000 = 5,000; patron reduction 5,000.
    # At or below the threshold (taxable income 134,250), Form 8995-A line 13 = line 3 = 16,000; line 15 11,000.
    assert run(kb, 2025, PATRON, ["qbi_deduction_line"]).values["qbi_deduction_line"] == 11000
    asked = {k: v for k, v in PATRON.items() if k not in ("qbi_coop_qbi", "qbi_coop_w2_wages")}
    assert set(run(kb, 2025, asked, ["qbi_deduction_line"]).missing) == {"qbi_coop_qbi", "qbi_coop_w2_wages"}
    # Above the range (taxable income 284,250): line 3 30,000, line 10 20,000 (40,000 of W-2 wages), line 13 20,000;
    # Schedule D 9,000 (vs 10,000); line 15 11,000. A DPAD of 3,000 on line 38 makes 14,000.
    above = {**PATRON, "wages": 300000, "k1_qbi": 150000, "qbi_w2_wages": 40000, "qbi_ubia": 0, "qbi_is_sstb": False,
             "qbi_coop_qbi": 100000, "qbi_coop_w2_wages": 20000}
    assert run(kb, 2025, above, ["qbi_deduction_line"]).values["qbi_deduction_line"] == 11000
    assert run(kb, 2025, {**above, "qbi_dpad": 3000}, ["qbi_deduction_line"]).values["qbi_deduction_line"] == 14000
    # Line 38 is capped at line 33 minus line 37: taxable income 34,250, line 37 6,850 (the income limit), DPAD
    # 30,000 capped at 27,400, line 39 34,250.
    r = run(kb, 2025, {**PATRON, "wages": 50000, "qbi_dpad": 30000}, ["qbi_deduction_line"])
    assert r.values["qbi_deduction_line"] == 34250
    # Two businesses at or below the threshold: B's 20,000 loss nets against A (Schedule C), A's line 3 12,000,
    # less A's patron reduction 5,000: 7,000.
    r = run(kb, 2025, {**PATRON, "k1_qbi": 60000, "qbi_multiple_businesses": True, "qbi_b1_income": 80000,
                       "qbi_b2_income": -20000, "qbi_b1_coop_qbi": 60000, "qbi_b1_coop_w2_wages": 10000,
                       "qbi_b2_coop_qbi": 0, "qbi_b2_coop_w2_wages": 0}, ["qbi_deduction_line"])
    assert r.values["qbi_deduction_line"] == 7000
