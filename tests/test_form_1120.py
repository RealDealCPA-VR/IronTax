"""Form 1120: total income, the charitable limit, the dividends-received deduction, the NOL deduction and Schedule J."""
import pytest

from irontax.engine import evaluate
from irontax.knowledge import load_knowledge
from irontax.pipeline import render_markdown, resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def calc(kb, year, facts, targets):
    return evaluate(kb.registry, year, facts, targets)


def corp(kb, year, facts):
    wp = resolve({"tax_year": year, "return": "1120", "facts": facts}, kb)
    return wp, {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


@pytest.mark.parametrize("facts, drd, line30", [
    # 65% dividends 100,000 against line 28 of 80,000: the limit is 65% of 80,000 = 52,000 (worksheet lines 4-12).
    ({"corp_div_20_or_more": 100000, "corp_deductions": 20000}, 52000, 28000),
    # Line 28 of 60,000 less the full 65,000 is a loss: the limit does not apply in an NOL year.
    ({"corp_div_20_or_more": 100000, "corp_deductions": 40000}, 65000, -5000),
    # 50% dividends 100,000 against line 28 of 90,000: the limit is 50% of 90,000 = 45,000 (lines 16-25).
    ({"corp_div_less_than_20": 100000, "corp_deductions": 10000}, 45000, 45000),
    # Affiliated dividends get 100% outside the limit.
    ({"corp_div_affiliated": 50000, "corp_gross_receipts": 10000}, 50000, 10000),
    # Line 4 (23.3%): line 28 90,000; worksheet line 18 45,000 covers line 19's 23,300.
    ({"corp_div_pu_pref_less_than_20": 100000, "corp_deductions": 10000}, 23300, 66700),
    # Line 5 (26.7%) and line 7 (65%) sit with line 2 in worksheet line 5.
    ({"corp_div_pu_pref_20_or_more": 100000, "corp_deductions": 10000}, 26700, 63300),
    ({"corp_div_foreign_20_or_more": 100000, "corp_deductions": 20000}, 52000, 28000),
    # Line 6 (50%) is limited like line 1.
    ({"corp_div_foreign_less_than_20": 100000, "corp_deductions": 10000}, 45000, 45000),
    # Line 8 (100%): line 28 60,000 less 100,000 is a loss, so no limit.
    ({"corp_div_foreign_wholly_owned": 100000, "corp_deductions": 40000}, 100000, -40000),
    # Lines 10 and 12 (100%) come off worksheet line 1 like line 11.
    ({"corp_div_sbic": 50000, "corp_gross_receipts": 10000}, 50000, 10000),
    ({"corp_div_fsc": 50000, "corp_div_20_or_more": 100000, "corp_deductions": 20000}, 102000, 28000),
    # Line 13 (section 245A, 100%) comes off worksheet line 1; line 16a (100%) is outside the worksheet.
    ({"corp_div_245a": 50000, "corp_div_20_or_more": 100000, "corp_deductions": 20000}, 102000, 28000),
    ({"corp_subpart_f_964e4": 10000, "corp_gross_receipts": 5000}, 10000, 5000),
    # GILTI 130,000 with its 65,000 section 250 deduction and 100,000 of line 2 dividends: line 28 160,000; worksheet
    # lines 9 and 13 0.500; line 12 52,000; line 15 52,000; line 18 30,000; line 22 0.000; line 28 30,000.
    ({"corp_gross_receipts": 100000, "corp_div_20_or_more": 100000, "corp_gilti": 130000,
      "corp_f8993_section_250": 65000, "corp_deductions": 170000}, 82000, 78000),
    # A loss year: no limit on either deduction.
    ({"corp_gilti": 100000, "corp_f8993_section_250": 50000, "corp_deductions": 80000}, 50000, -30000),
    # Lines 14, 16b, 16c, 18 and 19: income, no deduction.
    ({"corp_div_foreign_other": 1000, "corp_subpart_f_hybrid": 2000, "corp_subpart_f_other": 3000,
      "corp_foreign_tax_gross_up": 4000, "corp_div_disc_not_eligible": 5000}, 0, 15000),
])
def test_dividends_received_deduction_and_its_limit(kb, facts, drd, line30):
    r = calc(kb, 2025, facts, ["corp_line29b", "corp_line30"])
    assert r.values["corp_line29b"] == drd and r.values["corp_line30"] == line30


def test_the_80_percent_limit_applies_to_post_2017_nols_after_pre_2018_nols(kb):
    facts = {"corp_gross_receipts": 400000, "corp_deductions": 250000, "corp_nol_carryover_pre2018": 50000,
             "corp_nol_carryover_post2017": 200000}
    r = calc(kb, 2024, facts, ["corp_line29a", "corp_line30", "corp_nol_carryover_out", "corp_sch_j_line1a"])
    # Taxable income 150,000: pre-2018 50,000 in full; post-2017 limited to 80% of (150,000 - 50,000) = 80,000.
    assert (r.values["corp_line29a"], r.values["corp_line30"]) == (130000, 20000)
    assert r.values["corp_nol_carryover_out"] == 120000 and r.values["corp_sch_j_line1a"] == 4200


S382 = {"corp_section_382_ownership_change": True, "corp_nol_all_pre_change": True,
        "corp_section_382_old_loss_corp_value": 1000000, "corp_section_382_rate": 0.035}


@pytest.mark.parametrize("extra, line29a, carry_out, unused_out", [
    # Section 382(b)(1): limitation 1,000,000 x 3.5% = 35,000. Taxable income 150,000, carryovers pre-2018 50,000 and
    # post-2017 200,000: pre-2018 used 35,000, post-2017 nothing (no limitation left).
    ({}, 35000, 215000, 0),
    # Section 382(b)(2): 20,000 unused from last year makes the limitation 55,000; pre-2018 50,000, then post-2017 5,000.
    ({"corp_section_382_unused_limitation_in": 20000}, 55000, 195000, 0),
    # A limitation above what the 80% rule allows: 1,000,000 x 15% = 150,000 -> pre-2018 50,000 and post-2017 80,000
    # (80% of 100,000), 20,000 of the limitation unused and carried forward.
    ({"corp_section_382_rate": 0.15}, 130000, 120000, 20000),
    # Section 382(d)(1): 60,000 of the post-2017 carryovers arose after the change date and are not limited. Pre-2018
    # 35,000 (the whole limitation); then post-2017, oldest (pre-change) first: the limitation is used up, so only the
    # 60,000 post-change part (within 80% of 100,000): line 29a 95,000.
    ({"corp_nol_all_pre_change": False, "corp_nol_post_change": 60000}, 95000, 155000, 0),
    # With a 150,000 limitation: pre-2018 50,000; post-2017 limited by 80% of 100,000 = 80,000, all of it pre-change
    # (oldest first), so 20,000 of the limitation carries; the post-change 60,000 waits.
    ({"corp_nol_all_pre_change": False, "corp_nol_post_change": 60000, "corp_section_382_rate": 0.15}, 130000, 120000, 20000),
    # Section 382(c)(1): the business enterprise not continued -> limitation zero.
    ({"corp_section_382_continuity_met": False}, 0, 250000, 0),
    # Section 382(h)(1)(A): a net unrealized built-in gain of 60,000, 45,000 recognized in earlier years of the
    # recognition period, 30,000 recognized this year: the increase is the smaller, 15,000; limitation 50,000.
    ({"corp_section_382_built_in_items": True, "corp_section_382_built_in_kind": "nubig", "corp_section_382_nubig": 60000,
      "corp_section_382_rbig": 30000, "corp_section_382_prior_rbig": 45000}, 50000, 200000, 0),
    # Section 382(h)(1)(C): section 338 gain of 40,000 recognized this year, a net unrealized built-in gain of 25,000
    # figured without the threshold: the increase is the lesser, 25,000; limitation 60,000.
    ({"corp_section_382_built_in_items": True, "corp_section_382_built_in_kind": "section_338", "corp_section_382_nubig": 25000,
      "corp_section_382_rbig": 40000}, 60000, 190000, 0),
    # The same with business continuity broken: the limitation is not less than the 15,000 increase (382(c)(2)(A)).
    ({"corp_section_382_built_in_items": True, "corp_section_382_built_in_kind": "nubig", "corp_section_382_nubig": 60000,
      "corp_section_382_rbig": 30000, "corp_section_382_prior_rbig": 45000, "corp_section_382_continuity_met": False},
     15000, 235000, 0),
    # Section 382(c)(2)(B): continuity not met with 20,000 of unused limitation carried in, 8,000 of it from recognized
    # built-in gains: the limitation is 8,000 (not zero); pre-2018 8,000 is deducted and 242,000 carries.
    ({"corp_section_382_continuity_met": False, "corp_section_382_unused_limitation_in": 20000,
      "corp_section_382_unused_builtin_in": 8000}, 8000, 242000, 0),
])
def test_the_section_382_limitation_caps_pre_change_losses(kb, extra, line29a, carry_out, unused_out):
    facts = {"corp_gross_receipts": 400000, "corp_deductions": 250000, "corp_nol_carryover_pre2018": 50000,
             "corp_nol_carryover_post2017": 200000, **S382, **extra}
    r = calc(kb, 2025, facts, ["corp_line29a", "corp_line30", "corp_nol_carryover_out",
                               "corp_s382_unused_limitation_out"])
    assert r.values["corp_line29a"] == line29a and r.values["corp_line30"] == 150000 - line29a
    assert r.values["corp_nol_carryover_out"] == carry_out
    assert r.values["corp_s382_unused_limitation_out"] == unused_out


@pytest.mark.parametrize("extra, line29a, carry_out, unused_out", [
    # Section 382(b)(3): a change date with 146 of the year's 365 days after it. Taxable income 150,000 is allocated
    # ratably: 90,000 to the days on or before the change date, which the limitation does not reach; the 35,000
    # limitation is prorated to 14,000 for the rest. Cap 104,000: pre-2018 50,000, post-2017 54,000 (80% of 100,000 is
    # 80,000); the 14,000 is used in full (104,000 - 90,000), so none carries; 146,000 of post-2017 NOL carries.
    ({}, 104000, 146000, 0),
    # Business continuity not met: the prorated limitation is zero (382(c)(1)); cap 90,000.
    ({"corp_section_382_continuity_met": False}, 90000, 160000, 0),
    # Only 20,000 of post-2017 carryovers: all used against the pre-change part; the 14,000 limitation carries out.
    ({"corp_nol_carryover_pre2018": 0, "corp_nol_carryover_post2017": 20000}, 20000, 0, 14000),
])
def test_section_382_in_the_year_that_includes_the_change_date(kb, extra, line29a, carry_out, unused_out):
    facts = {"corp_gross_receipts": 400000, "corp_deductions": 250000, "corp_nol_carryover_pre2018": 50000,
             "corp_nol_carryover_post2017": 200000, **S382, "corp_section_382_change_year": True,
             "corp_section_382_days_after_change": 146, "corp_section_382_days_in_year": 365, **extra}
    r = calc(kb, 2025, facts, ["corp_line29a", "corp_line30", "corp_nol_carryover_out",
                               "corp_s382_unused_limitation_out"])
    assert r.values["corp_line29a"] == line29a and r.values["corp_line30"] == 150000 - line29a
    assert r.values["corp_nol_carryover_out"] == carry_out
    assert r.values["corp_s382_unused_limitation_out"] == unused_out


@pytest.mark.parametrize("extra, line28, line29a, carry_out, rbil_out, unused_out", [
    # Section 382(h)(1)(B) and 26 CFR 1.383-1(d)(2): a net unrealized built-in loss of 50,000, 30,000 recognized this
    # year (all within the 50,000). The 35,000 limitation is absorbed first by the built-in loss: 30,000 is deducted
    # (line 28 120,000), leaving 5,000 for the NOL carryovers: pre-2018 5,000; 245,000 carries; no built-in loss carries.
    ({}, 120000, 5000, 245000, 0, 0),
    # A 20,000 limitation (rate 2%): the whole 30,000 is subject; 20,000 is deducted (line 28 130,000) and 10,000
    # carries under 382(h)(4); nothing is left for the NOL carryovers.
    ({"corp_section_382_rate": 0.02}, 130000, 0, 250000, 10000, 0),
    # 40,000 recognized in earlier years: only 10,000 of this year's 30,000 is subject; the other 20,000 is deducted
    # in full. Line 28 120,000; the 10,000 absorbs 10,000 of the 35,000; NOLs 25,000 (pre-2018).
    ({"corp_section_382_prior_rbil": 40000}, 120000, 25000, 225000, 0, 0),
])
def test_a_recognized_built_in_loss_absorbs_the_limitation_first(kb, extra, line28, line29a, carry_out, rbil_out, unused_out):
    facts = {"corp_gross_receipts": 400000, "corp_deductions": 250000, "corp_nol_carryover_pre2018": 50000,
             "corp_nol_carryover_post2017": 200000, **S382, "corp_section_382_built_in_items": True,
             "corp_section_382_built_in_kind": "nubil", "corp_section_382_nubil": 50000, "corp_section_382_rbil": 30000,
             **extra}
    r = calc(kb, 2025, facts, ["corp_line28", "corp_line29a", "corp_nol_carryover_out", "corp_s382_rbil_carryover_out",
                               "corp_s382_unused_limitation_out"])
    assert r.values["corp_line28"] == line28 and r.values["corp_line29a"] == line29a
    assert r.values["corp_nol_carryover_out"] == carry_out
    assert r.values["corp_s382_rbil_carryover_out"] == rbil_out
    assert r.values["corp_s382_unused_limitation_out"] == unused_out


@pytest.mark.parametrize("extra, message", [
    ({"corp_section_382_change_year": True, "corp_section_382_days_after_change": 146,
      "corp_section_382_days_in_year": 365, "corp_section_382_closing_books": True}, "other than ratably"),
    ({"corp_section_382_change_year": True, "corp_section_382_days_after_change": 365,
      "corp_section_382_days_in_year": 365}, "365 or 366"),
    ({"corp_section_382_change_year": True, "corp_section_382_days_after_change": 146,
      "corp_section_382_days_in_year": 365, "corp_section_382_unused_limitation_in": 1}, "carried into the year"),
    ({"corp_section_382_built_in_items": True, "corp_section_382_built_in_kind": "nubil", "corp_section_382_nubil": 10,
      "corp_section_382_rbil": 5, "corp_section_382_rbil_capital": 1}, "built-in capital loss"),
    ({"corp_section_382_built_in_items": True, "corp_section_382_built_in_kind": "nubil", "corp_section_382_nubil": 10,
      "corp_section_382_rbil": 5, "corp_section_382_rbil_carryover_in": 1}, "382(h)(4)"),
    ({"corp_section_382_built_in_items": True, "corp_section_382_built_in_kind": "nubig", "corp_section_382_change_year": True,
      "corp_section_382_days_after_change": 100, "corp_section_382_days_in_year": 365}, "382(h)(5)"),
    ({"corp_nol_all_pre_change": False, "corp_nol_post_change": 200001}, "from 0 up to corp_nol_carryover_post2017"),
    ({"corp_section_382_continuity_met": False, "corp_section_382_unused_limitation_in": 1,
      "corp_section_382_unused_builtin_in": 2}, "from 0 up to"),
])
def test_section_382_refusals(kb, extra, message):
    facts = {"corp_gross_receipts": 400000, "corp_deductions": 250000, "corp_nol_carryover_post2017": 200000,
             **S382, **extra}
    r = calc(kb, 2026, facts, ["corp_line30"])
    assert "corp_line30" not in r.values and message in r.abstained["corp_line30"]


def test_a_loss_year_creates_an_nol_carryover(kb):
    r = calc(kb, 2025, {"corp_gross_receipts": 100000, "corp_deductions": 130000, "corp_nol_carryover_post2017": 5000},
             ["corp_line29a", "corp_line30", "corp_nol_generated", "corp_nol_carryover_out", "corp_sch_j_line1a"])
    assert r.values["corp_line29a"] == 0 and r.values["corp_line30"] == -30000
    assert r.values["corp_nol_generated"] == 30000 and r.values["corp_nol_carryover_out"] == 35000
    assert r.values["corp_sch_j_line1a"] == 0


@pytest.mark.parametrize("year, contributions, deduction, carryover", [
    (2025, 40000, 37000, 3000),        # 10% of 370,000
    (2025, 10000, 10000, 0),
    (2026, 40000, 33300, 6700),        # over the ceiling: 37,000 - 3,700 (1%); the 1% part carries over
    (2026, 10000, 6300, 0),            # under the ceiling: 10,000 - 3,700; the 1% part is lost
    (2026, 2000, 0, 0),
])
def test_charitable_contribution_limit(kb, year, contributions, deduction, carryover):
    facts = {"corp_gross_receipts": 700000, "corp_deductions": 330000, "corp_charitable_contributions": contributions}
    r = calc(kb, year, facts, ["corp_line19", "corp_charitable_carryover_out"])
    assert (r.values["corp_line19"], r.values["corp_charitable_carryover_out"]) == (deduction, carryover)


@pytest.mark.parametrize("nol", ["corp_nol_carryover_pre2018", "corp_nol_carryover_post2017"])
def test_charitable_limit_after_the_nol_deduction(kb, nol):
    # Taxable income before contributions 200,000; the 50,000 NOL carryover is deducted in full, so the 10% limit is
    # 10% of 150,000 = 15,000 and 15,000 of the 30,000 carries over.
    wp, v = corp(kb, 2025, {"corp_gross_receipts": 500000, "corp_deductions": 300000,
                            "corp_charitable_contributions": 30000, nol: 50000})
    assert (v["corp_line19"], v["corp_charitable_carryover_out"], v["corp_line29a"], v["corp_line30"]) == \
        (15000, 15000, 50000, 135000)


@pytest.mark.parametrize("year, facts, target, message", [
    (2025, {"corp_charitable_contributions": 100, "corp_nol_carryover_post2017": 100}, "corp_line29a", "not used in full"),
    (2025, {"corp_capital_gain_net_income": -100}, "corp_line11", "never a loss"),
    (2024, {"corp_section_1062_first_installment": 100}, "corp_amount_owed", "before 2025"),
])
def test_what_is_refused_by_name(kb, year, facts, target, message):
    r = calc(kb, year, facts, [target])
    assert target in r.abstained and message in r.abstained[target]


def test_schedule_j_and_payments(kb):
    facts = {"corp_gross_receipts": 300000, "corp_deductions": 100000, "corp_credits": 2000, "corp_other_taxes": 500,
             "corp_payments": 30000, "corp_section_1062_first_installment": 1000, "corp_estimated_tax_penalty": 100}
    r = calc(kb, 2025, facts, ["corp_sch_j_line1a", "corp_line31", "corp_amount_owed", "corp_overpayment"])
    assert r.values["corp_sch_j_line1a"] == 42000 and r.values["corp_line31"] == 40500
    assert r.values["corp_amount_owed"] == 40500 + 1000 + 100 - 30000 and r.values["corp_overpayment"] == 0


def test_a_corporation_case_runs_only_its_own_issues_and_guards(kb):
    wp, v = corp(kb, 2026, {"corp_gross_receipts": 50000, "corp_consolidated_or_special": True})
    assert v["corp_line31"] == 10500 and "total_income" not in v
    assert [g["rule"] for g in wp.calculation["guards_fired"]] == ["fed.corp.guard.consolidated_return"]
    assert not wp.calculation.get("guards_undetermined")
    assert "(Form 1120)" in render_markdown(wp).splitlines()[0]


def test_an_individual_case_does_not_run_corporation_guards(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 1000, "corp_consolidated_or_special": True}}, kb)
    assert not [g for g in wp.calculation["guards_fired"] if g["rule"].startswith("fed.corp.")]


