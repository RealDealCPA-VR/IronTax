"""Schedule K-1 (Form 1041) for each beneficiary: DNI by tier and class (irontax.fiduciary_k1 via flowthrough.simulate).

Expected amounts come from the examples in Treas. Reg. 1.652(c)-4 and 1.662(c)-4 (26 CFR, 2024 edition), restated for
today's law: the old dividend exclusion and 50% capital gain deduction do not change DNI's classes, which are the
regulation's own figures."""
from decimal import Decimal as D

import pytest

from irontax.flowthrough import render_markdown, simulate
from irontax.knowledge import load_knowledge


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


# Treas. Reg. 1.652(c)-4: a simple trust; rents 25,000 less 5,000 of rental expenses, dividends 50,000, tax-exempt
# interest 25,000 less 975 of commissions, capital gains of 15,000 to corpus, commissions of 3,900 of which 2,925 are
# allocated to rents. DNI 91,100: rents 17,075, dividends 50,000, tax-exempt interest 24,025. Each of A and B is owed
# half the accounting income (46,200), more than half of DNI, so each includes 45,550: rents 8,537.50, dividends
# 25,000 and tax-exempt interest 12,012.50.
SIMPLE = {"id": "reg-1.652c-4", "tax_year": 2025, "return": "1041", "entity_name": "Trust",
          "governing_instrument_allocates_classes": False,
          "facts": {"fid_entity": "simple_trust", "fid_rents_royalties": 20000, "fid_ordinary_dividends": 50000,
                    "fid_capital_gain": 15000, "fid_fiduciary_fees": 2925, "fid_adjusted_tax_exempt_interest": 24025},
          "dni_classes": {"box7": 17075, "box2a": 50000, "box14a": 24025},
          "beneficiaries": [{"name": "A", "income_required": 46200, "owner_type": "trust"},
                            {"name": "B", "income_required": 46200, "owner_type": "trust"}]}


def test_simple_trust_regulation_example(kb):
    r = simulate(SIMPLE, kb)
    assert r["missing"] == []
    for o in r["owners"]:
        assert o["k1"] == {"estate_or_trust": "Trust", "box7": D("8537.50"), "box2a": 25000, "box14a": D("12012.50")}
        assert o["share"] == 50
    assert r["entity"].calculation["values"]["fid_sch_b_line15"] == 67075       # 91,100 - 24,025


# Treas. Reg. 1.662(c)-4: rents 50,000 (expenses 15,400), dividends 50,000, partially tax-exempt (taxable) interest
# 10,000, tax-exempt interest 20,000, capital gains of 20,000 to corpus; commissions 3,900 (600 allocated to tax-exempt
# interest, the rest to rents); a charitable contribution of 27,950 (4,300 attributable to tax-exempt interest). DNI
# 82,750: rents 20,550, dividends 39,250, taxable interest 7,850, tax-exempt interest 15,100. W is owed 55,900 (first
# tier); D is paid 27,950 (second tier) but includes only 26,850, the DNI left. The regulation's rounded amounts: W
# rents 13,882, dividends 26,515, interest 5,303, tax-exempt interest 10,200; D 6,668, 12,735, 2,547 and 4,900.
COMPLEX = {"id": "reg-1.662c-4", "tax_year": 2025, "return": "1041", "entity_name": "Testamentary trust",
          "governing_instrument_allocates_classes": False,
           "facts": {"fid_entity": "complex_trust", "fid_interest": 10000, "fid_ordinary_dividends": 50000,
                     "fid_rents_royalties": 34600, "fid_capital_gain": 20000, "fid_fiduciary_fees": 3300,
                     "fid_charity_paid": 27950, "fid_charity_tax_exempt": 4300,
                     "fid_adjusted_tax_exempt_interest": 15100},
           "dni_classes": {"box7": 20550, "box2a": 39250, "box1": 7850, "box14a": 15100},
           "beneficiaries": [{"name": "W", "income_required": 55900, "owner_type": "trust"},
                             {"name": "D", "other_amounts": 27950, "owner_type": "trust"}]}


