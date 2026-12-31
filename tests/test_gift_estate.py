"""Gift and estate taxes (TODO 13.11): Form 709 with the gifts list and Form 706 with the DSUE amount."""
import re
from decimal import Decimal
from pathlib import Path

import pytest

from irontax.expr import bracket_tax
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

ROOT = Path(__file__).resolve().parents[1]
KB = load_knowledge()


def value(wp, name):
    c = {x.name: x for x in wp.conclusions}.get(name)
    return Decimal(str(c.value if c else wp.calculation["values"][name]))


def gift(year=2025, **case):
    return resolve({"tax_year": year, "return": "709", **case}, KB)


def test_rate_table_matches_column_c_and_the_credit_amounts():
    """The schedule's brackets give the instructions' column C tax and each year's basic credit amount."""
    sched = KB.registry.rules["fed.gift.form_709"].params["gift_rate_schedule"].by_year[2025]
    column_c = [0, 1800, 3800, 8200, 13000, 18200, 23800, 38800, 70800, 155800, 248300, 345800]
    assert [bracket_tax(r["over"], sched) for r in sched] == column_c
    for year, credit in ((2024, "5,389,800"), (2025, "5,541,800"), (2026, "5,945,800")):
        basic = KB.registry.rules["fed.gift.form_709"].params["gift_basic_exclusion"].by_year[year]
        text = " ".join((ROOT / f"src/irontax/knowledge/sources/irs-i709-{year}.txt").read_text(encoding="utf-8").split())
        assert f"${credit}" in text and f"${basic:,}" in text
        assert f"{bracket_tax(basic, sched):,.0f}" == credit
    assert KB.registry.rules["fed.estate.form_706"].params["estate_rate_schedule"].by_year[2026] == sched


def test_split_gifts_by_donee():
    wp = gift(split_gifts=True,
              gifts=[{"donee": "Daughter", "value": 50000},
                     {"donee": "Trust", "value": 30000, "future_interest": True},
                     {"donee": "Food bank", "value": 10000, "kind": "charity"},
                     {"donee": "Spouse", "value": 100000, "kind": "spouse"}],
              spouse_gifts=[{"donee": "Son", "value": 40000}])
    rows = {r["donee"]: r for r in wp.gift_schedule["rows"]}
    assert rows["Daughter"]["exclusion"] == 19000 and rows["Trust"]["exclusion"] == 0
    assert rows["Son"]["total"] == 20000 and "Spouse" not in rows
    assert value(wp, "gift_line1") == 22000 and value(wp, "gift_line6") == Decimal("4240")
    assert value(wp, "gift_line17") == 0 and value(wp, "gift_credit_remaining") == Decimal("5537560")
    assert "gifts by donee" in wp.to_markdown()


def test_without_splitting_one_donee_gets_one_exclusion():
    wp = gift(year=2024, gifts=[{"donee": "Niece", "value": 10000}, {"donee": "Niece", "value": 15000}])
    assert value(wp, "gift_line1") == 7000          # 25,000 less one 18,000 exclusion


def test_charity_and_noncitizen_spouse():
    wp = gift(year=2026, gifts=[{"donee": "Museum", "value": 500000, "kind": "charity"},
                                {"donee": "Wife", "value": 250000, "kind": "noncitizen_spouse"}])
    rows = {r["donee"]: r for r in wp.gift_schedule["rows"]}
    assert rows["Museum"]["charitable"] == 481000 and rows["Museum"]["taxable"] == 0
    assert rows["Wife"]["exclusion"] == 194000
    assert value(wp, "gift_line1") == 56000


def test_prior_gifts_use_the_prior_credit():
    wp = gift(year=2024, facts={"gift_sch_a_line1": 2018000, "gift_sch_a_line2": 18000,
                                "gift_prior_taxable_gifts": 13000000, "gift_prior_credit": 5145800})
    assert value(wp, "gift_line4") == Decimal("5945800") and value(wp, "gift_line12") == 244000
    assert value(wp, "gift_line19") == 556000
    asked = gift(year=2024, facts={"gift_sch_a_line1": 100000, "gift_sch_a_line2": 18000,
                                   "gift_prior_taxable_gifts": 50000})
    assert "gift_prior_credit" in asked.calculation["missing_facts"]