def test_policies_read_the_corporation_balance_due(kb):
    wp, _ = corp(kb, 2025, {"corp_gross_receipts": 500000})
    assert [p for p in wp.policy_actions if p["policy"] == "review-large-balance-due"]


@pytest.mark.parametrize("case, message", [
    ({"return": "990"}, "not supported"),
    ({"return": "1120", "partnership_k1s": [{"partnership": "P"}]}, "individual return"),
])
def test_return_type_checks(kb, case, message):
    with pytest.raises(ValueError, match=message):
        resolve({"tax_year": 2025, "facts": {}, **case}, kb)


QUARTERS = ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"]


def test_distributions_split_by_current_and_accumulated_earnings_and_profits(kb):
    wp = resolve({"tax_year": 2025, "return": "1120", "facts": {"corp_current_ep": 131050, "corp_accumulated_ep_begin": 20900},
                  "distributions": [{"date": "2025-09-30", "amount": 90000}, {"date": "2025-03-31", "amount": 90000}]}, kb)
    v = wp.calculation["values"]
    # The Form 5452 example's common stock: current E&P pro rata, accumulated E&P to the first distribution.
    assert [(r["from_current"], r["from_accumulated"], r["nondividend"]) for r in wp.form_5452["rows"]] == \
        [(65525, 20900, 3575), (65525, 0, 24475)]
    assert (v["corp_dividends_paid"], v["corp_nondividend_distributions"], v["corp_accumulated_ep_end"]) == (151950, 28050, 0)
    assert "## Form 5452" in render_markdown(wp) and wp.to_dict()["form_5452"]["total"] == 180000


