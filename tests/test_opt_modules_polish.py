"""Comprehensive regression tests for the 28 domain-module polish pass (P1, P2, P3)."""
from __future__ import annotations

import concurrent.futures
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
from irontax.errors import ExprError, IronTaxError
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


# ── 1. underpayment.py ────────────────────────────────────────────────────────

def test_underpayment_holidays_negatives_and_bounds():
    # MLK Day: Jan 15, 2028 is Sat -> Sun 16 -> Mon 17 MLK Day -> Tue Jan 18, 2028 timely.
    due_2027 = ["2027-04-15", "2027-06-15", "2027-09-15", "2028-01-15"]
    assert underpayment.in_column("2028-01-18", 3, due_2027) is True
    assert underpayment.in_column("2028-01-19", 3, due_2027) is False
    # Jan 15, 2024 is Mon (MLK Day) -> Tue Jan 16, 2024 timely.
    due_2023 = ["2023-04-15", "2023-06-15", "2023-09-15", "2024-01-15"]
    assert underpayment.in_column("2024-01-16", 3, due_2023) is True
    # DC Emancipation Day: Apr 15, 2023 is Sat -> Sun 16 -> Mon 17 observed -> Tue Apr 18, 2023 timely.
    assert underpayment.in_column("2023-04-18", 0, due_2023) is True
    assert underpayment.in_column("2023-04-19", 0, due_2023) is False
    # Apr 16, 2022 is Sat -> Fri Apr 15 observed -> Sat 16 -> Sun 17 -> Mon Apr 18, 2022 timely.
    due_2022 = ["2022-04-15", "2022-06-15", "2022-09-15", "2023-01-15"]
    assert underpayment.in_column("2022-04-18", 0, due_2022) is True
    # Negative payments rejected in _pairs and installment_penalty.
    with pytest.raises(ExprError, match="cannot be negative"):
        underpayment._pairs(["2025-04-15", -500])
    with pytest.raises(ExprError, match="cannot be negative"):
        underpayment.installment_penalty(
            [1000, 1000, 1000, 1000], [("2025-04-15", -100)],
            ["2025-04-15", "2025-06-15", "2025-09-15", "2026-01-15"],
            ["2025-06-30", "2025-09-30", "2025-12-31", "2026-04-15"],
            ["0.07"] * 4, [365] * 4,
        )
    # Column bounds checked.
    for bad_col in (-1, 4, True):
        with pytest.raises(ExprError):
            underpayment.in_column("2025-04-15", bad_col, ["2025-04-15", "2025-06-15", "2025-09-15", "2026-01-15"])
    # Overflow guard via money.D().
    with pytest.raises(ExprError, match="out of supported range"):
        underpayment._pairs(["2025-04-15", "1e1000000"])


# ── 2. form8824.py ────────────────────────────────────────────────────────────

def _ex(**kw):
    base = {
        "description": "Warehouse", "real_property": True, "property_use": "investment", "related_party": False,
        "date_acquired": "2018-01-01", "date_transferred": "2025-03-01", "date_identified": "2025-03-20",
        "date_received": "2025-05-01", "adjusted_basis": 100000, "like_kind_received_fmv": 250000,
    }
    base.update(kw)
    return base


def test_form8824_dates_extension_cash_nonneg_bool_and_allocate():
    # Reverse exchange dates rejected.
    with pytest.raises(ValueError, match="before date_transferred"):
        form8824.prepare([_ex(date_received="2025-02-01")], 2025)
    with pytest.raises(ValueError, match="before date_transferred"):
        form8824.prepare([_ex(date_identified="2025-02-01")], 2025)

    # IRC 1031(a)(3)(B)(ii) return-due-date cap (2025 transfer -> unextended due 2026-04-15).
    late = _ex(date_transferred="2025-11-15", date_identified="2025-12-20", date_received="2026-05-01")
    with pytest.raises(ValueError, match="return_extended"):
        form8824.prepare([late], 2025)
    with pytest.raises(ValueError, match="1031\\(a\\)\\(3\\)\\(B\\)\\(ii\\)"):
        form8824.prepare([{**late, "return_extended": False}], 2025)
    assert form8824.prepare([{**late, "return_extended": True}], 2025)["rows"][0]["lines"][19] == 150000
    # DC Emancipation Day shift on Apr 15, 2023 -> Apr 18, 2023 unextended due date.
    emanc = _ex(date_transferred="2022-11-15", date_identified="2022-12-20", date_received="2023-04-18")
    assert form8824.prepare([emanc], 2022)["rows"][0]["lines"][19] == 150000

    # Simultaneous cash_received and cash_paid rejected; non-like-kind received_properties + cash_paid allowed.
    with pytest.raises(ValueError, match="net cash"):
        form8824.prepare([_ex(cash_received=10000, cash_paid=5000)], 2025)
    ok_boot = _ex(
        cash_paid=5000,
        received_properties=[{"description": "Land", "fmv": 200000, "like_kind": True},
                             {"description": "Equipment", "fmv": 10000, "like_kind": False}],
    )
    del ok_boot["like_kind_received_fmv"]
    assert form8824.prepare([ok_boot], 2025)["rows"][0]["lines"][15] == 10000

    # Non-negativity and strict bool checks.
    for field in ("cash_received", "liabilities_relieved", "liabilities_assumed", "cash_paid", "exchange_expenses",
                  "section_1245_depreciation", "adjusted_basis", "like_kind_received_fmv"):
        with pytest.raises(ValueError, match="cannot be negative"):
            form8824.prepare([_ex(**{field: -1})], 2025)
    for flag in ("related_party_sold_in", "multi_asset", "partly_home", "related_party_disposition", "return_extended"):
        with pytest.raises(ValueError, match="true or false"):
            form8824.prepare([_ex(**{flag: "false"})], 2025)

    # _allocate never produces negative -0.01 share.
    props = [{"description": f"P{i}", "fmv": Decimal(100), "like_kind": True} for i in range(4)]
    bases = form8824._allocate(props, Decimal("0.02"))
    assert sum(b["basis"] for b in bases) == Decimal("0.02")
    assert all(b["basis"] >= 0 for b in bases)