@pytest.mark.parametrize("case, message", [
    ({"spouse_gifts": [{"donee": "Son", "value": 1}]}, "split_gifts"),
    ({"gifts": [{"donee": "Son", "value": 1, "kind": "cousin"}]}, "kind"),
    ({"gifts": [{"donee": "Son", "value": 0}]}, "more than zero"),
    ({"gifts": [{"donee": "Wife", "value": 1, "kind": "spouse", "terminable": True}]}, "13.23"),
    ({"gifts": [{"donee": "A", "value": 1}, {"donee": "A", "value": 1, "kind": "charity"}]}, "two kinds"),
    ({"gifts": [{"donee": "A", "value": 1}], "facts": {"gift_sch_a_line1": 5}}, "figured from the case's gifts"),
])
def test_gift_refusals(case, message):
    with pytest.raises(ValueError, match=message):
        gift(**case)


def test_qtp_five_year_election_follows_the_instructions_example():
    # Instructions for Form 709 (2025), line B example: Pat contributes 100,000 for Max and elects 95,000, so Pat
    # reports 5,000 + 19,000 = 24,000 to Max for 2025 and 19,000 in each later year.
    wp = gift(gifts=[{"donee": "Max", "value": 100000, "qtp_election": 95000}])
    q = wp.gift_schedule["qtp_elections"][0]
    assert (q["this_year"], q["qtp_later_years"]) == (24000, 19000)
    assert value(wp, "gift_line1") == 5000 and value(wp, "gift_line4") == 900
    assert "i709-2025-qtp" in wp.gift_schedule["authorities"] and "section 529(c)(2)(B)" in wp.to_markdown()


def test_qtp_election_applies_after_gift_splitting():
    # Gift splitting first: the donor's half of the spouse's 90,000 contribution is 45,000, all elected: 9,000 a year.
    wp = gift(year=2024, split_gifts=True,
              spouse_gifts=[{"donee": "Grandson", "value": 90000, "qtp_election": 45000}])
    q = wp.gift_schedule["qtp_elections"][0]
    assert (q["share"], q["this_year"], q["qtp_later_years"]) == (45000, 9000, 9000)
    assert value(wp, "gift_line1") == 0


@pytest.mark.parametrize("row, message", [
    ({"value": 19000, "qtp_election": 19000}, "more than the annual exclusion"),
    ({"value": 120000, "qtp_election": 100000}, "at most 95000"),
    ({"value": 50000, "qtp_election": 0}, "more than zero"),
    ({"value": 50000, "qtp_election": 50000, "future_interest": True}, "present interest"),
    ({"value": 50000, "qtp_election": 50000, "kind": "charity"}, "qualified tuition program"),
])
def test_qtp_election_refusals(row, message):
    with pytest.raises(ValueError, match=message):
        gift(gifts=[{"donee": "Max", **row}])


def test_gifts_need_a_709():
    with pytest.raises(ValueError, match="709"):
        resolve({"tax_year": 2025, "gifts": [{"donee": "A", "value": 1}], "facts": {}}, KB)


def estate(year, **facts):
    return resolve({"tax_year": year, "return": "706", "facts": facts}, KB)


def test_estate_tax_with_dsue_received():
    wp = estate(2026, estate_sch_a=8000000, estate_sch_b=12000000, estate_sch_j=100000, estate_debts=200000,
                estate_charitable=1000000, estate_adjusted_taxable_gifts=500000, estate_gift_tax_payable=0,
                estate_dsue_received=3000000)
    assert value(wp, "estate_line6") == Decimal("7625800") and value(wp, "estate_line9e") == Decimal("7145800")
    assert value(wp, "estate_net_tax") == 480000
    assert wp.calculation["values"]["estate_filing_required"] is True


def test_portability_dsue_amount():
    wp = estate(2025, estate_sch_b=3000000, estate_sch_e=2000000, estate_marital=2000000,
                estate_adjusted_taxable_gifts=1000000, estate_gift_tax_payable=0, estate_surviving_spouse=True)
    assert value(wp, "estate_net_tax") == 0 and value(wp, "estate_dsue_portable") == 9990000
    small = estate(2024, estate_sch_b=1000000, estate_surviving_spouse=True)
    assert value(small, "estate_dsue_portable") == 12610000   # capped at the basic exclusion less line 5


def test_item_18_limits_claims_to_the_property_subject_to_claims():
    wp = estate(2025, estate_sch_c=500000, estate_debts=300000, estate_claims_covered=False,
                estate_property_subject_to_claims=200000, estate_claims_paid=250000)
    assert value(wp, "estate_line3c") == 250000          # 500,000 less the greater of 200,000 and 250,000 paid