def test_complex_trust_two_tiers_regulation_example(kb):
    r = simulate(COMPLEX, kb)
    v = r["entity"].calculation["values"]
    assert (v["fid_sch_b_line7"], v["fid_sch_b_line15"]) == (82750, 67650)    # 82,750 - 15,100
    rows = {o["name"]: o for o in r["entity"].owner_k1s}
    assert (rows["W"]["first_tier"], rows["D"]["second_tier"]) == (55900, 26850)
    dollars = {n: {k: round(x) for k, x in o["k1"].items() if k.startswith("box")} for n, o in rows.items()}
    assert dollars["W"] == {"box7": 13882, "box2a": 26515, "box1": 5303, "box14a": 10200}
    assert dollars["D"] == {"box7": 6668, "box2a": 12735, "box1": 2547, "box14a": 4900}
    assert sum(x for k, x in rows["W"]["k1"].items() if k.startswith("box")) == 55900
    assert sum(x for k, x in rows["D"]["k1"].items() if k.startswith("box")) == 26850


def test_beneficiary_form_1040_takes_the_k1(kb):
    case = {**COMPLEX, "beneficiaries": [
        {"name": "W", "income_required": 55900, "case": {"facts": {"filing_status": "single"}},
         "k1": {"real_estate_professional": False, "active_participation": False}},
        {"name": "D", "other_amounts": 27950, "owner_type": "trust"}]}
    r = simulate(case, kb)
    w = next(o for o in r["owners"] if o["name"] == "W")
    # W's Form 1040: the 55,900 less the tax-exempt interest is in AGI (interest, dividends and passive rents).
    assert w["work_product"].calculation["values"]["agi"] == float(D(55900) - w["k1"]["box14a"])
    assert w["work_product"].facts["provided"]["tax_exempt_interest"]["value"] == float(w["k1"]["box14a"])
    assert "# Beneficiary: W (67.55%)" in render_markdown(r)


@pytest.mark.parametrize("change, message", [
    ({"dni_classes": {"box7": 20550, "box2a": 39250, "box1": 7000, "box14a": 15100}}, "add up to"),
    ({"dni_classes": {"box7": 20550, "box2a": 39250, "box1": 8850, "box14a": 14100}}, "Schedule B line 2"),
    ({"dni_classes": {"box7": -1000, "box2a": 60800, "box1": 7850, "box14a": 15100}}, "negative"),
    ({"dni_classes": {"box9": 100}}, "unknown boxes"),
    ({"facts": {**COMPLEX["facts"], "fid_income_required": 1}}, "on the beneficiaries"),
    ({"beneficiaries": []}, "beneficiaries list"),
    ({"governing_instrument_allocates_classes": None}, "allocates different classes"),
    ({"governing_instrument_allocates_classes": True}, "not figured"),
])
def test_refusals(kb, change, message):
    with pytest.raises(ValueError, match=message):
        simulate({**COMPLEX, **change}, kb)


def test_first_tier_over_dni_with_a_charitable_deduction_is_refused(kb):
    case = {**COMPLEX, "beneficiaries": [{"name": "W", "income_required": 90000, "owner_type": "trust"}]}
    with pytest.raises(ValueError, match="without the charitable deduction"):
        simulate(case, kb)


def test_example_case_runs(kb):
    import json
    from pathlib import Path
    case = json.loads(Path(__file__).resolve().parent.parent.joinpath("examples", "trust-beneficiaries.json")
                      .read_text(encoding="utf-8"))
    r = simulate(case, kb)
    assert [o["name"] for o in r["owners"]] == ["W", "D"] and r["owners"][0]["work_product"] is not None


