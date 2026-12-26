"""TY2024 Form 1040 slice. Expected values are worked by hand from the form lines
(shown in each comment), not produced by running IronTax."""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

TARGETS = ["agi", "standard_deduction", "deduction", "taxable_income", "regular_tax", "se_tax",
           "se_tax_deduction", "ctc_odc_nonrefundable", "additional_child_tax_credit", "total_tax",
           "refund", "amount_owed"]


def run(kb, facts, targets=TARGETS):
    return evaluate(kb.registry, 2024, facts, targets)


def test_self_employed_single(kb):
    # SE 4a 50,000 x .9235 = 46,175.00; line10 46,175 x .124 = 5,725.70; line11 x .029 = 1,339.075 -> 1,339.08
    # SE tax 7,064.78; half 3,532.39; AGI 46,467.61; TI 46,467.61 - 14,600 - 6,000 = 25,867.61
    # Tax Table row 25,850-25,900 -> midpoint 25,875: 1,160 + 12% x 14,275 = 2,873
    r = run(kb, {"filing_status": "single", "schedule_c_net_profit": 50000, "qbi_deduction": 6000})
    v = r.values
    assert v["se_tax"] == Decimal("7064.78")
    assert v["se_tax_deduction"] == Decimal("3532.39")
    assert v["agi"] == Decimal("46467.61")
    assert v["regular_tax"] == 2873
    assert v["total_tax"] == Decimal("9937.78")


def test_wage_base_coordination(kb):
    # 4a 18,470; line9 168,600 - 160,000 = 8,600; line10 1,066.40; line11 18,470 x .029 = 535.63
    r = run(kb, {"filing_status": "single", "wages": 160000, "ss_wages": 160000,
                 "schedule_c_net_profit": 20000, "qbi_deduction": 3000}, ["se_tax"])
    assert r.values["se_tax"] == Decimal("1602.03")


def test_se_below_400_owes_nothing_and_does_not_ask_for_ss_wages(kb):
    r = run(kb, {"filing_status": "single", "wages": 30000, "schedule_c_net_profit": 400,
                 "qbi_deduction": 0}, ["se_tax"])
    # 400 x .9235 = 369.40 < 400
    assert r.values["se_tax"] == 0 and "ss_wages" not in r.missing


def test_missing_facts_reported_together(kb):
    r = run(kb, {"filing_status": "mfj", "wages": 80000, "schedule_c_net_profit": 40000}, ["total_tax"])
    assert r.missing == ["ss_wages"]  # the QBI deduction is figured on Form 8995 (12.5)


def test_ctc_phaseout(kb):
    # line3 410,500; line10 ceil(10,500) = 11,000; line11 550; line8 4,000 -> line12 3,450
    r = run(kb, {"filing_status": "mfj", "wages": 410500, "qualifying_children_under_17": 2},
            ["ctc_odc_nonrefundable", "additional_child_tax_credit"])
    assert r.values["ctc_odc_nonrefundable"] == 3450
    assert r.values["additional_child_tax_credit"] == 0


def test_actc_refundable(kb):
    # TI 0, tax 0; line12 2,000, line14 0, 16a 2,000, 16b 1,700, line17 1,700;
    # line19 17,500, line20 2,625 -> ACTC min(1,700, 2,625) = 1,700
    r = run(kb, {"filing_status": "hoh", "wages": 20000, "qualifying_children_under_17": 1})
    assert r.values["additional_child_tax_credit"] == 1700
    assert r.values["refund"] == 1700


def test_part_iib(kb):
    # three children, 16b 5,100, line20 1,125 < line17 5,100 -> Part II-B (TODO 12.8): line 21 needs W-2 boxes 4 and 6
    facts = {"filing_status": "mfj", "wages": 10000, "qualifying_children_under_17": 3,
             "eic_age_25_to_64": True, "eic_main_home_us": True, "eic_valid_ssn": True}  # line 24 takes the EIC
    r = run(kb, facts)
    assert r.missing == ["medicare_tax_withheld", "ss_tax_withheld"] and "total_tax" in r.values
    # line 21 = 620 + 145 = 765, less the EIC on line 24: line 25 is below line 20, so line 26 = line 20 = 1,125
    r = run(kb, {**facts, "ss_tax_withheld": 620, "medicare_tax_withheld": 145})
    assert r.values["additional_child_tax_credit"] == 1125
    # tier 1 RRTA taxes on line 21 are not implemented
    r = run(kb, {**facts, "ss_tax_withheld": 620, "medicare_tax_withheld": 145, "rrta_compensation": 5000})
    assert "RRTA" in r.abstained["additional_child_tax_credit"] and "refund" in r.abstained