def test_current_earnings_and_profits_from_the_worksheet(kb):
    _, v = corp(kb, 2024, {"corp_gross_receipts": 214700, "corp_ep_federal_income_tax": 60000,
                           "corp_ep_other_subtractions": 18650, "corp_ep_additions": 35000})
    assert v["corp_current_ep"] == 171050


def test_earnings_and_profits_needs_the_federal_income_tax(kb):
    wp = resolve({"tax_year": 2025, "return": "1120", "facts": {"corp_gross_receipts": 1000},
                  "distributions": [{"date": "2025-06-30", "amount": 100}]}, kb)
    assert "corp_ep_federal_income_tax" in wp.calculation["missing_facts"] and not wp.form_5452


@pytest.mark.parametrize("facts, distributions, message", [
    ({"corp_current_ep": -100}, [{"date": "2025-06-30", "amount": 100}], "current_ep_to_date"),
    ({"corp_current_ep": -100}, [{"date": "2025-06-30", "amount": 100, "current_ep_to_date": -200}], "between"),
    ({"corp_current_ep": 100}, [{"date": "2024-06-30", "amount": 100}], "outside tax year"),
    ({"corp_current_ep": 100}, [{"date": "2025-06-30", "amount": 200, "class": "preferred"}], "preferred stock"),
    ({"corp_current_ep": 100}, [{"date": "2025-06-30", "amount": 100, "class": "voting"}], "preferred or common"),
    ({"corp_current_ep": 100}, [{"date": "2025-06-30", "amount": 0}], "more than zero"),
    ({"corp_current_ep": 100, "corp_distributions_total": 5}, [{"date": "2025-06-30", "amount": 5}], "not both"),
])
def test_distributions_refused_by_name(kb, facts, distributions, message):
    with pytest.raises(ValueError, match=message):
        resolve({"tax_year": 2025, "return": "1120", "facts": facts, "distributions": distributions}, kb)