def test_depreciation_apportioned_on_trust_income(kb):
    # Treas. Reg. 1.652(c)-4: depreciation of 5,000, accounting income 92,400, half to each of A and B: "each
    # beneficiary is allowed a deduction of $2,500". Treas. Reg. 1.662(c)-4: depreciation of 10,000, accounting income
    # 111,800, W's 55,900 is half: "one-half of the total depreciation deduction, or $5,000".
    case = {**SIMPLE, "depreciation": {"amount": 5000, "box": "box7", "accounting_income": 92400, "reserve": 0},
            "beneficiaries": [{**b, "accounting_income": 46200} for b in SIMPLE["beneficiaries"]]}
    assert [o["k1"]["box9"] for o in simulate(case, kb)["owners"]] == [{"box7": 2500}, {"box7": 2500}]
    case = {**COMPLEX, "depreciation": {"amount": 10000, "box": "box7", "accounting_income": 111800, "reserve": 0},
            "beneficiaries": [{**COMPLEX["beneficiaries"][0], "accounting_income": 55900},
                              {**COMPLEX["beneficiaries"][1], "accounting_income": 27950}]}
    assert simulate(case, kb)["owners"][0]["k1"]["box9"] == {"box7": 5000}


@pytest.mark.parametrize("dep, message", [
    ({"amount": 5000, "box": "box7", "accounting_income": 92400}, "reserve"),
    ({"amount": 5000, "box": "box2a", "accounting_income": 92400, "reserve": 0}, "box of the activity"),
])
def test_depreciation_refusals(kb, dep, message):
    with pytest.raises(ValueError, match=message):
        simulate({**SIMPLE, "depreciation": dep,
                  "beneficiaries": [{**b, "accounting_income": 46200} for b in SIMPLE["beneficiaries"]]}, kb)
    with pytest.raises(ValueError, match="every beneficiary gives accounting_income"):
        simulate({**SIMPLE, "amortization": {"amount": 500, "box": "box7", "accounting_income": 92400, "reserve": 0}},
                 kb)
    with pytest.raises(ValueError, match="allocable must be an object by beneficiary name"):
        simulate({**SIMPLE, "depletion": {"amount": 500, "box": "box7", "accounting_income": 20000, "reserve": 0,
                                          "allocable": {"C": 10000}}}, kb)
    with pytest.raises(ValueError, match="every beneficiary gives accounting_income"):
        simulate({**SIMPLE, "depreciation": {"amount": 5000, "box": "box7", "accounting_income": 92400, "reserve": 0}},
                 kb)


def test_depletion_and_amortization_join_box9(kb):
    # Hand-worked from Treas. Reg. 1.611-1(c)(4) and 1.642(f)-1 (restated on the 1.652(c)-4 facts). Depletion of 3,000
    # on property whose trust income of 20,000 is all owed to A and B, 10,000 each, with no reserve: 1,500 each.
    # Amortization of 1,000 follows the depreciation rule: on the accounting income of 92,400, half to each: 500 each.
    # Added to the 2,500 of depreciation by the box of the activity (box7): 2,500 + 1,500 + 500 = 4,500 each.
    bens = [{**b, "accounting_income": 46200} for b in SIMPLE["beneficiaries"]]
    case = {**SIMPLE, "beneficiaries": bens,
            "depreciation": {"amount": 5000, "box": "box7", "accounting_income": 92400, "reserve": 0},
            "depletion": {"amount": 3000, "box": "box7", "accounting_income": 20000, "reserve": 0,
                          "allocable": {"A": 10000, "B": 10000}},
            "amortization": {"amount": 1000, "box": "box7", "accounting_income": 92400, "reserve": 0}}
    assert [o["k1"]["box9"] for o in simulate(case, kb)["owners"]] == [{"box7": 4500}, {"box7": 4500}]
    # A depletion reserve of 3,000 (income set aside, Treas. Reg. 1.611-1(c)(4)(ii)) takes the whole deduction first.
    case["depletion"] = {**case["depletion"], "reserve": 3000, "accounting_income": 23000}
    assert [o["k1"]["box9"] for o in simulate(case, kb)["owners"]] == [{"box7": 3000}, {"box7": 3000}]


