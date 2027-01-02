"""Comprehensive regression tests for the 28 domain-module audit fixes."""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import pytest

from irontax import (
    assets,
    casualty,
    cfc,
    debt_financed,
    excise_claims,
    fiduciary_k1,
    flowthrough,
    form4562,
    form4797,
    form5452,
    form6197,
    form6252,
    form6627,
    form8814,
    form8824,
    form8863,
    form8949,
    gifts,
    hvut,
    mining,
    payroll,
    pfic,
    rentals,
    schedule_k1,
    schedule_k1_1041,
    schedule_k1s,
    ubit,
    underpayment,
)
from irontax.errors import Abstain, ExprError
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def _val(wp, name: str) -> Decimal:
    c = {x.name: x for x in wp.conclusions}.get(name)
    return Decimal(str(c.value if c else wp.calculation["values"][name]))


# ── CRITICAL #1: payroll.py ────────────────────────────────────────────────────

def test_payroll_fica_exempt_does_not_double_subtract_or_exclude_futa():
    # $10,000 wages with both $6,000 FICA-exempt and $6,000 FUTA-exempt -> $4,000 taxable FUTA wages ($24.00 tax).
    case = {
        "tax_year": 2025, "state": "TX",
        "employees": [{"name": "Bob", "quarters": [{"wages": 10000, "fica_exempt": 6000, "futa_exempt": 6000}, {}, {}, {}]}],
    }
    r = payroll.figure(case, KB)
    f940 = r["form_940"]["case"]["facts"]
    assert f940["f940_line3"] == Decimal("10000")
    assert f940["f940_line4"] == Decimal("6000")
    assert f940["f940_line5"] == Decimal("0")
    assert f940["f940_line16a"] == Decimal("24.00")
    assert _val(r["form_940"]["work_product"], "f940_line12") == Decimal("24.00")
    assert r["w2s"][0]["box3"] == Decimal("4000") and r["w2s"][0]["box5"] == Decimal("4000")

    # $10,000 wages FICA-only exempt (futa_exempt=0) -> $7,000 taxable FUTA wages ($42.00 tax), $3,000 excess.
    case2 = {
        "tax_year": 2025, "state": "TX",
        "employees": [{"name": "Bob", "quarters": [{"wages": 10000, "fica_exempt": 10000, "futa_exempt": 0}, {}, {}, {}]}],
    }
    r2 = payroll.figure(case2, KB)
    f940_2 = r2["form_940"]["case"]["facts"]
    assert f940_2["f940_line4"] == Decimal("0")
    assert f940_2["f940_line5"] == Decimal("3000")
    assert f940_2["f940_line16a"] == Decimal("42.00")
    assert _val(r2["form_940"]["work_product"], "f940_line12") == Decimal("42.00")
    assert r2["w2s"][0]["box3"] == Decimal("0") and r2["w2s"][0]["box5"] == Decimal("0")


def test_payroll_f941_line8_third_party_sick_pay_reconciles():
    # $1,000 third-party sick pay where insurer withheld $76.50 employee FICA (f941_line8=-76.50), employer withheld 0.
    case = {
        "tax_year": 2025, "state": "TX",
        "employees": [{"name": "Pat", "quarters": [{"wages": 1000, "ss_withheld": 0, "medicare_withheld": 0}, {}, {}, {}]}],
        "quarter_facts": [{"f941_line8": -76.50, "f941_line13": 76.50}, {"f941_line13": 0}, {"f941_line13": 0}, {"f941_line13": 0}],
        "futa_facts": {"f940_line13": 0},
    }
    r = payroll.figure(case, KB)
    q1 = r["returns"][0]
    assert q1["case"]["facts"]["f941_line7"] == Decimal("0.00")
    assert _val(q1["work_product"], "f941_line10") == Decimal("76.50")
    assert payroll.reconciled(r)


def test_payroll_2027_and_nonfinite_raise_value_error():
    case = {"tax_year": 2027, "state": "TX", "employees": [{"name": "A", "quarters": [{"wages": 1000}]}]}
    with pytest.raises(ValueError, match="2027"):
        payroll.figure(case, KB)
    for bad in ("NaN", "Infinity"):
        with pytest.raises(ValueError, match="finite"):
            payroll.figure({"tax_year": 2025, "state": "TX", "employees": [{"name": "A", "quarters": [{"wages": bad}]}]}, KB)


# ── CRITICAL #2: form6252.py ───────────────────────────────────────────────────