def test_an_individual_case_refuses_distributions(kb):
    with pytest.raises(ValueError, match="1120"):
        resolve({"tax_year": 2025, "facts": {}, "distributions": [{"date": "2025-06-30", "amount": 5}]}, kb)



def test_preferred_stock_first_the_form_5452_example(kb):
    # XYZ Corporation on Form 5452: current earnings and profits 171,050, accumulated 20,900. The four 10,000
    # preferred distributions take 40,000 of current earnings and profits; the two 90,000 common distributions share
    # the other 131,050 (65,525 each); the first common one also takes the 20,900 accumulated (nondividend 3,575),
    # the second has 24,475 from other distribution.
    pref = [{"date": f"2024-{m}-15", "amount": 10000, "class": "preferred"} for m in ("03", "06", "09", "12")]
    common = [{"date": "2024-03-31", "amount": 90000}, {"date": "2024-09-30", "amount": 90000, "class": "common"}]
    wp = resolve({"tax_year": 2024, "return": "1120", "facts": {"corp_current_ep": 171050,
                                                                "corp_accumulated_ep_begin": 20900},
                  "distributions": pref + common}, kb)
    rows = {(r["date"], r.get("class", "common")): r for r in wp.form_5452["rows"]}
    first, second = rows[("2024-03-31", "common")], rows[("2024-09-30", "common")]
    assert (first["from_current"], first["from_accumulated"], first["nondividend"]) == (65525, 20900, 3575)
    assert (second["from_current"], second["from_accumulated"], second["nondividend"]) == (65525, 0, 24475)
    assert all(rows[(p["date"], "preferred")]["dividend"] == 10000 for p in pref)



