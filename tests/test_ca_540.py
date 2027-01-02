"""California Form 540 (TODO 14.2 part 1, 3.8): the state return starts from federal AGI."""
from decimal import Decimal

import pytest

from irontax.bench import ca_tax_table_benchmark
from irontax.pipeline import resolve

BASE = {"filing_status": "mfj", "ca_resident": True, "ca_other_subtractions": 0, "ca_line16_additions": 0}


def _run(year, **facts):
    wp = resolve({"tax_year": year, "facts": {**BASE, **facts}})
    values = {k: Decimal(str(v)) for k, v in wp.calculation["values"].items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return wp, values, wp.calculation.get("abstained", {})


@pytest.mark.parametrize("year", [2024, 2025])
def test_every_published_tax_table_row(kb, year):
    out = ca_tax_table_benchmark(kb, year)
    assert out["rows"] == 1001 and out["matched"] == out["points"] == 3003, out["mismatches"]


def test_line_13_is_federal_agi_and_line_17_adds_the_schedule_ca_adjustments():
    _, v, _ = _run(2025, wages=80000, taxable_interest=500, ca_other_subtractions=300, ca_line16_additions=200)
    assert v["ca_line13"] == v["agi"] == 80500
    assert v["ca_line17"] == 80400


@pytest.mark.parametrize("year, wages, line31", [(2025, 136412, Decimal("4768.10")), (2024, 136080, Decimal("4920.48"))])
def test_booklet_rate_schedule_example(year, wages, line31):
    _, v, _ = _run(year, wages=wages)
    assert v["ca_line19"] == 125000 and v["ca_line31"] == line31


def test_exemption_credits_phase_out_above_the_agi_threshold():
    # 2025 single: AGI 262,204 is 10,001 over $252,203; 5 steps of $2,500 cost $30 per credit
    _, v, _ = _run(2025, filing_status="single", wages=262204, ca_dependents=1, other_dependents=1)
    assert v["ca_line11"] == 153 + 475
    assert v["ca_line32"] == (153 - 30) + (475 - 30)
    # married filing separately: $1,250 steps
    _, v, _ = _run(2025, filing_status="mfs", wages=252203 + 1251)
    assert v["ca_line32"] == 153 - 2 * 6


def test_blind_and_senior_credits_count_the_spouse_on_a_joint_return():
    _, v, _ = _run(2025, wages=50000, taxpayer_65_or_older=True, spouse_65_or_older=True, spouse_blind=True)
    assert v["ca_line11"] == (2 + 1 + 2) * 153


def test_married_filing_separately_follows_the_spouse_choice():
    _, v, _ = _run(2025, filing_status="mfs", wages=60000, ca_itemized_deductions=3000, ca_spouse_itemizes=True)
    assert v["ca_line18"] == 3000
    _, v, _ = _run(2025, filing_status="mfs", wages=60000, ca_itemized_deductions=3000, ca_spouse_itemizes=False)
    assert v["ca_line18"] == 5706
    _, v, _ = _run(2025, filing_status="mfs", wages=60000, ca_itemized_deductions=9000)
    assert v["ca_line18"] == 9000
    _, v, _ = _run(2025, filing_status="single", wages=60000, ca_itemized_deductions=9000)
    assert v["ca_line18"] == 9000


def test_behavioral_health_services_tax_and_total():
    _, v, _ = _run(2025, wages=1600000, ca_other_taxes=40)
    assert v["ca_line62"] == Decimal("5885.88")      # (1,588,588 - 1,000,000) x 1%
    assert v["ca_line32"] == 0
    assert v["ca_line61"] == 0                       # tentative minimum tax 112,000 is under the regular tax
    assert v["ca_line64"] == v["ca_line48"] + Decimal("5885.88") + 40


def test_schedule_ca_amounts_must_be_stated():
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000, "ca_resident": True}})
    missing = set(wp.calculation["missing_facts"])
    assert {"ca_other_subtractions", "ca_line16_additions"} <= missing


@pytest.mark.parametrize("facts, words", [
    ({"ca_rdp": True, "ca_pro_forma_federal": False}, "pro forma Form 1040"),
    ({"ca_filing_status_differs": True}, "filing status different"),
    ({"files_form_8814": True, "form_8814_more_than_one": True, "child_taxable_interest_8814": 3000,
      "child_ordinary_dividends_8814": 0}, "more than one child"),
])
def test_refused_cases_report_no_california_figures(facts, words):
    _, v, abstained = _run(2025, wages=70000, **facts)
    assert "ca_line64" not in v and "ca_line13" not in v
    assert words in abstained["ca_line64"]


def test_2026_and_form_540nr_are_guarded():
    wp, v, _ = _run(2026, wages=70000)
    assert "ca.ind.form_540_2026" in [g["rule"] for g in wp.calculation["guards_fired"]]
    assert not any(k.startswith("ca_") for k in v)
    wp = resolve({"tax_year": 2026, "facts": {"filing_status": "single", "wages": 70000, "ca_part_year_or_nonresident": True}})
    assert "ca.ind.form_540_2026" in [g["rule"] for g in wp.calculation["guards_fired"]]


def test_fewer_dependents_than_the_federal_return_is_a_conflict():
    wp, _, _ = _run(2025, wages=70000, qualifying_children_under_17=2, ca_dependents=1)
    assert "ca-dependents-fewer-than-federal" in [c["id"] for c in wp.to_dict()["conflicts"]]


def test_no_california_figures_without_a_california_resident():
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000}})
    assert not any(k.startswith("ca_") for k in wp.calculation["values"])
    assert not [g for g in wp.calculation["guards_fired"] + wp.calculation["guards_undetermined"]
                if g["rule"].startswith("ca.")]


@pytest.mark.parametrize("year, status, wages, flags, credit", [
    (2025, "single", 53994, {}, 60),
    (2025, "single", 53995, {}, 0),                       # question 2: California AGI over $53,994
    (2025, "hoh", 107988, {}, 120),
    (2025, "mfj", 60000, {"ca_renter_joint_homeowner_apart": True}, 60),
    (2025, "mfs", 30000, {}, 60),
    (2025, "mfs", 30000, {"ca_renter_mfs_full_credit": True}, 120),
    (2024, "single", 52422, {}, 0),
])
def test_renters_credit(year, status, wages, flags, credit):
    _, v, _ = _run(year, filing_status=status, wages=wages, ca_renter_qualifies=True, **flags)
    assert v["ca_line46"] == credit
    assert v["ca_line47"] == credit


def test_refund_after_contributions_and_amount_due_with_penalties():
    _, v, _ = _run(2025, filing_status="single", wages=45000, ca_withholding=1200, ca_contributions=10,
                   ca_interest_penalties=5, ca_estimated_tax_penalty=7)
    assert v["ca_line97"] == 1200 - v["ca_line64"] and v["ca_line115"] == v["ca_line97"] - 22
    _, v, _ = _run(2025, filing_status="single", wages=45000, ca_withholding=500, ca_use_tax=40, ca_contributions=3,
                   ca_estimated_tax_penalty=9)
    assert v["ca_line100"] == v["ca_line64"] - 460
    assert v["ca_line111"] == v["ca_line100"] + 3 and v["ca_line114"] == v["ca_line111"] + 9 and v["ca_line115"] == 0


def test_contributions_larger_than_the_overpayment_become_an_amount_due():
    _, v, _ = _run(2025, filing_status="single", wages=45000, ca_withholding=v_tax_plus(5), ca_contributions=20)
    assert v["ca_line97"] == 5 and v["ca_line111"] == 15 and v["ca_line114"] == 15 and v["ca_line115"] == 0


def v_tax_plus(extra):
    _, v, _ = _run(2025, filing_status="single", wages=45000)
    return v["ca_line64"] + extra


def test_applying_more_than_the_overpayment_is_refused():
    _, v, abstained = _run(2025, filing_status="single", wages=45000, ca_withholding=100, ca_applied_to_estimate=50)
    assert "ca_line115" not in v and "line 98" in abstained["ca_line115"]


def test_taxable_social_security_is_subtracted_on_schedule_ca():
    _, v, _ = _run(2025, filing_status="single", wages=40000, social_security_benefits=24000, ca_state_tax_refund=300,
                   ca_unemployment_compensation=1000, ca_other_subtractions=50)
    assert v["taxable_social_security"] > 0
    assert v["ca_line14"] == v["taxable_social_security"] + 300 + 1000 + 50
    assert v["ca_line17"] == v["agi"] - v["ca_line14"]


@pytest.mark.parametrize("year, wages, std", [(2025, 3000, 3450), (2025, 500, 1350), (2025, 9000, 5706), (2024, 600, 1300)])
def test_dependent_filer_uses_the_worksheet_and_gets_no_personal_credit(year, wages, std):
    _, v, _ = _run(year, filing_status="single", wages=wages, can_be_claimed_as_dependent=True, taxpayer_65_or_older=True)
    assert v["ca_line18"] == std                      # min(max(earned income + $450, minimum), $5,706)
    assert v["ca_line11"] == 0 and v["ca_line32"] == 0


KID = {"files_form_8814": True, "child_taxable_interest_8814": 3000, "child_ordinary_dividends_8814": 1000,
       "child_qualified_dividends_8814": 0}