def test_estate_line_10_cap_and_guard():
    over = estate(2025, estate_sch_b=1000000, estate_credit_adjustment=7000)
    assert "estate_line12" in over.calculation["abstained"] or any(
        "6,000" in str(v) for v in over.calculation["abstained"].values())
    g = estate(2025, estate_sch_b=1000000, estate_other_situation=True)
    assert [x["rule"] for x in g.calculation["guards_fired"]] == ["fed.estate.guard.other"]


def test_gift_tax_needs_the_line_7_worksheet_only_with_gifts():
    wp = estate(2025, estate_sch_b=1000000, estate_adjusted_taxable_gifts=100000)
    assert "estate_gift_tax_payable" in wp.calculation["missing_facts"]
    assert not re.search("estate_gift_tax_payable", " ".join(estate(2025, estate_sch_b=1).calculation["missing_facts"]))


# TODO 13.23 part 2: the GST tax on outright direct skips (Form 709 Schedule D), hand-worked for 2025.
def test_direct_skip_with_the_exemption_allocated_automatically():
    # 2,000,000 to a grandchild; 13,000,000 of the 13,990,000 exemption used before, so 990,000 is available.
    # Net transfer 2,000,000 - 19,000 = 1,981,000; 990,000 allocated automatically (IRC 2632(b)(1)); column (d)
    # 990,000 / 1,981,000 = 0.500 (three places); inclusion ratio 0.500; rate 0.200; GST tax 396,200.
    wp = gift(gifts=[{"donee": "Grandchild", "value": 2000000, "direct_skip": True, "date": "2025-03-01"}],
              gst_exemption_used=13000000)
    d = wp.gift_schedule["schedule_d"]
    item = d["items"][0]
    assert (item["net_transfer"], item["exemption"], item["col_d"], item["tax"]) == (1981000, 990000, Decimal("0.5"), 396200)
    assert d["part2"]["line8"] == 0 and d["automatic"]
    # Schedule A line 11 = 1,981,000 + 396,200; Part II line 16-17: the GST tax (the gift tax is under the credit).
    assert value(wp, "gift_line1") == 2377200 and value(wp, "gift_line17") == 396200
    assert "irc-2632-b-1" in wp.gift_schedule["authorities"] and "Schedule D" in wp.to_markdown()


def test_split_direct_skips_in_date_order_with_an_election_out():
    # The spouse's February gift (the donor's half: 30,000) comes first and takes the 19,000 exclusion: net 11,000,
    # with the 5,000 of exemption left: 5,000 / 11,000 = 0.455, inclusion 0.545, rate 0.218, tax 2,398. The donor's
    # May gift (half of 100,000) has no exclusion left and elects out: inclusion 1, tax 50,000 x 40% = 20,000.
    wp = gift(split_gifts=True, gst_exemption_used=13985000,
              gifts=[{"donee": "GC", "value": 100000, "direct_skip": True, "date": "2025-05-01", "gst_election_out": True}],
              spouse_gifts=[{"donee": "GC", "value": 60000, "direct_skip": True, "date": "2025-02-01"}])
    first, second = wp.gift_schedule["schedule_d"]["items"]
    assert (first["made_by"], first["nontaxable"], first["net_transfer"], first["exemption"]) == ("spouse", 19000, 11000, 5000)
    assert (first["inclusion_ratio"], first["tax"]) == (Decimal("0.545"), Decimal("2398"))
    assert (second["nontaxable"], second["exemption"], second["tax"]) == (0, 0, 20000)
    assert wp.gift_schedule["facts"]["gift_gst_tax"] == 22398 and value(wp, "gift_line17") >= 22398


# Hand-worked for 2025 from the Instructions for Form 709 (Gifts Subject to Both Gift and GST Taxes): a nontaxable gift
# that is a direct skip to a trust is subject to the GST tax unless the two conditions of section 2642(c)(2) hold.
@pytest.mark.parametrize("qualifies, nontaxable, tax", [
    (False, 0, 7600),       # 19,000 present interest in trust; the exclusion is not a nontaxable portion: 40% of 19,000
    (True, 19000, 0),       # both conditions hold: the 19,000 is nontaxable, net transfer 0
])
def test_direct_skip_to_a_trust_with_a_present_interest(qualifies, nontaxable, tax):
    wp = gift(gst_exemption_used=0, gifts=[{"donee": "GC trust", "value": 19000, "direct_skip": True,
                                            "date": "2025-06-01", "in_trust": True, "trust_2642c2": qualifies,
                                            "gst_election_out": True}])
    item = wp.gift_schedule["schedule_d"]["items"][0]
    assert (item["nontaxable"], item["net_transfer"], item["tax"]) == (nontaxable, 19000 - nontaxable, tax)