@pytest.mark.parametrize("stocks, drd, line30", [
    # 100,000 of 20%-or-more debt-financed dividends, 40% average indebtedness: 65% x 60% = 39,000 (the 26,000
    # reduction under the 30,000 of allocable interest); line 28 90,000, so the 58,500 limit does not bind.
    ([{"amount": 100000, "owned_20_or_more": True, "average_indebtedness_pct": 0.4, "allocable_interest": 30000}],
     39000, 51000),
    # The same with only 10,000 of allocable interest: the reduction is capped at 10,000, so 55,000.
    ([{"amount": 100000, "owned_20_or_more": True, "average_indebtedness_pct": 0.4, "allocable_interest": 10000}],
     55000, 35000),
    # Less than 20% owned: 50% x 75% = 37,500, in worksheet line 19 (line 18 45,000 does not bind).
    ([{"amount": 100000, "owned_20_or_more": False, "average_indebtedness_pct": 0.25, "allocable_interest": 50000}],
     37500, 52500),
    # Two stocks of one class with different percentages: 50,000 x 65% x 80% + 50,000 x 65% x 40% = 26,000 + 13,000.
    ([{"amount": 50000, "owned_20_or_more": True, "average_indebtedness_pct": 0.2, "allocable_interest": 9000},
      {"amount": 50000, "owned_20_or_more": True, "average_indebtedness_pct": 0.6, "allocable_interest": 50000}],
     39000, 51000),
    # A foreign corporation: 65% of the 60,000 U.S.-source portion, less 50% = 19,500.
    ([{"amount": 100000, "owned_20_or_more": True, "average_indebtedness_pct": 0.5, "allocable_interest": 50000,
       "foreign": True, "us_source_portion": 60000}], 19500, 70500),
])
def test_debt_financed_stock(kb, stocks, drd, line30):
    wp = resolve({"tax_year": 2025, "return": "1120", "facts": {"corp_deductions": 10000},
                  "debt_financed_stock": stocks}, kb)
    v = wp.calculation["values"]
    assert (v["corp_line29b"], v["corp_line30"]) == (drd, line30)
    assert len(wp.schedule_c_line3) == len(stocks) and "Schedule C line 3" in wp.to_markdown()