def test_form6252_second_disposition_exception_does_not_shadow_453a():
    # $6M commercial land sold to related party with Part III exception "c": still owes section 453A interest!
    land = {
        "description": "Commercial land", "property_type": "capital",
        "date_acquired": "2010-01-01", "date_sold": "2025-06-01",
        "related_party": True, "buyer_can_depreciate": False,
        "second_disposition": {"exception": "c"},
        "selling_price": 6000000, "cost": 1000000, "payments": 0,
        "pledged": False, "section_453a_interest": False,
    }
    with pytest.raises(ValueError, match="more than \\$5 million"):
        form6252.prepare([land], 2025)
    out = form6252.prepare([{**land, "section_453a_interest": True}], 2025)
    assert out["rows"][0]["section_453a"]["applicable_pct"] == Decimal("0.166667")

    # $6M exempt farm with related-party second disposition (no Part III exception) + $1M non-exempt sale:
    # farm must NOT be counted in section 453A arising total!
    farm = {
        "description": "Farm", "property_type": "nondepreciable", "net_investment_income": False,
        "date_acquired": "2010-01-01", "date_sold": "2025-06-01",
        "related_party": True, "buyer_can_depreciate": False,
        "second_disposition": {"amount_realized": 500000},
        "selling_price": 6000000, "cost": 1000000, "payments": 0,
        "pledged": False, "section_453a_interest": False, "section_453a_exception": "farm",
    }
    lot = {
        "description": "Lot", "property_type": "capital",
        "date_acquired": "2015-01-01", "date_sold": "2025-06-01",
        "related_party": False, "selling_price": 1000000, "cost": 200000, "payments": 0,
        "pledged": False, "section_453a_interest": False,
    }
    out2 = form6252.prepare([farm, lot], 2025)
    assert "section_453a" not in out2["rows"][0] and "section_453a" not in out2["rows"][1]


def test_form6252_reduced_price_2026_2027_feb29_and_nonfinite():
    base = {
        "description": "Land", "property_type": "capital", "related_party": False,
        "date_acquired": "2024-02-29", "term": "long", "date_sold": "2025-06-01",
        "selling_price": 100000, "cost": 40000, "payments": 20000,
    }
    r = form6252.prepare([base], 2025)
    assert r["rows"][0]["term"] == "long"

    red = {**base, "date_acquired": "2010-01-01", "date_sold": "2023-06-01", "prior_payments": 40000,
           "reduced_selling_price": {"selling_price": 85000, "year": 2026, "prior_income": 24000,
                                     "future_installments": 45000}}
    for yr in (2026, 2027):
        with pytest.raises(ValueError, match="not stored"):
            form6252.prepare([red], yr)
    with pytest.raises(ValueError, match="not an amount"):
        form6252.prepare([{**base, "selling_price": "NaN"}], 2025)
    with pytest.raises(ValueError, match="contract price"):
        form6252.prepare([{**base, "like_kind_fmv": 90000, "like_kind_deferred_gain": 0}], 2025)


# ── CRITICAL #3: schedule_k1.py excess_distribution_sales ──────────────────────

def test_schedule_k1_excess_distribution_sales_folds_code_q_and_code_s():
    k1_q = {
        "partnership": "Q Fund", "beginning_basis": 10000,
        "box11q_long_term": 50000, "financial_institution": False,
        "box19a": 40000, "all_at_risk": True,
    }
    assert schedule_k1.excess_distribution_sales([k1_q], 2025) == []
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
                  "partnership_k1s": [k1_q]}, KB)
    assert wp.form_8949 == {}
    assert wp.schedule_k1["partnerships"][0]["ending_basis"] == Decimal("20000")

    k1_s = {
        "partnership": "S Fund", "beginning_basis": 10000,
        "box11s_long_term": 50000, "material_participation": True, "trading_business": False,
        "box19a": 40000, "all_at_risk": True,
    }
    assert schedule_k1.excess_distribution_sales([k1_s], 2025) == []
    wp2 = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
                   "partnership_k1s": [k1_s]}, KB)
    assert wp2.form_8949 == {}
    assert wp2.schedule_k1["partnerships"][0]["ending_basis"] == Decimal("20000")


# ── CRITICAL #4: pfic.py ───────────────────────────────────────────────────────

@pytest.mark.parametrize("fund, match", [
    ({"name": "Bad1", "kind": "qef", "ordinary_earnings": -5000, "net_capital_gain": 0}, "cannot be negative"),
    ({"name": "Bad2", "kind": "qef", "ordinary_earnings": 0, "net_capital_gain": -1000}, "cannot be negative"),
    ({"name": "Bad3", "kind": "qef", "ordinary_earnings": 1000, "net_capital_gain": 0, "excluded_ordinary": -1}, "cannot be negative"),
    ({"name": "Bad4", "kind": "qef", "ordinary_earnings": 1000, "net_capital_gain": 0, "excluded_ordinary": 2000}, "cannot exceed"),
    ({"name": "Bad5", "kind": "qef", "ordinary_earnings": 0, "net_capital_gain": 500, "excluded_capital_gain": 600}, "cannot exceed"),
    ({"name": "Bad6", "kind": "qef", "ordinary_earnings": "NaN", "net_capital_gain": 0}, "finite"),
    ({"name": "Bad7", "kind": "mtm", "fmv": "Infinity", "basis": 100}, "finite"),
])
def test_pfic_rejects_negative_qef_and_nonfinite(fund, match):
    with pytest.raises(ValueError, match=match):
        pfic.prepare({"pfics": [fund]}, 2025, KB.registry)


