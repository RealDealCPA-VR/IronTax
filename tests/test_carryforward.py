"""Net operating losses (Form 172, Schedule 1 line 8a) and carrying one year's results into the next."""
import json
from decimal import Decimal as D

import pytest

from irontax import carryforward
from irontax.cli import main
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


F172 = {"f172_nonbusiness_capital_losses": 0, "f172_nonbusiness_capital_gains": 0, "f172_nonbusiness_deductions": 15750,
        "f172_nonbusiness_income": 2000, "f172_business_capital_losses": 0, "f172_business_capital_gains": 0,
        "amt_f172_nonbusiness_deductions": 0, "amt_f172_nonbusiness_income": 2000}


def loss_year(**extra):
    return {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 10000, "taxable_interest": 2000,
                                        "schedule_c_net_profit": -80000, **F172, **extra}}


def values(wp, *names):
    v = wp.calculation["values"]
    return tuple(v.get(n) for n in names)


def test_the_years_nol(kb):
    wp = resolve(loss_year(), kb)
    # Line 1: -68,000 - 15,750 = -83,750; line 9: 15,750 - 2,000 = 13,750; NOL 70,000 (the business loss less wages).
    assert values(wp, "nol_generated", "nol_carryover_next_year", "taxable_income") == (70000, 70000, 0)
    assert "fed.ind.net_operating_loss" in [i["id"] for i in wp.issues]


def test_a_loss_year_asks_for_the_business_and_nonbusiness_amounts(kb):
    case = loss_year()
    for k in F172:
        case["facts"].pop(k)
    wp = resolve(case, kb)
    # The AMT amounts are asked only for the ATNOL carried to next year (irontax carryforward).
    assert set(wp.calculation["missing_facts"]) == {k for k in F172 if not k.startswith("amt_")}


def test_no_loss_asks_for_nothing(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000}}, kb)
    assert not any(m.startswith("f172_") for m in wp.calculation["missing_facts"])
    assert "fed.ind.net_operating_loss" not in [i["id"] for i in wp.issues]


def test_capital_losses_in_the_nol(kb):
    case = loss_year(schedule_d_short_term_transactions=-9000, schedule_d_long_term_transactions=-1000,
                     f172_nonbusiness_capital_losses=10000)
    wp = resolve(case, kb)
    # Line 22 = 10,000 - 7,000 adds back the $3,000 capital loss deduction: the NOL is still 70,000.
    assert values(wp, "capital_gain_line7", "nol_generated") == (-3000, 70000)


def test_nol_deduction_with_the_80_percent_limit(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "nol_carryover": 70000,
                                              "amt_atnold": 67400}}, kb)
    # 100,000 - 15,750 = 84,250; 80% = 67,400.
    assert values(wp, "nol_deduction", "nol_carryover_next_year", "agi", "taxable_income") == (67400, 2600, 32600, 16850)


def test_nol_fully_used_and_no_atnold_needed_below_the_exemption(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 30000, "nol_carryover": 5000}}, kb)
    assert values(wp, "nol_deduction", "nol_carryover_next_year", "agi") == (5000, 0, 25000)
    assert wp.calculation["missing_facts"] == []


def test_atnold_asked_when_the_amt_could_apply(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "nol_carryover": 70000}}, kb)
    assert wp.calculation["missing_facts"] == ["amt_atnol_carryover"]


def atnold_trace(wp):
    return {e["step"]: e["result"] for e in wp.calculation["trace"] if e["rule"] == "fed.ind.form_6251"}


def test_atnold_is_the_atnol_carryover_at_most_90_percent_of_amti(kb):
    # Instructions for Form 6251, line 2f: AMTI without the ATNOLD is taxable income 16,850 + line 2a 15,750 + the NOL
    # deduction 67,400 added back (line 2e) = 100,000; the ATNOLD is at most 90% of it, 90,000.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "nol_carryover": 70000,
                                        "amt_atnol_carryover": 95000}}
    t = atnold_trace(resolve(case, kb))
    assert (t["amt_rest_before_atnold"], t["amt_atnold_line2a"], t["amt_line2f"]) == (84250, 15750, 90000)
    # 60,000 is under 90% of AMTI even before line 2a (75,825), so line 2a is not needed for the limit.
    case["facts"]["amt_atnol_carryover"] = 60000
    t = atnold_trace(resolve(case, kb))
    assert t["amt_line2f"] == 60000 and "amt_atnold_line2a" not in t
    # A stated ATNOLD is taken as it is, and the carryover is not asked.
    del case["facts"]["amt_atnol_carryover"]
    case["facts"]["amt_atnold"] = 67400
    wp = resolve(case, kb)
    assert atnold_trace(wp)["amt_line2f"] == 67400 and wp.calculation["missing_facts"] == []