# Treas. Reg. 1.642(h)-5(b), Example 2: the estate's final year; dividends 3,000, interest 500, rent 2,000 less 2,000
# of rental expenses, capital gain 1,000; section 67(e) deductions 12,000, personal property taxes 3,500. E has 75% of
# the residue, F 25% (taken here as trusts, so no Form 1040 is run). The excess deductions are $11,000.
ESTATE_FINAL = {"id": "reg-1.642h-5-ex2", "tax_year": 2025, "return": "1041", "entity_name": "Estate of D",
                "governing_instrument_allocates_classes": False,
                "facts": {"fid_entity": "estate", "fid_ordinary_dividends": 3000, "fid_interest": 500,
                          "fid_capital_gain": 1000, "fid_professional_fees": 12000, "fid_taxes": 3500,
                          "fid_f172_nonbusiness_income": 3500, "fid_f172_nonbusiness_capital_gains": 1000,
                          "fid_f172_nonbusiness_capital_losses": 0, "fid_f172_nonbusiness_deductions": 15500,
                          "fid_f172_business_capital_losses": 0, "fid_f172_business_capital_gains": 0},
                "beneficiaries": [{"name": "E", "owner_type": "trust", "succeeding_share": 0.75},
                                  {"name": "F", "owner_type": "trust", "succeeding_share": 0.25}]}


def test_final_year_box11_regulation_example(kb):
    # (b)(3): all section 67(e) deductions: "E's share of the excess deductions is $8,250" and F's "$2,750".
    case = {**ESTATE_FINAL, "final_year": {"box11a": 11000}}
    assert [o["k1"].get("box11a") for o in simulate(case, kb)["owners"]] == [8250, 2750]
    # (b)(4): allocating 4,500 of section 67(e) deductions to income instead leaves 7,500 of them and the 3,500 of
    # personal property taxes, separately stated (box 11 code B, Schedule A line 5c).
    case = {**ESTATE_FINAL, "final_year": {"box11a": 7500, "box11b": {"salt_personal_property_taxes": 3500}}}
    k1s = [o["k1"] for o in simulate(case, kb)["owners"]]
    assert [(k["box11a"], k["box11b"]) for k in k1s] == [(5625, {"salt_personal_property_taxes": 2625}),
                                                          (1875, {"salt_personal_property_taxes": 875})]


def test_final_year_nol_carryover_regulation_example():
    # Treas. Reg. 1.642(h)-5(a), Example 1: gross income 5,500, deductions 14,800, an NOL of 2,000 and 7,300 of section
    # 67(e) excess deductions, B and the trust for C each succeeding to half: 1,000 of NOL and 3,650 each.
    from irontax.fiduciary_k1 import allocate
    case = {"governing_instrument_allocates_classes": False, "final_year": {"box11a": 7300, "box11e": 2000},
            "beneficiaries": [{"name": "B", "succeeding_share": 0.5}, {"name": "Trust", "succeeding_share": 0.5}]}
    rows = allocate(case, {"fid_sch_b_line7": 0, "fid_line17": -9300, "fid_sch_a_line7": 0, "fid_nol_generated": 2000})
    assert [r["k1"] for r in rows] == [{"box11a": 3650, "box11e": 1000}, {"box11a": 3650, "box11e": 1000}]


@pytest.mark.parametrize("change, message", [
    ({"final_year": {"box11a": 10000}}, "excess deductions on termination are 11000"),
    ({"final_year": {"box11a": 11000}, "beneficiaries": [{"name": "E", "owner_type": "trust"}]}, "succeeding_share"),
    ({"final_year": {"box11a": 11000}, "beneficiaries": [{"name": "E", "owner_type": "trust", "succeeding_share": 0.5}]},
     "add up to 1"),
    ({"final_year": {"box11g": 1}}, "final_year is an object"),
])
def test_final_year_refusals(kb, change, message):
    with pytest.raises(ValueError, match=message):
        simulate({**ESTATE_FINAL, **change}, kb)