def test_direct_skip_to_a_trust_that_is_a_skip_person():
    # Instructions for Form 709, Schedule A Part 2, Example 3: a trust whose only beneficiaries are skip persons is a
    # skip person; 100,000 of future interests (no exclusion) is all net transfer, covered by the GST exemption
    # allocated automatically (inclusion ratio 0, no GST tax).
    wp = gift(gst_exemption_used=0, gifts=[{"donee": "GC trust", "value": 100000, "direct_skip": True,
                                            "date": "2025-06-01", "in_trust": True, "future_interest": True}])
    item = wp.gift_schedule["schedule_d"]["items"][0]
    assert (item["nontaxable"], item["net_transfer"], item["exemption"], item["tax"]) == (0, 100000, 100000, 0)


@pytest.mark.parametrize("case, message", [
    ({"gifts": [{"donee": "GC", "value": 50000, "direct_skip": True, "date": "2025-01-05", "future_interest": True}],
      "gst_exemption_used": 0}, "transfer in trust"),
    ({"gifts": [{"donee": "GC trust", "value": 19000, "direct_skip": True, "date": "2025-01-05", "in_trust": True}],
      "gst_exemption_used": 0}, "trust_2642c2"),
    ({"gifts": [{"donee": "Child trust", "value": 19000, "in_trust": True}]}, "for a direct skip"),
    ({"gifts": [{"donee": "GC", "value": 50000, "direct_skip": True}], "gst_exemption_used": 0}, "needs its date"),
    ({"gifts": [{"donee": "GC", "value": 50000, "direct_skip": True, "date": "2025-01-05"}]}, "gst_exemption_used"),
    ({"gifts": [{"donee": "GC", "value": 50000, "direct_skip": True, "date": "2025-01-05"},
                {"donee": "GC", "value": 5000}], "gst_exemption_used": 0}, "direct skips and gifts that are not"),
    ({"gifts": [{"donee": "GC", "value": 50000, "direct_skip": True, "date": "2025-01-05", "gst_exemption": 40000}],
      "gst_exemption_used": 0}, "more than the net transfer"),
    ({"gifts": [{"donee": "GC", "value": 50000, "direct_skip": True, "date": "2025-01-05", "gst_exemption": 20000}],
      "gst_exemption_used": 13980000}, "more than the exemption available"),
    ({"gifts": [{"donee": "GC", "value": 50000, "gst_election_out": True}]}, "for a direct skip"),
    ({"gifts": [{"donee": "Child", "value": 50000}], "gst_exemption_used": 0}, "for a return with direct or indirect skips"),
    ({"gifts": [{"donee": "GC", "value": 50000, "direct_skip": True, "date": "2025-01-05"}], "gst_exemption_used": 0,
      "facts": {"gift_gst_tax": 100}}, "figured from the direct skips"),
])
def test_direct_skip_refusals(case, message):
    with pytest.raises(ValueError, match=message):
        gift(**case)


# TODO 13.23 part 4: indirect skips (Schedule A Part 3) and Schedule D Part 2 lines 5-6, hand-worked for 2025 from the
# Instructions for Form 709 (Part 2, line 5: "allocated to indirect skips to the extent necessary to make the inclusion
# ratio zero"; line 6: exemption applied to Part 3 transfers and Notices of Allocation).
def test_indirect_skip_takes_the_unused_exemption_automatically():
    wp = gift(gst_exemption_used=13500000,
              gifts=[{"donee": "Dynasty trust", "value": 1000000, "future_interest": True, "indirect_skip": True,
                      "date": "2025-04-01"}])
    d = wp.gift_schedule["schedule_d"]
    assert d["items"] == [] and d["indirect_skips"][0]["exemption"] == 490000
    assert (d["part2"]["line5"], d["part2"]["line6"], d["part2"]["line8"]) == (490000, 0, 0)
    assert wp.gift_schedule["facts"].get("gift_gst_tax", 0) == 0


def test_indirect_skip_election_out_and_stated_allocations():
    wp = gift(gst_exemption_used=0, gst_late_allocations=50000,
              gifts=[{"donee": "Trust A", "value": 300000, "future_interest": True, "indirect_skip": True,
                      "date": "2025-02-01", "gst_exemption": 200000},
                     {"donee": "Trust B", "value": 100000, "future_interest": True, "indirect_skip": True,
                      "date": "2025-03-01", "gst_election_out": True}])
    p2 = wp.gift_schedule["schedule_d"]["part2"]
    assert (p2["line5"], p2["line6"], p2["line7"], p2["line8"]) == (0, 250000, 250000, 13990000 - 250000)


