"""Entity-level to owner-level flow-through: Form 1065 and Form 1120-S with each owner's K-1 and Form 1040."""
import copy
import json
from decimal import Decimal as D

import pytest

from irontax import flowthrough
from irontax.bench import run_case
from irontax.cli import main
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


OWNER_FLAGS = {"trading_business": False, "all_at_risk": True}


def partnership(**over):
    case = {"tax_year": 2025, "return": "1065", "id": "ABC LLC",
            "facts": {"pship_gross_receipts": 500000, "pship_cost_of_goods_sold": 200000, "pship_deductions": 100000,
                      "pship_k_interest": 3000, "pship_k_long_term": 10000},
            "owners": [{"name": "Ann", "share": 60, "general_partner": True, "guaranteed_payments_services": 40000,
                        "distributions": 50000,
                        "k1": {"beginning_basis": 100000, "material_participation": True, **OWNER_FLAGS},
                        "case": {"facts": {"filing_status": "single", "federal_withholding": 20000}}},
                       {"name": "Bob", "share": 40, "general_partner": False, "distributions": 20000,
                        "k1": {"beginning_basis": 60000, "material_participation": False, **OWNER_FLAGS},
                        "case": {"facts": {"filing_status": "single", "wages": 80000}}}]}
    case.update(over)
    return case


def s_corporation():
    return {"tax_year": 2026, "return": "1120S", "entity_name": "Widget Inc",
            "facts": {"scorp_gross_receipts": 400000, "scorp_cost_of_goods_sold": 100000, "scorp_officer_compensation": 80000,
                      "scorp_salaries": 50000, "scorp_deductions": 70000, "scorp_k_interest": 2000,
                      "scorp_k_distributions": 40000},
            "owners": [{"name": "Carol", "share": 75,
                        "k1": {"beginning_stock_basis": 50000, "material_participation": True, "officer_services": True,
                               "wages_from_corporation": 80000, **OWNER_FLAGS},
                        "case": {"facts": {"filing_status": "single", "wages": 80000}}},
                       {"name": "Dan", "share": 25,
                        "k1": {"beginning_stock_basis": 20000, "material_participation": False, "officer_services": False,
                               **OWNER_FLAGS},
                        "case": {"facts": {"filing_status": "single"}}}]}


def test_partnership_k1s_flow_to_each_partner(kb):
    r = flowthrough.simulate(partnership(), kb)
    assert r["entity"].calculation["values"]["pship_line23"] == 160000   # 300,000 - (40,000 + 100,000)
    ann, bob = r["owners"]
    assert (ann["k1"]["box1"], ann["k1"]["box4a"], ann["k1"]["box14a"], ann["k1"]["box19a"]) == (96000, 40000, 136000, 50000)
    assert "box14a" not in bob["k1"] and bob["k1"]["box1"] == 64000 and bob["k1"]["box9a"] == 4000
    a, b = (o["work_product"].calculation["values"] for o in r["owners"])
    assert a["total_income"] == 96000 + 40000 + 1800 + 6000 and a["se_tax"] > 0
    assert b["total_income"] == 80000 + 64000 + 1200 + 4000 and b.get("se_tax") is None
    assert "## Schedule K-1s to the owners" in flowthrough.render_markdown(r)


def test_s_corporation_pro_rata_shares_flow_to_each_shareholder(kb):
    r = flowthrough.simulate(s_corporation(), kb)
    assert r["entity"].calculation["values"]["scorp_line22"] == 100000
    carol, dan = r["owners"]
    assert (carol["k1"]["box1"], carol["k1"]["box4"], carol["k1"]["box16d"]) == (75000, 1500, 30000)
    assert (dan["k1"]["box1"], dan["k1"]["box4"], dan["k1"]["box16d"]) == (25000, 500, 10000)
    assert carol["k1"]["corporation"] == "Widget Inc"
    v = carol["work_product"].calculation["values"]
    assert v["total_income"] == 80000 + 75000 + 1500


def test_rounding_goes_to_the_largest_share():
    assert flowthrough.split(D(100), [D("33.33"), D("33.33"), D("33.34")]) == [D("33.33"), D("33.33"), D("33.34")]
    assert sum(flowthrough.split(D("1000.01"), [D(1), D(2), D(97)])) == D("1000.01")


@pytest.mark.parametrize("change, message", [
    (lambda c: c["owners"][1].update(share=30), "add up to 90"),
    (lambda c: c["owners"][1].pop("general_partner"), "general partner"),
    (lambda c: c["owners"][1].update(name="Ann"), "name of its own"),
    (lambda c: c["owners"][1].update(color="blue"), "unknown keys"),
    (lambda c: c["facts"].update(pship_guaranteed_payments=5), "on the owners"),
    (lambda c: c["owners"][0]["k1"].update(box1=5), "come from the entity"),
    (lambda c: c["owners"][0]["k1"].pop("beginning_basis"), "owner Ann: K-1 1"),
    (lambda c: c["owners"][0]["case"].update(tax_year=2024), "is for 2024"),
    (lambda c: c.update({"return": "1040"}), "partnership"),
])
def test_refused_by_name(kb, change, message):
    case = partnership()
    change(case)
    with pytest.raises(ValueError, match=message):
        flowthrough.simulate(case, kb)


