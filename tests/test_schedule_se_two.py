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
