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