def test_atnol_carried_to_next_year(kb):
    # 95,000 of ATNOL less the 90,000 ATNOLD leaves 5,000 for 2026; 60,000 is absorbed in full.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "nol_carryover": 70000,
                                        "amt_atnol_carryover": 95000}}
    r = carryforward.roll_forward(case, kb)
    assert r["next_year"]["facts"]["amt_atnol_carryover"] == D("5000.00") and r["not_figured"] == []
    case["facts"]["amt_atnol_carryover"] = 60000
    assert "amt_atnol_carryover" not in carryforward.roll_forward(case, kb)["next_year"]["facts"]
    # With no regular NOL left, a stated ATNOL carryover is still deducted on line 2f: AMTI without it is 84,250 +
    # 15,750 = 100,000, so all 20,000 is absorbed.
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000,
                                              "amt_atnol_carryover": 20000}}, kb)
    assert atnold_trace(wp)["amt_line2f"] == 20000


def test_atnol_from_losses_outside_the_90_percent_limit(kb):
    # TODO 13.20 part 16: Instructions for Form 6251 (2025), line 2f. AMTI without the ATNOLD is 100,000 (as above). An ATNOL
    # of 105,000, 10,000 of it from qualified disaster losses: (1) the smaller of 95,000 or 90,000 = 90,000, plus (2)
    # the smaller of 10,000 or 100,000 - 90,000 = 10,000: line 2f 100,000 and 5,000 carried to 2026. With 20,000 of
    # the 95,000 special: 75,000 + the smaller of 20,000 or 25,000 = 95,000, all absorbed.
    facts = {"filing_status": "single", "wages": 100000, "nol_carryover": 70000, "amt_atnol_carryover": 105000,
             "amt_atnol_special_losses": True}
    assert "amt_atnol_special_carryover" in resolve({"tax_year": 2025, "facts": facts}, kb).calculation["missing_facts"]
    case = {"tax_year": 2025, "facts": {**facts, "amt_atnol_special_carryover": 10000}}
    assert atnold_trace(resolve(case, kb))["amt_line2f"] == 100000
    assert carryforward.roll_forward(case, kb)["next_year"]["facts"]["amt_atnol_carryover"] == D("5000.00")
    case["facts"].update(amt_atnol_carryover=95000, amt_atnol_special_carryover=20000)
    assert atnold_trace(resolve(case, kb))["amt_line2f"] == 95000
    case["facts"]["amt_atnol_special_carryover"] = 96000
    assert "from 0 to amt_atnol_carryover" in str(resolve(case, kb).calculation["abstained"])


def test_carryover_with_a_capital_loss_deduction_uses_modified_taxable_income(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "nol_carryover": 90000,
                                        "amt_atnold": 0, "schedule_d_short_term_transactions": -5000}}
    assert resolve(case, kb).calculation["missing_facts"] == ["f172_agi_item_adjustments"]
    case["facts"]["f172_agi_item_adjustments"] = 0
    wp = resolve(case, kb)
    # Taxable income without the NOL: 100,000 - 3,000 - 15,750 = 81,250; deduction 80% = 65,000. Form 172 Part II
    # line 9: 81,250 + the 3,000 capital loss deduction = 84,250, less 20% x 81,250 (§172(b)(2)(C)) = 68,000 absorbed;
    # 90,000 - 68,000 = 22,000 carries to 2026.
    assert values(wp, "nol_deduction", "nol_modified_taxable_income", "nol_carryover_next_year") == (65000, 84250, 22000)


