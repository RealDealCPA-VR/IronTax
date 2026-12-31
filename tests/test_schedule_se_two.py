"""Two Schedules SE on a joint return when both spouses have self-employment income (Instructions for Schedule SE:
"If both spouses have self-employment income, each must file a separate Schedule SE")."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def run(kb, **facts):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "mfj", **facts}}, kb)
    trace = {t["step"]: t["result"] for t in wp.calculation["trace"]}
    merged = {**trace, **wp.calculation["values"]}
    return wp, {k: Decimal(str(x)) if isinstance(x, (int, float)) and not isinstance(x, bool) else x
                for k, x in merged.items()}


def test_each_spouse_figures_a_schedule_se_against_the_wage_base(kb):
    # 2025, wage base 176,100. Schedule C 250,000: the taxpayer's 200,000, the spouse's 50,000; no wages.
    # Taxpayer: line 4a 184,700; line 10 176,100 x .124 = 21,836.40; line 11 184,700 x .029 = 5,356.30; line 12
    # 27,192.70; line 13 13,596.35. Spouse: line 4a 46,175; 5,725.70 + 1,339.08 (1,339.075) = 7,064.78; line 13
    # 3,532.39. Schedule 2 line 4: 34,257.48; Schedule 1 line 15: 17,128.74; AGI 232,871.26.
    wp, v = run(kb, schedule_c_net_profit=250000, both_spouses_self_employed=True, spouse_schedule_c_net_profit=50000,
                spouse_k1_se_earnings=0)
    assert (v["own_line12"], v["sp_line12"]) == (Decimal("27192.70"), Decimal("7064.78"))
    assert v["se_tax"] == Decimal("34257.48") and v["se_tax_deduction"] == Decimal("17128.74")
    assert v["agi"] == Decimal("232871.26")
    # One Schedule SE on the same 250,000 (230,875 at 15.3% with the wage base): 21,836.40 + 6,695.38 = 28,531.78.
    _, one = run(kb, schedule_c_net_profit=250000)
    assert one["se_tax"] == Decimal("28531.78")


def test_each_spouse_uses_their_own_wages_and_the_spouse_split_is_asked(kb):
    # The spouse's 50,000 of Schedule C with 150,000 of the spouse's own wages: line 9 = 176,100 - 150,000 = 26,100, so
    # line 10 = 26,100 x .124 = 3,236.40 and line 11 1,339.08: 4,575.48. The taxpayer (no wages of their own here,
    # ss_wages 0) still owes 27,192.70.
    wp, v = run(kb, wages=150000, ss_wages=0, spouse_ss_wages=150000, schedule_c_net_profit=250000,
                both_spouses_self_employed=True, spouse_schedule_c_net_profit=50000, spouse_k1_se_earnings=0)
    assert (v["own_line12"], v["sp_line12"]) == (Decimal("27192.70"), Decimal("4575.48"))
    wp, _ = run(kb, schedule_c_net_profit=250000, both_spouses_self_employed=True)
    assert {"spouse_schedule_c_net_profit", "spouse_k1_se_earnings"} <= set(wp.calculation["missing_facts"])


def test_one_persons_schedule_se_line_13_is_refused_by_name(kb):
    # Form 7206 takes the deduction from one person's Schedule SE: with two, which one is not figured.
    wp, _ = run(kb, schedule_c_net_profit=250000, both_spouses_self_employed=True, spouse_schedule_c_net_profit=50000,
                spouse_k1_se_earnings=0, f7206_premiums=6000)
    assert "two Schedules SE" in str(wp.calculation["abstained"])


def test_the_spouse_elects_the_nonfarm_optional_method_on_the_spouse_s_own_schedule_se(kb):
    # 2025: the taxpayer's Schedule C 10,000 (regular method): line 4a 9,235; line 10 1,145.14, line 11 267.82 (267.815):
    # 1,412.96. The spouse's Schedule C 1,000 with 6,000 of gross nonfarm income (1,000 is less than 7,840 and than
    # 4,331.34, 72.189%): line 2 is skipped, line 17 = smaller of 4,000 (2/3) and 7,240 = 4,000, not less than 923.50
    # (1,000 x 92.35%); line 4c 4,000; line 12 612 (496 + 116). SE tax 2,024.96; deduction 706.48 + 306 = 1,012.48;
    # AGI 11,000 - 1,012.48 = 9,987.52.
    wp, v = run(kb, schedule_c_net_profit=11000, both_spouses_self_employed=True, spouse_schedule_c_net_profit=1000,
                spouse_k1_se_earnings=0, spouse_se_nonfarm_optional_method=True, spouse_se_gross_nonfarm_income=6000,
                spouse_se_regularly_self_employed=True, spouse_se_nonfarm_optional_prior_years=0)
    assert (v["sp_line17"], v["sp_line3"], v["sp_line6"]) == (Decimal("4000"), Decimal("0"), Decimal("4000"))
    assert (v["own_line12"], v["sp_line12"]) == (Decimal("1412.96"), Decimal("612"))
    assert (v["se_tax"], v["se_tax_deduction"], v["agi"]) == (Decimal("2024.96"), Decimal("1012.48"), Decimal("9987.52"))


def test_the_taxpayer_and_spouse_each_use_their_own_optional_method_limits(kb):
    # The taxpayer's own Schedule C 1,000 with 6,000 gross (nonfarm method: 4,000); the spouse's 2,000 with 2,500
    # gross is not less than 72.189% of 2,500 (1,804.73), so the spouse's election is refused by name.
    wp, v = run(kb, schedule_c_net_profit=3000, both_spouses_self_employed=True, spouse_schedule_c_net_profit=2000,
                spouse_k1_se_earnings=0, se_nonfarm_optional_method=True, se_gross_nonfarm_income=6000,
                se_regularly_self_employed=True, se_nonfarm_optional_prior_years=0,
                spouse_se_nonfarm_optional_method=True, spouse_se_gross_nonfarm_income=2500,
                spouse_se_regularly_self_employed=True, spouse_se_nonfarm_optional_prior_years=0)
    assert v["se_line17"] == Decimal("4000")
    assert "se_tax" not in wp.calculation["values"]
    assert any("spouse's nonfarm optional method may be used only" in str(x)
               for x in wp.calculation.get("abstained", {}).values())


def test_a_spouse_election_needs_two_schedules_se(kb):
    wp, v = run(kb, schedule_c_net_profit=3000, spouse_se_nonfarm_optional_method=True)
    assert "se_tax" not in wp.calculation["values"]
    assert any("apply only with two Schedules SE" in str(x) for x in wp.calculation.get("abstained", {}).values())


def test_crp_payments_and_church_employee_income_on_each_schedule_se(kb):
    # TODO 13.16 part 87: Schedule SE lines 1b and 5a are each spouse's own (Form 1040 Schedule SE; Instructions for Schedule SE,
    # "each must file a separate Schedule SE"). 2025, Schedule F 60,000, the spouse's 20,000. Taxpayer: 40,000 less CRP
    # 10,000 = 30,000; line 4a 27,705; 3,435.42 + 803.45 = 4,238.87. Spouse: 20,000 less CRP 5,000 = 15,000; line 4a
    # 13,852.50; 1,717.71 + 401.72 = 2,119.43. Total 6,358.30.
    _, v = run(kb, schedule_f_net_profit=60000, schedule_f_material_participation=True, both_spouses_self_employed=True,
               spouse_schedule_f_net_profit=20000, spouse_schedule_c_net_profit=0, spouse_k1_se_earnings=0,
               se_crp_payments=10000, spouse_se_crp_payments=5000)
    assert (v["own_line12"], v["sp_line12"], v["se_tax"]) == (Decimal("4238.87"), Decimal("2119.43"), Decimal("6358.30"))
    # The taxpayer's Schedule C 40,000 (5,651.82); the spouse's only self-employment income is 30,000 of church employee
    # income (in wages, not social security wages): line 4c 0, line 5b 27,705, line 6 27,705: 4,238.87. Total 9,890.69.
    _, v = run(kb, wages=30000, ss_wages=0, spouse_ss_wages=0, schedule_c_net_profit=40000, both_spouses_self_employed=True,
               spouse_schedule_c_net_profit=0, spouse_k1_se_earnings=0, spouse_church_employee_income=30000)
    assert (v["own_line12"], v["sp_line6"], v["sp_line12"], v["se_tax"]) == (
        Decimal("5651.82"), Decimal("27705"), Decimal("4238.87"), Decimal("9890.69"))