@pytest.mark.parametrize("stock, message", [
    ({"amount": 100, "owned_20_or_more": True, "average_indebtedness_pct": 1.5, "allocable_interest": 0}, "from 0 to 1"),
    ({"amount": 100, "owned_20_or_more": True, "average_indebtedness_pct": 0.5}, "needs allocable_interest"),
    ({"amount": 100, "owned_20_or_more": True, "average_indebtedness_pct": 0.5, "allocable_interest": 0,
      "foreign": True}, "us_source_portion"),
    ({"amount": 100, "owned_20_or_more": True, "average_indebtedness_pct": 0.5, "allocable_interest": 0,
      "us_source_portion": 50}, "foreign: true"),
])
def test_debt_financed_stock_refused_by_name(kb, stock, message):
    with pytest.raises(ValueError, match=message):
        resolve({"tax_year": 2025, "return": "1120", "facts": {}, "debt_financed_stock": [stock]}, kb)


def test_debt_financed_columns_can_be_stated(kb):
    wp, v = corp(kb, 2025, {"corp_div_debt_financed_less_than_20": 1000})
    assert "corp_debt_financed_deduction_less_than_20" in wp.calculation["missing_facts"]
    wp, v = corp(kb, 2025, {"corp_div_debt_financed_less_than_20": 1000, "corp_debt_financed_deduction_less_than_20": 400})
    assert v["corp_line29b"] == 400
    with pytest.raises(ValueError, match="not both"):
        resolve({"tax_year": 2025, "return": "1120", "facts": {"corp_div_debt_financed_20_or_more": 5},
                 "debt_financed_stock": [{"amount": 100, "owned_20_or_more": True, "average_indebtedness_pct": 0,
                                          "allocable_interest": 0}]}, kb)



@pytest.mark.parametrize("facts, line21, line30", [
    # Taxable income without the deduction 200,000: 40% of the 100,000 of dividends paid.
    ({"corp_gross_receipts": 200000}, 40000, 160000),
    # Taxable income without it 50,000 is smaller: 40% of 50,000.
    ({"corp_gross_receipts": 50000}, 20000, 30000),
    # A loss year: 40% of the dividends paid (section 247(a)(1)(B) does not apply).
    ({"corp_gross_receipts": 10000, "corp_deductions": 30000}, 40000, -60000),
])
def test_public_utility_preferred_dividends_paid(kb, facts, line21, line30):
    wp, v = corp(kb, 2025, {**facts, "corp_pu_preferred_dividends_paid": 100000})
    assert (v["corp_line29b"], v["corp_line30"]) == (line21, line30)


def test_public_utility_deduction_with_an_nol_carryover_is_refused(kb):
    r = calc(kb, 2025, {"corp_gross_receipts": 100, "corp_pu_preferred_dividends_paid": 50,
                        "corp_nol_carryover_post2017": 10}, ["corp_sch_c_line21c"])
    assert "corp_sch_c_line21c" in r.abstained and "section 247" in r.abstained["corp_sch_c_line21c"]