# ── 3. excise_claims.py ───────────────────────────────────────────────────────

def test_excise_claims_schedule_c_lines_2b_4f_5d():
    for line, use in (("2b", 9), ("2b", 16), ("4f", 2), ("5d", 1), ("5d", 15)):
        r = excise_claims.prepare({"fuel_claims": [{"line": line, "amount": 1000, "type_of_use": use}]}, 2025, KB.registry)
        assert r["facts"]["ex_claims"] == 1000 and r["rows"][0]["type_of_use"] == use
    with pytest.raises(ValueError, match="type_of_use is the number"):
        excise_claims.prepare({"fuel_claims": [{"line": "4f", "amount": 1000, "type_of_use": 5}]}, 2025, KB.registry)
    with pytest.raises(ValueError, match="valid keys:"):
        excise_claims.prepare({"fuel_claims": [{"line": "3a", "gallons": 4000, "type_of_use": 2, "extra": 1}]},
                              2025, KB.registry)


# ── 4. ubit.py ────────────────────────────────────────────────────────────────

def test_ubit_gross_income_nonneg_and_allocate_floor():
    # Negative income on Trade 2 cannot offset Trade 1's gross income below $1,000 filing threshold.
    r = ubit.prepare({
        "unrelated_trades": [
            {"activity": "Shop", "income": 5000, "expenses": 0, "deductions": 0},
            {"activity": "Loss trade", "income": -4500, "expenses": 0, "deductions": 0},
        ]
    }, 2025, KB.registry)
    assert r["facts"]["eo_gross_income"] == Decimal("5000")

    # Non-negativity on Schedule A lines.
    for sa, match in (
        ({"rents": [{"property": "A", "personal_property_rent": 100, "deductions": -10}]}, "rent deductions"),
        ({"officers": [{"name": "CEO", "compensation": -1}]}, "officer compensation"),
        ({"investment_income": {"subsection": "501(c)(7)", "items": [{"description": "I", "income": 100, "deductions": -5}]}},
         "investment_income"),
    ):
        with pytest.raises(ValueError, match=match):
            ubit.prepare({"unrelated_trades": [{"activity": "T", "schedule_a": sa}]}, 2025, KB.registry)

    # _allocate never allocates more than fractional pre-2018 NOL.
    rows = [{"ut_line16": Decimal("100"), "nol_carryover": Decimal("0")}]
    alloc = ubit._allocate(Decimal("100.005"), rows)
    assert sum(alloc) <= Decimal("100.005") and alloc == [Decimal("100.00")]


# ── 5. debt_financed.py ───────────────────────────────────────────────────────

def test_debt_financed_section_245a2_and_split_errors():
    base = {"amount": 100000, "owned_20_or_more": False, "average_indebtedness_pct": 0.2,
            "allocable_interest": 50000, "foreign": True, "us_source_portion": 100000}
    with pytest.raises(ValueError, match="owned_10_or_more"):
        debt_financed.prepare([base])
    with pytest.raises(ValueError, match="245\\(a\\)\\(2\\)"):
        debt_financed.prepare([{**base, "owned_10_or_more": False}])
    ok = debt_financed.prepare([{**base, "owned_10_or_more": True}])
    assert ok["facts"]["corp_debt_financed_deduction_less_than_20"] == Decimal("40000.00")
    with pytest.raises(ValueError, match="owned_10_or_more"):
        debt_financed.prepare([{**base, "owned_20_or_more": True, "owned_10_or_more": True}])
    with pytest.raises(ValueError, match="foreign: true"):
        debt_financed.prepare([{"amount": 100, "owned_20_or_more": False, "owned_10_or_more": True,
                                "average_indebtedness_pct": 0.1, "allocable_interest": 10}])
    # Split per-field errors.
    with pytest.raises(ValueError, match=r"amount \(-5\)"):
        debt_financed.prepare([{"amount": -5, "owned_20_or_more": False, "average_indebtedness_pct": 0.1, "allocable_interest": 0}])
    with pytest.raises(ValueError, match=r"allocable_interest \(-1\)"):
        debt_financed.prepare([{"amount": 100, "owned_20_or_more": False, "average_indebtedness_pct": 0.1, "allocable_interest": -1}])