def test_indirect_and_direct_skips_share_the_exemption_in_date_order():
    # 60,000 of exemption left: the January indirect skip of 50,000 takes 50,000; the March direct skip (net transfer
    # 100,000 - 19,000 = 81,000) gets the 10,000 left.
    wp = gift(gst_exemption_used=13930000,
              gifts=[{"donee": "GC", "value": 100000, "direct_skip": True, "date": "2025-03-01"},
                     {"donee": "Trust", "value": 50000, "future_interest": True, "indirect_skip": True,
                      "date": "2025-01-15"}])
    d = wp.gift_schedule["schedule_d"]
    assert d["indirect_skips"][0]["exemption"] == 50000 and d["items"][0]["exemption"] == 10000
    assert (d["part2"]["line4"], d["part2"]["line5"], d["part2"]["line8"]) == (10000, 50000, 0)


# TODO 13.23 part 5: a section 529 5-year election on a direct skip, hand-worked for 2025 from the Instructions for
# Form 709, Line B (the Pat example's figures, for a skip person): 100,000 contributed, 95,000 elected; this year's
# gift is 5,000 + 19,000 = 24,000, a direct skip whose nontaxable portion is the 19,000 exclusion (net transfer 5,000).
@pytest.mark.parametrize("extra, exemption, tax", [
    ({}, 5000, 0),                              # the automatic allocation covers the 5,000
    ({"gst_election_out": True}, 0, 2000),      # elected out: 40% of 5,000
])
def test_qtp_election_on_a_direct_skip(extra, exemption, tax):
    wp = gift(gst_exemption_used=0, gifts=[{"donee": "Grandchild", "value": 100000, "qtp_election": 95000,
                                            "direct_skip": True, "date": "2025-08-01", **extra}])
    item = wp.gift_schedule["schedule_d"]["items"][0]
    assert (item["value"], item["nontaxable"], item["net_transfer"], item["exemption"], item["tax"]) == (
        24000, 19000, 5000, exemption, tax)
    assert wp.gift_schedule["qtp_elections"][0]["qtp_later_years"] == 19000


# TODO 13.23 part 6: the Worksheet for Schedule B, Column (c), from the Instructions for Form 709 (2025) Examples 1-4.
@pytest.mark.parametrize("periods, credit, taxable", [
    ([{"period": "2004", "taxable_gifts": 800000}, {"period": "2007", "taxable_gifts": 300000},
      {"period": "2009", "taxable_gifts": 200000}], 345800, 1300000),                                   # Example 1
    ([{"period": "pre-1977", "taxable_gifts": 200000}, {"period": "1987", "taxable_gifts": 600000},
      {"period": "1999", "taxable_gifts": 200000}, {"period": "2002", "taxable_gifts": 100}], 211340, 1000100),  # Ex 2
    ([{"period": "2011", "taxable_gifts": 10000000, "dsue_restored": 4000000}], 3545800, 10000000),         # Example 3
    ([{"period": "2002", "taxable_gifts": 4000000},
      {"period": "2011", "taxable_gifts": 4000000, "dsue_restored": 4000000}], 1945800, 8000000),           # Example 4
])
def test_worksheet_for_schedule_b_column_c(periods, credit, taxable):
    wp = gift(prior_periods=periods, gifts=[{"donee": "A", "value": 19000}])
    b = wp.gift_schedule["schedule_b"]
    assert b["facts"] == {"gift_prior_credit": credit, "gift_prior_taxable_gifts": taxable}
    assert value(wp, "gift_line3") == taxable   # Part II line 3: line 1 (0) plus Schedule B line 3
    assert value(wp, "gift_credit_remaining") == 5541800 - credit   # line 7 (credit on 13,990,000) less line 8


def test_worksheet_rows_match_example_4():
    b = gift(prior_periods=[{"period": "2011", "taxable_gifts": 4000000, "dsue_restored": 4000000},
                            {"period": "2002", "taxable_gifts": 4000000}],
             gifts=[{"donee": "A", "value": 19000}]).gift_schedule["schedule_b"]
    row = b["rows"][1]   # sorted: 2002 first
    assert [row[c] for c in "BCDEFGHIJKLMN"] == [4000000, 4000000, 8000000, 1545800, 3145800, 1600000, 4000000,
                                                5000000, 9000000, 3545800, 345800, 3200000, 1600000]


