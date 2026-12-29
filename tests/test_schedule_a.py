"""Schedule A computed from its lines (TODO 12.3): medical floor, SALT limit and its 2025-2026 phasedown,
the 2026 mortgage insurance premiums worksheet, the 2026 0.5% charitable floor and overall limitation.

Expected amounts are worked by hand from the Schedule A forms and the worksheets in the stored instructions
(irs-f1040sa-*, irs-i1040sca-*); the benchmark cases carry the same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate
from irontax.errors import ExprError
from irontax.expr import compile_expr
from irontax.pipeline import resolve


def run(kb, year, facts, targets=("schedule_a_total", "deduction", "uses_itemized", "taxable_income")):
    return evaluate(kb.registry, year, facts, list(targets))


def guards(r):
    return {g["rule"].rsplit(".", 1)[1] for g in r.guards_fired}


def test_supplied_reads_only_whether_a_fact_was_stated():
    c = compile_expr("1 if supplied(a, b) else 2")
    assert c.names == {"a", "b"}
    assert c.evaluate(lambda n: n == "supplied:a,b") == 1
    for bad in ("supplied()", "supplied(1)", "supplied(a + b)"):
        with pytest.raises(ExprError):
            compile_expr(bad)


def test_a_return_without_schedule_a_lines_is_unchanged(kb):
    r = run(kb, 2024, {"filing_status": "single", "wages": 50000}, ["taxable_income"])
    names = {a["name"] for a in r.assumptions}
    assert "itemized_deductions" in names and "medical_dental_expenses" not in names
    assert "fed.ind.schedule_a" not in r.rules_applied
    total = run(kb, 2024, {"filing_status": "single", "wages": 120000, "itemized_deductions": 25000},
                ["deduction", "taxable_income"])
    assert total.values["deduction"] == 25000 and "fed.ind.schedule_a" not in total.rules_applied


def test_schedule_a_lines_2024(kb):
    r = run(kb, 2024, {"filing_status": "single", "wages": 120000, "medical_dental_expenses": 12000,
                       "salt_income_or_sales_taxes": 8000, "salt_real_estate_taxes": 6000,
                       "mortgage_interest_form_1098": 9000, "gifts_by_cash_or_check": 3000})
    # line 4 = 12,000 - 7.5% x 120,000 = 3,000; line 5e = 10,000 (cap); line 10 = 9,000; line 14 = 3,000
    assert r.values["schedule_a_total"] == 25000 and r.values["uses_itemized"] is True
    assert r.values["taxable_income"] == 95000
    mfs = run(kb, 2024, {"filing_status": "mfs", "wages": 90000, "salt_income_or_sales_taxes": 7000})
    assert mfs.values["schedule_a_total"] == 5000


@pytest.mark.parametrize("status,wages,salt,want", [
    ("mfj", 550000, 50000, 25000),   # 40,000 - 30% x 50,000
    ("mfj", 600000, 50000, 10000),   # reduced to the $10,000 floor
    ("mfs", 300000, 30000, 12500),   # half of 40,000 - 30% x (300,000 - 250,000)
    ("single", 80000, 9000, 9000),   # at or under $10,000: no worksheet
    ("single", 400000, 60000, 40000),  # under the threshold: the full $40,000
])
def test_salt_phasedown_2025(kb, status, wages, salt, want):
    r = run(kb, 2025, {"filing_status": status, "wages": wages, "salt_income_or_sales_taxes": salt})
    assert r.values["schedule_a_total"] == want


def test_salt_worksheet_asks_for_excluded_income_only_when_needed(kb):
    small = run(kb, 2025, {"filing_status": "single", "wages": 80000, "salt_income_or_sales_taxes": 9000})
    assert "excluded_territory_income" not in {a["name"] for a in small.assumptions}
    big = run(kb, 2025, {"filing_status": "single", "wages": 80000, "salt_income_or_sales_taxes": 12000})
    assert "excluded_territory_income" in {a["name"] for a in big.assumptions}
    # excluded Puerto Rico income raises MAGI on worksheet line 4: 480,000 + 70,000 - 500,000 = 50,000 over
    pr = run(kb, 2025, {"filing_status": "single", "wages": 480000, "salt_income_or_sales_taxes": 50000,
                        "excluded_territory_income": 70000})
    assert pr.values["schedule_a_total"] == 25000
    assert run(kb, 2024, {"filing_status": "single", "wages": 900000,
                          "salt_income_or_sales_taxes": 50000}).values["schedule_a_total"] == 10000


def test_mortgage_insurance_premiums_2026_only(kb):
    facts = {"filing_status": "single", "wages": 104500, "mortgage_insurance_premiums": 1200,
             "mortgage_interest_form_1098": 15000}
    assert run(kb, 2026, facts).values["schedule_a_total"] == 15600  # 1,200 x (1 - 5,000 / 10,000)
    assert run(kb, 2025, facts).values["schedule_a_total"] == 15000  # no line 8d before 2026
    # married filing separately: $50,000, $500 steps, $5,000 divisor -> 2,100 rounds up to 2,500 -> half
    mfs = run(kb, 2026, {"filing_status": "mfs", "wages": 52100, "mortgage_insurance_premiums": 1000})
    assert mfs.values["schedule_a_total"] == 500
    assert run(kb, 2026, {**facts, "wages": 110000}).values["schedule_a_total"] == 15000


def test_charitable_floor_and_overall_limit_2026(kb):
    r = run(kb, 2026, {"filing_status": "single", "wages": 200000, "gifts_by_cash_or_check": 5000,
                       "salt_income_or_sales_taxes": 15000})
    assert r.values["schedule_a_total"] == 19000  # 15,000 + (5,000 - 0.5% x 200,000)
    assert run(kb, 2025, {"filing_status": "single", "wages": 200000, "gifts_by_cash_or_check": 5000,
                          "salt_income_or_sales_taxes": 15000}).values["schedule_a_total"] == 20000
    big = run(kb, 2026, {"filing_status": "mfj", "wages": 1000000, "salt_income_or_sales_taxes": 50000,
                         "mortgage_interest_form_1098": 30000, "gifts_by_cash_or_check": 50000})
    assert big.values["schedule_a_total"] == Decimal("80410")  # 85,000 - 5.4% x 85,000
    # only the excess over $768,700 is reduced: 770,000 - 768,700 = 1,300; SALT is phased to the $10,000 floor
    near = run(kb, 2026, {"filing_status": "mfj", "wages": 770000, "salt_income_or_sales_taxes": 20000,
                          "mortgage_interest_form_1098": 30000})
    assert near.values["schedule_a_total"] == 40000 - Decimal("0.054") * 1300


def test_2026_limits_guard_applies_only_to_a_given_total(kb):
    lines = {"filing_status": "single", "wages": 700000, "gifts_by_cash_or_check": 20000,
             "salt_income_or_sales_taxes": 20000}
    assert "itemized_limits_2026" not in guards(run(kb, 2026, lines, ["refund"]))
    total = {"filing_status": "single", "wages": 700000, "itemized_deductions": 40000}
    assert "itemized_limits_2026" in guards(run(kb, 2026, total, ["refund"]))


def test_mortgage_and_charitable_guards(kb):
    base = {"filing_status": "mfj", "wages": 400000, "mortgage_interest_form_1098": 40000,
            "salt_income_or_sales_taxes": 20000}
    assert not {"schedule_a_mortgage_limits", "schedule_a_charitable_limits"} & guards(run(kb, 2025, base, ["refund"]))
    assert "schedule_a_mortgage_limits" in guards(run(kb, 2025, {**base, "mortgage_debt_over_limit": True}, ["refund"]))
    assert "schedule_a_mortgage_limits" in guards(run(kb, 2025, {**base, "mortgage_proceeds_not_all_for_home": True},
                                                      ["refund"]))
    # a filer who takes the standard deduction is not screened
    small = {"filing_status": "mfj", "wages": 80000, "mortgage_interest_form_1098": 5000, "mortgage_debt_over_limit": True}
    assert "schedule_a_mortgage_limits" not in guards(run(kb, 2025, small, ["refund"]))
    # charitable: all gifts over 30% of AGI, noncash over 20%, or appreciated property
    assert "schedule_a_charitable_limits" in guards(run(kb, 2025, {**base, "gifts_by_cash_or_check": 120001}, ["refund"]))
    assert "schedule_a_charitable_limits" not in guards(run(kb, 2025, {**base, "gifts_by_cash_or_check": 120000},
                                                            ["refund"]))
    assert "schedule_a_charitable_limits" in guards(run(kb, 2025, {**base, "gifts_other_than_cash": 80001}, ["refund"]))
    assert "schedule_a_charitable_limits" in guards(run(kb, 2025, {**base, "gifts_other_than_cash": 1000,
                                                                   "noncash_gifts_include_appreciated_property": True},
                                                        ["refund"]))


def test_total_and_lines_together_is_a_conflict(kb):
    facts = {"filing_status": "single", "wages": 120000, "itemized_deductions": 30000,
             "medical_dental_expenses": 12000}
    wp = resolve({"tax_year": 2025, "facts": facts}, kb)
    assert [c["id"] for c in wp.conflicts] == ["schedule-a-total-and-lines"]
    assert {c.name: c for c in wp.conclusions}["deduction"].classification == "uncertain"
    plain = resolve({"tax_year": 2025, "facts": {**facts, "itemized_deductions": 0}}, kb)
    assert plain.conflicts == []
    assert "schedule_a_total" in {c.name for c in plain.conclusions}


def test_round_to():
    assert compile_expr("round_to(2 / 3, 3)").evaluate(lambda n: None) == Decimal("0.667")


@pytest.mark.parametrize("status,balances,want", [
    ("mfj", {"mortgage_post_2017_debt_average": 1000000}, 37500),        # 750/1000
    ("mfj", {"mortgage_pre_2018_debt_average": 600000, "mortgage_post_2017_debt_average": 400000}, 37500),
    ("mfj", {"mortgage_pre_2018_debt_average": 900000, "mortgage_post_2017_debt_average": 200000},
     Decimal("50000") * Decimal("0.818")),                               # line 11 = 900,000; 900/1100 = 0.818
    ("mfj", {"mortgage_grandfathered_debt_average": 1200000}, 50000),    # grandfathered debt is not limited
    ("mfj", {"mortgage_post_2017_debt_average": 700000}, 50000),         # under the limit: all deductible
    ("mfs", {"mortgage_post_2017_debt_average": 500000}, 37500),         # 375/500
])
def test_pub936_table1(kb, status, balances, want):
    r = run(kb, 2025, {"filing_status": status, "wages": 900000, "mortgage_interest_form_1098": 50000, **balances})
    assert r.values["schedule_a_total"] == want
    assert "schedule_a_mortgage_limits" not in guards(run(kb, 2025, {"filing_status": status, "wages": 900000,
                                                                      "mortgage_interest_form_1098": 50000,
                                                                      "mortgage_debt_over_limit": True, **balances},
                                                           ["refund"]))


def test_pub936_not_applied_for_2026(kb):
    facts = {"filing_status": "mfj", "wages": 300000, "mortgage_interest_form_1098": 45000,
             "mortgage_post_2017_debt_average": 900000}
    r = run(kb, 2026, facts, ["schedule_a_total", "refund"])
    assert r.values["schedule_a_total"] == 45000  # interest as entered; Pub. 936 for 2026 is not published
    assert "schedule_a_mortgage_limits" in guards(r)
    assert "schedule_a_mortgage_limits" in guards(run(kb, 2025, {**facts, "mortgage_debt_exceeds_home_value": True},
                                                      ["refund"]))


def test_pub526_worksheet2_examples(kb):
    s = {"filing_status": "single", "wages": 50000}
    t = ["schedule_a_total", "charitable_ws2_carryover", "refund"]
    a = run(kb, 2025, {**s, "charity_cg_property_50pct_org_fmv": 15000, "charity_other_non_50pct_org": 10000}, t)
    assert a.values["schedule_a_total"] == 25000 and a.values["charitable_ws2_carryover"] == 0
    b = run(kb, 2025, {**s, "charity_cash_50pct_org": 2000, "charity_cg_property_50pct_org_fmv": 28000,
                       "charity_other_non_50pct_org": 5000}, t)
    assert b.values["schedule_a_total"] == 17000 and b.values["charitable_ws2_carryover"] == 18000
    assert "schedule_a_charitable_limits" not in guards(b)  # the limits were applied
    # 20% limit for capital gain property to organizations that are not 50% limit organizations
    c = run(kb, 2024, {**s, "charity_cg_property_non_50pct_org": 20000}, t)
    assert c.values["schedule_a_total"] == 10000 and c.values["charitable_ws2_carryover"] == 10000


def test_pub526_guard_cases(kb):
    s = {"filing_status": "single", "wages": 50000, "charity_cash_50pct_org": 20000}
    assert "schedule_a_charitable_limits" not in guards(run(kb, 2025, s, ["refund"]))
    # the worksheet does not apply with a carryover from an earlier year
    assert "schedule_a_charitable_limits" in guards(run(kb, 2025, {**s, "charitable_carryover": 1000}, ["refund"]))
    # 2026: no Pub. 526 yet, so the categories are added unlimited and flagged
    r = run(kb, 2026, s, ["schedule_a_total", "refund"])
    assert r.values["schedule_a_total"] == 20000 - Decimal("0.005") * 50000
    assert "schedule_a_charitable_limits" in guards(r)


def test_charitable_lines_and_categories_conflict(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000, "gifts_by_cash_or_check": 500,
                                              "charity_cash_50pct_org": 2000}}, kb)
    assert [c["id"] for c in wp.conflicts] == ["charitable-lines-and-categories"]


@pytest.mark.parametrize("medical, want", [(0, 20000), (1000, 21000)])
def test_a_negative_agi_adds_nothing_to_the_medical_deduction(kb, medical, want):
    # AGI -68,000: line 3 = 7.5% x -68,000 = -5,100. IRC 213(a) allows the expenses paid to the extent they exceed
    # 7.5% of AGI, so line 4 is at most line 1: 0 or 1,000, not 5,100 or 6,100. Taxes 8,000 + interest 12,000.
    r = run(kb, 2025, {"filing_status": "single", "wages": 10000, "taxable_interest": 2000, "schedule_c_net_profit": -80000,
                       "medical_dental_expenses": medical, "salt_income_or_sales_taxes": 8000,
                       "mortgage_interest_form_1098": 12000}, ["schedule_a_total", "agi"])
    assert (r.values["agi"], r.values["schedule_a_total"]) == (-68000, want)