def test_a_pre2018_nol_absorbed_by_modified_taxable_income(kb):
    # 20,000 - 3,000 - 15,750 = 1,250; Part II line 9: 1,250 + 3,000 + 500 of stated adjustments = 4,750 absorbed.
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 20000, "nol_carryover_pre2018": 10000,
                                              "schedule_d_long_term_transactions": -4000, "f172_agi_item_adjustments": 500,
                                              **F172, "f172_nonbusiness_income": 0, "f172_nonbusiness_capital_losses": 4000}}, kb)
    assert values(wp, "nol_deduction", "nol_modified_taxable_income", "nol_pre2018_carryover_next_year") == (10000, 4750, 5250)


def test_pre2018_nols_and_carrybacks_are_guarded(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000,
                                              "nol_other_situation": True}}, kb)
    assert "fed.ind.guard.nol_other" in [g["rule"] for g in wp.calculation["guards_fired"]]


def test_roll_forward_an_individual(kb):
    case = loss_year(schedule_d_short_term_transactions=-9000, schedule_d_long_term_transactions=-1000,
                     f172_nonbusiness_capital_losses=10000)
    case["partnership_k1s"] = [{"partnership": "Alpha LP", "box1": -30000, "beginning_basis": 10000,
                                "material_participation": False, "trading_business": False, "all_at_risk": True}]
    r = carryforward.roll_forward(case, kb)
    ny = r["next_year"]
    # Taxable income is below zero, so the Capital Loss Carryover Worksheet carries the whole loss.
    assert ny["tax_year"] == 2026
    assert ny["facts"] == {"schedule_d_line6": D("9000.00"), "schedule_d_line14": D("1000.00"),
                           "qbi_loss_carryforward": D("80000.00"), "nol_carryover": D("70000.00"),
                           # The year's ATNOL: AMTI without the ATNOLD -71,000 (-86,750 + 15,750), with Form 172 line 22
                           # (3,000) added back and no nonbusiness deductions for the AMT: 68,000.
                           "amt_atnol_carryover": D("68000.00")}
    assert ny["partnership_k1s"] == [{"partnership": "Alpha LP", "beginning_basis": 0,
                                      "prior_suspended": {"ordinary": 20000}, "prior_passive": {"ordinary": 10000}}]
    assert r["not_figured"] == [] and any("TODO 13.21" in x for x in r["review"])


def test_the_rolled_case_runs_next_year(kb):
    r = carryforward.roll_forward(loss_year(), kb)
    nxt = r["next_year"]
    nxt["facts"].update(filing_status="single", wages=100000, amt_atnold=0)
    wp = resolve(nxt, kb)
    # 2026: 100,000 - the 16,100 standard deduction = 83,900; 80% = 67,120.
    assert values(wp, "nol_deduction", "nol_carryover_next_year") == (67120, 2880)


def test_roll_forward_a_corporation(kb):
    case = {"tax_year": 2025, "return": "1120", "facts": {"corp_gross_receipts": 100000, "corp_deductions": 50000,
                                                          "corp_nol_carryover_pre2018": 10000,
                                                          "corp_nol_carryover_post2017": 60000,
                                                          "corp_ep_federal_income_tax": 0}}
    r = carryforward.roll_forward(case, kb)
    # 50,000: pre-2018 10,000 first, then 80% of 40,000 = 32,000 of the post-2017 NOL.
    assert r["next_year"] == {"tax_year": 2026, "return": "1120", "facts": {"corp_nol_carryover_post2017": D("28000.00")}}
    case["facts"]["corp_gross_receipts"] = 40000
    r = carryforward.roll_forward(case, kb)
    assert r["next_year"]["facts"] == {"corp_nol_carryover_pre2018": D("10000.00"),
                                       "corp_nol_carryover_post2017": D("70000.00")}


def test_unfigured_carryover_is_listed(kb):
    r = carryforward.roll_forward({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000,
                                                               "nol_carryover": 90000, "amt_atnold": 0,
                                                               "schedule_d_short_term_transactions": -5000}}, kb)
    assert [n["carryover"] for n in r["not_figured"]] == ["nol_carryover_next_year"]
    assert r["not_figured"][0]["needs"] == ["f172_agi_item_adjustments"]
    assert r["next_year"]["facts"]["schedule_d_line6"] == D("2000.00")