def test_an_s_corporation_has_no_guaranteed_payments(kb):
    case = s_corporation()
    case["owners"][0]["guaranteed_payments_services"] = 1
    with pytest.raises(ValueError, match="for partnerships"):
        flowthrough.simulate(case, kb)


def test_missing_entity_facts_stop_before_the_owners(kb):
    case = partnership()
    case["facts"]["pship_has_other_items"] = True
    r = flowthrough.simulate(case, kb)
    assert [g["rule"] for g in r["entity"].calculation["guards_fired"]] == ["fed.pship.guard.other_items"]
    case = partnership()
    case["facts"]["pship_k_qualified_dividends"] = 5
    r = flowthrough.simulate(case, kb)
    assert r["missing"] == ["pship_line23", "pship_se_base"] and r["owners"] == []


def test_resolve_refuses_a_case_with_owners(kb):
    with pytest.raises(ValueError, match="simulate"):
        resolve(partnership(), kb)


def test_bench_runs_a_flowthrough_case(kb):
    case = {**partnership(), "expect": {"values": {"pship_line23": 160000},
                                        "owners": {"Ann": {"k1": {"box14a": 136000}, "values": {"total_income": 143800}},
                                                   "Bob": {"values": {"total_income": 149200}}}}}
    r = run_case(case, kb)
    assert r["ok"], r["checks"]