# ── 6. form6252.py, form4562.py, form4797.py ──────────────────────────────────

def test_form6252_sale_keys_nonneg_and_strict_bool():
    s = {"description": "Equip", "property_type": "1245", "date_acquired": "2020-01-01", "date_sold": "2025-06-01",
         "related_party": False, "net_investment_income": False, "selling_price": 100000, "cost": 60000,
         "depreciation": 10000, "payments": 20000}
    with pytest.raises(ValueError, match="valid keys:"):
        form6252.prepare([{**s, "expense_of_sale": 500}], 2025)
    with pytest.raises(ValueError, match="cannot be negative"):
        form6252.prepare([{**s, "depreciation": -20000}], 2025)
    with pytest.raises(ValueError, match="macrs_real_property must be true or false"):
        form6252.prepare([{**s, "property_type": "1250", "macrs_real_property": "false"}], 2025)
    with pytest.raises(ValueError, match="installment sale 1"):
        form6252.prepare([{**s, "date_acquired": "2025-02-29"}], 2025)


def test_form4562_strict_bool_feb29_197_bounds_and_retained_cents():
    truck = {"description": "Truck", "property_class": "5", "cost": 10000, "placed_in_service": "2025-03-01"}
    with pytest.raises(ValueError, match="special_allowance must be true or false"):
        form4562.prepare([{**truck, "special_allowance": "false"}], 2025, KB.registry)
    with pytest.raises(ValueError, match="between 0 and 100"):
        form4562.prepare([{**truck, "placed_in_service": "2024-03-01", "convention": "HY", "special_allowance_percent": 150}],
                         2025, KB.registry)
    with pytest.raises(ValueError, match="first_year_business_use"):
        form4562.prepare([{**truck, "listed": True, "first_year_business_use": 1.5}], 2025, KB.registry)

    # Two Feb-29 section 197 intangibles sold together preserve term="long" into form4797.
    g1 = {"description": "G1", "property_class": "197", "cost": 18000, "placed_in_service": "2024-02-29", "term": "long",
          "disposed": {"date": "2025-06-01", "gross_sales_price": 20000, "net_investment_income": False,
                       "amortization": 500, "retained_same_transaction": False, "sale": "bundle"}}
    g2 = {**g1, "description": "G2"}
    sales = form4562.prepare([g1, g2], 2025, KB.registry)["sales"]
    assert len(sales) == 1 and sales[0]["term"] == "long"
    assert form4797.prepare(sales, 2025)["rows"][0]["term"] == "long"

    # _retained_197 with $0.02 disallowed loss across 4 retained intangibles never yields negative share.
    sold_loss = {"description": "S", "property_class": "197", "cost": 180, "placed_in_service": "2024-01-01",
                 "transaction": "t1", "disposed": {"date": "2025-01-15", "gross_sales_price": "167.98",
                                                   "net_investment_income": False, "amortization": 0,
                                                   "retained_same_transaction": True}}
    kept = [{"description": f"K{i}", "property_class": "197", "cost": 180, "placed_in_service": "2024-01-01",
             "transaction": "t1"} for i in range(4)]
    out = form4562.prepare([sold_loss, *kept], 2025, KB.registry)
    incs = [r.get("basis_increase", {}).get("amount", Decimal(0)) for r in out["rows"][1:]]
    assert sum(incs) == Decimal("0.02") and all(x >= 0 for x in incs)


def test_form4797_strict_bool_and_additional_depreciation_guards():
    bldg = {"description": "Bldg", "property_type": "1250", "date_acquired": "2020-01-01", "date_sold": "2025-06-01",
            "gross_sales_price": 200000, "cost": 150000, "depreciation": 20000, "net_investment_income": False}
    with pytest.raises(ValueError, match="macrs_real_property must be true or false"):
        form4797.prepare([{**bldg, "macrs_real_property": "false"}], 2025)
    with pytest.raises(ValueError, match="no additional_depreciation"):
        form4797.prepare([{**bldg, "macrs_real_property": True, "additional_depreciation": 5000}], 2025)
    with pytest.raises(ValueError, match="only for section 1250"):
        form4797.prepare([{**bldg, "property_type": "1245", "additional_depreciation": 5000}], 2025)


# ── 7. schedule_k1.py, schedule_k1s.py, schedule_k1_1041.py ───────────────────

