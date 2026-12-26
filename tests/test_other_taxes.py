"""Additional Medicare Tax (Form 8959) and net investment income tax (Form 8960), TODO 12.6.

Expected amounts are worked by hand from the stored forms and instructions (irs-f8959-*, irs-i8959-*,
irs-f8960-*, irs-i8960-*); the benchmark cases amt-* and niit-* carry the same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

T = ("additional_medicare_tax", "additional_medicare_withholding", "niit", "total_tax", "total_payments")


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, list(targets))


@pytest.mark.parametrize("year,facts,amt,withheld,niit", [
    (2024, {"filing_status": "single", "wages": 250000, "taxable_interest": 10000}, "450", "450", "380"),
    (2024, {"filing_status": "single", "wages": 300000, "employer_withheld_additional_medicare": False,
            "medicare_tax_withheld": 5000}, "900", "650", "0"),
    # self-employment income above what the wages leave of the $250,000 joint threshold (Part II)
    (2025, {"filing_status": "mfj", "wages": 230000, "ss_wages": 230000, "schedule_c_net_profit": 60000,
            "qbi_deduction": 0}, "318.69", "270", "0"),
    # W-2 box 5 above box 1, married filing separately ($125,000)
    (2025, {"filing_status": "mfs", "wages": 120000, "medicare_wages_same_as_wages": False,
            "medicare_wages": 143500}, "166.50", "0", "0"),
    (2026, {"filing_status": "single", "wages": 150000, "other_income": 100000, "niit_other_investment_income": 80000,
            "schedule_d_long_term_transactions": 20000, "niit_investment_expenses": 5000}, "0", "0", "2660"),
    # RRTA compensation: its own threshold, and the RRTA employer's withholding over $200,000
    (2026, {"filing_status": "single", "rrta_compensation": 230000}, "270", "270", "0"),
])
def test_hand_worked(kb, year, facts, amt, withheld, niit):
    r = run(kb, year, facts)
    assert not r.missing and not r.abstained
    assert r.values["additional_medicare_tax"] == Decimal(amt)
    assert r.values["additional_medicare_withholding"] == Decimal(withheld)
    assert r.values["niit"] == Decimal(niit)


def test_both_reach_total_tax_and_payments(kb):
    base = {"filing_status": "single", "wages": 250000, "taxable_interest": 10000}
    r, r0 = run(kb, 2024, base), run(kb, 2024, {**base, "other_taxes": 0})
    assert r.values["total_tax"] == r0.values["total_tax"]
    r2 = run(kb, 2024, {**base, "wages": 199000, "taxable_interest": 0}, ["total_tax", "regular_tax", "total_payments"])
    assert r2.values["total_tax"] == r2.values["regular_tax"] and r2.values["total_payments"] == 0
    # 450 + 380 above the income tax, and the 450 withheld counts as a payment
    r3 = run(kb, 2024, base, ["total_tax", "income_tax_after_credits", "total_payments"])
    assert r3.values["total_tax"] - r3.values["income_tax_after_credits"] == 830
    assert r3.values["total_payments"] == 450


def test_questions_are_asked_only_when_needed(kb):
    # box 6 is needed only when the employer-withholding assumption is refused above $200,000
    r = run(kb, 2024, {"filing_status": "single", "wages": 300000, "employer_withheld_additional_medicare": False})
    assert r.missing == ["medicare_tax_withheld"]
    r = run(kb, 2024, {"filing_status": "single", "wages": 150000, "employer_withheld_additional_medicare": False})
    assert not r.missing
    # box 5 is needed when it differs from box 1
    r = run(kb, 2025, {"filing_status": "single", "wages": 150000, "medicare_wages_same_as_wages": False})
    assert r.missing == ["medicare_wages"]
    # stated zero tips and Form 8919 wages change nothing
    r = run(kb, 2025, {"filing_status": "single", "wages": 150000, "unreported_tips_4137": 0, "wages_8919": 0})
    assert not r.missing and r.values["additional_medicare_tax"] == 0
    # unreported tips count toward line 4
    r = run(kb, 2025, {"filing_status": "single", "wages": 195000, "unreported_tips_4137": 10000})
    assert r.values["additional_medicare_tax"] == 45


def test_niit_lines(kb):
    # a capital loss on line 7 reduces investment income; line 12 is never below zero
    r = run(kb, 2025, {"filing_status": "single", "wages": 300000, "taxable_interest": 1000,
                       "schedule_d_short_term_transactions": -10000})
    assert r.values["niit"] == 0
    # qualifying surviving spouse uses the $250,000 threshold
    r = run(kb, 2025, {"filing_status": "qss", "wages": 240000, "ordinary_dividends": 20000,
                       "qualified_dividends": 20000})
    assert r.values["niit"] == Decimal("380")
    # CFC/PFIC adjustments abstain, but only above the threshold
    r = run(kb, 2025, {"filing_status": "single", "wages": 300000, "taxable_interest": 1000, "owns_cfc_or_pfic": True})
    assert "niit" in r.abstained and "CFC" in r.abstained["niit"]
    r = run(kb, 2025, {"filing_status": "single", "wages": 100000, "taxable_interest": 1000, "owns_cfc_or_pfic": True})
    assert r.values["niit"] == 0