def test_form_ftb_3803_follows_federal_form_8814():
    _, plain, _ = _run(2025, wages=90000)
    _, v, _ = _run(2025, wages=90000, **KID)
    assert v["ca_line13"] == plain["ca_line13"] + 1300           # federal Form 8814 line 6: 4,000 - 2,700
    assert v["ca_line14"] == 0 and v["ca_line16"] == 0          # same line 6 on FTB 3803: no Schedule CA entry
    _, same_agi, _ = _run(2025, wages=91300)
    assert v["ca_line31"] == same_agi["ca_line31"] + 14       # line 8 2,650 is not less than $1,350: $14


def test_form_ftb_3803_difference_goes_to_schedule_ca_line_8z():
    # $500 of the child interest is U.S. savings bond interest, not taxable by California
    _, v, _ = _run(2025, wages=90000, ca_child_interest_difference_3803=-500, **KID)
    assert v["ca_line14"] == 500 and v["ca_line16"] == 0
    _, v, _ = _run(2025, wages=90000, ca_child_interest_difference_3803=-3000, **KID)   # FTB 3803 line 4 1,000
    assert v["ca_line14"] == 1300                                # all of federal line 6 comes off


def test_form_ftb_3803_small_amount_is_taxed_at_one_percent():
    _, v, _ = _run(2024, wages=60000, files_form_8814=True, child_taxable_interest_8814=1800,
                   child_ordinary_dividends_8814=0)
    _, plain, _ = _run(2024, wages=60000)
    assert v["ca_line13"] == plain["ca_line13"]                  # line 4 1,800 is not over $2,600
    assert v["ca_line31"] - plain["ca_line31"] == 5              # (1,800 - 1,300) x 1%


CHILD = {"filing_status": "single", "taxable_interest": 20000, "can_be_claimed_as_dependent": True,
         "files_form_8615": True, "child_unearned_income_8615": 20000, "parent_filing_status_8615": "mfj",
         "parent_taxable_income_8615": 200000, "parent_qualified_dividends_8615": 0, "parent_net_capital_gain_8615": 0,
         "ca_amt_certain_child": True}


def test_form_ftb_3800_taxes_net_unearned_income_at_the_parent_rate():
    _, v, _ = _run(2025, **CHILD, ca_parent_taxable_income_3800=200000)
    # line 5 = min(20,000 - 2,700, 20,000 - 1,350) = 17,300; parent Schedule Y on 217,300 less on 200,000
    # line 11: Schedule Y tax on 217,300 (13,086.18) less on 200,000 (11,477.28) = 1,608.90
    assert v["ca_line31"] == Decimal("1608.90") + 13              # line 13 + tax on line 14 (1,350): 13
    assert v["ca_line64"] == v["ca_line31"]                        # no exemption credit for a dependent


def test_form_ftb_3800_other_children_share_and_the_child_rate_floor():
    _, v, _ = _run(2025, **CHILD, ca_parent_taxable_income_3800=200000, ca_other_children_net_unearned_3800=17300)
    # two children with equal net unearned income share line 11 half and half (line 12b .5000)
    full = Decimal("13086.18") + (17300 * Decimal("0.093")).quantize(Decimal("0.01")) - Decimal("11477.28")
    assert v["ca_line31"] == (full / 2).quantize(Decimal("0.01")) + 13
    _, v, _ = _run(2025, **CHILD, ca_parent_taxable_income_3800=0)
    plain = {k: x for k, x in CHILD.items() if "8615" not in k}
    _, own, _ = _run(2025, **plain)
    assert v["ca_line31"] == own["ca_line31"] == 261               # the parent rate is lower: line 17 wins


CARE = {"filing_status": "mfj", "wages": 47000, "dependent_care_spouse_earned_income": 9000,
        "dependent_care_expenses": 5000, "dependent_care_qualifying_persons": 1}


def test_form_ftb_3506_is_a_share_of_the_federal_credit():
    _, v, _ = _run(2025, **CARE)
    # line 6 = smallest of 3,000, 38,000 and 9,000; AGI 47,000 is in the .20 row; line 9 .43
    assert v["ca_line40"] == Decimal("258.00")
    _, v, _ = _run(2025, **{**CARE, "wages": 39000})          # AGI 39,000: .23 and .50
    assert v["ca_line40"] == Decimal("345.00")


def test_form_ftb_3506_limits():
    _, v, _ = _run(2025, **{**CARE, "wages": 100000})         # AGI $100,000: .20 and .34
    assert v["ca_line40"] == Decimal("204.00")
    _, v, _ = _run(2025, **{**CARE, "wages": 100001})         # AGI over $100,000
    assert v["ca_line40"] == 0
    _, v, _ = _run(2025, **{**CARE, "filing_status": "mfs"})
    assert v["ca_line40"] == 0
    _, v, _ = _run(2025, **{**CARE, "ca_prior_year_care_credit_3506": 40})
    assert v["ca_line40"] == Decimal("298.00")
    # Some care outside California (FTB 3506 instructions: only care provided in California qualifies). Line 3 is the
    # column (e) expenses for care in California, 2,000; line 6 = smallest of 2,000, 38,000 and 9,000; 2,000 x .20 =
    # 400 x .43 = 172.
    wp, v, _ = _run(2025, **{**CARE, "ca_care_outside_california_3506": True})
    assert "ca_3506_california_expenses" in wp.calculation["missing_facts"]
    _, v, _ = _run(2025, **{**CARE, "ca_care_outside_california_3506": True, "ca_3506_california_expenses": 2000})
    assert v["ca_line40"] == Decimal("172.00")
    _, v, ab = _run(2025, **{**CARE, "ca_care_outside_california_3506": True, "ca_3506_california_expenses": 6000})
    assert "ca_line40" not in v and any("ca_3506_california_expenses" in str(m) for m in ab.values())


@pytest.mark.parametrize("year", [2024, 2025])
def test_caleitc_table_parameter_is_the_published_table(year):
    import json, re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "src" / "irontax" / "knowledge"
    rule = json.loads((root / "rules" / "state" / "ca" / "form_540.json").read_text(encoding="utf-8"))[0]
    table = rule["params"]["ca_eitc"]["by_year"][str(year)]
    text = re.sub(r"\s+", " ", (root / "sources" / f"ftb-3514-booklet-{year}.txt").read_text(encoding="utf-8"))
    pos = text.index("Earned Income Tax Credit Table")
    for i in range(len(table["c0"])):
        low = 50 * i + 1
        m = re.compile(rf" {low:,} {low + 49:,} ([\d,]+) ([\d,]+) ([\d,]+) ([\d,]+) ").search(text, pos)
        assert m, (year, low)
        printed = [int(g.replace(",", "")) for g in m.groups()]
        assert printed == [table[c][i] for c in ("c0", "c1", "c2", "c3")], (year, low)
        pos = m.end() - 1
    assert 50 * len(table["c0"]) + 1 == table["limit"]


EITC = {"filing_status": "single", "ca_eitc_qualifies": True, "ca_eitc_qualifying_children": 0}


def test_caleitc_uses_the_smaller_credit_when_agi_differs():
    _, v, _ = _run(2025, wages=8000, taxable_interest=3000, **EITC)
    assert v["ca_line75"] == 202              # rows 7,951-8,000 (229) and 10,951-11,000 (202), no children
    _, v, _ = _run(2025, wages=8000, taxable_interest=4815, **EITC)
    assert v["ca_line75"] == 0                # investment income over $4,814


def test_foster_youth_tax_credit_for_both_spouses():
    _, v, _ = _run(2025, filing_status="mfj", wages=28000, ca_eitc_qualifies=True, ca_eitc_qualifying_children=0,
                   ca_fytc_claimants=2)
    assert v["ca_line77"] == 2128             # 2,378 - (5.75 x 43.42 = 249.66), rounded
    assert v["ca_line78"] == v["ca_line75"] + 2128


@pytest.mark.parametrize("line23a, net_loss, agi_interest, credit", [
    # TODO 14.4 part 18: FTB 3514 (2025) Step 8 and lines 23a-23b. No earned income (line 19 is 0), otherwise allowed the
    # California EITC with a child under six: wages (line 23a) and total net loss at most $35,640 and federal AGI at
    # most $32,900 give the full $1,189 on line 28 (Form 540 line 76).
    (0, 0, 500, 1189),
    (35640, 35640, 500, 1189),
    (35641, 0, 500, 0),       # line 23a over $35,640
    (0, 35641, 500, 0),       # total net loss over $35,640
    (0, 0, 5000, 0),          # investment income over the $4,814 EITC limit: not otherwise allowed the EITC
])
def test_yctc_with_no_earned_income(line23a, net_loss, agi_interest, credit):
    facts = dict(wages=0, taxable_interest=agi_interest, ca_yctc_zero_earned_income_claim=True, ca_eitc_qualifies=True,
                 ca_eitc_qualifying_children=1, ca_yctc_child_under_6=True)
    wp, _, _ = _run(2025, **facts)
    # Line 23a is asked only when the EITC tests pass (with too much investment income nothing more is needed).
    assert wp.calculation["missing_facts"] == ([] if agi_interest > 4814 else ["ca_yctc_line23a"])
    _, v, ab = _run(2025, **facts, ca_yctc_line23a=line23a, ca_yctc_total_net_loss=net_loss)
    assert v["ca_line76"] == credit, ab
    # A claim with California earned income above zero is refused by name.
    _, _, ab = _run(2025, wages=1000, ca_yctc_zero_earned_income_claim=True, ca_eitc_qualifies=True)
    assert "zero or less" in ab["ca_line76"]


ITEMIZER = {"filing_status": "mfj", "wages": 150000, "salt_income_or_sales_taxes": 9000, "salt_real_estate_taxes": 7000,
            "mortgage_interest_form_1098": 12000, "gifts_by_cash_or_check": 2000, "ca_tax_preparation_fees": 1000}