def test_schedule_k1_passive_credits_qbi_basis_cents_and_context():
    # Option A passive credits: passive_credits_from_rental_real_estate=True requires active_participation.
    with pytest.raises(ValueError, match="active_participation"):
        schedule_k1.prepare([{"partnership": "P", "beginning_basis": 1000, "box15w": 5000,
                              "credits_from_passive_activity": True,
                              "passive_credits_from_rental_real_estate": True}], 2025)
    ok = schedule_k1.prepare([{"partnership": "P", "beginning_basis": 1000, "box15w": 5000,
                               "credits_from_passive_activity": True,
                               "passive_credits_from_rental_real_estate": True,
                               "active_participation": True}], 2025)
    assert ok["facts"]["f8582cr_line1a_other"] == 5000 and ok["facts"]["f8582cr_line4a_other"] == 0
    # Housing-only passive credit does not spuriously require passive_credits_from_rental_real_estate.
    lihc = schedule_k1.prepare([{"partnership": "P", "beginning_basis": 1000, "box15a": 1000,
                                 "credits_from_passive_activity": True, "low_income_housing_before_1990": False,
                                 "active_participation": True}], 2025)
    assert lihc["facts"]["f8582cr_line3a_other"] == 1000

    # qbi validation (sstb bool, non-negative w2_wages/ubia).
    with pytest.raises(ValueError, match="sstb must be true or false"):
        schedule_k1.prepare([{"partnership": "P", "beginning_basis": 1000, "qbi": {"amount": 1000, "sstb": "false"}}], 2025)
    with pytest.raises(ValueError, match="w2_wages can't be negative"):
        schedule_k1.prepare([{"partnership": "P", "beginning_basis": 1000, "qbi": {"amount": 1000, "w2_wages": -1}}], 2025)

    # basis() & schedule_k1s._pro_rata never produce negative -0.01 share.
    w = schedule_k1.basis({"beginning_basis": "0.02", "box1": -1, "box2": -1, "box3": -1, "box8": -1})
    assert w["line16"] == Decimal("0.02") and all(v >= 0 for v in w["line15d"].values())
    pr = schedule_k1s._pro_rata({"a": Decimal(1), "b": Decimal(1), "c": Decimal(1), "d": Decimal(1)}, Decimal("0.02"))
    assert sum(pr.values()) == Decimal("0.02") and all(v >= 0 for v in pr.values())

    # Bare _d errors include K-1 and box name.
    with pytest.raises(ValueError, match="Alpha.*box1"):
        schedule_k1.prepare([{"partnership": "Alpha", "beginning_basis": 1000, "box1": "bad"}], 2025)


def test_schedule_k1_1041_passive_credits_negative_box12j_and_valid_keys():
    with pytest.raises(ValueError, match="active_participation"):
        schedule_k1_1041.prepare([{"estate_or_trust": "T", "box13d": 5000, "credits_from_passive_activity": True,
                                   "passive_credits_from_rental_real_estate": True}], 2025)
    ok = schedule_k1_1041.prepare([{"estate_or_trust": "T", "box13d": 5000, "credits_from_passive_activity": True,
                                    "passive_credits_from_rental_real_estate": True,
                                    "active_participation": True}], 2025)
    assert ok["facts"]["f8582cr_line1a_other"] == 5000
    assert schedule_k1_1041.prepare([{"estate_or_trust": "T", "box12j": -750}], 2025)["rows"][0]["box12j"] == -750
    with pytest.raises(ValueError, match="box14i"):
        schedule_k1_1041.prepare([{"estate_or_trust": "T", "bogus": 1}], 2025)


# ── 8. rentals.py ─────────────────────────────────────────────────────────────

