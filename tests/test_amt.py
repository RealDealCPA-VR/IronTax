"""Alternative minimum tax (TODO 12.12): Form 6251 Parts I-III for 2024-2026.

Expected amounts are worked by hand from the stored Form 6251 and its instructions (irs-f6251-*, irs-i6251-*) and
the rate schedules; the AMT benchmark cases carry the same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

T = ["amt", "regular_tax", "total_tax"]


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, targets)


def trace(r):
    return {e["step"]: e["result"] for e in r.to_dict()["trace"]}


@pytest.mark.parametrize("year,facts,amt", [
    (2025, {"filing_status": "single", "wages": 200000, "amt_iso_adjustment": 200000}, 45483),
    (2025, {"filing_status": "single", "wages": 300000}, 0),
    (2024, {"filing_status": "mfj", "wages": 400000, "salt_income_or_sales_taxes": 30000, "salt_real_estate_taxes": 15000,
            "mortgage_interest_form_1098": 30000, "amt_iso_adjustment": 100000}, 17139),
    (2025, {"filing_status": "single", "wages": 150000, "ordinary_dividends": 100000, "qualified_dividends": 100000,
            "amt_iso_adjustment": 150000}, 30027),
    (2026, {"filing_status": "mfs", "wages": 300000, "amt_iso_adjustment": 400000}, Decimal("133792.75")),
    (2026, {"filing_status": "single", "wages": 700000}, 0),
    (2025, {"filing_status": "single", "wages": 50000}, 0),
])
def test_form_6251(kb, year, facts, amt):
    assert run(kb, year, facts).values["amt"] == amt


def test_exemption_phaseout_and_rate_break(kb):
    # 2025 single, ISO 600,000 on wages 200,000: line 4 = 800,000; exemption 88,100 - 25% x 173,650 = 44,687.50
    r = run(kb, 2025, {"filing_status": "single", "wages": 200000, "amt_iso_adjustment": 600000})
    t = trace(r)
    assert t["amt_line4"] == 800000 and t["amt_line6"] == Decimal("755312.50")
    assert t["amt_line7"] == Decimal("206705.50")  # 755,312.50 x 28% - 4,782
    # 2026: the phase-out starts at 500,000 and runs at 50%
    r = run(kb, 2026, {"filing_status": "single", "wages": 200000, "amt_iso_adjustment": 400000})
    assert trace(r)["amt_line6"] == Decimal("600000") - (Decimal("90100") - Decimal("50000"))
    # 2026 married filing jointly below 1,000,000 keeps the full 140,200
    r = run(kb, 2026, {"filing_status": "mfj", "wages": 400000, "amt_iso_adjustment": 400000})
    assert trace(r)["amt_line6"] == 800000 - 140200


def test_amt_feeds_line_18_and_credits(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 200000, "amt_iso_adjustment": 200000},
            ["amt", "regular_tax", "total_tax", "tax_before_credits"])
    assert r.values["tax_before_credits"] == r.values["regular_tax"] + r.values["amt"]


def test_itemized_total_screen(kb):
    base = {"filing_status": "single", "wages": 120000, "itemized_deductions": 20000}
    r = run(kb, 2025, base)
    assert r.values["amt"] == 0 and not r.missing  # upper bound 2 x 20,000 cannot reach line 10
    assert run(kb, 2025, {**base, "amt_iso_adjustment": 100000}).missing == ["itemized_taxes_line7"]
    assert run(kb, 2025, {**base, "amt_iso_adjustment": 100000, "itemized_taxes_line7": 12000}).values["amt"] == 15300


def test_seniors_deduction_is_added_back(kb):
    # Form 6251 line 1a subtracts Schedule 1-A line 37 (the enhanced deduction for seniors) from Form 1040 line 14.
    f = {"filing_status": "single", "wages": 60000, "taxpayer_65_or_older": True, "taxpayer_valid_ssn": True,
         "amt_iso_adjustment": 150000}
    r = run(kb, 2025, f, ["amt", "senior_deduction", "taxable_income"])
    t = trace(r)
    assert r.values["senior_deduction"] > 0
    assert t["amt_line1"] == r.values["taxable_income"] + r.values["senior_deduction"]


def test_remic_residual_interest_floor_on_line_4(kb):
    # TODO 12.12: Instructions for Form 6251 (2025), line 4 special rule for REMIC residual interests. Single,
    # wages 50,000: line 1 34,250 + line 2a 15,750 = 50,000, but Schedule E line 38(c) is 200,000, so line 4 is
    # 200,000. Line 6 = 200,000 - 88,100 = 111,900; line 7 = 26% = 29,094; regular tax (Tax Table, 34,250-34,300)
    # 3,875; AMT 25,219.
    f = {"filing_status": "single", "wages": 50000, "amt_remic_residual_interest": True}
    assert run(kb, 2025, f).missing == ["amt_remic_line38c"]
    r = run(kb, 2025, {**f, "amt_remic_line38c": 200000})
    t = trace(r)
    assert (t["amt_line4"], t["amt_line6"], t["amt_line7"]) == (200000, 111900, 29094)
    assert r.values["amt"] == 25219
    # Below line 4 the floor changes nothing.
    assert run(kb, 2025, {**f, "amt_remic_line38c": 1000}).values["amt"] == 0


@pytest.mark.parametrize("extra,text", [({"foreign_tax_credit": 100}, "foreign tax credit"),
                                        ({"amt_gains_refigured": True}, "refigured")])
def test_abstains(kb, extra, text):
    r = run(kb, 2025, {"filing_status": "single", "wages": 200000, "amt_iso_adjustment": 200000, **extra})
    assert r.abstained and text in " ".join(map(str, r.abstained.values()))
    # Without AMT income above the exemption nothing is needed.
    assert run(kb, 2025, {"filing_status": "single", "wages": 50000, **extra}).values["amt"] == 0