def test_schedule_ca_part_ii_from_the_federal_schedule_a():
    _, v, _ = _run(2025, **ITEMIZER)
    # taxes 7,000 (no state income tax), interest 12,000, gifts 2,000; tax preparation 1,000 is under 2% of 150,000
    assert v["ca_line18"] == 21000
    _, v, _ = _run(2025, **{**ITEMIZER, "ca_tax_preparation_fees": 3500})
    assert v["ca_line18"] == 21500                                 # 3,500 - 3,000


def test_schedule_ca_line_29_worksheet():
    _, v, _ = _run(2025, filing_status="single", wages=300000, salt_real_estate_taxes=10000,
                   mortgage_interest_form_1098=20000, investment_interest=5000)
    # line 28 35,000; worksheet line 4 .80 x 30,000 = 24,000; line 8 .06 x (300,000 - 252,203) = 2,867.82
    assert v["ca_line18"] == Decimal("32132.18")


def test_schedule_ca_limits_cash_gifts_to_half_of_agi():
    # Schedule CA (540) Part II line 11 instructions: California limits the deduction to 50% of federal AGI (the federal
    # 60% cash limit does not apply). AGI 150,000: 80,000 of cash gifts is 75,000 for California, 5,000 in column B.
    # Line 18 = 7,000 real estate taxes + 12,000 mortgage interest + 75,000 (state income taxes come off; the 1,000
    # of preparation fees is under the 2% floor) = 94,000.
    for year in (2024, 2025):
        _, v, _ = _run(year, **{**ITEMIZER, "gifts_by_cash_or_check": 80000})
        assert v["ca_line18"] == 94000
    _, v, _ = _run(2025, **{**ITEMIZER, "gifts_by_cash_or_check": 75000})
    assert v["ca_line18"] == 94000
    # Noncash gifts over the limit (the 30% and 20% classes) are still refused by name.
    _, v, ab = _run(2025, **{**ITEMIZER, "gifts_by_cash_or_check": 70000, "gifts_other_than_cash": 10000})
    assert "ca_line18" not in v and any("50% of federal AGI" in str(m) for m in ab.values())


def test_schedule_ca_part_i_named_differences():
    _, plain, _ = _run(2025, wages=60000, taxable_interest=2000, tax_exempt_interest=1000, other_adjustments=3000,
                       ca_non_california_exempt_interest=0, ca_nonconforming_adjustments=0)
    _, v, _ = _run(2025, wages=60000, taxable_interest=2000, tax_exempt_interest=1000, other_adjustments=3000,
                   ca_us_obligation_interest=1500, ca_non_california_exempt_interest=400, ca_nonconforming_adjustments=3000,
                   ca_employer_hsa_contributions=1000)
    assert v["ca_line13"] == plain["ca_line13"] == 59000
    assert v["ca_line14"] == 1500 - 3000 and v["ca_line16"] == 400 + 1000
    assert v["ca_line17"] == 59000 + 1500 + 1400


def test_schedule_ca_part_i_asks_only_when_the_federal_amounts_exist():
    wp, v, _ = _run(2025, wages=60000, tax_exempt_interest=1000)
    assert "ca_non_california_exempt_interest" in wp.calculation["missing_facts"]
    wp, v, _ = _run(2025, wages=60000)
    assert "ca_non_california_exempt_interest" not in wp.calculation["missing_facts"] and v["ca_line17"] == 60000


AMT = {"filing_status": "single", "wages": 250000, "salt_real_estate_taxes": 30000, "salt_personal_property_taxes": 2000,
       "mortgage_interest_form_1098": 40000, "ca_other_miscellaneous_expenses": 60000}


def test_schedule_p_alternative_minimum_tax():
    _, v, _ = _run(2025, **AMT)
    assert v["ca_line19"] == 123000                     # itemized 32,000 + 40,000 + (60,000 - 5,000)
    assert v["ca_line31"] == Decimal("7877.64")         # 3,201.97 + 9.3% of 50,276
    assert v["ca_p_line24"] == Decimal("8207.57")       # (123,000 + 32,000 + 55,000 - 92,749) x 7%
    assert v["ca_line61"] == Decimal("329.93")
    assert v["ca_line64"] == v["ca_line48"] + Decimal("329.93")


def test_schedule_p_exemption_phases_out():
    _, v, _ = _run(2025, filing_status="single", wages=400000)
    # AMTI 400,000 (394,294 + 5,706); exemption 92,749 - 25% of (400,000 - 347,808) = 79,701
    assert v["ca_p_line22"] == 79701
    assert v["ca_p_line24"] == Decimal("22420.93")
    assert v["ca_line61"] == 0


def test_child_care_credit_is_limited_to_tax_over_the_tentative_minimum_tax():
    _, v, _ = _run(2025, **{**CARE, "wages": 90000, "ca_amt_adjustments": 150000})     # e.g. an ISO exercise
    # AMTI 78,588 + 11,412 + 150,000 = 240,000; TMT (240,000 - 123,667) x 7% = 8,143.31, over line 35 (1,091)
    assert v["ca_p_line24"] == Decimal("8143.31")
    assert v["ca_line40"] == 0
    assert v["ca_line61"] == Decimal("8143.31") - 1872


def test_stated_itemized_total_asks_for_amt_addbacks_only_above_the_exemption():
    wp, _, _ = _run(2025, filing_status="single", wages=60000, ca_itemized_deductions=9000)
    assert "ca_amt_itemized_addbacks" not in wp.calculation["missing_facts"]
    wp, _, _ = _run(2025, filing_status="single", wages=160000, ca_itemized_deductions=30000)
    assert "ca_amt_itemized_addbacks" in wp.calculation["missing_facts"]


FTB5805 = {"filing_status": "single", "wages": 120000, "ca_withholding": 5000, "ca_estimated_payments": 1000,
           "ca_5805_short_method": True, "ca_5805_payments_on_time": True, "ca_prior_year_tax": 7000,
           "ca_prior_year_ca_agi": 110000}


def test_form_ftb_5805_short_method():
    _, v, _ = _run(2025, **FTB5805)
    assert v["ca_line113"] == Decimal("11.24")           # (6,223.48 - 6,000) x .05028767
    assert v["ca_line114"] == v["ca_line100"] + Decimal("11.24")


def test_form_ftb_5805_prior_year_110_percent_and_early_payment_2024():
    _, v, _ = _run(2024, **{**FTB5805, "ca_prior_year_tax": 6000, "ca_prior_year_ca_agi": 160000, "ca_5805_days_paid_early": 30})
    line10 = min((v["ca_line48"] * Decimal("0.9")).quantize(Decimal("0.01")), Decimal("6600.00")) - 6000
    expect = (line10 * Decimal(".05576573")).quantize(Decimal("0.01")) - (line10 * 30 * Decimal(".00022")).quantize(Decimal("0.01"))
    assert v["ca_line113"] == expect and expect > 0


def test_form_ftb_5805_under_500_owes_nothing_and_asks_nothing():
    wp, v, _ = _run(2025, filing_status="single", wages=120000, ca_withholding=6600, ca_5805_short_method=True)
    assert v["ca_line113"] == 0
    assert not {"ca_prior_year_tax", "ca_prior_year_ca_agi"} & set(wp.calculation["missing_facts"])


@pytest.mark.parametrize("extra, words", [
    ({"ca_5805_payments_on_time": False}, "estimated payment was late"),
    ({"ca_5805_annualized": True}, "annualized income installment method"),
    ({"ca_5805_uneven_withholding": True}, "uneven withholding"),
])
def test_form_ftb_5805_refusals(extra, words):
    _, _, abstained = _run(2025, **{**FTB5805, **extra})
    assert words in abstained["ca_line113"]


SCHS = {"wages": 150000, "ca_other_state": "NY", "ca_s_line3": 30000, "ca_s_line7": 1500, "ca_s_line8": 30000, "ca_s_line9": 30000}


def test_schedule_s_other_state_tax_credit():
    _, v, _ = _run(2025, **SCHS)
    assert v["ca_s_line12"] == Decimal("1109.83")       # 5,549.14 x .2000, under New York's 1,500
    assert v["ca_line48"] == v["ca_line35"] - Decimal("1109.83")


def test_schedule_s_other_state_side_is_smaller_and_ratios_are_rounded():
    _, v, _ = _run(2024, **{**SCHS, "ca_s_line7": 900, "ca_s_line8": 20000, "ca_s_line9": 30000})
    assert v["ca_s_line12"] == Decimal("600.03")        # 900 x .6667 (20,000 / 30,000 to four places)


def test_schedule_s_none_asks_nothing():
    wp, v, _ = _run(2025, wages=150000)
    assert v["ca_s_line12"] == 0
    assert not {"ca_s_line3", "ca_s_line7"} & set(wp.calculation["missing_facts"])


@pytest.mark.parametrize("extra, words", [
    ({"ca_other_state": "other"}, "General Information C"),
    ({"ca_s_more_than_one_state": True, "ca_s_more_than_two_states": True, "ca_s_states": 7}, "more than six"),
    ({"ca_s_more_than_one_state": True, "ca_other_state_2": "PA", "ca_s2_line3": 1, "ca_s2_line7": 1, "ca_s2_line8": 1,
      "ca_s2_line9": 1, "ca_s_more_than_two_states": True, "ca_s_states": 3, "ca_other_state_3": "PA", "ca_s3_line3": 1,
      "ca_s3_line7": 1, "ca_s3_line8": 1, "ca_s3_line9": 1}, "same state as an earlier one"),
    ({"ca_s_more_than_one_state": True, "ca_other_state_2": "NY", "ca_s2_line3": 1, "ca_s2_line7": 1, "ca_s2_line8": 1,
      "ca_s2_line9": 1}, "same state"),
    ({"ca_nonrefundable_credits": 50}, "order of the stated special credits"),
])
def test_schedule_s_refusals(extra, words):
    _, _, abstained = _run(2025, **{**SCHS, **extra})
    assert words in abstained["ca_s_line12"]