def test_rentals_prior_at_risk_qbi_fifo_zero_carryover_and_spread():
    # Pre-2018 prior_at_risk on trade-or-business rental profit: does NOT reduce QBI!
    prop_pre = {
        "description": "Duplex", "type": 2, "fair_rental_days": 365, "personal_use_days": 0,
        "rents": 25000, "expenses": {"taxes": 10000}, "active_participation": True,
        "trade_or_business": True, "all_at_risk": False, "prior_at_risk": 10000,
        "prior_at_risk_qbi": [{"year": 2017, "amount": 10000, "qbi": 0}],
        "at_risk": {"adjusted_basis_begin": 0},
    }
    prep = rentals.prepare([prop_pre], 2025)
    fin = rentals.finish(prep, [{"property": "Duplex", "rental_index": 0, "income": Decimal(5000),
                                 "allowed": Decimal(0), "unallowed": Decimal(0)}])
    assert fin["rows"][0]["line21"] == 5000
    assert fin["rental_qbi"] == 15000 and fin["rental_qbi_prior_allowed"] == 0
    assert fin["rows"][0]["at_risk_qbi_tracking_next"] == []

    # Post-2017 prior_at_risk goes to rental_qbi_prior_allowed (Form 8995 line 3), separate from rental_qbi.
    prop_post = {**prop_pre, "prior_at_risk_qbi": [{"year": 2023, "amount": 10000, "qbi": 10000}]}
    fin2 = rentals.finish(rentals.prepare([prop_post], 2025),
                          [{"property": "Duplex", "rental_index": 0, "income": Decimal(5000),
                            "allowed": Decimal(0), "unallowed": Decimal(0)}])
    assert fin2["rental_qbi"] == 15000 and fin2["rental_qbi_prior_allowed"] == 10000

    # Prior at-risk freed into a passive loss chains into Form 8582 & qbi_loss_tracking_next.
    prop_pass = {
        "description": "Quad", "type": 2, "fair_rental_days": 365, "personal_use_days": 0,
        "rents": 15000, "expenses": {"taxes": 10000}, "active_participation": False,
        "trade_or_business": True, "all_at_risk": False, "prior_at_risk": 10000,
        "prior_at_risk_qbi": [{"year": 2017, "amount": 4000, "qbi": 0}, {"year": 2023, "amount": 6000, "qbi": 6000}],
        "at_risk": {"adjusted_basis_begin": 10000},
    }
    fin_p = rentals.finish(rentals.prepare([prop_pass], 2025),
                           [{"property": "Quad", "rental_index": 0, "income": Decimal(0),
                             "allowed": Decimal(0), "unallowed": Decimal(5000)}])
    assert fin_p["rental_qbi"] == 5000 and fin_p["rental_qbi_prior_allowed"] == 1000
    assert fin_p["rows"][0]["qbi_loss_tracking_next"] == [{"year": 2023, "amount": Decimal(5000), "qbi": Decimal(5000)}]

    # Omitting prior_at_risk_qbi when trade_or_business=True and prior_at_risk > 0 raises.
    bad = {k: v for k, v in prop_pre.items() if k != "prior_at_risk_qbi"}
    with pytest.raises(ValueError, match="prior_at_risk_qbi"):
        rentals.prepare([bad], 2025)

    # String "0" carryover must NOT trigger Worksheet 5-1 on a profitable home rental.
    home_ok = {
        "description": "Cabin", "type": 1, "fair_rental_days": 100, "personal_use_days": 100,
        "rents": 10000, "expenses": {"taxes": 2000}, "trade_or_business": False, "all_at_risk": True,
        "prior_operating_carryover": "0",
    }
    with pytest.raises(ValueError, match="Worksheet 5-1"):
        rentals.prepare([home_ok], 2025)

    # _spread never produces negative -0.01 share.
    sp = rentals._spread({5: Decimal(1), 6: Decimal(1), 7: Decimal(1), 8: Decimal(1)}, Decimal("0.02"))
    assert sum(sp.values()) == Decimal("0.02") and all(v >= 0 for v in sp.values())


# ── 9. flowthrough.py ─────────────────────────────────────────────────────────

def test_flowthrough_interim_gp_validation_and_split_cents():
    # split() never flips sign on rounding remainder.
    pos = flowthrough.split(Decimal("0.02"), [Decimal(25)] * 4)
    assert sum(pos) == Decimal("0.02") and all(x >= 0 for x in pos)
    neg = flowthrough.split(Decimal("-0.02"), [Decimal(25)] * 4)
    assert sum(neg) == Decimal("-0.02") and all(x <= 0 for x in neg)

    # Interim closing requires pship_guaranteed_payments in first_part_facts and bounds-checks it.
    base_case = {
        "tax_year": 2025, "return": "1065",
        "facts": {"pship_gross_receipts": 100000},
        "varying_interests": {
            "method": "interim_closing", "convention": "calendar_day", "extraordinary_items": False,
            "date": "2025-06-30", "first_part_facts": {"pship_gross_receipts": 50000},
        },
        "owners": [
            {"name": "Ann", "owner_type": "trust", "guaranteed_payments_services": 40000,
             "holdings": [{"from": "2025-01-01", "to": "2025-06-30", "share": 100}]},
            {"name": "Bob", "owner_type": "trust",
             "holdings": [{"from": "2025-07-01", "to": "2025-12-31", "share": 100}]},
        ],
    }
    with pytest.raises(ValueError, match="pship_guaranteed_payments"):
        flowthrough.simulate(base_case, KB)
    over = {**base_case, "varying_interests": {**base_case["varying_interests"],
            "first_part_facts": {"pship_gross_receipts": 50000, "pship_guaranteed_payments": 99999}}}
    with pytest.raises(ValueError, match="between 0 and"):
        flowthrough.simulate(over, KB)


# ── 10. gifts.py ──────────────────────────────────────────────────────────────

def test_gifts_same_day_gst_refusal_and_trust_2642c2():
    # Two same-day automatic direct skips exceeding unused exemption refused (no arbitrary list-order allocation).
    same_day = {
        "gst_exemption_used": 13900000,   # $90,000 unused in 2025 (exemption 13,990,000)
        "gifts": [
            {"donee": "GC1", "value": 100000, "direct_skip": True, "date": "2025-03-01"},
            {"donee": "GC2", "value": 100000, "direct_skip": True, "date": "2025-03-01"},
        ],
    }
    with pytest.raises(ValueError, match="same-date GST transfers"):
        gifts.prepare(same_day, 2025, KB.registry)
    # Explicit allocations on same-day transfers succeed deterministically.
    explicit = {
        "gst_exemption_used": 13900000,
        "gifts": [
            {"donee": "GC1", "value": 100000, "direct_skip": True, "date": "2025-03-01", "gst_exemption": 45000},
            {"donee": "GC2", "value": 100000, "direct_skip": True, "date": "2025-03-01", "gst_exemption": 45000},
        ],
    }
    out = gifts.prepare(explicit, 2025, KB.registry)
    assert [i["exemption"] for i in out["schedule_d"]["items"]] == [45000, 45000]
    # trust_2642c2 without in_trust=True rejected.
    with pytest.raises(ValueError, match="in_trust: true"):
        gifts.prepare({"gst_exemption_used": 0, "gifts": [
            {"donee": "GC", "value": 50000, "direct_skip": True, "date": "2025-03-01", "trust_2642c2": True}
        ]}, 2025, KB.registry)