def test_cli_rollforward(tmp_path, capsys):
    path, out = tmp_path / "case.json", tmp_path / "next.json"
    path.write_text(json.dumps(loss_year()), encoding="utf-8")
    code = main(["rollforward", str(path), "--out", str(out)])
    assert code == 0 and "nol_carryover" in capsys.readouterr().out
    assert json.loads(out.read_text(encoding="utf-8"))["facts"]["nol_carryover"] == 70000


def test_roll_forward_disallowed_section_179(kb):
    # Line 10 carryover 5,000 against 1,000 of business income and 2,000 of wages: 3,000 allowed, 2,000 carried.
    r = carryforward.roll_forward({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 2000,
                                                               "f4562_line10": 5000, "f4562_business_income": 1000,
                                                               "schedule_c_net_profit": 1000}}, kb)
    assert r["next_year"]["facts"].get("f4562_line10") == D("2000.00")


def test_roll_forward_assets_and_installment_sales(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
            "assets": [{"description": "truck", "property_class": "5", "cost": 30000, "placed_in_service": "2025-03-01",
                        "special_allowance": False},
                       {"description": "desk", "property_class": "7", "cost": 3000, "placed_in_service": "2025-05-01"},
                       {"description": "office", "property_class": "39", "cost": 390000,
                        "placed_in_service": "2024-07-15"}],
            "depreciation": {"profit_before_depreciation": 100000},
            "installment_sales": [{"description": "land", "property_type": "capital", "date_acquired": "2015-01-01",
                                   "date_sold": "2025-06-01", "related_party": False, "selling_price": 100000,
                                   "cost": 40000, "payments": 20000}]}
    r = carryforward.roll_forward(case, kb)
    ny = r["next_year"]
    assert [a["description"] for a in ny["assets"]] == ["truck", "office"]
    assert (ny["assets"][0]["convention"], ny["assets"][0]["special_allowance_percent"]) == ("HY", 0)
    # The desk (acquired after January 19, 2025) took a 100% special allowance.
    assert r["finished"] == [{"kind": "asset", "description": "desk", "reason": "fully deducted in its first year"}]
    assert ny["installment_sales"][0]["prior_payments"] == 20000 and "payments" not in ny["installment_sales"][0]


def test_roll_forward_carries_each_rental_and_its_losses(kb):
    # With 200,000 of wages the special allowance is gone (Form 8582 line 7 over 150,000): the 5,000 loss on the
    # house is unallowed and carried as prior_unallowed. The cottage (a home) carries its Worksheet 5-1 lines 7a and
    # 7b. Next year's rents, expenses and days are left to fill in.
    house = {"description": "House", "type": 1, "fair_rental_days": 365, "personal_use_days": 0, "rents": 10000,
             "expenses": {"repairs": 15000}, "active_participation": True, "all_at_risk": True,
             "trade_or_business": False}
    cottage = {"description": "Cottage", "type": 1, "fair_rental_days": 60, "personal_use_days": 30, "rents": 6000,
               "expenses": {"mortgage_interest": 6000, "taxes": 3000, "utilities": 1500, "insurance": 900,
                            "repairs": 600, "depreciation": 4500},
               "direct_expenses": {"advertising": 300, "commissions": 600}, "trade_or_business": False,
               "itemizes_deductions": False}
    r = carryforward.roll_forward({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000},
                                   "rentals": [house, cottage]}, kb)
    assert r["next_year"]["rentals"] == [
        {"description": "House", "type": 1, "active_participation": True, "all_at_risk": True,
         "trade_or_business": False, "prior_unallowed": D("5000")},
        {"description": "Cottage", "type": 1, "trade_or_business": False, "prior_operating_carryover": D("2900"),
         "prior_depreciation_carryover": D("3000")}]
    assert any("Each rental property" in x for x in r["review"])
    assert "Rental property, House" in carryforward.render_markdown(r)