NR = {"filing_status": "single", "ca_part_year_or_nonresident": True, "ca_other_subtractions": 0, "ca_line16_additions": 0,
      "wages": 100000, "ca_nr_ca_agi": 40000, "ca_withholding": 1500}


def _nr(year, **facts):
    wp = resolve({"tax_year": year, "facts": {**NR, **facts}})
    values = {k: Decimal(str(v)) for k, v in wp.calculation["values"].items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return wp, values, wp.calculation.get("abstained", {})


def test_form_540nr_prorates_tax_and_exemption_credits():
    _, v, _ = _nr(2025)
    assert v["ca_nr_line35"] == Decimal("37717.6")       # 40,000 - 5,706 x .4000
    assert v["ca_nr_line36"] == Decimal("0.0552") and v["ca_nr_line38"] == Decimal("0.4")
    assert v["ca_nr_line40"] == Decimal("2020.81") and v["ca_nr_line121"] == Decimal("520.81")


def test_form_540nr_part_year_renter_credit_by_months_matches_the_chart(kb):
    import re
    for year in (2024, 2025):
        text = re.sub(r"\s+", " ", kb.store.source_text(f"ftb-540nr-booklet-{year}"))
        m = re.search(r"Filing status 6 Single or married/RDP filing separately \$(\d+) Married/RDP filing jointly, head of household or qualifying surviving \$(\d+) spouse/RDP Number of months 7 8 9 10 11 12 ((?:\$\d+ ){5})\$60 File ((?:\$\d+ ?){5})", text)
        single = [int(m.group(1))] + [int(x) for x in re.findall(r"\d+", m.group(3))]
        joint = [int(m.group(2))] + [int(x) for x in re.findall(r"\d+", m.group(4))]
        for months, (s_amt, j_amt) in zip(range(6, 12), zip(single, joint)):
            for status, want in (("single", s_amt), ("mfj", j_amt)):
                _, v, _ = _nr(year, filing_status=status, wages=40000, ca_nr_ca_agi=20000, ca_renter_qualifies=True,
                              ca_nr_rental_months=months)
                assert v["ca_nr_line61"] == want, (year, status, months)


def test_form_540nr_renter_credit_under_six_months_and_full_year():
    _, v, _ = _nr(2025, wages=40000, ca_nr_ca_agi=10000, ca_renter_qualifies=True, ca_nr_rental_months=5)
    assert v["ca_nr_line61"] == 0
    _, _, abstained = _nr(2025, wages=40000, ca_nr_ca_agi=10000, ca_renter_qualifies=True, ca_nr_rental_months=12)
    assert "files Form 540" in abstained["ca_nr_line61"]


def test_form_540nr_behavioral_health_tax_on_california_taxable_income():
    _, v, _ = _nr(2025, wages=3000000, ca_nr_ca_agi=1500000)
    assert v["ca_nr_line72"] == ((v["ca_nr_line35"] - 1000000) * Decimal("0.01")).quantize(Decimal("0.01"))


def test_form_540nr_dependent_care_credit_needs_california_earned_income():
    care = {"filing_status": "mfj", "wages": 47000, "ca_nr_ca_agi": 30000, "dependent_care_expenses": 5000,
            "dependent_care_qualifying_persons": 1, "dependent_care_spouse_earned_income": 9000}
    _, v1, a1 = _nr(2025, **care, ca_nr_ca_source_earned_income=True)
    _, v0, _ = _nr(2025, **care, ca_nr_ca_source_earned_income=False)
    assert v1["ca_nr_line50"] == Decimal("258.00") and v0["ca_nr_line50"] == 0, a1    # as Form 540 line 40, not prorated


@pytest.mark.parametrize("extra, words", [
    ({"ca_resident": True}, "not both"),
    ({"ca_5805_short_method": True, "ca_prior_year_tax": 3000, "ca_prior_year_ca_agi": 80000, "ca_5805_annualized": True}, "annualized"),
])
def test_form_540nr_refusals(extra, words):
    _, _, abstained = _nr(2025, **extra)
    assert any(words in m for m in abstained.values()), abstained


def test_joint_custody_and_dependent_parent_credit():
    _, v, _ = _run(2025, filing_status="single", wages=60000, ca_joint_custody_hoh=True)
    assert v["ca_custody_parent_credit"] == 492 and v["ca_line48"] == 1148      # 30% of 1,640
    _, v, _ = _run(2024, filing_status="mfs", wages=150000, ca_dependent_parent=True)
    assert v["ca_custody_parent_credit"] == 592                                # the 2024 cap


def test_senior_head_of_household_credit():
    _, v, _ = _run(2024, filing_status="hoh", wages=60000, ca_senior_hoh=True)
    assert v["ca_senior_hoh_credit"] == round(v["ca_line19"] * Decimal("0.02"))
    _, v, _ = _run(2025, filing_status="single", wages=200000, ca_senior_hoh=True)
    assert v["ca_senior_hoh_credit"] == 1860


@pytest.mark.parametrize("facts, words", [
    ({"filing_status": "mfj", "ca_joint_custody_hoh": True}, "joint custody"),
    ({"filing_status": "single", "ca_dependent_parent": True}, "filing separately"),
])
def test_special_credit_filing_status_refusals(facts, words):
    _, _, abstained = _run(2025, wages=60000, **facts)
    assert words in abstained["ca_custody_parent_credit"]


def test_form_540nr_special_credits_are_prorated():
    _, v, _ = _nr(2025, ca_joint_custody_hoh=True)
    assert v["ca_nr_line51_52"] == 610 and v["ca_nr_line55"] == 244          # 610 x .4000
    _, v, _ = _nr(2024, ca_senior_hoh=True)
    line53 = min(round(v["ca_line19"] * Decimal("0.02")), 1806)
    assert v["ca_nr_line53"] == line53 and v["ca_nr_line55"] == round(line53 * v["ca_nr_line38"])


def test_form_540nr_ftb_5805_short_method():
    _, v, _ = _nr(2025, ca_5805_short_method=True, ca_prior_year_tax=3000, ca_prior_year_ca_agi=80000)
    assert v["ca_nr_line123"] == Decimal("16.03") and v["ca_nr_line124"] == Decimal("536.84")
    wp, v, _ = _nr(2025, ca_5805_short_method=True, ca_withholding=1700)            # line 4 320.81: under $500
    assert v["ca_nr_line123"] == 0 and "ca_prior_year_tax" not in wp.calculation["missing_facts"]


def test_schedule_p_540nr_amt():
    _, v, _ = _nr(2025, wages=250000, salt_real_estate_taxes=30000, salt_personal_property_taxes=2000,
                  mortgage_interest_form_1098=40000, ca_other_miscellaneous_expenses=60000, ca_nr_ca_agi=125000, ca_withholding=0)
    assert v["ca_nr_p_line40"] == 105000 and v["ca_nr_p_line42"] == Decimal("0.0391")
    assert v["ca_nr_line71"] == Decimal("169.5")                        # 4,105.50 - 3,936.00


def test_schedule_p_540nr_with_stated_adjustments():
    # TODO 14.4 part 16. The case above (AMTI 210,000, line 35 40,000, regular tax 3,936.00) with 10,000 of stated
    # Part I adjustments (none on lines 4 or 7), 4,000 of them in Schedule CA (540NR) column E: AMTI 220,000; TMT
    # (220,000 - 92,749) x 7% = 8,907.57; line 42 8,907.57 / 220,000 = .0405. Line 32 125,000 + 4,000 = 129,000; line 35
    # 250,000 - 220,000 + 10,000 = 40,000; line 37 260,000; line 38 .4962; line 39 19,848; line 40 109,152; line 43
    # 4,420.66; line 45 (Form 540NR line 71) 484.66.
    case = dict(wages=250000, salt_real_estate_taxes=30000, salt_personal_property_taxes=2000,
                mortgage_interest_form_1098=40000, ca_other_miscellaneous_expenses=60000, ca_nr_ca_agi=125000,
                ca_withholding=0, ca_amt_adjustments=10000)
    wp, _, _ = _nr(2025, **case)
    assert {"ca_nr_p_ca_adjustments", "ca_nr_p_itemized_adjustments"} <= set(wp.calculation["missing_facts"])
    _, v, ab = _nr(2025, **case, ca_nr_p_ca_adjustments=4000, ca_nr_p_itemized_adjustments=0)
    assert (v["ca_p_amti"], v["ca_p_line24"], v["ca_nr_p_line42"]) == (220000, Decimal("8907.57"), Decimal("0.0405")), ab
    assert (v["ca_nr_p_line40"], v["ca_nr_p_line43"]) == (109152, Decimal("4420.66"))
    assert v["ca_nr_line71"] == Decimal("484.66")
    # Without stated adjustments nothing more is asked.
    wp, v, _ = _nr(2025)
    assert "ca_nr_p_ca_adjustments" not in wp.calculation["missing_facts"] and v["ca_nr_line71"] == 0


def test_form_540nr_part_year_caleitc_is_prorated():
    facts = dict(wages=20000, ca_nr_ca_agi=16000, ca_withholding=200, ca_eitc_qualifies=True, ca_eitc_qualifying_children=1,
                 ca_yctc_child_under_6=True, ca_eitc_earned_income_adjustment=-4000)
    _, v, _ = _nr(2025, ca_nr_lived_in_ca_183_days=True, **facts)
    assert v["ca_nr_line85"] == Decimal("311.20") and v["ca_nr_line86"] == Decimal("951.20")
    _, v, _ = _nr(2025, ca_nr_lived_in_ca_183_days=False, **facts)            # fewer than 183 days in California
    assert v["ca_nr_line85"] == 0 and v["ca_nr_line86"] == 0
    wp, v, _ = _nr(2025)                                                        # federal AGI over the limit: not asked
    assert "ca_nr_lived_in_ca_183_days" not in wp.calculation["missing_facts"] and v["ca_nr_line85"] == 0


def test_form_ftb_3514_worksheet_4_for_negative_total_taxable_income():
    # TODO 14.3 part 12: Form FTB 3514 Worksheet 4 (2025). Same credit facts as above (line 20 = 311.20 / 0.8 = 389; line 28
    # 1,189), but other subtractions of 24,294 make line 17 -4,294 and Schedule CA (540NR) Part IV line 1 is -6,794.
    # Line 3 = -4,294 - 5,706 = -10,000. Part IV line 3 = -6,794 / -4,294 (more than 1: 1.0000), line 4 = 5,706, so
    # line 6 = -6,794 - 5,706 = -12,500. Line 7 = -10,000 + 12,500 = 2,500; line 8 10,000; line 9 0.25; line 10
    # 0.75. Line 85 = 389 x 0.75 = 291.75; line 86 (YCTC) = 1,189 x 0.75 = 891.75.
    facts = dict(wages=20000, ca_withholding=200, ca_eitc_qualifies=True, ca_eitc_qualifying_children=1,
                 ca_yctc_child_under_6=True, ca_eitc_earned_income_adjustment=-4000, ca_nr_lived_in_ca_183_days=True,
                 ca_other_subtractions=24294, ca_nr_ca_agi=-6794)
    _, v, abstained = _nr(2025, **facts)
    assert v["ca_line17"] == -4294 and v["ca_nr_line38"] == 0 and "ca_nr_line85" not in abstained
    assert v["ca_nr_line85"] == Decimal("291.75") and v["ca_nr_line86"] == Decimal("891.75")
    # California AGI no lower than the total: Part IV line 1 -2,000 gives line 6 -2,000 - 5,706 x 0.4658 (2,657.85),
    # line 7 -10,000 + 4,657.85 < 0, so line 9 is negative and line 10 is capped at 1.000: line 85 = 389.
    _, v, _ = _nr(2025, **{**facts, "ca_nr_ca_agi": -2000})
    assert v["ca_nr_line85"] == 389


def test_form_540_joint_return_with_a_dependent_spouse():
    def counts(**kw):
        _, v, _ = _run(2025, wages=60000, can_be_claimed_as_dependent=True, **kw)
        return v["ca_line32"]
    one = counts(ca_dependent_spouses="spouse")
    assert one == 153                                                   # line 7: 1 x $153
    assert counts(ca_dependent_spouses="both") == 0
    # blind and 65 or older: only the spouse who cannot be claimed gets the credit
    assert counts(ca_dependent_spouses="spouse", taxpayer_blind=True, spouse_blind=True,
                  taxpayer_65_or_older=False, spouse_65_or_older=False) == 306
    wp, _, _ = _run(2025, wages=60000)
    assert "ca_dependent_spouses" not in wp.calculation["missing_facts"]


AZ = {"ca_other_state": "AZ", "ca_nr_nonresident_all_year": True, "ca_s_line3": 40000, "ca_s_line7": 2180, "ca_s_line8": 40000,
      "ca_s_line9": 100000}


def test_schedule_s_for_a_nonresident_of_a_general_information_d_state():
    # Schedule S (2025) for an Arizona resident: line 2 is line 63 before the credit (2,020.81); line 5 is 40,000 / 40,000
    # (California AGI, line 32) = 1.0000, so line 6 2,020.81; line 10 40,000 / 100,000 = .4000, line 11 2,180 x .4000 = 872.
    _, v, _ = _nr(2025, **AZ)
    assert v["ca_nr_s_line12"] == 872 and v["ca_nr_line63"] == Decimal("1148.81") and v["ca_nr_line125"] == Decimal("351.19")
    _, v, _ = _nr(2024, **{**AZ, "ca_other_state": "OR", "ca_s_line7": 9000})     # the California side is smaller: line 6
    assert v["ca_nr_s_line12"] == v["ca_nr_line40"] and v["ca_nr_line63"] == 0


def test_schedule_s_none_asks_a_nonresident_nothing():
    wp, v, _ = _nr(2025)
    assert v["ca_nr_s_line12"] == 0 and "ca_nr_nonresident_all_year" not in wp.calculation["missing_facts"]


@pytest.mark.parametrize("extra, words", [
    ({"ca_nr_nonresident_all_year": False, "ca_s_part_year_period": "nonresident", "ca_other_state": "NY"},
     "General Information D"),
    ({"ca_nr_nonresident_all_year": False, "ca_s_part_year_period": "resident"}, "General Information C"),
    ({"ca_other_state": "NY"}, "General Information D"),
    ({"ca_s_more_than_one_state": True}, "more than one state"),
    ({"ca_nr_special_credits": 50}, "order of the stated special credits"),
])
def test_schedule_s_540nr_refusals(extra, words):
    _, _, abstained = _nr(2025, **{**AZ, **extra})
    assert words in abstained["ca_nr_s_line12"]


def test_schedule_s_for_a_part_year_resident():
    # General Information E: the resident rules for the resident part of the year (a New York credit, General
    # Information C), the nonresident rules for the rest (Arizona, General Information D). Lines 2 and 4 come from
    # Form 540NR (lines 63 and 32) either way, so the AZ figures above repeat: 872.
    part = {**AZ, "ca_nr_nonresident_all_year": False}
    _, v, _ = _nr(2025, **{**part, "ca_other_state": "NY", "ca_s_part_year_period": "resident"})
    assert v["ca_nr_s_line12"] == 872
    _, v, _ = _nr(2025, **{**part, "ca_s_part_year_period": "nonresident"})
    assert v["ca_nr_s_line12"] == 872
    _, v, _ = _nr(2025, **{**part, "ca_other_state": "TN", "ca_s_part_year_period": "resident",
                           "ca_s_limited_tax_qualifies": False})
    assert v["ca_nr_s_line12"] == 0                              # a Tennessee tax General Information C does not name
    wp, _, _ = _nr(2025, **{**part, "ca_other_state": "NY"})
    assert "ca_s_part_year_period" in wp.calculation["missing_facts"]


def test_schedule_s_540nr_for_two_states():
    # A part-year resident with a New York credit for the resident part (the first Schedule S, 872 as above) and an
    # Arizona credit for the nonresident part (a second Schedule S with the same line 2, 2,020.81): line 5 10,000 /
    # 40,000 = .2500, line 6 505.20; line 10 10,000 / 100,000 = .1000, line 11 1,000 x .1000 = 100. Total 972.
    part = {**AZ, "ca_nr_nonresident_all_year": False, "ca_other_state": "NY", "ca_s_part_year_period": "resident",
            "ca_s_more_than_one_state": True, "ca_other_state_2": "AZ", "ca_s2_part_year_period": "nonresident",
            "ca_s2_line3": 10000, "ca_s2_line7": 1000, "ca_s2_line8": 10000, "ca_s2_line9": 100000}
    _, v, _ = _nr(2025, **part)
    assert v["ca_nr_s_line12"] == 972
    assert v["ca_nr_line63"] == Decimal("1048.81")
    for extra, words in [({"ca_s2_part_year_period": "resident"}, "General Information C"),
                         ({"ca_other_state_2": "NY"}, "same state"),
                         ({"ca_s_more_than_two_states": True, "ca_s_states": 7}, "more than six"),
                         ({"ca_nr_nonresident_all_year": True, "ca_other_state": "OR"}, "only for a part-year resident")]:
        _, _, abstained = _nr(2025, **{**part, **extra})
        assert words in abstained["ca_nr_s_line12"], extra


def test_schedule_s_540nr_for_three_states():
    # The two states above (972) and a third Schedule S, Massachusetts for the resident part (General Information C),
    # with the same line 2 (2,020.81): line 5 5,000 / 40,000 = .1250, line 6 252.60; line 10 5,000 / 50,000 = .1000,
    # line 11 300 x .1000 = 30. Total 1,002.
    part = {**AZ, "ca_nr_nonresident_all_year": False, "ca_other_state": "NY", "ca_s_part_year_period": "resident",
            "ca_s_more_than_one_state": True, "ca_other_state_2": "AZ", "ca_s2_part_year_period": "nonresident",
            "ca_s2_line3": 10000, "ca_s2_line7": 1000, "ca_s2_line8": 10000, "ca_s2_line9": 100000,
            "ca_s_more_than_two_states": True, "ca_s_states": 3, "ca_other_state_3": "MA",
            "ca_s3_part_year_period": "resident", "ca_s3_line3": 5000, "ca_s3_line7": 300, "ca_s3_line8": 5000,
            "ca_s3_line9": 50000}
    _, v, _ = _nr(2025, **part)
    assert v["ca_nr_s_line12"] == Decimal("1002")
    for extra, words in [({"ca_other_state_3": "AZ"}, "same state"),
                         ({"ca_s3_part_year_period": "nonresident"}, "General Information D"),
                         ({"ca_other_state_3": "other"}, "General Information C")]:
        _, _, abstained = _nr(2025, **{**part, **extra})
        assert words in abstained["ca_nr_s_line12"], extra
    wp, _, _ = _nr(2025, **{k: x for k, x in part.items() if k != "ca_s3_part_year_period"})
    assert "ca_s3_part_year_period" in wp.calculation["missing_facts"]


def test_schedule_s_for_a_resident_refuses_a_general_information_d_state():
    _, _, abstained = _run(2025, **{**SCHS, "ca_other_state": "AZ"})
    assert "General Information C" in abstained["ca_s_line12"]


def test_schedule_s_limited_states_only_for_the_taxes_named():
    # General Information C: DC, NH, TN and VA qualify only for the taxes it names (a Virginia dual resident here).
    _, ny, _ = _run(2025, **SCHS)
    wp, v, _ = _run(2025, **{**SCHS, "ca_other_state": "VA", "ca_s_limited_tax_qualifies": True})
    assert v["ca_s_line12"] == ny["ca_s_line12"] == Decimal("1109.83")
    _, v, _ = _run(2025, **{**SCHS, "ca_other_state": "TN", "ca_s_limited_tax_qualifies": False})
    assert v["ca_s_line12"] == 0
    wp, _, _ = _run(2025, **{**SCHS, "ca_other_state": "NH"})
    assert "ca_s_limited_tax_qualifies" in wp.calculation["missing_facts"]
    wp, _, _ = _run(2025, **SCHS)
    assert "ca_s_limited_tax_qualifies" not in wp.calculation["missing_facts"]


def test_schedule_s_for_two_states_adds_each_line_12():
    # A separate Schedule S for each state (2025): New York as before (1,109.83) and Pennsylvania on 20,000 of wages taxed
    # 614: line 6 5,549.14 x .1333 = 739.70, line 11 614 x 1.0000 = 614, so 614; the total 1,723.83.
    two = {**SCHS, "ca_s_more_than_one_state": True, "ca_other_state_2": "PA", "ca_s2_line3": 20000, "ca_s2_line7": 614,
           "ca_s2_line8": 20000, "ca_s2_line9": 20000}
    _, v, _ = _run(2025, **two)
    assert (v["ca_s1_line12"], v["ca_s2_line12"], v["ca_s_line12"]) == (Decimal("1109.83"), 614, Decimal("1723.83"))
    wp, _, _ = _run(2025, **SCHS)
    assert "ca_other_state_2" not in wp.calculation["missing_facts"]


def test_schedule_s_for_four_states():
    # TODO 14.3: a separate Schedule S for each state, the line 12 amounts added (2025). New York 1,109.83 and
    # Pennsylvania 614 as above; New Jersey on 10,000 taxed 500: line 6 5,549.14 x .0667 = 370.13, line 11 500, so
    # 370.13; Massachusetts on 5,000 taxed 100: line 6 5,549.14 x .0333 = 184.79, line 11 100, so 100. Total 2,193.96.
    four = {**SCHS, "ca_s_more_than_one_state": True, "ca_other_state_2": "PA", "ca_s2_line3": 20000, "ca_s2_line7": 614,
            "ca_s2_line8": 20000, "ca_s2_line9": 20000, "ca_s_more_than_two_states": True, "ca_s_states": 4,
            "ca_other_state_3": "NJ", "ca_s3_line3": 10000, "ca_s3_line7": 500, "ca_s3_line8": 10000, "ca_s3_line9": 10000,
            "ca_other_state_4": "MA", "ca_s4_line3": 5000, "ca_s4_line7": 100, "ca_s4_line8": 5000, "ca_s4_line9": 5000}
    wp, v, _ = _run(2025, **four)
    assert (v["ca_s3_line12"], v["ca_s4_line12"], v["ca_s5_line12"]) == (Decimal("370.13"), 100, 0)
    assert v["ca_s_line12"] == Decimal("2193.96")
    assert "ca_other_state_5" not in wp.calculation["missing_facts"]
    # Two states asks nothing about a third.
    wp, _, _ = _run(2025, **{k: v for k, v in four.items() if k[:7] not in ("ca_s3_l", "ca_s4_l") and k not in (
        "ca_other_state_3", "ca_other_state_4", "ca_s_states", "ca_s_more_than_two_states")})
    assert not {"ca_s_states", "ca_other_state_3"} & set(wp.calculation["missing_facts"])


REG = {**{k: v for k, v in FTB5805.items() if k not in ("ca_5805_short_method", "ca_5805_payments_on_time")},
       "ca_5805_regular_method": True, "ca_5805_paid_on_due_dates": True}


def test_form_ftb_5805_regular_method():
    # Worksheet II (2025), required annual payment 6,223.48: line 1 1,867.04 / 2,489.39 / 0 / 1,867.04; withholding 5,000
    # as 1,500 / 2,000 / 0 / 1,500 and the 1,000 estimate on January 15. Column (a) 367.04 short, paid June 15: 61 days
    # at 8% = 4.91. Column (b) 856.43 short, paid January 15: 15 days at 8% (2.82) and 199 days at 7% (32.69). Column (d)
    # 223.47 short, unpaid: 90 days at 7% = 3.86. Line 14 44.28.
    _, v, _ = _run(2025, **REG, ca_5805_est_q1=0, ca_5805_est_q2=0, ca_5805_est_q3=0, ca_5805_est_q4=1000)
    assert v["ca_line113"] == Decimal("44.28") and v["ca_line114"] == v["ca_line100"] + Decimal("44.28")


def test_form_ftb_5805_regular_method_with_uneven_withholding():
    # Withheld 1,000 / 1,000 / 1,000 / 2,000 and 250 of estimates each due date: column (a) 617.04 paid June 15 (8.25);
    # column (b) 1,856.43 (6.10 to June 30), 1,250 paid September 15 (77 days) and 606.43 January 15 (199 days) at 7%
    # = 41.60; column (d) 223.47 unpaid (3.86). Total 59.81.
    _, v, _ = _run(2025, **REG, ca_5805_uneven_withholding=True, ca_5805_withheld_q1=1000, ca_5805_withheld_q2=1000,
                   ca_5805_withheld_q3=1000, ca_5805_withheld_q4=2000, ca_5805_est_q1=250, ca_5805_est_q2=250,
                   ca_5805_est_q3=250, ca_5805_est_q4=250)
    assert v["ca_line113"] == Decimal("59.81")


def test_form_ftb_5805_regular_method_2024_rates():
    # 2024: required annual payment 6,000 (the 2024 tax, AGI not over $150,000); 1,800 / 2,400 / 0 / 1,800 against
    # 1,800 / 2,400 / 0 / 1,500: only column (d) is short, 300 for 90 days at 8% over 365 = 5.92.
    _, v, _ = _run(2024, **{**REG, "ca_prior_year_tax": 6000, "ca_estimated_payments": 700}, ca_5805_est_q1=300,
                   ca_5805_est_q2=400, ca_5805_est_q3=0, ca_5805_est_q4=0)
    assert v["ca_line113"] == Decimal("5.92")


def _dated(*payments):
    facts = {"ca_5805_paid_on_due_dates": False}
    for k, (d, a) in enumerate(payments, 1):
        facts |= {f"ca_est_paid_{k}": a, f"ca_est_paid_{k}_date": d}
    return facts


def test_form_ftb_5805_regular_method_with_payments_on_their_dates():
    # Subsequent payments (Worksheet II instructions): the 1,000 estimate paid December 1, 2025 instead of January 15.
    # Column (a) 367.04 paid June 15 (61 days at 8%: 4.91). Column (b) 856.43 paid December 1: 15 days at 8% (2.82) and
    # 154 days at 7% (25.29); the other 143.57 is ahead for column (d), whose 1,867.04 less 143.57 less the 1,500
    # withheld leaves 223.47 unpaid for 90 days (3.86). Line 14 36.88.
    _, v, _ = _run(2025, **{**REG, **_dated(("2025-12-01", 1000))})
    assert v["ca_line113"] == Decimal("36.88")
    # The same payments dated on their due dates give the answers above; June 15, 2025 and June 15, 2024 fell on a
    # weekend, so payments the next Monday count as on time.
    _, v, _ = _run(2025, **{**REG, **_dated(("2026-01-15", 1000))})
    assert v["ca_line113"] == Decimal("44.28")
    _, v, _ = _run(2025, **{**REG, **_dated(("2025-04-15", 250), ("2025-06-16", 250), ("2025-09-15", 250),
                                           ("2026-01-15", 250))}, ca_5805_uneven_withholding=True,
                   ca_5805_withheld_q1=1000, ca_5805_withheld_q2=1000, ca_5805_withheld_q3=1000, ca_5805_withheld_q4=2000)
    assert v["ca_line113"] == Decimal("59.81")
    _, v, _ = _run(2024, **{**REG, "ca_prior_year_tax": 6000, "ca_estimated_payments": 700,
                            **_dated(("2024-04-15", 300), ("2024-06-17", 400))})
    assert v["ca_line113"] == Decimal("5.92")
    _, _, abstained = _run(2025, **{**REG, **_dated(("2025-12-01", 900))})
    assert "ca_est_paid_1 to ca_est_paid_8" in abstained["ca_line113"]


def test_form_540nr_ftb_5805_regular_method():
    # Form 540NR (2025): line 1 2,020.81, required annual payment 90% = 1,818.73 (the 2024 tax 3,000 is larger);
    # 545.62 / 727.49 / 0 / 545.62 against withholding 450 / 600 / 0 / 450: column (a) 95.62 paid June 15 (1.28),
    # column (b) 223.11 paid January 15 (0.73 + 8.51), column (d) 318.73 unpaid (5.50). Total 16.02.
    _, v, _ = _nr(2025, ca_5805_regular_method=True, ca_prior_year_tax=3000, ca_prior_year_ca_agi=80000)
    assert v["ca_nr_line123"] == Decimal("16.02") and v["ca_nr_line124"] == Decimal("536.83")


def test_form_540nr_ftb_5805_regular_method_with_a_dated_payment():
    # The case above with a 300 estimate paid July 31, 2025: column (a) 95.62 paid June 15 (1.28); column (b) 223.11
    # paid July 31, 15 days at 8% (0.73) and 31 days at 7% (1.33), the other 76.89 ahead for column (d), which is
    # 545.62 less 76.89 less 450 withheld = 18.73 unpaid for 90 days (0.32). Total 3.66.
    _, v, _ = _nr(2025, ca_5805_regular_method=True, ca_prior_year_tax=3000, ca_prior_year_ca_agi=80000,
                  ca_estimated_payments=300, **_dated(("2025-07-31", 300)))
    assert v["ca_nr_line123"] == Decimal("3.66")


@pytest.mark.parametrize("extra, words", [
    ({"ca_5805_short_method": True}, "not both"),
    ({"ca_5805_paid_before_feb_1": True, "ca_5805_return_payment": 0, "ca_5805_return_days": 5}, "February 1"),
    ({"ca_5805_est_q4": 900}, "must add up"),
])
def test_form_ftb_5805_regular_method_refusals(extra, words):
    facts = {**REG, "ca_5805_est_q1": 0, "ca_5805_est_q2": 0, "ca_5805_est_q3": 0, "ca_5805_est_q4": 1000, **extra}
    _, _, abstained = _run(2025, **facts)
    assert words in abstained["ca_line113"]


# TODO 14.4 part 6: form FTB 5805 Part III, the annualized income installment method (2025). Single, California AGI
# 10,000 / 20,000 / 60,000 / 120,000 by March 31, May 31, August 31 and December 31; standard deduction 5,706;
# exemption credit 153; no special credits. Annualized taxable income 34,294 / 42,294 / 84,294 / 114,294; tax (table,
# then schedule) 736 / 1,073 / 4,279 / 7,067.98; less 153; times 27% / 63% / 63% / 90%: 157.41 / 579.60 / 2,599.38 /
# 6,223.48. Line 23: 157.41 / 422.19 / 2,019.78 / 3,624.09 (the regular installments 1,867.04 / 2,489.39 / 0 / 1,867.04
# plus the savings carried on line 20).
ANNUAL = {**REG, "ca_5805_annualized": True, "ca_5805_ai_agi_a": 10000, "ca_5805_ai_agi_b": 20000,
          "ca_5805_ai_agi_c": 60000, "ca_5805_est_q1": 0, "ca_5805_est_q2": 0, "ca_5805_est_q3": 0, "ca_5805_est_q4": 1000}


def test_form_ftb_5805_annualized_method():
    # Withholding 1,500 / 2,000 / 0 / 1,500 and 1,000 on January 15 cover columns (a)-(c); column (d) is 223.47 short
    # for 90 days at 7% = 3.86 (the regular method gives 44.28).
    _, v, _ = _run(2025, **ANNUAL)
    assert (v["ca_line32"], v["ca_line47"]) == (153, 0)
    assert v["ca_line113"] == Decimal("3.86")


def test_form_ftb_5805_annualized_method_column_c_underpayment():
    # All 5,000 withheld in the last period: column (a) 157.41 short (76 days at 8% 2.62, 199 at 7% 6.01), column (b)
    # 422.19 (15 days 1.39, 199 days 16.11), column (c) 2,019.78 paid January 15 (122 days at 7% 47.26), column (d)
    # 223.47 (90 days 3.86). Total 77.25.
    _, v, _ = _run(2025, **ANNUAL, ca_5805_uneven_withholding=True, ca_5805_withheld_q1=0, ca_5805_withheld_q2=0,
                   ca_5805_withheld_q3=0, ca_5805_withheld_q4=5000)
    assert v["ca_line113"] == Decimal("77.25")


def test_form_ftb_5805_annualized_method_with_ftb_3803_tax():
    # Part III line 10: "Also, include any tax from form FTB 3803" (here 14, as above), in each column. The same AGI
    # (wages 118,700 plus the 1,300 from the child): line 10 750 / 1,087 / 4,293 / 7,081.98; line 23 (750 - 153) x 27%
    # = 161.19, then 427.23 and 2,019.78; column (d) the regular 6,236.07 cumulative less 2,608.20 = 3,627.87 against
    # 891.80 carried and 2,500 paid: 236.07 short for 90 days at 7% = 4.07.
    wp, v, _ = _run(2025, **{**ANNUAL, "wages": 118700, **KID})
    t = {e["step"]: Decimal(str(e["result"])) for e in wp.calculation["trace"] if e["step"][:12] in ("ca_5805ai_10", "ca_5805ai_23")}
    assert [t[f"ca_5805ai_10{c}"] for c in "abcd"] == [750, 1087, 4293, Decimal("7081.98")]
    assert [t[f"ca_5805ai_23{c}"] for c in "abcd"] == [Decimal("161.19"), Decimal("427.23"), Decimal("2019.78"),
                                                       Decimal("3627.87")]
    assert v["ca_line113"] == Decimal("4.07")


@pytest.mark.parametrize("extra, words", [
    ({"ca_5805_regular_method": False, "ca_5805_short_method": True, "ca_5805_payments_on_time": True},
     "works through Worksheet II"),
    ({"ca_5805_regular_method": False}, "works through Worksheet II"),
])
def test_form_ftb_5805_annualized_refusals(extra, words):
    _, _, abstained = _run(2025, **{**ANNUAL, **extra})
    assert words in abstained["ca_line113"]


# TODO 14.4 part 17: the form FTB 5805 Part III line 6 worksheet (2025). Itemized 10,000 for the year (2,000 / 4,000
# / 9,000 by period); federal AGI 70,000 / 80,000 / 90,000 / 120,000 against California AGI 10,000 / 20,000 / 60,000 /
# 120,000. Column (a): federal annualized income 280,000 is over 252,203 (single). Worksheet: line 1 2,000, line 2
# 500, line 3 1,500, line 5 8,000, line 6 6,000, line 7 4,800, line 10 27,797, line 11 1,667.82, line 12 1,667.82,
# line 13 6,332.18 (more than the 5,706 standard deduction). Line 9 = 40,000 - 6,332.18 = 33,667.82: Tax Table 712,
# less 153 = 559, times 27% = 150.93, less than the regular installment (30% of 90% of 6,515.64), so line 23 is
# 150.93. Columns (b)-(d) (192,000 / 135,000 / 120,000) are not limited and ask nothing more.
FTB5805_LIMIT = {"ca_itemized_deductions": 10000, "ca_5805_ai_itemized_a": 2000, "ca_5805_ai_itemized_b": 4000,
                 "ca_5805_ai_itemized_c": 9000, "ca_5805_ai_fed_agi_a": 70000, "ca_5805_ai_fed_agi_b": 80000,
                 "ca_5805_ai_fed_agi_c": 90000, "ca_amt_itemized_addbacks": 0}


def test_form_ftb_5805_annualized_itemized_deduction_limit():
    wp, _, _ = _run(2025, **ANNUAL, **FTB5805_LIMIT)
    assert "ca_5805_ai_sch_a_excluded_a" in wp.calculation["missing_facts"]
    assert not {"ca_5805_ai_sch_a_excluded_b", "ca_5805_ai_sch_a_excluded_d"} & set(wp.calculation["missing_facts"])
    wp, _, _ = _run(2025, **ANNUAL, **FTB5805_LIMIT, ca_5805_ai_sch_a_excluded_a=500)
    step = {t["step"]: t["result"] for t in wp.calculation["trace"] if t.get("rule") == "ca.ind.form_540"}
    assert (step["ca_5805ai_8a"], step["ca_5805ai_9a"]) == (6332.18, 33667.82)
    assert (step["ca_5805ai_21a"], step["ca_5805ai_23a"]) == (1759.22, 150.93)
    _, _, abstained = _run(2025, **ANNUAL, **FTB5805_LIMIT, ca_5805_ai_sch_a_excluded_a=2500)
    assert "more than the itemized deductions" in abstained["ca_line113"]


# TODO 14.4 part 7: the annualized method on Form 540NR (2025), Worksheet I. Total AGI 20,000 / 40,000 / 70,000 /
# 100,000 and California AGI 0 / 10,000 / 25,000 / 40,000. Column (b): annualized taxable income 90,294, tax 4,837,
# rate .0536; annualized California AGI 24,000, deduction rate .2500, so 5,706 x .25 = 1,426.50 and K 22,573.50; L
# 1,209.94 less 153 x .2500 = 38.25: P 1,171.69. Column (c): P 1,970.26. Column (d) is line 1, 2,020.81. Line 23:
# 0 / 738.16 / 503.10 / 577.47 (the required annual payment 1,818.73).
NR_ANNUAL = {"ca_5805_regular_method": True, "ca_5805_annualized": True, "ca_prior_year_tax": 3000,
             "ca_prior_year_ca_agi": 80000, "ca_5805_ai_agi_a": 20000, "ca_5805_ai_agi_b": 40000,
             "ca_5805_ai_agi_c": 70000, "ca_5805_ai_nr_ca_agi_a": 0, "ca_5805_ai_nr_ca_agi_b": 10000,
             "ca_5805_ai_nr_ca_agi_c": 25000}


def test_form_540nr_ftb_5805_annualized_method():
    # Withholding 450 / 600 / 0 / 450: column (c) is 191.26 short, paid January 15 (122 days at 7% = 4.47); column (d)
    # 318.73 short (90 days, 5.50). Total 9.97 (the regular method gives 16.02).
    _, v, _ = _nr(2025, **NR_ANNUAL)
    assert v["ca_nr_line123"] == Decimal("9.97")


def test_form_540nr_ftb_5805_annualized_method_withheld_late():
    # All 1,500 withheld in the last period, which pays the earlier shortfalls on January 15: column (b) 738.16 (15
    # days at 8% 2.43, 199 days at 7% 28.17), column (c) 503.10 (122 days, 11.77), column (d) 318.73 unpaid (5.50).
    _, v, _ = _nr(2025, **NR_ANNUAL, ca_5805_uneven_withholding=True, ca_5805_withheld_q1=0, ca_5805_withheld_q2=0,
                  ca_5805_withheld_q3=0, ca_5805_withheld_q4=1500)
    assert v["ca_nr_line123"] == Decimal("47.87")


# TODO 14.4 part 8: tax paid with a return filed before February 1 (2025 Worksheet II). Withholding 4,000 as 2,000 /
# 2,000 / 0 / 0, no estimates, and the 2,914.98 balance paid with a return filed January 26 (11 days after January 15).
# Column (a) is over by 132.96; column (b) 356.43 short, paid with the return: 15 days at 8% (1.17) and 199 + 11 = 210
# days at 7% (14.35). Column (d) is covered and the January 15 installment carries no penalty. Total 15.52.
FEB1 = {**REG, "ca_withholding": 4000, "ca_estimated_payments": 0, "ca_5805_uneven_withholding": True,
        "ca_5805_withheld_q1": 2000, "ca_5805_withheld_q2": 2000, "ca_5805_withheld_q3": 0, "ca_5805_withheld_q4": 0,
        "ca_5805_paid_before_feb_1": True, "ca_5805_return_payment": 2914.98, "ca_5805_return_days": 11}


def test_form_ftb_5805_return_filed_before_february_1():
    _, v, _ = _run(2025, **FEB1)
    assert v["ca_line113"] == Decimal("15.52")


@pytest.mark.parametrize("extra, words", [
    ({"ca_5805_return_payment": 100}, "must pay the balance"),
    ({"ca_5805_return_days": 20}, "0 to 16"),
])
def test_form_ftb_5805_return_filed_before_february_1_refusals(extra, words):
    _, _, abstained = _run(2025, **{**FEB1, **extra})
    assert words in abstained["ca_line113"]


def test_form_540nr_ftb_5805_return_filed_before_february_1():
    # Form 540NR (2025): installments 545.62 / 727.49 / 0 / 545.62 against withholding 500 / 1,000 / 0 / 0 and 400 paid
    # with a return filed January 20. Column (a) is 45.62 short, paid June 15 (61 days at 8% = 0.61); column (b) is
    # over, and the 226.89 carried plus the 400 cover column (d), which carries no penalty.
    _, v, _ = _nr(2025, ca_5805_regular_method=True, ca_prior_year_tax=3000, ca_prior_year_ca_agi=80000,
                  ca_5805_uneven_withholding=True, ca_5805_withheld_q1=500, ca_5805_withheld_q2=1000,
                  ca_5805_withheld_q3=0, ca_5805_withheld_q4=0, ca_5805_paid_before_feb_1=True,
                  ca_5805_return_payment=400, ca_5805_return_days=5)
    assert v["ca_nr_line123"] == Decimal("0.61")


NR_PARENT = {"ca_parent_files_540nr_3800": True, "ca_parent_taxable_income_3800": 238588,
             "ca_parent_540nr_ca_agi_3800": 100000, "ca_parent_540nr_agi_3800": 250000,
             "ca_parent_540nr_deduction_3800": 11412}


def test_form_ftb_3800_with_a_form_540nr_parent():
    # TODO 14.4 part 11, the FTB 3800 instructions' Form 540NR worksheets (2025). Line 5 17,300.
    # Line 9 worksheet: C 17,300 + 100,000 = 117,300; F 17,300 + 250,000 = 267,300; G .438833 (unrounded);
    # I 11,412 x G = 5,007.96; J 112,292.04; K 267,300 - 11,412 = 255,888; L Schedule Y on 255,888 =
    # 11,477.28 + 55,888 x 9.3% = 16,674.86; M = L / K; line 9 J x M = 7,317.48.
    # Line 10 is the parent's Form 540NR line 37, 7,000: line 11 317.48, line 13 the same; line 31 adds 13 (line 14).
    _, v, _ = _run(2025, **CHILD, **NR_PARENT, ca_parent_540nr_line37_3800=7000)
    assert v["ca_line31"] == Decimal("317.48") + 13
    # With 14 of FTB 3803 tax in the parent's tax, line 10 is 100,000 (line 35) x (9,000 - 14) / 238,588 = 3,766.33.
    _, v, _ = _run(2025, **CHILD, **NR_PARENT, ca_parent_540nr_3803_tax_3800=14, ca_parent_540nr_line31_3800=9000,
                   ca_parent_540nr_line35_3800=100000)
    assert v["ca_line31"] == Decimal("7317.48") - Decimal("3766.33") + 13


def test_schedule_p_part_iii_limits_section_a_credits_to_the_excess_tax():
    # TODO 14.4 part 12. Line 19 250,000 - (32,000 + 40,000 + 45,000) = 133,000; line 31 3,201.97 + 9.3% of 60,276 =
    # 8,807.64; exemption credit 153; line 35 8,654.64. TMT (133,000 + 32,000 + 45,000 - 92,749) x 7% = 8,207.57.
    # Part III line 3: excess tax 447.07. Of 3,000 of stated credits, 1,000 are Section A: 447.07 is used; the
    # 2,000 Section B credits offset the line 11 balance, 8,207.57. Line 47 2,447.07; line 48 6,207.57.
    case = {**AMT, "ca_other_miscellaneous_expenses": 50000, "ca_nonrefundable_credits": 3000}
    _, v, _ = _run(2025, **case, ca_credits_section_a=1000)
    assert (v["ca_line35"], v["ca_p_line24"]) == (Decimal("8654.64"), Decimal("8207.57"))
    assert (v["ca_line47"], v["ca_line48"]) == (Decimal("2447.07"), Decimal("6207.57"))
    # 9,000 of Section B credits: at most the 8,207.57 balance, so line 48 is 0.
    _, v, _ = _run(2025, **{**case, "ca_nonrefundable_credits": 10000}, ca_credits_section_a=1000)
    assert (v["ca_line47"], v["ca_line48"]) == (Decimal("8654.64"), 0)
    # Credits under the excess tax are not split: nothing is asked.
    wp, v, _ = _run(2025, **{**case, "ca_nonrefundable_credits": 400})
    assert "ca_credits_section_a" not in wp.calculation["missing_facts"] and v["ca_line47"] == 400
    _, _, abstained = _run(2025, **case, ca_credits_section_a=4000)
    assert "can not be more" in abstained["ca_line64"]


def test_schedule_p_540nr_part_iii_limits_section_a_credits():
    # TODO 14.4 part 13 (2025). Line 19 133,000; line 31 8,807.64; line 36 .0662; line 35 125,000 - 117,000 x .5 =
    # 66,500; line 37 4,402.30; line 39 153 x .5 = 76.50; line 42 4,325.80. Schedule P (540NR): line 35 250,000 -
    # 210,000 = 40,000; line 38 125,000 / 250,000 = .5; line 40 105,000; line 42 8,207.57 / 210,000 = .0391; TMT
    # 4,105.50. Part III excess tax 220.30: 1,000 of Section A credits uses 220.30, and the 2,000 Section B credits
    # are used in full against the 4,105.50 balance: line 62 2,220.30, line 63 2,105.50.
    _, v, _ = _nr(2025, wages=250000, salt_real_estate_taxes=30000, salt_personal_property_taxes=2000,
                  mortgage_interest_form_1098=40000, ca_other_miscellaneous_expenses=50000, ca_nr_ca_agi=125000,
                  ca_withholding=0, ca_nr_special_credits=3000, ca_credits_section_a=1000)
    assert (v["ca_nr_line42"], v["ca_nr_p_line43"]) == (Decimal("4325.8"), Decimal("4105.5"))
    assert (v["ca_nr_line62"], v["ca_nr_line63"]) == (Decimal("2220.3"), Decimal("2105.5"))


def test_registered_domestic_partners_figure_california_from_a_pro_forma_federal_return():
    # TODO 14.4 part 14. Form 540 line 13 instructions: RDPs "complete a federal pro forma Form 1040"; the case's facts
    # are that return (here a joint one with both RDPs' wages), so California is figured from it as for spouses.
    wp, _, _ = _run(2025, wages=120000, ca_rdp=True)
    assert "ca_pro_forma_federal" in wp.calculation["missing_facts"]
    _, rdp, _ = _run(2025, wages=120000, ca_rdp=True, ca_pro_forma_federal=True)
    _, spouses, _ = _run(2025, wages=120000)
    assert rdp["ca_line13"] == rdp["agi"] == 120000 and rdp["ca_line64"] == spouses["ca_line64"]