def test_cli_simulate(tmp_path, capsys):
    path = tmp_path / "case.json"
    path.write_text(json.dumps(partnership()), encoding="utf-8")
    code = main(["simulate", str(path), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert [o["name"] for o in out["owners"]] == ["Ann", "Bob"] and out["owners"][0]["k1"]["box14a"] == "136000.00"
    assert code in (0, 3)


def test_s_corporation_shares_held_for_part_of_the_year_are_weighted_by_day(kb):
    # 2026 (365 days): Carol holds 100% through March 31, the day she sells 25% to Dan (a shareholder who disposes of
    # stock is a shareholder for that day); Carol 75% and Dan 25% from April 1 (275 days). Item G: Dan 25 x 275 / 365
    # = 18.8356%, Carol (100 x 90 + 75 x 275) / 365 = 81.1644%. Box 1 (ordinary income 100,000): Dan 18,835.62,
    # Carol 81,164.38; box 4 (interest 2,000): 376.71 and 1,623.29; box 16d (40,000): 7,534.25 and 32,465.75.
    case = s_corporation()
    case["owners"][0].pop("share")
    case["owners"][0]["holdings"] = [{"from": "2026-01-01", "to": "2026-03-31", "share": 100},
                                     {"from": "2026-04-01", "to": "2026-12-31", "share": 75}]
    case["owners"][1].pop("share")
    case["owners"][1]["holdings"] = [{"from": "2026-04-01", "to": "2026-12-31", "share": 25}]
    r = flowthrough.simulate(case, kb)
    carol, dan = r["owners"]
    assert (carol["share"], dan["share"]) == (D("81.1644"), D("18.8356"))
    assert (dan["k1"]["box1"], dan["k1"]["box4"], dan["k1"]["box16d"]) == (D("18835.62"), D("376.71"), D("7534.25"))
    assert (carol["k1"]["box1"], carol["k1"]["box4"], carol["k1"]["box16d"]) == (D("81164.38"), D("1623.29"), D("32465.75"))


def test_a_full_year_holding_is_the_same_as_a_share(kb):
    case = s_corporation()
    case["owners"][1].pop("share")
    case["owners"][1]["holdings"] = [{"from": "2026-01-01", "to": "2026-12-31", "share": 25}]
    r = flowthrough.simulate(case, kb)
    assert r["owners"][1]["share"] == 25 and r["owners"][1]["k1"]["box1"] == D("25000.00")
    assert str(r["owners"][0]["share"]) == "75"


@pytest.mark.parametrize("change, message", [
    (lambda o: o[1].update(holdings=[{"from": "2026-04-02", "to": "2026-12-31", "share": 25}]), "on 2026-04-01, not 100%"),
    (lambda o: o[1].update(holdings=[{"from": "2026-04-01", "to": "2027-01-31", "share": 25}]), "calendar tax year"),
    (lambda o: o[1].update(holdings=[{"from": "2026-04-01", "to": "2026-12-31", "share": 25},
                                     {"from": "2026-12-01", "to": "2026-12-31", "share": 1}]), "overlap"),
    (lambda o: o[1].update(share=25, holdings=[{"from": "2026-04-01", "to": "2026-12-31", "share": 25}]), "not both"),
    (lambda o: o[1].update(holdings=[{"from": "2026-04-01", "to": "2026-12-31", "share": 25, "x": 1}]), "unknown holdings"),
    (lambda o: o[1].update(holdings=[{"from": "April", "to": "2026-12-31", "share": 25}]), "must be a date"),
])
def test_holdings_refused_by_name(kb, change, message):
    case = s_corporation()
    case["owners"][0].pop("share")
    case["owners"][0]["holdings"] = [{"from": "2026-01-01", "to": "2026-03-31", "share": 100},
                                     {"from": "2026-04-01", "to": "2026-12-31", "share": 75}]
    case["owners"][1].pop("share")
    change(case["owners"])
    with pytest.raises(ValueError, match=message):
        flowthrough.simulate(case, kb)


def test_a_partner_interest_changing_during_the_year_is_refused(kb):
    case = partnership()
    case["owners"][1].pop("share")
    case["owners"][1]["holdings"] = [{"from": "2025-01-01", "to": "2025-12-31", "share": 40}]
    with pytest.raises(ValueError, match="section 706"):
        flowthrough.simulate(case, kb)


ENPI = {"scorp_k_interest": 50000, "scorp_k_royalties": 30000, "scorp_aep_at_year_end": True,
        "scorp_enpi_gross_receipts": 200000, "scorp_passive_investment_income": 80000, "scorp_passive_deductions": 10000,
        "scorp_enpi_taxable_income": 60000, "scorp_estimated_payments": 4000, "scorp_form_7004_deposit": 1000}


def test_excess_net_passive_income_tax_and_the_reduced_passive_items(kb):
    # Worksheet: line 3 = 25% x 200,000 = 50,000; line 4 = 30,000; line 6 = 70,000; line 8 = 70,000 x 30,000 / 80,000
    # = 26,250; line 10 = smaller of 26,250 or 60,000; tax = 21% = 5,512.50. Line 23c 5,512.50 - payments 5,000 = 512.50
    # owed. Section 1366(f)(3): interest bears 5,512.50 x 50,000 / 80,000 = 3,445.31, royalties the other 2,067.19.
    case = s_corporation()
    case["facts"].update(ENPI)
    r = flowthrough.simulate(case, kb)
    values = r["entity"].calculation["values"]
    assert D(str(values["scorp_enpi_tax"])) == D("5512.50") and D(str(values["scorp_line26"])) == D("512.50")
    assert D(str(values["scorp_k_interest_passed"])) == D("46554.69")
    assert D(str(values["scorp_k_royalties_passed"])) == D("27932.81")
    carol, dan = r["owners"]
    assert (carol["k1"]["box4"], dan["k1"]["box4"]) == (D("34916.02"), D("11638.67"))
    assert (carol["k1"]["box6"], dan["k1"]["box6"]) == (D("20949.61"), D("6983.20"))


@pytest.mark.parametrize("facts, owed, refund", [
    ({"scorp_aep_at_year_end": False}, D(0), D("5000")),                        # no AE&P: no tax
    ({"scorp_passive_investment_income": 50000, "scorp_k_royalties": 0}, D(0), D("5000")),   # not over 25%
    ({"scorp_enpi_taxable_income": 10000}, D("0"), D("2900")),                  # line 10 is taxable income: 2,100 tax
])
def test_excess_net_passive_income_tax_limits(kb, facts, owed, refund):
    wp = resolve({"tax_year": 2025, "return": "1120S", "facts": {**ENPI, **facts}}, kb)
    values = wp.calculation["values"]
    assert D(str(values["scorp_line26"])) == owed and D(str(values["scorp_line27"])) == refund


def test_passive_items_other_than_schedule_k_interest_dividends_and_royalties_are_refused(kb):
    wp = resolve({"tax_year": 2025, "return": "1120S", "facts": {**ENPI, "scorp_passive_investment_income": 90000}}, kb)
    assert "scorp_k_interest_passed" in wp.calculation["abstained"]
    wp = resolve({"tax_year": 2025, "return": "1120S", "facts": {**ENPI, "scorp_k_royalties": 0, "scorp_k_ordinary_dividends": 30000,
                                                                "scorp_k_qualified_dividends": 1}}, kb)
    assert "scorp_k_interest_passed" in wp.calculation["abstained"]
    case = s_corporation()
    case["facts"]["scorp_builtin_gains_tax"] = 100   # without the built-in gains by character
    assert {"scorp_line22", "scorp_k_long_term_passed"} <= set(flowthrough.simulate(case, kb)["missing"])


@pytest.mark.parametrize("facts, line28, owed, over", [
    # Form 1065 line 28 = lines 24-27; line 31 or 32 against lines 29 and 30.
    ({"pship_lookback_interest_8697": 1200, "pship_bba_imputed_underpayment": 5000, "pship_payment": 2000}, D(6200), D(4200), D(0)),
    ({"pship_lookback_interest_8866": 300, "pship_other_taxes": 700, "pship_elective_payment": 2500}, D(1000), D(0), D(1500)),
    ({}, D(0), D(0), D(0)),
])
def test_partnership_tax_and_payment_lines(kb, facts, line28, owed, over):
    case = partnership()
    case["facts"].update(facts)
    r = flowthrough.simulate(case, kb)
    values = r["entity"].calculation["values"]
    assert [D(str(values[n])) for n in ("pship_line28", "pship_line31", "pship_line32")] == [line28, owed, over]


def test_a_partner_that_is_not_an_individual_gets_its_k1_only(kb):
    # Bob is a corporation: his 40% K-1 (box 1 = 40% x 160,000 = 64,000; box 5 = 1,200; box 9a = 4,000) has no box 14
    # code A (Form 1065 instructions, line 14a), and no Form 1040 is figured for him. Ann's K-1 is unchanged.
    case = partnership()
    bob = case["owners"][1]
    for key in ("general_partner", "case", "k1"):
        bob.pop(key)
    bob["owner_type"] = "corporation"
    r = flowthrough.simulate(case, kb)
    ann, bob = r["owners"]
    assert bob["work_product"] is None and bob["owner_type"] == "corporation"
    assert bob["k1"]["box1"] == D("64000.00") and bob["k1"]["box5"] == D("1200.00") and "box14a" not in bob["k1"]
    assert ann["k1"]["box14a"] == D("136000.00") and ann["work_product"] is not None
    assert "corporation" in flowthrough.render_markdown(r)
    assert flowthrough.to_dict(r)["owners"][1]["work_product"] is None


def test_a_general_partner_that_is_a_trust_has_no_self_employment_earnings(kb):
    case = partnership()
    ann = case["owners"][0]
    ann.pop("case"), ann.pop("k1")
    ann["owner_type"] = "trust"
    r = flowthrough.simulate(case, kb)
    assert "box14a" not in r["owners"][0]["k1"] and r["owners"][0]["k1"]["box4a"] == D("40000")


@pytest.mark.parametrize("change, message", [
    (lambda o: o.update(owner_type="robot"), "owner_type must be one of"),
    (lambda o: o.update(owner_type="estate"), "takes no case"),
])
def test_owner_type_refused_by_name(kb, change, message):
    case = s_corporation()
    change(case["owners"][1])
    with pytest.raises(ValueError, match=message):
        flowthrough.simulate(case, kb)


def test_worksheet_line_1b_rentals_count_toward_self_employment(kb):
    # Schedule K line 2 rental real estate income 20,000, all from rentals with services to the occupants (worksheet
    # line 1b). Line 3a = 160,000 + 20,000 = 180,000; Ann (60%, general partner): box 14 code A = 108,000 + 40,000
    # guaranteed payments = 148,000; Bob (limited, no guaranteed payments) has none.
    case = partnership()
    case["facts"].update(pship_k_rental_real_estate=20000, pship_ws_line1b=20000)
    for o in case["owners"]:
        o["k1"]["active_participation"] = True
    r = flowthrough.simulate(case, kb)
    ann, bob = r["owners"]
    assert ann["k1"]["box14a"] == D("148000.00") and ann["k1"]["box2"] == D("12000.00") and "box14a" not in bob["k1"]
    assert D(str(r["entity"].calculation["values"]["pship_se_base"])) == D("180000")


def proration_case():
    # 2025 (365 days): Bob holds 40% through June 30 (181 days) and sells it to Cy, who holds it from July 1 (184 days).
    case = partnership(varying_interests={"method": "proration", "extraordinary_items": False})
    bob = case["owners"][1]
    bob.pop("share")
    bob["holdings"] = [{"from": "2025-01-01", "to": "2025-06-30", "share": 40}]
    cy = copy.deepcopy(bob)
    cy.update(name="Cy", holdings=[{"from": "2025-07-01", "to": "2025-12-31", "share": 40}], distributions=0)
    case["owners"].append(cy)
    return case


def test_a_partner_interest_that_varies_is_prorated_by_day(kb):
    # Proration method, calendar day convention (Treas. Reg. 1.706-4): box 1 (160,000): Bob 160,000 x 40% x 181/365 =
    # 31,736.99, Cy x 184/365 = 32,263.01, Ann 96,000; box 5 (3,000): Bob 595.07, Cy 604.93, Ann 1,800.
    r = flowthrough.simulate(proration_case(), kb)
    ann, bob, cy = r["owners"]
    assert (ann["k1"]["box1"], bob["k1"]["box1"], cy["k1"]["box1"]) == (D("96000.00"), D("31736.99"), D("32263.01"))
    assert (ann["k1"]["box5"], bob["k1"]["box5"], cy["k1"]["box5"]) == (D("1800.00"), D("595.07"), D("604.93"))
    assert ann["k1"]["box14a"] == D("136000.00") and (bob["share"], cy["share"]) == (D("19.8356"), D("20.1644"))


@pytest.mark.parametrize("varying", [None, {"method": "interim_closing", "extraordinary_items": False},
                                     {"method": "proration", "extraordinary_items": True}])
def test_section_706d_needs_proration_without_extraordinary_items(kb, varying):
    case = proration_case()
    if varying is None:
        case.pop("varying_interests")
    else:
        case["varying_interests"] = varying
    with pytest.raises(ValueError, match="1.706-4"):
        flowthrough.simulate(case, kb)


def closing_case(election="qualifying_disposition"):
    # Carol sells 25% of the stock to Dan on March 31, 2026 and the corporation elects to close its books that day.
    # First part (January 1-March 31): ordinary income 80,000 - 20,000 - 20,000 - 12,000 - 13,000 = 15,000, interest
    # 500, distributions 10,000, all Carol's. Second part: the year less the first: 85,000, 1,500 and 30,000, shared
    # 75% / 25%. Carol: box 1 15,000 + 63,750 = 78,750; box 4 500 + 1,125 = 1,625; box 16d 10,000 + 22,500 = 32,500.
    # Dan: 21,250; 375; 7,500.
    case = s_corporation()
    case["owners"][0].pop("share")
    case["owners"][0]["holdings"] = [{"from": "2026-01-01", "to": "2026-03-31", "share": 100},
                                     {"from": "2026-04-01", "to": "2026-12-31", "share": 75}]
    case["owners"][1].pop("share")
    case["owners"][1]["holdings"] = [{"from": "2026-04-01", "to": "2026-12-31", "share": 25}]
    case["closing_of_books"] = {"election": election, "date": "2026-03-31", "first_part_facts": {
        "scorp_gross_receipts": 80000, "scorp_cost_of_goods_sold": 20000, "scorp_officer_compensation": 20000,
        "scorp_salaries": 12000, "scorp_deductions": 13000, "scorp_k_interest": 500, "scorp_k_distributions": 10000}}
    return case


def test_an_election_to_close_the_books_splits_the_year_in_two(kb):
    r = flowthrough.simulate(closing_case(), kb)
    carol, dan = r["owners"]
    assert (carol["k1"]["box1"], carol["k1"]["box4"], carol["k1"]["box16d"]) == (D("78750.00"), D("1625.00"), D("32500.00"))
    assert (dan["k1"]["box1"], dan["k1"]["box4"], dan["k1"]["box16d"]) == (D("21250.00"), D("375.00"), D("7500.00"))


@pytest.mark.parametrize("change, message", [
    (lambda c: c["closing_of_books"].update(election="section_1377a2"), "entire interest"),
    (lambda c: c["closing_of_books"].update(election="other"), "takes"),
    (lambda c: c["closing_of_books"].update(date="2026-12-31"), "before December 31"),
    (lambda c: c["closing_of_books"].update(first_part_facts={"scorp_k_qualified_dividends": 5}), "do not give"),
])
def test_closing_of_books_refused_by_name(kb, change, message):
    case = closing_case()
    change(case)
    with pytest.raises(ValueError, match=message):
        flowthrough.simulate(case, kb)


def test_special_allocations_follow_the_partnership_agreement(kb):
    # Interest (3,000) all to Bob, long-term gain (10,000) 50/50; the rest 60/40. Ann's box 14 code A stays
    # 96,000 + 40,000 = 136,000.
    case = partnership()
    case["owners"][0]["allocations"] = {"box5": 0, "box9a": 50}
    case["owners"][1]["allocations"] = {"box5": 100, "box9a": 50}
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert "box5" not in ann["k1"] and bob["k1"]["box5"] == D("3000.00")
    assert ann["k1"]["box9a"] == bob["k1"]["box9a"] == D("5000.00")
    assert (ann["k1"]["box1"], ann["k1"]["box14a"]) == (D("96000.00"), D("136000.00"))


def test_self_employment_follows_a_special_allocation_of_ordinary_income(kb):
    # Box 1 (160,000) 70/30: Ann 112,000, Bob 48,000; worksheet line 3c follows line 23: Ann 112,000 + 40,000 = 152,000.
    case = partnership()
    case["owners"][0]["allocations"] = {"box1": 70}
    case["owners"][1]["allocations"] = {"box1": 30}
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box1"], bob["k1"]["box1"], ann["k1"]["box14a"]) == (D("112000.00"), D("48000.00"), D("152000.00"))


@pytest.mark.parametrize("change, message", [
    (lambda o: o[0].update(allocations={"box5": 50}), "every partner"),
    (lambda o: (o[0].update(allocations={"box5": 50}), o[1].update(allocations={"box5": 40})), "add up to 90"),
    (lambda o: (o[0].update(allocations={"box4a": 50}), o[1].update(allocations={"box4a": 50})), "allocations take"),
    (lambda o: (o[0].update(allocations={"box5": 150}), o[1].update(allocations={"box5": -50})), "from 0 to 100"),
])
def test_special_allocations_refused_by_name(kb, change, message):
    case = partnership()
    change(case["owners"])
    with pytest.raises(ValueError, match=message):
        flowthrough.simulate(case, kb)


def test_special_allocations_are_for_partnerships(kb):
    case = s_corporation()
    case["owners"][0]["allocations"] = {"box1": 50}
    with pytest.raises(ValueError, match="for partnerships"):
        flowthrough.simulate(case, kb)
    case = proration_case()
    for o in case["owners"]:
        o["allocations"] = {"box5": 0}
    case["owners"][0]["allocations"] = {"box5": 100}
    with pytest.raises(ValueError, match="change in a partner"):
        flowthrough.simulate(case, kb)


def interim_case():
    # Interim closing at the close of June 30, 2025 (calendar day convention). First segment: 200,000 - 80,000 -
    # 40,000 - 20,000 guaranteed payments = 60,000, interest 1,000, long-term gain 10,000; second segment, the year
    # less the first: 100,000, interest 2,000, no gain. Ann 60% throughout; Bob 40% in the first, Cy 40% in the second.
    case = proration_case()
    case["varying_interests"] = {"method": "interim_closing", "convention": "calendar_day", "extraordinary_items": False,
                                 "date": "2025-06-30", "first_part_facts": {
                                     "pship_gross_receipts": 200000, "pship_cost_of_goods_sold": 80000,
                                     "pship_deductions": 40000, "pship_guaranteed_payments": 20000,
                                     "pship_k_interest": 1000, "pship_k_long_term": 10000}}
    return case


def test_one_interim_closing_makes_two_segments(kb):
    # Box 1: Ann 36,000 + 60,000 = 96,000; Bob 24,000; Cy 40,000. Box 5: Ann 600 + 1,200 = 1,800; Bob 400; Cy 800.
    # Box 9a: Ann 6,000; Bob 4,000; Cy none. Ann's box 14 code A: 96,000 + 40,000 = 136,000.
    ann, bob, cy = flowthrough.simulate(interim_case(), kb)["owners"]
    assert (ann["k1"]["box1"], bob["k1"]["box1"], cy["k1"]["box1"]) == (D("96000.00"), D("24000.00"), D("40000.00"))
    assert (ann["k1"]["box5"], bob["k1"]["box5"], cy["k1"]["box5"]) == (D("1800.00"), D("400.00"), D("800.00"))
    assert (ann["k1"]["box9a"], bob["k1"]["box9a"], "box9a" in cy["k1"]) == (D("6000.00"), D("4000.00"), False)
    assert ann["k1"]["box14a"] == D("136000.00")


@pytest.mark.parametrize("change, message", [
    (lambda c: c["varying_interests"].update(convention="monthly"), "1.706-4"),
    (lambda c: c["owners"][2].update(holdings=[{"from": "2025-07-01", "to": "2025-09-30", "share": 40},
                                               {"from": "2025-10-01", "to": "2025-12-31", "share": 20}]), "constant"),
    (lambda c: c.update(closing_of_books={"election": "qualifying_disposition", "date": "2025-06-30",
                                          "first_part_facts": {}}), "S corporation"),
])
def test_interim_closing_refused_by_name(kb, change, message):
    case = interim_case()
    change(case)
    if message == "constant":
        case["owners"][0]["holdings"] = [{"from": "2025-01-01", "to": "2025-09-30", "share": 60},
                                         {"from": "2025-10-01", "to": "2025-12-31", "share": 80}]
        case["owners"][0].pop("share", None)
    with pytest.raises(ValueError, match=message):
        flowthrough.simulate(case, kb)


def big_case():
    # Built-in gains tax 21,000 on net recognized built-in gains of 100,000: 20,000 ordinary (Form 4797) and 80,000
    # long-term capital gain (all of Schedule K line 8a).
    case = s_corporation()
    case["facts"].update(scorp_form_4797_gain=20000, scorp_k_long_term=80000, scorp_builtin_gains_tax=21000,
                         scorp_big_ordinary=20000, scorp_big_long_term=80000)
    return case


def test_the_built_in_gains_tax_is_a_deemed_loss_by_character(kb):
    # Long-term part 21,000 x 80% = 16,800 off line 8a (63,200); ordinary part 4,200 on line 12. Line 21 = 200,000 +
    # 4,200 = 204,200; line 22 = 320,000 - 204,200 = 115,800. Carol 75%: box 1 86,850, box 8a 47,400; Dan 28,950, 15,800.
    r = flowthrough.simulate(big_case(), kb)
    v = r["entity"].calculation["values"]
    assert (D(str(v["scorp_big_loss_long_term"])), D(str(v["scorp_big_loss_ordinary"]))) == (D("16800.00"), D("4200.00"))
    carol, dan = r["owners"]
    assert (carol["k1"]["box1"], carol["k1"]["box8a"]) == (D("86850.00"), D("47400.00"))
    assert (dan["k1"]["box1"], dan["k1"]["box8a"]) == (D("28950.00"), D("15800.00"))


@pytest.mark.parametrize("facts, abstained", [
    ({"scorp_big_section_1231": 10000}, "scorp_big_gain"),
    ({"scorp_k_collectibles": 5000}, "scorp_k_long_term_passed"),
    ({"scorp_big_ordinary": -1}, "scorp_big_gain"),
])
def test_built_in_gains_tax_cases_not_figured_abstain(kb, facts, abstained):
    case = big_case()
    case["facts"].update(facts)
    wp = resolve({"tax_year": 2026, "return": "1120S", "facts": case["facts"]}, kb)
    assert abstained in wp.calculation["abstained"]


def test_built_in_gains_tax_with_a_closing_of_books_refused(kb):
    case = closing_case()
    case["facts"].update(scorp_builtin_gains_tax=1000, scorp_big_ordinary=5000)
    with pytest.raises(ValueError, match="built-in gains tax"):
        flowthrough.simulate(case, kb)


def test_schedule_k_contributions_reach_each_partners_schedule_a(kb):
    # Line 13a, code A cash contributions 10,000: Ann (60%) 6,000 and Bob (40%) 4,000 in box 13 code A; neither
    # changes line 23 or self-employment earnings.
    case = partnership()
    case["facts"]["pship_k_contributions_a"] = 10000
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box13a"], bob["k1"]["box13a"]) == (D("6000.00"), D("4000.00"))
    assert (ann["k1"]["box1"], ann["k1"]["box14a"]) == (D("96000.00"), D("136000.00"))
    assert ann["work_product"].calculation["values"]["charitable_ws2_deduction"] == 6000


def test_schedule_k_noncash_contributions_reach_each_shareholder(kb):
    # Line 12b, code C noncash contributions 8,000: Carol (75%) 6,000, Dan 2,000.
    case = s_corporation()
    case["facts"]["scorp_k_contributions_c"] = 8000
    for o in case["owners"]:
        o["k1"]["property_basis_equals_amount"] = True
    carol, dan = flowthrough.simulate(case, kb)["owners"]
    assert (carol["k1"]["box12c"], dan["k1"]["box12c"]) == (D("6000.00"), D("2000.00"))
    del case["owners"][0]["k1"]["property_basis_equals_amount"]
    with pytest.raises(ValueError, match="property_basis_equals_amount"):
        flowthrough.simulate(case, kb)


def test_schedule_k_investment_interest_reaches_each_owners_form_4952(kb):
    # Line 13c 5,000: Ann (60%) 3,000 and Bob (40%) 2,000 in box 13 code H; line 12c 4,000: Carol 3,000, Dan 1,000.
    case = partnership()
    case["facts"]["pship_k_investment_interest"] = 5000
    for o in case["owners"]:
        o["case"]["facts"]["f4952_line4a"] = 10000
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box13h"], bob["k1"]["box13h"]) == (D("3000.00"), D("2000.00"))
    assert ann["work_product"].calculation["values"]["form_4952_line8"] == 3000
    case = s_corporation()
    case["facts"]["scorp_k_investment_interest"] = 4000
    carol, dan = flowthrough.simulate(case, kb)["owners"]
    assert (carol["k1"]["box12h"], dan["k1"]["box12h"]) == (D("3000.00"), D("1000.00"))


def test_schedule_k_investment_income_and_expenses_reach_each_owner(kb):
    # Line 20a 5,000 and 20b 1,000: Ann (60%) 3,000 and 600, Bob 2,000 and 400; line 17a 4,000, 17b 800: Carol (75%)
    # 3,000 and 600, Dan 1,000 and 200.
    case = partnership()
    case["facts"].update(pship_k_investment_income=5000, pship_k_investment_expenses=1000)
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box20a"], ann["k1"]["box20b"], bob["k1"]["box20a"]) == (D("3000.00"), D("600.00"), D("2000.00"))
    case = s_corporation()
    case["facts"].update(scorp_k_investment_income=4000, scorp_k_investment_expenses=800)
    carol, dan = flowthrough.simulate(case, kb)["owners"]
    assert (carol["k1"]["box17a"], carol["k1"]["box17b"], dan["k1"]["box17b"]) == (D("3000.00"), D("600.00"), D("200.00"))


def test_schedule_k_foreign_taxes_reach_each_owners_basis(kb):
    # Line 21 1,000: Ann (60%) 600 and Bob (40%) 400 in box 21; line 16f 800: Carol (75%) 600, Dan 200.
    case = partnership()
    case["facts"]["pship_k_foreign_taxes"] = 1000
    for o in case["owners"]:
        o["k1"]["foreign_taxes_from_k3_given"] = True
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box21"], bob["k1"]["box21"]) == (D("600.00"), D("400.00"))
    case = s_corporation()
    case["facts"]["scorp_k_foreign_taxes"] = 800
    for o in case["owners"]:
        o["k1"]["foreign_taxes_from_k3_given"] = True
    carol, dan = flowthrough.simulate(case, kb)["owners"]
    assert (carol["k1"]["box16f"], dan["k1"]["box16f"]) == (D("600.00"), D("200.00"))


def test_schedule_k_royalty_deductions_reach_each_owner(kb):
    # Line 13e (royalty deductions) 2,000: Ann (60%) 1,200 and Bob (40%) 800 in box 13 code I; line 12e 400: Carol
    # (75%) 300, Dan 100 in box 12 code I.
    case = partnership()
    case["facts"].update(pship_k_royalties=5000, pship_k_royalty_deductions=2000)
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box13i"], bob["k1"]["box13i"]) == (D("1200.00"), D("800.00"))
    case = s_corporation()
    case["facts"]["scorp_k_royalty_deductions"] = 400
    carol, dan = flowthrough.simulate(case, kb)["owners"]
    assert (carol["k1"]["box12i"], dan["k1"]["box12i"]) == (D("300.00"), D("100.00"))


def test_schedule_k_section_1256_contracts_reach_each_owner(kb):
    # Line 11 (section 1256) 5,000: Ann (60%) 3,000 and Bob (40%) 2,000 in box 11 code C; line 10 a (4,000) loss:
    # Carol (75%) (3,000), Dan (1,000) in box 10 code C.
    case = partnership()
    case["facts"]["pship_k_section_1256"] = 5000
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box11c"], bob["k1"]["box11c"]) == (D("3000.00"), D("2000.00"))
    case = s_corporation()
    case["facts"]["scorp_k_section_1256"] = -4000
    carol, dan = flowthrough.simulate(case, kb)["owners"]
    assert (carol["k1"]["box10c"], dan["k1"]["box10c"]) == (D("-3000.00"), D("-1000.00"))


def test_schedule_k_cancellation_of_debt_reaches_each_partner(kb):
    # Line 11 (cancellation of debt) 10,000: Ann (60%) 6,000 and Bob (40%) 4,000 in box 11 code E.
    case = partnership()
    case["facts"]["pship_k_cancellation_of_debt"] = 10000
    for o in case["owners"]:
        o["k1"].update(cod_excluded_under_section_108=False, cod_debt_allocable_to_passive=False)
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box11e"], bob["k1"]["box11e"]) == (D("6000.00"), D("4000.00"))


def test_schedule_k_gilti_and_subpart_f_reach_each_shareholder(kb):
    # Line 10 codes E 8,000 and F 4,000: Carol (75%) 6,000 and 3,000, Dan (25%) 2,000 and 1,000.
    case = s_corporation()
    case["facts"].update(scorp_k_section_951a_inclusion=8000, scorp_k_subpart_f_inclusion=4000)
    carol, dan = flowthrough.simulate(case, kb)["owners"]
    assert (carol["k1"]["box10e"], carol["k1"]["box10f"], dan["k1"]["box10e"], dan["k1"]["box10f"]) == \
        (D("6000.00"), D("3000.00"), D("2000.00"), D("1000.00"))


def test_schedule_k_gambling_gains_and_losses_reach_each_owner(kb):
    # Form 1065 line 11 code K: gains 5,000, losses 2,000 -> Ann (60%) 3,000/1,200, Bob (40%) 2,000/800.
    case = partnership()
    case["facts"].update(pship_k_gambling_gains=5000, pship_k_gambling_losses=2000)
    for o in case["owners"]:
        o["k1"]["gambling_trade_or_business"] = False
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box11k_gains"], ann["k1"]["box11k_losses"], bob["k1"]["box11k_gains"],
            bob["k1"]["box11k_losses"]) == (D("3000.00"), D("1200.00"), D("2000.00"), D("800.00"))
    # Form 1120-S line 10 code K: Carol (75%) and Dan (25%).
    case = s_corporation()
    case["facts"].update(scorp_k_gambling_gains=4000, scorp_k_gambling_losses=1000)
    for o in case["owners"]:
        o["k1"]["gambling_trade_or_business"] = False
    carol, dan = flowthrough.simulate(case, kb)["owners"]
    assert (carol["k1"]["box10k_gains"], carol["k1"]["box10k_losses"], dan["k1"]["box10k_gains"],
            dan["k1"]["box10k_losses"]) == (D("3000.00"), D("750.00"), D("1000.00"), D("250.00"))


def test_schedule_k_involuntary_conversions_reach_each_owner(kb):
    # Form 1065 line 11 code B: (b)(i) 10,000, (c) 5,000 -> Ann (60%) 6,000/3,000, Bob (40%) 4,000/2,000.
    case = partnership()
    case["facts"].update(pship_k_casualty_business_loss=10000, pship_k_casualty_gain=5000)
    for o in case["owners"]:
        o["k1"].update(involuntary_conversion_passive=False,
                       involuntary_conversion_gain_from_income_producing_property=False)
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box11b_business_loss"], ann["k1"]["box11b_gain"], bob["k1"]["box11b_business_loss"],
            bob["k1"]["box11b_gain"]) == (D("6000.00"), D("3000.00"), D("4000.00"), D("2000.00"))
    # Form 1120-S line 10 code B (a net loss): (b)(ii) 4,000 -> Carol (75%) 3,000, Dan (25%) 1,000.
    case = s_corporation()
    case["facts"]["scorp_k_casualty_income_producing_loss"] = 4000
    for o in case["owners"]:
        o["k1"]["involuntary_conversion_passive"] = False
    carol, dan = flowthrough.simulate(case, kb)["owners"]
    assert (carol["k1"]["box10b_income_producing_loss"], dan["k1"]["box10b_income_producing_loss"]) == \
        (D("3000.00"), D("1000.00"))