def test_a_pre2018_nol_is_deducted_in_full_before_the_80_percent_limit(kb):
    # 2025, single: 60,000 - 15,750 = 44,250 of taxable income without the NOL. §172(a)(2): the 10,000 pre-2018 NOL in
    # full, plus the post-2017 NOL up to 80% x (44,250 - 10,000) = 27,400. Deduction 37,400; taxable income 6,850.
    # The post-2017 NOL left: 50,000 - 27,400 = 22,600; the pre-2018 NOL is used up.
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "nol_carryover": 50000,
                                              "nol_carryover_pre2018": 10000, "amt_atnold": 37400}}, kb)
    assert values(wp, "nol_deduction", "taxable_income", "nol_carryover_next_year",
                  "nol_pre2018_carryover_next_year") == (37400, 6850, 22600, 0)


def test_a_pre2018_nol_over_taxable_income_carries_on_less_the_expiring_part(kb):
    # 30,000 - 15,750 = 14,250 absorbs the earliest 14,250 of the 40,000: the 5,000 in its last year is used, and
    # 40,000 - 14,250 = 25,750 carries to 2026. No post-2017 deduction: 80% x max(0, 14,250 - 40,000) = 0.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 30000, "nol_carryover": 8000,
                                        "nol_carryover_pre2018": 40000, "nol_carryover_pre2018_expiring": 5000,
                                        **F172, "f172_nonbusiness_income": 0}}
    # AGI 30,000 - 40,000 = (10,000), but Form 172 line 24 adds the NOL deduction back: no new NOL.
    wp = resolve(case, kb)
    assert values(wp, "nol_deduction", "taxable_income", "nol_carryover_next_year",
                  "nol_pre2018_carryover_next_year") == (40000, 0, 8000, 25750)
    # Had 20,000 been in its last year, 20,000 - 14,250 = 5,750 would drop off: 25,750 - 5,750 = 20,000 carries.
    case["facts"]["nol_carryover_pre2018_expiring"] = 20000
    assert values(resolve(case, kb), "nol_pre2018_carryover_next_year") == (20000,)
    nxt = carryforward.roll_forward(case, kb)
    assert nxt["next_year"]["facts"]["nol_carryover_pre2018"] == 20000
    assert nxt["next_year"]["facts"]["nol_carryover"] == 8000
    assert any("nol_carryover_pre2018_expiring" in r for r in nxt["review"])


def test_a_pre2018_expiring_part_over_the_carryover_is_refused(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 30000, "nol_carryover_pre2018": 1000,
                                              "nol_carryover_pre2018_expiring": 2000}}, kb)
    assert "nol_pre2018_carryover_next_year" not in wp.calculation["values"]


def test_the_years_atnol_is_carried_to_next_year(kb):
    # AMTI without the ATNOLD: -83,750 + 15,750 (line 2a, the standard deduction) = -68,000. Form 172 line 9 for the
    # AMT: no nonbusiness deductions are allowed, so the 2,000 of interest is kept: the ATNOL is 68,000 (the NOL 70,000).
    ny = carryforward.roll_forward(loss_year(), kb)["next_year"]["facts"]
    assert (ny["nol_carryover"], ny["amt_atnol_carryover"]) == (70000, 68000)


def test_a_section_1202_exclusion_in_a_loss_year_refuses_the_atnol(kb):
    r = carryforward.roll_forward(loss_year(f172_section_1202_exclusion=1000), kb)
    assert "section 1202 exclusion is not figured" in json.dumps(r, default=str)


def test_the_years_atnol_with_itemized_taxes(kb):
    # Itemized: taxes 8,000 + mortgage interest 12,000 = 20,000 (no medical deduction: line 3 is below zero).
    # Line 1: -68,000 - 20,000 = -88,000; line 9: 20,000 - 2,000 = 18,000; NOL 70,000. AMT: -88,000 + 8,000 (line 2a,
    # the taxes) = -80,000; line 9: 12,000 - 2,000 = 10,000; ATNOL 70,000.
    ny = carryforward.roll_forward(loss_year(salt_income_or_sales_taxes=8000, mortgage_interest_form_1098=12000,
                                             f172_nonbusiness_deductions=20000, amt_f172_nonbusiness_deductions=12000),
                                   kb)["next_year"]["facts"]
    assert (ny["nol_carryover"], ny["amt_atnol_carryover"]) == (70000, 70000)
