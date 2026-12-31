"""Schedule SE Part II, the optional methods (2025: line 14 $7,240; farm method if gross farm income was not more than
$10,860 or net farm profits were less than $7,840; nonfarm method if net nonfarm profits were less than $7,840 and
72.189% of gross nonfarm income). Expected values are worked by hand from the 2025 Schedule SE, the EIC Worksheet B
("1a. Enter the amount from Schedule SE, Part I, line 3." / line 4b), the Schedule 8812 Earned Income Worksheet
(lines 2c-2e) and the Standard Deduction Worksheet for Dependents."""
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


FARM = dict(schedule_f_net_profit=1000, schedule_f_material_participation=True)


def test_farm_optional_method(kb):
    # (One qualifying child, so that the Schedule 8812 earned income is figured.)
    # Gross farm income 9,000 (not more than 10,860): line 15 = smaller of 6,000 (2/3) and 7,240 = 6,000. Lines 1a-1b
    # are skipped, so line 3 is 0 and line 4a 0; line 4b 6,000; line 6 6,000. Line 10 744.00, line 11 174.00, SE tax
    # 918.00, deduction 459.00. AGI 1,000 - 459 = 541.
    # EIC Worksheet B: line 3 (0) + line 4b (6,000) - 459 = 5,541.
    # Schedule 8812 Earned Income Worksheet: line 2c 1,000 (a profit), 2d 6,000, 2e the smaller, 1,000; 1,000 - 459 = 541.
    wp, v = run(kb, **FARM, se_farm_optional_method=True, se_gross_farm_income=9000, qualifying_children_under_17=1, taxpayer_valid_ssn=True)
    assert (v["se_line15"], v["line4b"], v["line6"]) == (Decimal("6000"), Decimal("6000"), Decimal("6000"))
    assert (v["se_tax"], v["se_tax_deduction"], v["agi"]) == (Decimal("918"), Decimal("459"), Decimal("541"))
    assert v["eic_earned_income"] == Decimal("5541")
    assert v["earned_income"] == Decimal("541")


def test_nonfarm_optional_method(kb):
    # Schedule C net profit 2,000, gross nonfarm income 4,500: 2,000 < 7,840 and < 3,248.505 (72.189%). Line 16 7,240;
    # line 17 = smaller of 3,000 (2/3) and 7,240 = 3,000, not less than the actual 1,847 (2,000 x 92.35%). Line 2 is
    # skipped, so line 3 is 0 and lines 3 + 4b 3,000; line 6 3,000. SE tax 372.00 + 87.00 = 459.00, deduction 229.50; AGI 1,770.50.
    # EIC earned income 0 + 3,000 - 229.50 = 2,770.50. The 8812 worksheet keeps the actual profit: 1,770.50.
    wp, v = run(kb, schedule_c_net_profit=2000, se_nonfarm_optional_method=True, se_gross_nonfarm_income=4500,
                se_regularly_self_employed=True, se_nonfarm_optional_prior_years=0, qualifying_children_under_17=1, taxpayer_valid_ssn=True)
    assert (v["se_line17"], v["se_line3_plus_line4b"], v["line6"]) == (Decimal("3000"), Decimal("3000"), Decimal("3000"))
    assert (v["se_tax"], v["se_tax_deduction"], v["agi"]) == (Decimal("459"), Decimal("229.5"), Decimal("1770.5"))
    assert v["eic_earned_income"] == Decimal("2770.5")
    assert v["earned_income"] == Decimal("1770.5")