def test_schedule_k_non_portfolio_capital_gain_reaches_each_partner(kb):
    # Form 1065 line 11 code S: long-term 5,000 -> Ann (60%) 3,000, Bob (40%) 2,000 in box 11 code S.
    case = partnership()
    case["facts"]["pship_k_nonportfolio_long_term"] = 5000
    case["owners"][1]["k1"]["material_participation"] = True   # code S from a passive activity is refused by name
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box11s_long_term"], bob["k1"]["box11s_long_term"]) == (D("3000.00"), D("2000.00"))


def test_schedule_k_amt_items_reach_each_owner(kb):
    # Form 1065 line 17a 10,000 and 17c 2,000 -> Ann (60%) 6,000 and 1,200, Bob (40%) 4,000 and 800.
    case = partnership()
    case["facts"].update(pship_k_amt_depreciation=10000, pship_k_amt_depletion=2000)
    case["owners"][1]["k1"]["material_participation"] = True   # AMT items of a passive activity are refused by name
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box17a"], ann["k1"]["box17c"], bob["k1"]["box17a"], bob["k1"]["box17c"]) == \
        (D("6000.00"), D("1200.00"), D("4000.00"), D("800.00"))
    # Form 1120-S line 15a -4,000: Carol (75%) -3,000, Dan (25%) -1,000.
    case = s_corporation()
    case["facts"]["scorp_k_amt_depreciation"] = -4000
    case["owners"][1]["k1"]["material_participation"] = True
    carol, dan = flowthrough.simulate(case, kb)["owners"]
    assert (carol["k1"]["box15a"], dan["k1"]["box15a"]) == (D("-3000.00"), D("-1000.00"))


def test_a_partners_property_distribution_is_box_19_code_c(kb):
    case = partnership()
    case["owners"][0]["property_distributions"] = 15000
    case["owners"][0]["k1"]["liquidating_distribution"] = False
    ann, bob = flowthrough.simulate(case, kb)["owners"]
    assert (ann["k1"]["box19a"], ann["k1"]["box19c"], "box19c" in bob["k1"]) == (D("50000"), D("15000"), False)
    s = s_corporation()
    s["owners"][0]["property_distributions"] = 1000
    with pytest.raises(ValueError, match="per-owner distributions"):
        flowthrough.simulate(s, kb)