def test_dependent_standard_deduction(kb):
    assert run(kb, {"filing_status": "single", "wages": 3000, "can_be_claimed_as_dependent": True},
               ["standard_deduction"]).values["standard_deduction"] == 3450  # 3,000 + 450
    assert run(kb, {"filing_status": "single", "wages": 500, "can_be_claimed_as_dependent": True},
               ["standard_deduction"]).values["standard_deduction"] == 1300
    assert run(kb, {"filing_status": "single", "wages": 20000, "can_be_claimed_as_dependent": True},
               ["standard_deduction"]).values["standard_deduction"] == 14600


@pytest.mark.parametrize("facts,expected", [
    ({"filing_status": "mfj", "taxpayer_65_or_older": True, "spouse_65_or_older": True}, 32300),
    ({"filing_status": "single", "taxpayer_65_or_older": True, "taxpayer_blind": True}, 18500),
    ({"filing_status": "hoh", "taxpayer_blind": True}, 23850),
    ({"filing_status": "mfs", "taxpayer_65_or_older": True}, 16150),
    ({"filing_status": "single", "spouse_blind": True}, 14600),  # spouse boxes only on joint returns
])
def test_aged_blind(kb, facts, expected):
    assert run(kb, facts, ["standard_deduction"]).values["standard_deduction"] == expected


def test_mfs_spouse_itemizes_exception(kb):
    r = run(kb, {"filing_status": "mfs", "wages": 40000, "spouse_itemizes": True}, ["deduction"])
    assert r.values["deduction"] == 0
    assert r.exceptions_applied[0]["exception"] == "mfs-spouse-itemizes"


def test_itemize_election(kb):
    facts = {"filing_status": "single", "wages": 90000, "itemized_deductions": 10000}
    assert run(kb, facts, ["deduction"]).values["deduction"] == 14600
    assert run(kb, {**facts, "deduction_method": "itemize"}, ["deduction"]).values["deduction"] == 10000


def test_qss_uses_joint_table(kb):
    # TI 50,025 lands in row 50,000-50,050: joint column 5,539
    r = run(kb, {"filing_status": "qss", "wages": 79225}, ["regular_tax"])
    assert r.values["regular_tax"] == 5539


def test_tax_computation_worksheet_region(kb):
    # single TI 150,000: worksheet 150,000 x .24 - 6,957.50 = 29,042.50
    r = run(kb, {"filing_status": "single", "wages": 164600}, ["regular_tax", "regular_tax_check"])
    assert r.values["regular_tax"] == Decimal("29042.50") == r.values["regular_tax_check"]


def test_guards(kb):
    r = run(kb, {"filing_status": "single", "wages": 200000, "qualified_dividends": 500,
                 "ordinary_dividends": 500}, ["total_tax", "additional_medicare_tax", "niit"])
    fired = {g["rule"] for g in r.guards_fired}
    # Form 8959 and 8960 are computed (12.6): wages at the $200,000 threshold; MAGI 200,500 puts all $500 of NII
    # above it, 500 x 3.8% = 19
    assert r.values["additional_medicare_tax"] == 0 and r.values["niit"] == 19
    assert r.values["total_tax"] > 0  # qualified dividends are now computed, not guarded
    assert "fed.ind.guard.eitc" not in fired


def test_other_years_abstain(kb):
    for year in (2023, 2027):
        r = evaluate(kb.registry, year, {"filing_status": "single", "wages": 1}, ["total_tax"])
        assert "total_tax" in r.abstained


def test_forms_and_documentation_collected(kb):
    r = run(kb, {"filing_status": "single", "schedule_c_net_profit": 50000, "qbi_deduction": 6000})
    assert "Schedule SE (Form 1040)" in r.forms
    assert any("Schedule C books" in d for d in r.documentation)