def test_separate_shares_regulation_example_1(kb):
    # Treas. Reg. 1.663(c)-5, Example 1: royalties 20,000, expenses 5,000, three equal shares for A, B and C; the trustee
    # distributes 12,000 to A. "The distributable net income of each share of the trust is $5,000", so A includes 5,000
    # and "the trust is allowed a deduction of $5,000"; taxable income 9,900 (with the $100 exemption).
    share = {"box5": 5000}
    case = {"id": "reg-1.663c-5-ex1", "tax_year": 2025, "return": "1041", "entity_name": "Trust",
            "governing_instrument_allocates_classes": False,
            "facts": {"fid_entity": "complex_trust", "fid_other_income": 20000, "fid_other_deductions": 5000},
            "separate_shares": [{"name": n, "beneficiaries": [n], "dni_classes": share} for n in ("A", "B", "C")],
            "beneficiaries": [{"name": "A", "other_amounts": 12000, "owner_type": "trust"},
                              {"name": "B", "owner_type": "trust"}, {"name": "C", "owner_type": "trust"}]}
    r = simulate(case, kb)
    assert [o["k1"].get("box5") for o in r["owners"]] == [5000, None, None]
    values = r["entity"].calculation["values"]
    assert (values["fid_sch_b_line15"], values["fid_line23"]) == (5000, 9900)


def test_separate_shares_regulation_example_2(kb):
    # Example 2: an estate; dividends 20,000, expenses 8,000, a 60% marital share and a 40% share for the children's
    # trust, 600,000 and 400,000 distributed: DNI 7,200 and 4,800, "a distribution deduction of $12,000".
    case = {"id": "reg-1.663c-5-ex2", "tax_year": 2025, "return": "1041", "entity_name": "Estate",
            "governing_instrument_allocates_classes": False,
            "facts": {"fid_entity": "estate", "fid_ordinary_dividends": 20000, "fid_other_deductions": 8000},
            "separate_shares": [{"name": "marital", "beneficiaries": ["Spouse"], "dni_classes": {"box2a": 7200}},
                                {"name": "trust", "beneficiaries": ["Trust"], "dni_classes": {"box2a": 4800}}],
            "beneficiaries": [{"name": "Spouse", "other_amounts": 600000, "owner_type": "trust"},
                              {"name": "Trust", "other_amounts": 400000, "owner_type": "trust"}]}
    r = simulate(case, kb)
    assert [o["k1"]["box2a"] for o in r["owners"]] == [7200, 4800]
    assert r["entity"].calculation["values"]["fid_sch_b_line15"] == 12000


@pytest.mark.parametrize("shares, message", [
    ([{"name": "x", "beneficiaries": ["A", "B", "C"], "dni_classes": {"box5": 15000}}], "at least two"),
    ([{"name": "x", "beneficiaries": ["A"], "dni_classes": {"box5": 5000}},
      {"name": "y", "beneficiaries": ["B"], "dni_classes": {"box5": 10000}}], "in no share"),
    ([{"name": "x", "beneficiaries": ["A", "B"], "dni_classes": {"box5": 5000}},
      {"name": "y", "beneficiaries": ["B", "C"], "dni_classes": {"box5": 10000}}], "more than one separate share"),
    ([{"name": "x", "beneficiaries": ["A"], "dni_classes": {"box5": 5000}},
      {"name": "y", "beneficiaries": ["B", "C"], "dni_classes": {"box5": 5000}}], "add up to"),
])
def test_separate_share_refusals(kb, shares, message):
    case = {"id": "x", "tax_year": 2025, "return": "1041", "governing_instrument_allocates_classes": False,
            "facts": {"fid_entity": "complex_trust", "fid_other_income": 20000, "fid_other_deductions": 5000},
            "separate_shares": shares,
            "beneficiaries": [{"name": n, "other_amounts": 1000, "owner_type": "trust"} for n in ("A", "B", "C")]}
    with pytest.raises(ValueError, match=message):
        simulate(case, kb)