def test_exclusion_table_credits_are_the_tax_on_each_exclusion():
    sched = KB.registry.rules["fed.gift.form_709"].params["gift_rate_schedule"].by_year[2026]
    table = KB.registry.rules["fed.gift.form_709"].params["prior_exclusion_table"].by_year[2026]
    assert table[-1] == {"first": 2026, "last": 2026, "exclusion": 15000000, "credit": 5945800}
    assert all(round(bracket_tax(Decimal(t["exclusion"]), sched)) == t["credit"] for t in table)


def test_worksheet_uses_the_1977_half_year_credit_and_the_late_1976_exemption():
    # 1977 Q3: exclusion 120,667, credit 30,000 less 20% of a 10,000 late-1976 specific exemption = 28,000.
    b = gift(prior_periods=[{"period": "pre-1977", "taxable_gifts": 400000, "specific_exemption": 30000,
                             "late_1976_specific_exemption": 10000},
                            {"period": "1977-Q3", "taxable_gifts": 200000}],
             gifts=[{"donee": "A", "value": 19000}]).gift_schedule["schedule_b"]
    assert (b["rows"][1]["K"], b["rows"][1]["N"]) == (28000, 28000)


@pytest.mark.parametrize("periods, facts, message", [
    ([{"period": "2004", "taxable_gifts": 500000}], {}, "500,000 or less"),
    ([{"period": "1977", "taxable_gifts": 600000}], {}, "its quarter"),
    ([{"period": "1990-Q2", "taxable_gifts": 600000}], {}, "1977-1981"),
    ([{"period": "2009", "taxable_gifts": 600000, "dsue_restored": 1}], {}, "after 2010"),
    ([{"period": "2025", "taxable_gifts": 600000}], {}, "not after 2024"),
    ([{"period": "2004", "taxable_gifts": 600000}], {"gift_prior_credit": 1}, "leave them out"),
    ([{"period": "pre-1977", "taxable_gifts": 600000, "specific_exemption": 40000}], {}, "line 2"),
    ([{"period": "2004", "taxable_gifts": 600000}, {"period": "2004", "taxable_gifts": 1}], {}, "twice"),
])
def test_worksheet_refusals(periods, facts, message):
    with pytest.raises(ValueError, match=message):
        gift(prior_periods=periods, facts=facts, gifts=[{"donee": "A", "value": 19000}])


# TODO 13.23 part 7: the Form 706 Line 4 and Line 7 Worksheets, hand-worked for a 2025 death from the Instructions for
# Form 706 (rows (b)-(o); Part B lines 1-5).
def estate_case(year=2025, **case):
    facts = {"estate_sch_a": 8000000, "estate_sch_b": 12000000, "estate_debts": 200000, "estate_charitable": 1000000}
    return resolve({"tax_year": year, "return": "706", "facts": facts, **case}, KB)


def test_line_7_worksheet_gift_tax_payable_at_date_of_death_rates():
    # 2004: tax 267,800, all covered by the credit (o = 0). 2007: tax 118,000, credit 345,800 - 267,800 = 78,000,
    # o = 40,000. Line 4: 1,100,000 less the 300,000 included in the gross estate.
    wp = estate_case(lifetime_gifts=[{"period": "2004", "taxable_gifts": 800000},
                                     {"period": "2007", "taxable_gifts": 300000, "in_gross_estate": 300000}])
    w = wp.gift_schedule["estate_worksheets"]
    assert [r["O"] for r in w["rows"]] == [0, 40000]
    assert w["facts"] == {"estate_adjusted_taxable_gifts": 800000, "estate_gift_tax_payable": 40000,
                          "estate_gifts_tax_paid_value": 100000}
    # 2007: p = 385,800 - 40,000 = 345,800, q = 1,000,000 (Taxable Gift Amount Table), r = 1,100,000 - q.
    assert [(r["P"], r["Q"], r["R"]) for r in w["rows"]] == [(267800, 800000, 0), (345800, 1000000, 100000)]