# ── HIGH: TY2027 fail-closed & form6627 / excise_claims / gifts ────────────────

def test_ty2027_fail_closed_no_keyerror_or_fabricated_authorities():
    # form6627 imported_substances
    with pytest.raises(ValueError, match="2027"):
        form6627.prepare({"imported_substances": [{"substance": "CCl4", "tons": 1,
                                                   "chemicals": [{"line": 14, "conversion_factor": 1.5}]}]},
                         2027, KB.registry)
    # gifts: prepare, schedule_b, estate_worksheets, _schedule_d
    with pytest.raises(ValueError, match="2027"):
        gifts.prepare({"gifts": [{"donee": "A", "value": 1000}]}, 2027, KB.registry)
    with pytest.raises(ValueError, match="2027"):
        gifts.schedule_b({"prior_periods": [{"period": "2020", "taxable_gifts": 600000}]}, 2027, KB.registry)
    with pytest.raises(ValueError, match="2027"):
        gifts.estate_worksheets({"lifetime_gifts": [{"period": "2020", "taxable_gifts": 600000}]}, 2027, KB.registry)
    # excise_claims: 720 Sch C and 8849 Sch 1, 2, 3, 6, 8
    with pytest.raises(ValueError, match="2027"):
        excise_claims.prepare({"fuel_claims": [{"line": "3a", "gallons": 5000, "type_of_use": 2}]}, 2027, KB.registry)
    for sch, claim in ((1, {"line": "3a", "gallons": 5000, "type_of_use": 2}),
                       (2, {"line": "1a", "gallons": 5000}),
                       (6, {"crn": 365, "amount": 500}),
                       (8, {"line": "1", "gallons": 5000})):
        with pytest.raises(ValueError, match="2027"):
            excise_claims.prepare_8849({"form_8849_schedule": sch, "fuel_claims": [claim]}, 2027, KB.registry)
    # form8863 & form8949: no fabricated 2027 authority IDs
    with pytest.raises(ValueError, match="2027"):
        form8863.authorities(2027)
    with pytest.raises(ValueError, match="2027"):
        form8863.prepare([{"qualified_expenses": 1000, "valid_ssn": True, "credit": "lifetime_learning"}], 2027)
    with pytest.raises(ValueError, match="2027"):
        form8949.authorities(2027)
    with pytest.raises(ValueError, match="2027"):
        form8949.prepare([{"description": "X", "date_acquired": "2020-01-01", "date_sold": "2027-01-02",
                           "proceeds": 100, "cost": 50}], 2027)


def test_form6627_allows_conversion_factor_over_one_and_rejects_zero_or_nonfinite():
    # Chlorine (Part II line 14 = $5.40/ton) with conversion_factor 1.97 (Carbon tetrachloride): 10 * 1.97 * 5.40 = 106.38
    out = form6627.prepare(
        {"imported_substances": [{"substance": "Carbon tetrachloride", "tons": 10,
                                  "chemicals": [{"line": 14, "conversion_factor": 1.97}]}]},
        2025, KB.registry,
    )
    assert out["facts"]["ex_imported_substances_tax"] == Decimal("106.38")
    for bad in (0, -0.5, "NaN", "Infinity"):
        with pytest.raises(ValueError):
            form6627.prepare(
                {"imported_substances": [{"substance": "X", "tons": 1,
                                          "chemicals": [{"line": 14, "conversion_factor": bad}]}]},
                2025, KB.registry,
            )


def test_excise_claims_line14_bounds_and_nonfinite():
    with pytest.raises(ValueError, match="not a Schedule C line"):
        excise_claims.prepare({"fuel_claims": [{"line": "14z", "amount": 100}]}, 2025, KB.registry)
    assert excise_claims.prepare({"fuel_claims": [{"line": "14j", "amount": 100}]}, 2025, KB.registry)["facts"]["ex_claims"] == 100
    with pytest.raises(ValueError, match="finite"):
        excise_claims.prepare({"fuel_claims": [{"line": "14a", "amount": "NaN"}]}, 2025, KB.registry)


# ── HIGH: rentals.py ───────────────────────────────────────────────────────────