# ── 11. pfic, hvut, form8949, fiduciary_k1, casualty, payroll, mining, form8814, assets, cfc, form5452 ──

def test_pfic_and_hvut_nonneg_and_cross_reason_keys():
    with pytest.raises(ValueError, match="fmv is not negative"):
        pfic.prepare({"pfics": [{"name": "F", "kind": "mtm", "fmv": -100, "basis": 100}]}, 2025, KB.registry)
    with pytest.raises(ValueError, match="basis is not negative"):
        pfic.prepare({"pfics": [{"name": "F", "kind": "mtm", "fmv": 100, "basis": -100}]}, 2025, KB.registry)
    with pytest.raises(ValueError, match="expected_miles cannot be negative"):
        hvut.prepare({"vehicles": [{"vin": "V1", "weight": 60000, "suspended": True, "expected_miles": -10}]},
                     2025, KB.registry)
    with pytest.raises(ValueError, match="tax_paid cannot be negative"):
        hvut.prepare({"credits": [{"vin": "V1", "reason": "low_mileage", "tax_paid": -550, "weight": 80000, "miles": 100}]},
                     2025, KB.registry)
    with pytest.raises(ValueError, match="miles cannot be negative"):
        hvut.prepare({"credits": [{"vin": "V1", "reason": "low_mileage", "tax_paid": 550, "weight": 80000, "miles": -100}]},
                     2025, KB.registry)
    with pytest.raises(ValueError, match="not low_mileage"):
        hvut.prepare({"credits": [{"vin": "V1", "reason": "low_mileage", "tax_paid": 550, "weight": 80000,
                                   "miles": 1000, "month": "October"}]}, 2025, KB.registry)
    with pytest.raises(ValueError, match="not sold"):
        hvut.prepare({"credits": [{"vin": "V1", "reason": "sold", "tax_paid": 550, "weight": 80000,
                                   "month": "October", "miles": 1000}]}, 2025, KB.registry)


def test_form8949_feb29_date_and_order_validation():
    with pytest.raises(ValueError, match="not a date"):
        form8949.holding_term("2025-02-29", date(2025, 6, 1), "long")
    with pytest.raises(ValueError, match="after the date sold"):
        form8949.holding_term("2024-02-29", date(2024, 1, 1), "long")
    assert form8949.holding_term("2024-02-29", date(2025, 3, 1), "long") == "long"
    # "source" provenance key preserved.
    r = form8949.prepare([{"description": "AAPL", "date_acquired": "2020-01-01", "date_sold": "2025-06-01",
                           "proceeds": 1000, "cost": 500, "source": "1099-B"}], 2025)
    assert r["facts"]["schedule_d_long_term_transactions"] == 500


