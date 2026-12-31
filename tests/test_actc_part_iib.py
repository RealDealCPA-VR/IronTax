"""Schedule 8812 Part II-B, three or more qualifying children (TODO 12.8).

Line 21 is W-2 boxes 4 and 6 adjusted by the Additional Medicare Tax and RRTA Tax Worksheet, line 22 is one-half of
self-employment tax plus Schedule 2 payroll taxes, line 24 the EIC and excess social security withheld. Expected
amounts are worked by hand from the stored Schedules 8812 and their instructions; the actc-part-2b-* benchmark cases
carry the same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate


@pytest.mark.parametrize("year,facts,actc", [
    (2024, {"filing_status": "mfj", "wages": 4000, "taxable_interest": 12000, "qualifying_children_under_17": 3,
            "ss_tax_withheld": 248, "medicare_tax_withheld": 58}, "306"),
    (2025, {"filing_status": "hoh", "schedule_c_net_profit": 4000, "taxable_interest": 12000,
            "qualifying_children_under_17": 3, "taxpayer_valid_ssn": True}, "282.60"),
    (2026, {"filing_status": "mfj", "wages": 4500, "ordinary_dividends": 13000, "qualified_dividends": 13000,
            "qualifying_children_under_17": 4, "ss_tax_withheld": 279, "medicare_tax_withheld": 65.25,
            "taxpayer_valid_ssn": True}, "344.25"),
])
def test_hand_worked(kb, year, facts, actc):
    r = evaluate(kb.registry, year, facts, ["additional_child_tax_credit"])
    assert not r.missing and r.values["additional_child_tax_credit"] == Decimal(actc)


def test_line_24_and_two_children(kb):
    base = {"filing_status": "mfj", "wages": 4000, "taxable_interest": 12000, "qualifying_children_under_17": 3,
            "ss_tax_withheld": 248, "medicare_tax_withheld": 58}
    # excess social security withheld (Schedule 3 line 11) comes off line 23: 306 - 200 = 106 < line 20 (225)
    r = evaluate(kb.registry, 2024, {**base, "excess_ss_tax_withheld": 200}, ["additional_child_tax_credit"])
    assert r.values["additional_child_tax_credit"] == 225
    # Schedule 2 payroll taxes add to line 22
    r = evaluate(kb.registry, 2024, {**base, "uncollected_payroll_taxes": 100}, ["additional_child_tax_credit"])
    assert r.values["additional_child_tax_credit"] == 406
    # two children never reach Part II-B, and nothing is asked
    r = evaluate(kb.registry, 2024, {"filing_status": "mfj", "wages": 4000, "taxable_interest": 12000,
                                     "qualifying_children_under_17": 2}, ["additional_child_tax_credit"])
    assert not r.missing and r.values["additional_child_tax_credit"] == 225


def test_tier_1_rrta_taxes_on_line_21(kb):
    # Additional Medicare Tax and RRTA Tax Worksheet (2024), the first hand-worked case with railroad pay: W-2 boxes 4
    # and 6 are 0 and box 14 shows Tier 1 tax 248 and Medicare tax 58 (lines 8-11: 306, Form 8959 line 17 is 0), so
    # line 21 is 306 and the credit 306 as before. As an employee representative, one-half of Forms CT-2 lines 1 and 2
    # (524 and 116): 262 + 58 = 320.
    base = {"filing_status": "mfj", "wages": 4000, "taxable_interest": 12000, "qualifying_children_under_17": 3,
            "ss_tax_withheld": 0, "medicare_tax_withheld": 0, "rrta_compensation": 4000}
    r = evaluate(kb.registry, 2024, base, ["additional_child_tax_credit"])
    assert r.missing == ["rrta_employee_representative"]
    employee = {**base, "rrta_employee_representative": False, "rrta_tier1_tax": 248, "rrta_tier1_medicare_tax": 58}
    r = evaluate(kb.registry, 2024, employee, ["additional_child_tax_credit"])
    assert not r.missing and r.values["additional_child_tax_credit"] == 306
    rep = {**base, "rrta_employee_representative": True, "ct2_tier1_tax": 524, "ct2_tier1_medicare_tax": 116}
    r = evaluate(kb.registry, 2024, rep, ["additional_child_tax_credit"])
    assert not r.missing and r.values["additional_child_tax_credit"] == 320
    r = evaluate(kb.registry, 2024, {**employee, "rrta_both_kinds": True}, ["additional_child_tax_credit"])
    assert "employee representative" in r.abstained["additional_child_tax_credit"]