@pytest.mark.parametrize("facts, words", [
    # Gross farm income 20,000 (over 10,860) and net farm profits 9,000 (not less than 7,840).
    (dict(schedule_f_net_profit=9000, schedule_f_material_participation=True, se_farm_optional_method=True,
          se_gross_farm_income=20000), "farm optional method may be used only"),
    # Net nonfarm profits 3,500 are not less than 72.189% of 4,500 (3,248.505).
    (dict(schedule_c_net_profit=3500, se_nonfarm_optional_method=True, se_gross_nonfarm_income=4500,
          se_regularly_self_employed=True, se_nonfarm_optional_prior_years=0), "nonfarm optional method may be used"),
    # Five earlier uses.
    (dict(schedule_c_net_profit=2000, se_nonfarm_optional_method=True, se_gross_nonfarm_income=4500,
          se_regularly_self_employed=True, se_nonfarm_optional_prior_years=5), "nonfarm optional method may be used"),
    # Both methods: line 15 7,240 leaves line 16 0, so line 17 0 is less than the actual 1,847.
    (dict(**FARM, se_farm_optional_method=True, se_gross_farm_income=10800, schedule_c_net_profit=2000,
          se_nonfarm_optional_method=True, se_gross_nonfarm_income=4500, se_regularly_self_employed=True,
          se_nonfarm_optional_prior_years=0), "can't report less"),
])
def test_ineligible_optional_methods_are_refused(kb, facts, words):
    wp, _ = run(kb, **facts)
    assert any(words in str(u) for u in wp.unsupported), wp.unsupported


def test_crp_payments_stay_in_dependent_earned_income(kb):
    # 2025, a dependent: farm 4,000 with 3,000 of CRP payments on Schedule SE line 1b. Line 3 1,000; line 4a 923.50;
    # 114.51 + 26.78 = 141.29; line 13 70.65 (70.645). The Standard Deduction Worksheet for Dependents counts Schedule 1
    # line 6 (4,000) less line 15: 3,929.35 + 450 = 4,379.35.
    wp, v = run(kb, schedule_f_net_profit=4000, schedule_f_material_participation=True, se_crp_payments=3000,
                can_be_claimed_as_dependent=True)
    assert (v["se_tax"], v["se_tax_deduction"]) == (Decimal("141.29"), Decimal("70.65"))
    assert v["standard_deduction"] == Decimal("4379.35")


def test_form_7206_with_the_nonfarm_optional_method(kb):
    # Form 7206 footnote: with an optional method, lines 4 and 5 take the Schedule SE line 4b amount (3,000, as above)
    # instead of the net profit. Line 6 = 1; line 7 = Schedule 1 line 15 229.50; line 10 = 3,000 - 229.50 = 2,770.50;
    # line 14 = the smaller of the 2,000 premiums and line 10: 2,000. AGI 20,000 + 2,000 - 229.50 - 2,000 = 19,770.50.
    wp, v = run(kb, wages=20000, schedule_c_net_profit=2000, se_nonfarm_optional_method=True,
                se_gross_nonfarm_income=4500, se_regularly_self_employed=True, se_nonfarm_optional_prior_years=0,
                ss_wages=20000, f7206_premiums=2000, f7206_line4=3000, f7206_line5=3000)
    assert (v["f7206_line7"], v["f7206_line10"], v["f7206_line14"]) == (Decimal("229.5"), Decimal("2770.5"), Decimal("2000"))
    assert v["agi"] == Decimal("19770.5")


def test_self_employed_plan_with_the_nonfarm_optional_method(kb):
    # Pub. 560 Deduction Worksheet for Self-Employed: step 1 is the Schedule C net profit (2,000, not the optional
    # amount) and step 2 the Schedule 1 line 15 deduction the optional method gives (229.50, as above), in whole
    # dollars: step 3 = 2,000 - 230 = 1,770. Plan rate 25%: Rate Table 0.20; step 7 = 354. A 500 contribution is
    # limited to 354. AGI 2,000 - 229.50 - 354 = 1,416.50.
    wp, v = run(kb, schedule_c_net_profit=2000, se_nonfarm_optional_method=True, se_gross_nonfarm_income=4500,
                se_regularly_self_employed=True, se_nonfarm_optional_prior_years=0, se_plan_type="sep",
                se_plan_rate=0.25, se_plan_employer_contributions=500)
    assert not wp.calculation["abstained"]
    assert (v["sep_step3"], v["sep_step7"], v["self_employed_plan_deduction"]) == (Decimal("1770"), Decimal("354"), Decimal("354"))
    assert v["agi"] == Decimal("1416.5")
    # A SIMPLE IRA's compensation (Schedule SE line 4) with an optional method stays refused.
    wp, _ = run(kb, schedule_c_net_profit=2000, se_nonfarm_optional_method=True, se_gross_nonfarm_income=4500,
                se_regularly_self_employed=True, se_nonfarm_optional_prior_years=0, se_plan_type="simple_ira",
                se_plan_elective_deferrals=500, se_plan_employer_contributions=0)
    assert "plan compensation is not figured" in str(wp.calculation["abstained"])