def test_rentals_rejects_duplicate_description_negative_amounts_and_days_over_366():
    condo = {
        "description": "Condo", "type": 1, "fair_rental_days": 365, "personal_use_days": 0,
        "rents": 10000, "expenses": {"taxes": 30000}, "active_participation": True,
        "all_at_risk": True, "trade_or_business": False,
    }
    with pytest.raises(ValueError, match="duplicate rental description"):
        rentals.prepare([condo, {**condo, "expenses": {"taxes": 12000}}], 2025)
    with pytest.raises(ValueError, match="rents cannot be negative"):
        rentals.prepare([{**condo, "rents": -100}], 2025)
    with pytest.raises(ValueError, match="expenses cannot be negative"):
        rentals.prepare([{**condo, "expenses": {"taxes": -100}}], 2025)
    with pytest.raises(ValueError, match="direct_expenses cannot be negative"):
        rentals.prepare([{**condo, "direct_expenses": {"advertising": -50}}], 2025)
    with pytest.raises(ValueError, match="cannot exceed 366"):
        rentals.prepare([{**condo, "fair_rental_days": 300, "personal_use_days": 100}], 2025)
    with pytest.raises(ValueError, match="not an amount"):
        rentals.prepare([{**condo, "rents": "NaN"}], 2025)

    # Even if finish() is invoked with index-keyed activities sharing a description, allocations never overwrite.
    prepared = {"rows": [
        {"description": "Condo", "type": 1, "line3": Decimal(0), "line4": Decimal(0), "expenses": {},
         "line20": Decimal(20000), "line21": Decimal(-20000), "prior_unallowed": Decimal(0)},
        {"description": "Condo", "type": 1, "line3": Decimal(0), "line4": Decimal(0), "expenses": {},
         "line20": Decimal(2000), "line21": Decimal(-2000), "prior_unallowed": Decimal(0)},
    ]}
    acts = [
        {"property": "Condo", "rental_index": 0, "income": Decimal(0), "allowed": Decimal(10000), "unallowed": Decimal(10000)},
        {"property": "Condo", "rental_index": 1, "income": Decimal(0), "allowed": Decimal(1000), "unallowed": Decimal(1000)},
    ]
    out = rentals.finish(prepared, acts)
    assert [r["line22"] for r in out["rows"]] == [Decimal(-10000), Decimal(-1000)]
    assert out["rental_passive_reported"] == Decimal(-11000)


# ── HIGH: form4562.py ──────────────────────────────────────────────────────────

def test_form4562_mq_final_year_proration_acquired_check_unknown_keys_and_negatives():
    # 5-yr MQ4 asset ($10,000, placed 2020-11-01, disposed 2025-01-15): Year 6 full is 9.58% = $958.00;
    # Q1 early disposition prorates by 12.5 / 87.5 = 1/7 -> $136.86 (Reg. 1.168(d)-1(b)(3)(ii)).
    mq4 = {
        "description": "Press", "property_class": "5", "cost": 10000,
        "placed_in_service": "2020-11-01", "convention": "MQ4", "special_allowance_percent": 0,
        "disposed": {"date": "2025-01-15", "gross_sales_price": 5000, "net_investment_income": False},
    }
    r = form4562.prepare([mq4], 2025, KB.registry)
    assert r["rows"][0]["depreciation"] == Decimal("136.86")

    # Disposed in Q4 of final year (holds through end of recovery period) -> full $958.00.
    r_q4 = form4562.prepare([{**mq4, "disposed": {**mq4["disposed"], "date": "2025-11-20"}}], 2025, KB.registry)
    assert r_q4["rows"][0]["depreciation"] == Decimal("958.00")

    # _straight_line MQ4 final year early disposition in Q1: 1/7 of remaining 0.875 year = 0.125 year.
    p = KB.registry.rules["fed.ind.form_4562"].params
    params = {k: v.by_year[2025] for k, v in p.items()}
    sl_q1 = form4562._straight_line(Decimal(10000), 5, "MQ4", 6, date(2025, 1, 15), params)
    assert sl_q1 == Decimal("8500.00")  # Y1: 250 + Y2-Y5: 8000 + Y6 Q1: 250 (not 1750)

    # acquired > placed_in_service rejected (prevents OBBBA 100% bonus bypass).
    with pytest.raises(ValueError, match="cannot be after placed_in_service"):
        form4562.prepare([{"description": "X", "property_class": "5", "cost": 10000,
                           "placed_in_service": "2025-01-10", "acquired": "2025-06-01"}], 2025, KB.registry)

    # Unknown keys rejected on asset and disposed.
    with pytest.raises(ValueError, match="unknown keys"):
        form4562.prepare([{"description": "X", "property_class": "5", "cost": 10000,
                           "placed_in_service": "2025-03-01", "bonus_depreciation": False}], 2025, KB.registry)
    with pytest.raises(ValueError, match="unknown disposed keys"):
        form4562.prepare([{**mq4, "disposed": {**mq4["disposed"], "selling_price": 5000}}], 2025, KB.registry)

    # Negative cost / section_179 / non-finite rejected.
    with pytest.raises(ValueError, match="cost cannot be negative"):
        form4562.prepare([{"description": "X", "property_class": "5", "cost": -10000,
                           "placed_in_service": "2025-03-01"}], 2025, KB.registry)
    with pytest.raises(ValueError, match="section_179 cannot be negative"):
        form4562.prepare([{"description": "X", "property_class": "5", "cost": 10000, "section_179": -500,
                           "placed_in_service": "2025-03-01"}], 2025, KB.registry)
    with pytest.raises(ValueError, match="finite"):
        form4562.prepare([{"description": "X", "property_class": "5", "cost": "Infinity",
                           "placed_in_service": "2025-03-01"}], 2025, KB.registry)

    # _sale_197 allocates gross_sales_price by business_use.
    intg = {
        "description": "License", "property_class": "197", "cost": 36000, "business_use": 0.5,
        "placed_in_service": "2023-07-01",
        "disposed": {"date": "2025-04-15", "gross_sales_price": 40000, "net_investment_income": False,
                     "amortization": 300, "retained_same_transaction": False},
    }
    s197 = form4562.prepare([intg], 2025, KB.registry)["sales"][0]
    assert s197["gross_sales_price"] == Decimal("20000.00") and s197["cost"] == Decimal("18000.00")


