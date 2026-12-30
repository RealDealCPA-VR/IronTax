"""Schedule F: line 34 on Schedule 1 line 6 and Schedule SE line 1a ("Enter your net profit or loss on line 34 and on
Schedule 1 (Form 1040), line 6 and; Schedule SE (Form 1040), line 1a")."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def run(kb, year=2025, **facts):
    wp = resolve({"tax_year": year, "facts": {"filing_status": "single", **facts}}, kb)
    merged = {**{t["step"]: t["result"] for t in wp.calculation["trace"]}, **wp.calculation["values"]}
    return wp, {k: Decimal(str(x)) if isinstance(x, (int, float)) and not isinstance(x, bool) else x
                for k, x in merged.items()}


def test_farm_profit_is_income_and_self_employment_earnings(kb):
    # 2025: line 34 40,000. Schedule SE line 4a 36,940; line 10 4,580.56; line 11 1,071.26; line 12 5,651.82; line 13
    # 2,825.91. AGI 40,000 - 2,825.91 = 37,174.09. QBI 37,174.09 x 20% = 7,434.82, limited to 20% of 21,424.09
    # (37,174.09 - 15,750): 4,284.82.
    wp, v = run(kb, schedule_f_net_profit=40000, schedule_f_material_participation=True)
    assert v["se_tax"] == Decimal("5651.82") and v["se_tax_deduction"] == Decimal("2825.91")
    assert v["agi"] == Decimal("37174.09")
    assert v["qbi_deduction"] == Decimal("4284.82")
    # The same 40,000 on Schedule C gives the same return.
    _, c = run(kb, schedule_c_net_profit=40000)
    assert (c["se_tax"], c["agi"], c["qbi_deduction"]) == (v["se_tax"], v["agi"], v["qbi_deduction"])


def test_farm_loss_reduces_income_and_is_asked_about_risk(kb):
    wp, v = run(kb, wages=50000, schedule_f_net_profit=-10000, schedule_f_material_participation=True,
                schedule_f_all_at_risk=True)
    assert v["agi"] == Decimal("40000") and v["se_tax"] == 0
    wp, _ = run(kb, wages=50000, schedule_f_net_profit=-10000)
    assert {"schedule_f_material_participation"} <= set(wp.calculation["missing_facts"])
    wp, _ = run(kb, wages=50000, schedule_f_net_profit=-10000, schedule_f_material_participation=True)
    assert "schedule_f_all_at_risk" in wp.calculation["missing_facts"]


@pytest.mark.parametrize("facts, words", [
    ({"schedule_f_material_participation": True, "schedule_f_prior_unallowed": 5000}, "former passive activity"),
])
def test_schedule_f_refusals_by_name(kb, facts, words):
    wp, _ = run(kb, **{"schedule_f_net_profit": 40000, **facts})
    assert words in str(wp.calculation["abstained"])


def test_both_spouses_farm_on_two_schedules_se(kb):
    # 2025 joint return: Schedule F 60,000, of which the spouse's 20,000; no other self-employment. Taxpayer 40,000:
    # 5,651.82 as above; spouse 20,000: line 4a 18,470, 2,290.28 + 535.63 = 2,825.91. Total 8,477.73.
    wp, v = run(kb, filing_status="mfj", schedule_f_net_profit=60000, schedule_f_material_participation=True,
                both_spouses_self_employed=True, spouse_schedule_f_net_profit=20000, spouse_schedule_c_net_profit=0,
                spouse_k1_se_earnings=0)
    assert (v["own_line12"], v["sp_line12"], v["se_tax"]) == (Decimal("5651.82"), Decimal("2825.91"), Decimal("8477.73"))


def test_crp_payments_with_social_security_on_schedule_se_line_1b(kb):
    # 2025: line 1a 40,000 less line 1b 10,000 = 30,000; line 4a 27,705; 3,435.42 + 803.45 (803.445) = 4,238.87;
    # line 13 2,119.44 (2,119.435). The CRP payments stay in income: AGI 40,000 - 2,119.44 = 37,880.56.
    wp, v = run(kb, schedule_f_net_profit=40000, schedule_f_material_participation=True, se_crp_payments=10000)
    assert (v["se_tax"], v["se_tax_deduction"], v["agi"]) == (Decimal("4238.87"), Decimal("2119.44"), Decimal("37880.56"))


def test_church_employee_income_on_schedule_se_line_5a(kb):
    # 2025: 20,000 of church employee wages (no social security wages, W-2 box 3 is 0) and no other self-employment:
    # line 4c 0; line 5b 20,000 x 92.35% = 18,470; line 6 18,470; 2,290.28 + 535.63 = 2,825.91; line 13 1,412.96.
    wp, v = run(kb, wages=20000, ss_wages=0, church_employee_income=20000)
    assert (v["se_tax"], v["se_tax_deduction"]) == (Decimal("2825.91"), Decimal("1412.96"))
    # Line 5b under $100 is 0: 100 x 92.35% = 92.35.
    _, v = run(kb, wages=100, ss_wages=0, church_employee_income=100)
    assert v["se_tax"] == 0


def test_crp_payments_on_line_1b_are_not_earned_income(kb):
    # EIC Worksheet B line 1a is Schedule SE line 3, after line 1b. 2025: farm 20,000 less CRP 5,000 = 15,000; line 4a
    # 13,852.50; 1,717.71 + 401.72 = 2,119.43; line 13 1,059.72. Earned income 15,000 - 1,059.72 = 13,940.28.
    wp, v = run(kb, schedule_f_net_profit=20000, schedule_f_material_participation=True, se_crp_payments=5000)
    assert v["se_tax"] == Decimal("2119.43")
    assert v["eic_earned_income"] == Decimal("13940.28")


@pytest.mark.parametrize("facts, line34, carry", [
    # Form 6198: line 5 -30,000; line 6 8,000 + line 7 4,000 - line 9 2,000 = line 10b 10,000 = line 20; deductible
    # loss 10,000, 20,000 carried to next year.
    ({"schedule_f_at_risk_basis": 8000, "schedule_f_at_risk_increases": 4000, "schedule_f_at_risk_decreases": 2000},
     "-10000", "20000"),
    # Line 6 can't be less than zero: -5,000 -> 0; + 3,000 = 3,000.
    ({"schedule_f_at_risk_basis": -5000, "schedule_f_at_risk_increases": 3000}, "-3000", "27000"),
    # Part III line 19b 35,000 is larger than line 10b: the whole 30,000 loss.
    ({"schedule_f_at_risk_basis": 8000, "schedule_f_at_risk_line19b": 35000}, "-30000", "0"),
])
def test_farm_loss_not_all_at_risk(kb, facts, line34, carry):
    wp, v = run(kb, wages=80000, schedule_f_net_profit=-30000, schedule_f_material_participation=True,
                schedule_f_all_at_risk=False, **facts)
    assert v["farm_profit"] == Decimal(line34)
    assert v["schedule_f_at_risk_carryforward"] == Decimal(carry)
    assert v["agi"] == 80000 + Decimal(line34)


def test_at_risk_basis_is_asked(kb):
    wp, _ = run(kb, wages=80000, schedule_f_net_profit=-30000, schedule_f_material_participation=True,
                schedule_f_all_at_risk=False)
    assert "schedule_f_at_risk_basis" in wp.calculation["missing_facts"]


def test_spouse_part_of_an_at_risk_limited_loss_refused(kb):
    wp, _ = run(kb, filing_status="mfj", wages=80000, schedule_f_net_profit=-30000,
                schedule_f_material_participation=True, schedule_f_all_at_risk=False, schedule_f_at_risk_basis=10000,
                both_spouses_self_employed=True, spouse_schedule_f_net_profit=-10000, spouse_schedule_c_net_profit=0,
                spouse_k1_se_earnings=0)
    assert "at-risk rules (Form 6198) on a second Schedule SE" in str(wp.calculation["abstained"])