def run_k1(kb, k1, **facts):
    k1 = {"partnership": "P", "beginning_basis": 10000, "material_participation": True, "trading_business": False,
          "all_at_risk": True, "se_optional_method": True, **k1}
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", **facts}, "partnership_k1s": [k1]}, kb)
    merged = {**{t["step"]: t["result"] for t in wp.calculation["trace"]}, **wp.calculation["values"]}
    return {k: Decimal(str(x)) if isinstance(x, (int, float)) and not isinstance(x, bool) else x for k, x in merged.items()}


def test_nonfarm_optional_method_with_a_partnership_k1(kb):
    # Box 14 code A 2,000 from a nonfarm partnership is the net nonfarm profit (less than 7,840 and than 72.189% of the
    # 9,000 of box 14 code C, 6,497.01). Line 2 is skipped; line 17 = smaller of 6,000 (2/3 of 9,000) and line 16
    # (7,240) = 6,000, not less than the actual 1,847 (2,000 x 92.35%). SE tax 918, deduction 459; AGI 2,000 - 459.
    v = run_k1(kb, dict(box1=2000, box14a=2000, box14c=9000, farm_partnership=False), se_nonfarm_optional_method=True,
               se_regularly_self_employed=True, se_nonfarm_optional_prior_years=0)
    assert (v["se_line17"], v["line3"], v["line6"]) == (Decimal("6000"), Decimal("0"), Decimal("6000"))
    assert (v["se_tax"], v["se_tax_deduction"], v["agi"]) == (Decimal("918"), Decimal("459"), Decimal("1541"))


def test_farm_optional_method_with_a_farm_partnership_k1(kb):
    # Box 14 code A 3,000 from a farm partnership is a net farm profit (line 1a), skipped under the farm optional
    # method; gross farm income 9,000 (box 14 code B): line 15 6,000. Line 3 0, line 6 6,000; SE tax 918; AGI 2,541.
    v = run_k1(kb, dict(box1=3000, box14a=3000, box14b=9000, farm_partnership=True), se_farm_optional_method=True,
               farmer_or_fisherman_2210f=False)
    assert (v["se_line15"], v["line3"], v["line6"]) == (Decimal("6000"), Decimal("0"), Decimal("6000"))
    assert (v["se_tax"], v["agi"]) == (Decimal("918"), Decimal("2541"))


def test_a_farm_partnership_profit_counts_toward_the_farm_method_limits(kb):
    # Net farm profits 8,000 (box 14 code A of a farm partnership) are not less than 7,840 and gross farm income
    # 20,000 is more than 10,860: the farm optional method can't be used.
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "se_farm_optional_method": True,
                                             "farmer_or_fisherman_2210f": False},
                  "partnership_k1s": [{"partnership": "P", "beginning_basis": 10000, "material_participation": True,
                                       "trading_business": False, "all_at_risk": True, "se_optional_method": True,
                                       "box1": 8000, "box14a": 8000, "box14b": 20000, "farm_partnership": True}]}, kb)
    assert "agi" not in wp.calculation["values"]
    assert any("farm optional method may be used only" in str(x) for x in wp.calculation.get("abstained", {}).values())