# ── HIGH: form5452.py ──────────────────────────────────────────────────────────

def test_form5452_rounding_never_negative_preferred_priority_and_empty_decimal():
    # 4 x $1 common distributions with current_ep = 0.02: no negative from_current or nondividend > amount!
    dists = [{"date": f"2025-0{m}-01", "amount": 1} for m in (1, 2, 3, 4)]
    out = form5452.allocate(dists, Decimal("0.02"), Decimal("0"), 2025)
    assert out["from_current"] == Decimal("0.02")
    assert all(Decimal(0) <= r["from_current"] <= r["amount"] for r in out["rows"])
    assert all(Decimal(0) <= r["nondividend"] <= r["amount"] for r in out["rows"])

    # Same-date common listed before preferred: preferred takes accumulated E&P first (Rev. Rul. 69-440).
    same_day = [
        {"date": "2025-06-01", "amount": 1000, "class": "common", "current_ep_to_date": -200},
        {"date": "2025-06-01", "amount": 1000, "class": "preferred", "current_ep_to_date": -200},
    ]
    out2 = form5452.allocate(same_day, Decimal("-200"), Decimal("1100"), 2025)
    by_class = {r["class"]: r for r in out2["rows"]}
    assert by_class["preferred"]["from_accumulated"] == Decimal("900")
    assert by_class["common"]["from_accumulated"] == Decimal("0")

    # Empty distributions returns Decimal(0), not int(0).
    empty = form5452.allocate([], Decimal("0"), Decimal("0"), 2025)
    for k in ("total", "from_current", "from_accumulated", "nondividend"):
        assert isinstance(empty[k], Decimal) and empty[k] == Decimal(0)

    # Non-finite rejected.
    with pytest.raises(ValueError, match="finite"):
        form5452.allocate([{"date": "2025-06-01", "amount": "NaN"}], Decimal("0"), Decimal("0"), 2025)


# ── HIGH: hvut.py ──────────────────────────────────────────────────────────────

def test_hvut_validates_55000_weight_floor_on_increases_and_credits():
    with pytest.raises(ValueError, match="55,000"):
        hvut.prepare({"weight_increases": [{"vin": "V1", "month": "November", "from_weight": 40000, "to_weight": 60000}]},
                     2025, KB.registry)
    with pytest.raises(ValueError, match="55,000"):
        hvut.prepare({"credits": [{"vin": "V1", "reason": "sold", "tax_paid": 550, "weight": 40000, "month": "October"}]},
                     2025, KB.registry)
    with pytest.raises(ValueError, match="finite"):
        hvut.prepare({"vehicles": [{"vin": "V1", "weight": "Infinity"}]}, 2025, KB.registry)


# ── HIGH: schedule_k1.py, schedule_k1s.py, schedule_k1_1041.py ────────────────

