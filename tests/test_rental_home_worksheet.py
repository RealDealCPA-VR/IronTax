"""Pub. 527 Worksheet 5-1: rental deductions for a dwelling unit used as a home, and expenses only for the rental."""
from decimal import Decimal

import pytest

from irontax import rentals
from irontax.knowledge import load_knowledge
from irontax.pipeline import render_markdown, resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def cottage(**kw):
    # 60 fair rental days and 30 personal days: line F = 60 / 90; used as a home (30 > 14).
    base = {"description": "Cottage", "type": 1, "fair_rental_days": 60, "personal_use_days": 30, "rents": 6000,
            "expenses": {"mortgage_interest": 6000, "taxes": 3000, "utilities": 1500, "insurance": 900,
                         "repairs": 600, "depreciation": 4500},
            "direct_expenses": {"advertising": 300, "commissions": 600}, "trade_or_business": False}
    return {**base, **kw}


def test_standard_deduction_limits_operating_expenses_and_carries_the_rest():
    # Rental portions: interest 4,000, taxes 2,000, utilities 1,000, insurance 600, repairs 400, depreciation 3,000.
    # Line 2d 900 (not divided); line 3 = 6,000 - 900 = 5,100; lines 4a 2,000, 4b 4,000, 4c 2,000: 4e 8,000, 4f
    # 5,100; line 5 0, so no depreciation (6e 0). Carried: 7a 2,900, 7b 3,000.
    r = rentals.prepare([cottage(itemizes_deductions=False)], 2025)
    row = r["rows"][0]
    ws = row["worksheet_5_1"]
    assert (ws["line2e"], ws["line3"], ws["line4e"], ws["line4f"], ws["line6e"], ws["line7a"], ws["line7b"]) == \
        (900, 5100, 8000, 5100, 0, 2900, 3000)
    # Line 4f spread pro rata (5,100 / 8,000) over insurance, mortgage interest, repairs, taxes and utilities.
    assert row["expenses"] == {5: 300, 8: 600, 9: Decimal("382.50"), 12: Decimal("2550.00"), 14: Decimal("255.00"),
                               16: Decimal("1275.00"), 17: Decimal("637.50")}
    assert (row["line20"], row["line21"], row["line22"]) == (6000, 0, 0)
    assert r["deduction_checks"] == [{"description": "Cottage", "itemizes": False}]


def test_itemizing_deducts_lines_2a_and_2b_in_full_even_beyond_the_rents():
    # Itemizing with 500 of the rental taxes over the SALT limit: line 2a 4,000, 2b 1,500, 2d 900 = 2e 6,400 > 6,000
    # rents: line 3 0, nothing on lines 4f or 6e, and a 400 nonpassive loss.
    r = rentals.prepare([cottage(itemizes_deductions=True, excess_real_estate_taxes=500, all_at_risk=True)], 2025)
    row = r["rows"][0]
    ws = row["worksheet_5_1"]
    assert (ws["line2a"], ws["line2b"], ws["line3"], ws["line4e"], ws["line7a"], ws["line7b"]) == \
        (4000, 1500, 0, 2500, 2500, 3000)
    assert (row["line21"], row["line22"]) == (-400, -400) and r["facts"]["rental_nonpassive_income"] == -400


def test_a_carryover_is_limited_even_with_net_income():
    # Rents 20,000 leave room: everything is allowed, the 1,000 operating carryover on line 19.
    r = rentals.prepare([cottage(rents=20000, itemizes_deductions=False, prior_operating_carryover=1000)], 2025)
    row = r["rows"][0]
    assert row["worksheet_5_1"]["line7a"] == 0 and row["expenses"][19] == 1000
    assert row["line21"] == 20000 - 900 - 8000 - 1000 - 3000


def test_direct_expenses_are_not_divided_on_a_unit_not_used_as_a_home():
    # 200 rental days and 10 personal days (not a home): the 1,050 of utilities are divided (1,000); the 300 of
    # advertising for the rental is not.
    r = rentals.prepare([{"description": "Duplex", "type": 2, "fair_rental_days": 200, "personal_use_days": 10,
                          "rents": 10000, "expenses": {"utilities": 1050}, "direct_expenses": {"advertising": 300},
                          "active_participation": True, "trade_or_business": False}], 2025)
    assert r["rows"][0]["expenses"] == {5: 300, 17: 1000}


@pytest.mark.parametrize("kw, message", [
    ({}, "itemizes_deductions"),
    ({"itemizes_deductions": False, "excess_mortgage_interest": 5}, "for a return that itemizes"),
    ({"itemizes_deductions": True, "excess_mortgage_interest": 4001}, "parts of the rental portions"),
    ({"rents": 30000, "itemizes_deductions": False}, "are for Pub. 527 Worksheet 5-1"),
    ({"personal_use_days": 5, "prior_depreciation_carryover": 100, "active_participation": True, "all_at_risk": True},
     "not used as a home this year"),
])
def test_worksheet_questions_and_refusals(kw, message):
    with pytest.raises(ValueError, match=message):
        rentals.prepare([cottage(**kw)], 2025)


def test_the_return_flags_a_deduction_choice_that_differs(kb):
    # The worksheet was figured as itemizing, but with no Schedule A the return takes the standard deduction.
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 80000},
                  "rentals": [cottage(itemizes_deductions=True, all_at_risk=True)]}, kb)
    assert any(e.get("kind") == "Pub. 527 Worksheet 5-1" for e in wp.escalations)
    md = render_markdown(wp)
    assert "Pub. 527 Worksheet 5-1, Cottage" in md and "line 7a" in md


def test_royalties_take_no_worksheet_keys():
    with pytest.raises(ValueError, match="royalties take only"):
        rentals.prepare([{"description": "Song", "type": 6, "rents": 100, "prior_operating_carryover": 5}], 2025)