def test_fiduciary_k1_apportion_cents_box11b_shares_and_bool():
    bens = [{"name": n, "accounting_income": 100} for n in ("A", "B", "C")]
    shares = fiduciary_k1._apportion("depreciation", {"amount": 100, "box": "box7", "accounting_income": 300, "reserve": 0},
                                     bens)
    assert shares == [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")] and sum(shares) == Decimal("100.00")

    # Non-bool governing_instrument_allocates_classes rejected with bool message.
    with pytest.raises(ValueError, match="true or false"):
        fiduciary_k1.allocate({"governing_instrument_allocates_classes": "false",
                               "beneficiaries": [{"name": "A", "other_amounts": 10}],
                               "dni_classes": {"box1": 10}}, {"fid_sch_b_line7": 10})
    # Invalid box11b key rejected.
    with pytest.raises(ValueError, match="valid keys:"):
        fiduciary_k1.allocate(
            {"governing_instrument_allocates_classes": False,
             "beneficiaries": [{"name": "A", "succeeding_share": 1}],
             "final_year": {"box11b": {"not_a_line": 100}}},
            {"fid_sch_b_line7": 0, "fid_line17": -100, "fid_sch_a_line7": 0, "fid_nol_generated": 0},
        )
    # Duplicate beneficiary in separate_shares rejected.
    with pytest.raises(ValueError, match="duplicate beneficiary"):
        fiduciary_k1._shares([{"name": "S1", "beneficiaries": ["A", "A"], "dni_classes": {"box1": 10}},
                              {"name": "S2", "beneficiaries": ["B"], "dni_classes": {"box1": 10}}],
                             [{"name": "A"}, {"name": "B"}])


def test_casualty_section_b_no_declared_disaster_swapped_fmv_and_28_props():
    # Pure Section B event does NOT require declared_disaster.
    van = {"description": "Van", "use": "business", "long_term": True, "basis": 20000, "insurance": 5000,
           "destroyed": True, "net_investment_income": False}
    out = casualty.prepare({"casualties": [{"event": "Warehouse fire", "properties": [van]}]}, 2025, KB.registry)
    assert out["section_b"]["line38a"] == Decimal("-15000")

    # Swapped FMV rejected in both Section A and Section B.
    with pytest.raises(ValueError, match="swapped"):
        casualty.prepare({"casualties": [{"event": "Storm", "declared_disaster": True,
                                          "properties": [{"basis": 10000, "fmv_before": 5000, "fmv_after": 8000}]}]},
                         2025, KB.registry)
    with pytest.raises(ValueError, match="swapped"):
        casualty.prepare({"casualties": [{"event": "Fire", "properties": [
            {"use": "business", "long_term": True, "basis": 10000, "fmv_before": 5000, "fmv_after": 8000,
             "net_investment_income": False}]}]}, 2025, KB.registry)

    # 28 properties do not overflow chr(65+j).
    props = [{"basis": 1000, "fmv_before": 1000, "fmv_after": 900} for _ in range(28)]
    res = casualty.prepare({"casualties": [{"event": "Hail", "declared_disaster": True, "properties": props}]},
                           2025, KB.registry)
    assert res["rows"][0]["properties"][26]["description"] == "Property 27"
    assert res["rows"][0]["properties"][27]["description"] == "Property 28"


def test_payroll_territory_filter_and_validation():
    # TX employer with GU-labeled employee paid 100% in CA must NOT trigger territory guard.
    case_tx = {
        "tax_year": 2025, "state": "TX",
        "employees": [{"name": "A", "state": "GU", "quarters": [{"wages": 5000, "state": "CA"}, {}, {}, {}]}],
    }
    r = payroll.figure(case_tx, KB)
    assert "f940_employer_as_gu_mp" not in r["form_940"]["case"]["facts"]

    # GU non-American employer with CA employee having {"wages": 0} still has no Form 940.
    case_gu = {
        "tax_year": 2025, "state": "GU", "american_employer": False,
        "employees": [
            {"name": "Ana", "quarters": [{"wages": 10000}, {}, {}, {}]},
            {"name": "Ben", "state": "CA", "quarters": [{"wages": 0}, {}, {}, {}]},
        ],
    }
    assert payroll.figure(case_gu, KB)["form_940"]["not_required"]

    # Strict bool on household, integer tax_year, dict/nonneg w3.
    with pytest.raises(ValueError, match="household must be true or false"):
        payroll.figure({"tax_year": 2025, "household": "false", "employees": []}, KB)
    with pytest.raises(ValueError, match="integer tax_year"):
        payroll.figure({"employees": []}, KB)
    with pytest.raises(ValueError, match="w3 box amounts cannot be negative"):
        payroll.figure({
            "tax_year": 2025, "state": "TX",
            "employees": [{"name": "A", "quarters": [{"wages": 1000}, {}, {}, {}]}],
            "w3": {"box2": -1, "box3": 1000, "box4": 62, "box5": 1000, "box6": 14.5, "box7": 0},
        }, KB)


def test_mining_concurrent_log_inverted_index_and_corrupt_authorities(tmp_path):
    # Missing question ignored safely.
    assert mining.log({"answer": "x", "citations": [{"source": "s", "quote": "q"}]}, tmp_path) is None

    # Concurrent multi-thread appends produce valid JSONL lines with no interleaving.
    def write_one(idx: int):
        mining.log({
            "question": f"How is section 247 public utility deduction figured {idx % 5}?",
            "answer": "x" * 500,
            "citations": [{"source": "irs-i1120-2025", "quote": "public utilities", "authorities": "bad_not_list"}],
        }, tmp_path)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(write_one, range(20)))
    lines = (tmp_path / mining.LOG).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 20 and all(json.loads(ln)["question"] for ln in lines)

    # Inverted index groups identical quote records cleanly & tolerates non-list authorities.
    props = mining.mine(KB, tmp_path, min_count=3)
    assert len(props) == 1 and props[0]["asked"] == 20 and props[0]["authorities"] == []