def test_schedule_k1_hardening_8582_ebl_and_form_6198():
    # _d raises ValueError (not ConversionSyntax/InvalidOperation) on invalid or non-finite values.
    for bad in ("abc", None, "NaN", "Infinity", True):
        with pytest.raises(ValueError):
            schedule_k1._d(bad)

    # allocate_8582 never produces negative special or allowed on rounding remainders.
    acts = [
        {"partnership": f"P{i}", "class": "rental_real_estate", "part": "IV",
         "income": Decimal(0), "loss": loss, "prior": Decimal(0)}
        for i, loss in enumerate([Decimal("1"), Decimal("1"), Decimal("1"), Decimal("0.01")], 1)
    ]
    rows = schedule_k1.allocate_8582(acts, Decimal("-3.01"), Decimal("0.02"))
    assert sum(r["special"] for r in rows) == Decimal("0.02")
    assert sum(r["unallowed"] for r in rows) == Decimal("2.99")
    assert all(r["special"] >= 0 and r["allowed"] >= 0 and r["unallowed"] >= 0 for r in rows)

    # k1_business_losses uses post-at-risk loss (IRC 461(l)(6)), not pre-at-risk allowed ordinary loss.
    k1_at_risk = {
        "partnership": "P1", "beginning_basis": 600000, "liabilities_begin": 500000, "liabilities_end": 500000,
        "box1": -500000, "material_participation": True, "trading_business": False,
        "all_at_risk": False, "at_risk": {"nonrecourse_begin": 500000, "nonrecourse_end": 500000},
    }
    prep = schedule_k1.prepare([k1_at_risk], 2025)
    assert prep["rows"][0]["form_6198"]["line21"] == Decimal("-100000")
    assert prep["facts"]["k1_business_losses"] == Decimal("100000")

    # Form 6198 includes box18a/18b on line 7 and box18c/19c on line 9, rejects negative prior_at_risk,
    # and enforces all_at_risk=False on deduction-only K-1s (box13h).
    k1_6198 = {
        "partnership": "P2", "beginning_basis": 100000, "liabilities_begin": 0, "liabilities_end": 0,
        "box1": -80000, "box18a": 5000, "box18b": 2000, "box18c": 20000, "box19c": 10000,
        "liquidating_distribution": False, "material_participation": True, "trading_business": False,
        "all_at_risk": False, "at_risk": {"nonrecourse_begin": 0, "nonrecourse_end": 0},
    }
    f6198 = schedule_k1.prepare([k1_6198], 2025)["rows"][0]["form_6198"]
    assert f6198["line7"] == Decimal("7000")
    assert f6198["line9"] == Decimal("30000")
    assert f6198["line10b"] == Decimal("77000")
    assert f6198["line21"] == Decimal("-77000")

    with pytest.raises(ValueError, match="prior_at_risk can't be negative"):
        schedule_k1.prepare([{**k1_6198, "prior_at_risk": -10000}], 2025)
    with pytest.raises(ValueError, match="box13h"):
        schedule_k1.prepare([{"partnership": "P3", "beginning_basis": 10000, "box13h": 5000,
                              "all_at_risk": False}], 2025)

    # schedule_k1s: deduction-only all_at_risk=False refused; box12l works in 2026 (irs-i1120ssk-2026-draft.txt:457)
    # and is blocked for unstored 2027.
    with pytest.raises(ValueError, match="box13h"):
        schedule_k1s.prepare([{"corporation": "S1", "beginning_stock_basis": 10000, "box12h": 5000,
                               "all_at_risk": False}], 2025)
    with pytest.raises(ValueError, match="2027"):
        schedule_k1s.prepare([{"corporation": "S1", "beginning_stock_basis": 10000, "box12l": 500}], 2027)

    # schedule_k1_1041: does not alias caller box14i dict, rejects bool in _d.
    qbi_in = {"amount": 5000}
    res_1041 = schedule_k1_1041.prepare([{"estate_or_trust": "T", "box14i": qbi_in}], 2025)
    assert res_1041["qbi"][0] is not qbi_in
    with pytest.raises(ValueError, match="must be a number"):
        schedule_k1_1041.prepare([{"estate_or_trust": "T", "box1": True}], 2025)


# ── HIGH: fiduciary_k1.py & flowthrough.py ────────────────────────────────────

def test_fiduciary_k1_rejects_both_dni_classes_and_separate_shares():
    case = {
        "governing_instrument_allocates_classes": False,
        "beneficiaries": [{"name": "A", "other_amounts": 25000}, {"name": "B", "other_amounts": 25000}],
        "dni_classes": {"box1": 10000},
        "separate_shares": [
            {"name": "S1", "beneficiaries": ["A"], "dni_classes": {"box1": 25000}},
            {"name": "S2", "beneficiaries": ["B"], "dni_classes": {"box1": 25000}},
        ],
    }
    with pytest.raises(ValueError, match="not both"):
        fiduciary_k1.allocate(case, {"fid_sch_b_line7": 10000})

    # Tier rounding consistency: included == first + second.
    case2 = {
        "governing_instrument_allocates_classes": False,
        "beneficiaries": [
            {"name": "A", "income_required": 1, "other_amounts": 1},
            {"name": "B", "income_required": 1, "other_amounts": 1},
            {"name": "C", "income_required": 1, "other_amounts": 1},
        ],
        "dni_classes": {"box1": Decimal("1.00")},
    }
    rows = fiduciary_k1.allocate(case2, {"fid_sch_b_line7": Decimal("1.00")})
    for r in rows:
        assert r["included"] == r["first"] + r["second"]