def test_line_7_worksheet_with_pre_1977_gifts_and_split_gift_adjustments():
    # Pre-1977 200,000 (no tax counted); 1987 600,000: g 213,000, n 192,800, o 20,200; 1999 200,000: g 78,000,
    # m 211,300 - 192,800 = 18,500, o 59,500; 2002 100: g 40, n 40, o 0. Part B line 1 79,700, less 10,000 paid on
    # special-treatment gifts, plus 5,000 the spouse paid: line 5 74,700.
    w = estate_case(lifetime_gifts=[
        {"period": "pre-1977", "taxable_gifts": 200000},
        {"period": "1987", "taxable_gifts": 600000, "special_treatment": 50000, "special_treatment_tax_paid": 10000},
        {"period": "1999", "taxable_gifts": 200000, "in_gross_estate": 20000, "spouse_tax_paid": 5000},
        {"period": "2002", "taxable_gifts": 100}]).gift_schedule["estate_worksheets"]
    assert [r.get("O") for r in w["rows"]] == [None, 20200, 59500, 0]
    assert (w["part_b"]["line1"], w["part_b"]["line3"], w["part_b"]["line5"]) == (79700, 69700, 74700)
    assert (w["line4"]["line1"], w["line4"]["line4"], w["line4"]["line5"]) == (800100, 70000, 730100)
    # Row (q): 1987 p 247,600 -> 500,000 + 91,800 / 37% = 748,108.11, r 51,891.89; 1999 p 286,300 ->
    # 750,000 + 38,000 / 39% = 847,435.90, r 152,564.10. Part B line 6 204,455.99.
    assert [r.get("R") for r in w["rows"]] == [None, Decimal("51891.89"), Decimal("152564.10"), 0]
    assert w["part_b"]["line6"] == Decimal("204455.99")


def test_taxable_gift_amount_table_reads_table_a_backward():
    from irontax.gifts import _taxable_gift_amount
    rates = KB.registry.rules["fed.estate.form_706"].params["estate_rate_schedule"].by_year[2025]
    # The table's columns A and C (Instructions for Form 706): 1,800 -> 10,000 ... 345,800 -> 1,000,000.
    pairs = [(0, 0), (1800, 10000), (3800, 20000), (8200, 40000), (13000, 60000), (18200, 80000), (23800, 100000),
             (38800, 150000), (70800, 250000), (155800, 500000), (248300, 750000), (345800, 1000000)]
    assert all(_taxable_gift_amount(Decimal(a), rates) == c for a, c in pairs)
    assert _taxable_gift_amount(Decimal(385800), rates) == 1100000


def test_line_7_worksheet_feeds_part_ii():
    wp = estate_case(lifetime_gifts=[{"period": "2004", "taxable_gifts": 800000},
                                     {"period": "2007", "taxable_gifts": 300000}])
    ref = resolve({"tax_year": 2025, "return": "706", "facts": {
        "estate_sch_a": 8000000, "estate_sch_b": 12000000, "estate_debts": 200000, "estate_charitable": 1000000,
        "estate_adjusted_taxable_gifts": 1100000, "estate_gift_tax_payable": 40000}}, KB)
    assert value(wp, "estate_line9e") == value(ref, "estate_line9e")
    assert wp.calculation["values"] == ref.calculation["values"]


@pytest.mark.parametrize("gifts_, facts, message", [
    ([{"period": "2007", "taxable_gifts": 300000, "in_gross_estate": 400000}], {}, "parts of its taxable_gifts"),
    ([{"period": "pre-1977", "taxable_gifts": 1, "in_gross_estate": 1}], {}, "pre-1977 row"),
    ([{"period": "2026", "taxable_gifts": 1}], {}, "not after 2025"),
    ([{"period": "2007", "taxable_gifts": 1}], {"estate_gift_tax_payable": 0}, "leave them out"),
])
def test_line_7_worksheet_refusals(gifts_, facts, message):
    with pytest.raises(ValueError, match=message):
        resolve({"tax_year": 2025, "return": "706", "lifetime_gifts": gifts_,
                 "facts": {"estate_sch_a": 1, **facts}}, KB)


# TODO 13.23 part 9: Schedule R (Form 706), hand-worked from its lines: Part II tax = line 8 / 3.5, Part III tax = 40%
# of line 8, Part I reconciliation against the GST exemption.
SCHED_R = {"estate_sch_a": 8000000, "estate_sch_b": 12000000, "estate_debts": 200000, "estate_charitable": 1000000}


def test_schedule_r_direct_skips_at_death():
    # Part II: 1,000,000 less 300,000 allocated = 700,000 / 3.5 = 200,000 (40% of 700,000 - 200,000).
    # Part III: 100,000 at 40% = 40,000. Part I: 13,690,000 + 300,000 = 13,990,000 allocated; line 8 = 0.
    facts = {**SCHED_R, "estate_sr_p2_value": 1000000, "estate_sr_p2_exemption": 300000, "estate_sr_p3_value": 100000,
             "estate_sr_decedent_allocated": 13690000}
    wp = resolve({"tax_year": 2025, "return": "706", "facts": facts}, KB)
    assert value(wp, "estate_sr_p2_line9") == 200000 and value(wp, "estate_sr_p3_line9") == 40000
    assert value(wp, "estate_gst_tax") == 240000 and value(wp, "estate_sr_line8") == 0
    assert value(wp, "estate_total_transfer_taxes") == value(wp, "estate_net_tax") + 240000