def test_form8814_assets_cfc_and_form5452_polish(tmp_path):
    # form8814 rejects non-zero ca_interest_difference when california=False.
    with pytest.raises(ValueError, match="ca_resident: true"):
        form8814.prepare([{"taxable_interest": 3000, "ca_interest_difference": -500}], 2025, KB.registry, california=False)

    # assets validates tax_year and counterexample facts type.
    with pytest.raises(IronTaxError, match="tax_year"):
        assets.save_asset({"facts": {}}, verified_by="CPA", issue="fed.ind.tax_liability", directory=tmp_path, kb=KB)
    ok, detail = assets._check(
        {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
         "expected": {"agi": 50000}, "counterexamples": [{"facts": "not_a_dict", "note": "bad"}]},
        KB,
    )
    assert not ok and "facts must be an object" in detail

    # cfc only mentions tested_loss on tested_income, not qbai.
    with pytest.raises(ValueError) as exc_qbai:
        cfc.prepare({"cfcs": [{"name": "A", "qbai": -100}]}, 2025, KB.registry)
    assert "tested_loss" not in str(exc_qbai.value)
    with pytest.raises(ValueError, match="tested_loss"):
        cfc.prepare({"cfcs": [{"name": "A", "tested_income": -100}]}, 2025, KB.registry)

    # form5452 includes distribution date in negative-E&P errors.
    with pytest.raises(ValueError, match="2025-03-01"):
        form5452.allocate([{"date": "2025-09-01", "amount": 100, "current_ep_to_date": -50},
                           {"date": "2025-03-01", "amount": 100, "current_ep_to_date": 50}],
                          Decimal("-100"), Decimal("200"), 2025)


# ── 12. Systemic overflow guard via money.D() across domain parsers ───────────

def test_systemic_1e1000000_rejected_cleanly_without_overflow():
    huge = "1e1000000"
    for fn in (
        lambda: debt_financed.prepare([{"amount": huge, "owned_20_or_more": False, "average_indebtedness_pct": 0.1,
                                        "allocable_interest": 0}]),
        lambda: form5452.allocate([{"date": "2025-06-01", "amount": huge}], Decimal(0), Decimal(0), 2025),
        lambda: form8949.prepare([{"description": "X", "date_acquired": "2020-01-01", "date_sold": "2025-06-01",
                                   "proceeds": huge, "cost": 0}], 2025),
        lambda: form4797.prepare([{"description": "X", "property_type": "1245", "date_acquired": "2020-01-01",
                                   "date_sold": "2025-06-01", "gross_sales_price": huge, "cost": 0,
                                   "net_investment_income": False}], 2025),
        lambda: form6252.prepare([{"description": "X", "property_type": "capital", "date_acquired": "2020-01-01",
                                   "date_sold": "2025-06-01", "related_party": False, "selling_price": huge, "cost": 0}], 2025),
        lambda: form8824.prepare([_ex(adjusted_basis=huge)], 2025),
        lambda: form4562.prepare([{"description": "X", "property_class": "5", "cost": huge,
                                   "placed_in_service": "2025-03-01"}], 2025, KB.registry),
        lambda: form6197.prepare({"automobiles": [{"model": "X", "mpg": huge, "sold": 1}]}, 2025, KB.registry),
        lambda: form6627.prepare({"chemicals": [{"line": 8, "tons": huge}]}, 2025, KB.registry),
        lambda: form8814.prepare([{"taxable_interest": huge}], 2025, KB.registry),
        lambda: form8863.prepare([{"qualified_expenses": huge, "credit": "lifetime_learning"}], 2025),
        lambda: excise_claims.prepare({"fuel_claims": [{"line": "14a", "amount": huge}]}, 2025, KB.registry),
        lambda: ubit.prepare({"unrelated_trades": [{"activity": "T", "income": huge}]}, 2025, KB.registry),
        lambda: gifts.prepare({"gifts": [{"donee": "A", "value": huge}]}, 2025, KB.registry),
        lambda: pfic.prepare({"pfics": [{"name": "F", "kind": "mtm", "fmv": huge, "basis": 0}]}, 2025, KB.registry),
        lambda: hvut.prepare({"vehicles": [{"vin": "V1", "weight": huge}]}, 2025, KB.registry),
        lambda: cfc.prepare({"cfcs": [{"name": "C", "tested_income": huge}]}, 2025, KB.registry),
        lambda: casualty.prepare({"casualties": [{"event": "E", "declared_disaster": True,
                                                  "properties": [{"basis": huge, "fmv_before": 100, "fmv_after": 50}]}]},
                                 2025, KB.registry),
        lambda: payroll.figure({"tax_year": 2025, "state": "TX",
                                "employees": [{"name": "A", "quarters": [{"wages": huge}]}]}, KB),
        lambda: rentals.prepare([{"description": "H", "type": 1, "fair_rental_days": 365, "personal_use_days": 0,
                                  "rents": huge, "expenses": {}, "active_participation": True, "all_at_risk": True,
                                  "trade_or_business": False}], 2025),
        lambda: schedule_k1.prepare([{"partnership": "P", "beginning_basis": huge}], 2025),
        lambda: schedule_k1_1041.prepare([{"estate_or_trust": "T", "box1": huge}], 2025),
        lambda: fiduciary_k1.beneficiaries({"beneficiaries": [{"name": "A", "income_required": huge}]}),
        lambda: flowthrough.split(Decimal(100), [flowthrough._d(huge, "share")]),
    ):
        with pytest.raises(ValueError, match="out of supported range"):
            fn()