def test_flowthrough_scorp_enpi_tax_guard_and_strict_general_partner_bool():
    # S-corp with excess net passive income tax + closing_of_books must hit the ENPI guard.
    scorp_case = {
        "tax_year": 2025, "return": "1120S",
        "facts": {
            "scorp_gross_receipts": 200000,
            "scorp_aep_at_year_end": True,
            "scorp_passive_investment_income": 150000,
            "scorp_k_interest": 150000,
            "scorp_enpi_taxable_income": 100000,
        },
        "closing_of_books": {
            "election": "section_1377a2", "date": "2025-06-30",
            "first_part_facts": {"scorp_gross_receipts": 100000, "scorp_k_interest": 75000},
        },
        "owners": [
            {"name": "A", "owner_type": "trust", "holdings": [{"from": "2025-01-01", "to": "2025-06-30", "share": 100}]},
            {"name": "B", "owner_type": "trust", "holdings": [{"from": "2025-07-01", "to": "2025-12-31", "share": 100}]},
        ],
    }
    with pytest.raises(ValueError, match="excess net passive income tax"):
        flowthrough.simulate(scorp_case, KB)

    # Non-boolean general_partner="false" must be rejected instead of charging 15.3% SE tax.
    pship_case = {
        "tax_year": 2025, "return": "1065",
        "facts": {"pship_gross_receipts": 100000},
        "owners": [{"name": "LP", "share": 100, "general_partner": "false",
                    "k1": {"beginning_basis": 0, "material_participation": True, "trading_business": False},
                    "case": {"facts": {"filing_status": "single"}}}],
    }
    with pytest.raises(ValueError, match="general_partner must be true or false"):
        flowthrough.simulate(pship_case, KB)

    # Negative guaranteed payments / distributions rejected.
    pship_neg = {
        "tax_year": 2025, "return": "1065",
        "facts": {"pship_gross_receipts": 100000},
        "owners": [{"name": "GP", "share": 100, "general_partner": True, "guaranteed_payments_services": -5000,
                    "owner_type": "trust"}],
    }
    with pytest.raises(ValueError, match="cannot be negative"):
        flowthrough.simulate(pship_neg, KB)


# ── HIGH: form8824.py, form8949.py, form4797.py ───────────────────────────────

def test_form8824_installment_note_pledge_and_unknown_keys():
    ex = {
        "description": "Land", "real_property": True, "property_use": "investment", "related_party": False,
        "date_acquired": "2015-01-01", "date_transferred": "2025-03-01",
        "date_identified": "2025-03-20", "date_received": "2025-05-01",
        "adjusted_basis": 100000, "like_kind_received_fmv": 200000,
        "installment_note": {
            "face": 200000, "payments": 0, "pledged": True,
            "pledge_proceeds": 50000, "payments_before_pledge": 0,
            "section_453a_interest": False,
        },
    }
    out = form8824.prepare([ex], 2025)
    f6252 = form6252.prepare(out["installment_sales"], 2025)
    assert f6252["rows"][0]["pledge_payment"] == Decimal("50000")
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
                  "like_kind_exchanges": [ex]}, KB)
    assert _val(wp, "agi") > 50000

    # Unknown top-level key rejected.
    with pytest.raises(ValueError, match="unknown keys"):
        form8824.prepare([{**ex, "boot": 50000}], 2025)

    # Feb 29 acquisition works with explicit term.
    feb29 = {**ex, "date_acquired": "2024-02-29", "term": "long"}
    assert form8824.prepare([feb29], 2025)["rows"][0]["term"] == "long"


def test_form8949_and_form4797_holding_term_strict_bool_and_validation():
    # Rev. Rul. 66-7 end-of-month rule: Feb 28 (non-leap) -> Feb 29 (leap) is exactly 1 year = short-term!
    assert form8949.holding_term("2023-02-28", date(2024, 2, 29)) == "short"
    assert form8949.holding_term("2023-02-28", date(2024, 3, 1)) == "long"
    assert form8949.holding_term("2024-02-28", date(2025, 2, 28)) == "short"
    assert form8949.holding_term("2024-02-28", date(2025, 3, 1)) == "long"

    base8949 = {"description": "ABC", "date_acquired": "2020-01-01", "date_sold": "2025-06-01",
                "proceeds": 1000, "cost": 500}
    with pytest.raises(ValueError, match="basis_reported must be true or false"):
        form8949.prepare([{**base8949, "basis_reported": "false"}], 2025)
    with pytest.raises(ValueError, match="not an amount"):
        form8949.prepare([{**base8949, "proceeds": "NaN"}], 2025)
    with pytest.raises(ValueError, match="unknown keys"):
        form8949.prepare([{**base8949, "adjustments": 10}], 2025)

    base4797 = {"description": "Equip", "property_type": "1245", "date_acquired": "2020-01-01",
                "date_sold": "2025-06-01", "gross_sales_price": 10000, "cost": 5000, "depreciation": 0,
                "net_investment_income": False}
    for bad_field in ("depreciation", "cost", "gross_sales_price"):
        with pytest.raises(ValueError, match="cannot be negative"):
            form4797.prepare([{**base4797, bad_field: -100}], 2025)
    with pytest.raises(ValueError, match="unknown keys"):
        form4797.prepare([{**base4797, "expense_of_sale": 500}], 2025)
    assert form4797.prepare([{**base4797, "date_acquired": "2024-02-29", "term": "long"}], 2025)["rows"][0]["term"] == "long"


# ── HIGH: underpayment.py & assets.py ─────────────────────────────────────────