def test_schedule_r_2024_uses_the_2024_exemption():
    facts = {**SCHED_R, "estate_sr_p3_value": 500000, "estate_sr_p3_exemption": 400000,
             "estate_sr_decedent_allocated": 13210000}
    wp = resolve({"tax_year": 2024, "return": "706", "facts": facts}, KB)
    assert value(wp, "estate_sr_p3_line9") == 40000 and value(wp, "estate_sr_line8") == 0


@pytest.mark.parametrize("facts, message", [
    ({"estate_sr_p2_value": 100, "estate_sr_p2_exemption": 200}, "may not be more than line 6"),
    ({"estate_sr_p2_value": 1000000, "estate_sr_p3_value": 100000, "estate_sr_decedent_allocated": 13490000},
     "chapter 11 value"),
    ({"estate_sr_decedent_allocated": 14000000}, "more than the maximum allowable"),
    ({"estate_sr_p3_value": 100, "estate_sr_p3_charges": 200}, "more than the estate tax value"),
])
def test_schedule_r_refusals(facts, message):
    wp = resolve({"tax_year": 2025, "return": "706", "facts": {**SCHED_R, **facts}}, KB)
    assert any(message in str(a) for a in wp.calculation.get("abstained", [])) or message in repr(wp.to_dict())


# TODO 13.23 part 11: unused GST exemption deemed allocated to direct skips at death (section 2632(e); Instructions for
# Form 706, Schedule R line 9), 2025 exemption 13,990,000.
@pytest.mark.parametrize("facts, tax", [
    ({"estate_sr_p2_value": 1000000}, 0),                                      # 13,990,000 unused covers it all
    ({"estate_sr_p2_value": 1000000, "estate_sr_decedent_allocated": 13490000}, Decimal("142857.14")),  # 500,000 / 3.5
    ({"estate_sr_p3_value": 1000000, "estate_sr_decedent_allocated": 13690000}, 280000),  # 40% x (1,000,000 - 300,000)
    ({"estate_sr_p2_value": 1000000, "estate_sr_p3_value": 100000, "estate_sr_decedent_allocated": 12000000}, 0),
])
def test_schedule_r_deemed_allocation(facts, tax):
    wp = resolve({"tax_year": 2025, "return": "706", "facts": {**SCHED_R, **facts}}, KB)
    assert value(wp, "estate_gst_tax") == tax


# TODO 13.23 part 10: Schedule R-1 (Form 706), hand-worked from its lines (line 9 = line 8 / 3.5).
def test_schedule_r1_trustee_tax_and_the_exemption_it_uses():
    # 750,000 less 50,000 of charges = 700,000; 350,000 allocated; 350,000 / 3.5 = 100,000 owed by the trustee.
    # Part I: 13,640,000 + 350,000 = 13,990,000, nothing left, so no deemed-allocation refusal.
    wp = resolve({"tax_year": 2025, "return": "706", "facts": {**SCHED_R, "estate_sr_decedent_allocated": 13640000},
                  "schedule_r1": [{"trust": "Family trust", "value": 750000, "charges": 50000, "exemption": 350000}]}, KB)
    row = wp.gift_schedule["schedule_r1"]["rows"][0]
    assert (row["line6"], row["line8"], row["tax"]) == (700000, 350000, 100000)
    assert value(wp, "estate_sr_line7") == 13990000 and value(wp, "estate_gst_tax") == 0


def test_schedule_r1_with_exemption_left_is_refused():
    wp = resolve({"tax_year": 2025, "return": "706", "facts": dict(SCHED_R),
                  "schedule_r1": [{"trust": "T", "value": 700000}]}, KB)
    assert "Schedule R-1 line 7" in str(wp.calculation.get("abstained", {}).get("estate_gst_tax"))


@pytest.mark.parametrize("trust, message", [
    ({"trust": "T", "value": 100, "bears_tax": False}, "will not bear"),
    ({"trust": "T", "value": 100, "exemption": 200}, "may not be more than line 6"),
    ({"trust": "T", "value": 100, "rate": 1}, "unknown keys"),
])
def test_schedule_r1_refusals(trust, message):
    with pytest.raises(ValueError, match=message):
        resolve({"tax_year": 2024, "return": "706", "facts": dict(SCHED_R), "schedule_r1": [trust]}, KB)