def test_underpayment_ca_empty_ends_abstains_and_pairs_validate():
    with pytest.raises(Abstain):
        underpayment.ca_dated_penalty(
            {"due": ["2026-04-15", "2026-06-15", "2026-09-15", "2027-01-15"], "ends": []},
            {"r1": "0.07", "y1": 365, "r2": "0.07", "y2": 365},
            1000, 1000, 1000, 1000, 0, 0, 0, 0,
        )
    for bad in ("abc", "NaN", "Infinity"):
        with pytest.raises(ExprError):
            underpayment._pairs(["2025-04-15", bad])


def test_assets_save_and_regress_preserves_structured_cases(tmp_path):
    case = {
        "tax_year": 2025,
        "facts": {"filing_status": "single", "wages": 50000},
        "transactions": [{"description": "Stock", "date_acquired": "2020-01-01", "date_sold": "2025-06-01",
                          "proceeds": 20000, "cost": 10000}],
    }
    path = assets.save_asset(
        case, verified_by="A. CPA", issue="fed.ind.tax_liability",
        counterexamples=[{"facts": {"wages": 60000}, "note": "higher wages"}],
        directory=tmp_path, kb=KB,
    )
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert "case" in saved and "transactions" in saved["case"]
    rep = assets.regress(tmp_path, KB)
    assert rep == [{"id": saved["id"], "ok": True, "detail": "", "verified_by": "A. CPA"}]


# ── MEDIUM / Systemic: ubit, mining, form6197, form8863, casualty, cfc, debt_financed, form8814 ──

def test_ubit_allocate_never_overallocates_and_rejects_nonfinite():
    rows = [
        {"ut_line16": Decimal("50"), "nol_carryover": Decimal("10.02")},
        {"ut_line16": Decimal("50"), "nol_carryover": Decimal("10.02")},
        {"ut_line16": Decimal("50"), "nol_carryover": Decimal("0")},
    ]
    alloc = ubit._allocate(Decimal("100"), rows)
    assert sum(alloc) == Decimal("100.00")
    assert all(Decimal(0) <= a <= Decimal("50") for a in alloc)
    with pytest.raises(ValueError, match="finite"):
        ubit.prepare({"unrelated_trades": [{"activity": "Shop", "income": "NaN"}]}, 2025, KB.registry)


def test_mining_read_skips_malformed_jsonl_lines(tmp_path):
    log = tmp_path / mining.LOG
    good = {"time": "2025-01-01T00:00:00", "question": "What is section 247 deduction?",
            "answer": "40% deduction.", "citations": [{"source": "irs-i1120-2025", "quote": "public utilities"}]}
    bad_lines = [
        "{not json",
        json.dumps({"question": "missing citations"}),
        json.dumps({"question": "bad cits", "answer": "a", "time": "2025-01-01", "citations": [{"source": "only"}]}),
        json.dumps({"question": "missing time", "answer": "a", "citations": [{"source": "s", "quote": "q"}]}),
        json.dumps(good),
        json.dumps(good),
        json.dumps(good),
    ]
    log.write_text("\n".join(bad_lines) + "\n", encoding="utf-8")
    proposals = mining.mine(KB, tmp_path, min_count=3)
    assert len(proposals) == 1 and proposals[0]["asked"] == 3


def test_systemic_finite_decimal_guards_across_remaining_modules():
    with pytest.raises(ValueError, match="finite"):
        form6197.prepare({"automobiles": [{"model": "X", "mpg": 15, "sold": "Infinity"}]}, 2025, KB.registry)
    with pytest.raises(ValueError, match="finite"):
        form6197.prepare({"automobiles": [{"model": "X", "mpg": "NaN", "sold": 1}]}, 2025, KB.registry)
    with pytest.raises(ValueError, match="finite"):
        form8863.prepare([{"qualified_expenses": "NaN", "credit": "lifetime_learning"}], 2025)
    with pytest.raises(ValueError, match="unknown keys"):
        form8863.prepare([{"qualified_expenses": 1000, "credit": "lifetime_learning", "tuition": 500}], 2025)
    with pytest.raises(ValueError, match="finite"):
        casualty.prepare({"casualties": [{"event": "Storm", "declared_disaster": True,
                                          "properties": [{"basis": "NaN", "fmv_before": 100, "fmv_after": 50}]}]},
                         2025, KB.registry)
    with pytest.raises(ValueError, match="finite"):
        cfc.prepare({"cfcs": [{"name": "Alpha", "tested_income": "NaN"}]}, 2025, KB.registry)
    with pytest.raises(ValueError, match="finite"):
        debt_financed.prepare([{"amount": "NaN", "owned_20_or_more": False,
                                "average_indebtedness_pct": 0.5, "allocable_interest": 100}])
    with pytest.raises(ValueError, match="finite"):
        form8814.prepare([{"taxable_interest": "Infinity"}], 2025, KB.registry)
