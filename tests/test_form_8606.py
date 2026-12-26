"""Form 8606: nondeductible IRA basis, Roth IRA conversions and nonqualified Roth IRA distributions."""
import pytest

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase

BASIS = {"filing_status": "single", "wages": 50000, "ira_distributions": 10000, "ira_basis_form_8606": True,
         "f8606_line2": 20000, "f8606_line6": 190000, "f8606_line7": 10000}
T = ["retirement_taxable", "form_8606_line14", "form_8606_line23"]


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def values(kb, facts, year=2025):
    return evaluate(kb.registry, year, facts, T).values


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_basis_is_prorated(kb, year):
    v = values(kb, BASIS, year)
    assert (v["retirement_taxable"], v["form_8606_line14"]) == (9000, 19000)


def test_line10_rounds_to_three_places_and_caps_at_one(kb):
    # 20,000 / 30,000 = 0.6667 -> 0.667; line 12 = 6,670; taxable 3,330
    v = values(kb, {**BASIS, "f8606_line6": 20000})
    assert v["retirement_taxable"] == 10000 - 6670 and v["form_8606_line14"] == 20000 - 6670
    v = values(kb, {**BASIS, "f8606_line6": 0, "f8606_line2": 50000})  # basis more than the IRAs: line 10 is 1.000
    assert v["retirement_taxable"] == 0 and v["form_8606_line14"] == 40000


def test_contributions_made_next_year_are_left_out_of_the_proration(kb):
    v = values(kb, {**BASIS, "f8606_line1": 7000, "f8606_line4": 7000})
    assert v["retirement_taxable"] == 9000 and v["form_8606_line14"] == 27000 - 1000


def test_conversion_and_distribution_share_the_basis(kb):
    f = {**BASIS, "ira_distributions": 30000, "f8606_line8": 20000, "f8606_line6": 170000}
    v = values(kb, f)  # line 9 = 200,000; line 10 = 0.100; nontaxable 1,000 + 2,000
    assert v["retirement_taxable"] == 9000 + 18000 and v["form_8606_line14"] == 17000


def test_roth_distribution_ordering(kb):
    f = {"filing_status": "single", "wages": 50000, "ira_distributions": 30000, "ira_basis_form_8606": True,
         "f8606_line2": 0, "f8606_line7": 0, "f8606_line19": 30000, "f8606_line20": 5000}
    r = evaluate(kb.registry, 2026, f, T)
    assert r.missing == ["f8606_line22"]
    v = values(kb, {**f, "f8606_line22": 30000}, 2026)  # line 21 25,000 is all basis: line 24 is not asked
    assert (v["retirement_taxable"], v["form_8606_line23"]) == (0, 0)
    r = evaluate(kb.registry, 2026, {**f, "f8606_line20": 12000, "f8606_line22": 0}, T)
    assert "10,000" in str(r.abstained["retirement_taxable"])


def test_contributions_only_carry_the_basis(kb):
    r = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 90000, "ira_basis_form_8606": True,
                                     "f8606_line1": 7000, "f8606_line2": 3000}, T)
    assert not r.missing and r.values["form_8606_line14"] == 10000 and r.values["retirement_taxable"] == 0


@pytest.mark.parametrize("extra, phrase", [
    ({"f8606_more_than_one": True}, "More than one Form 8606"),
    ({"f8606_special_items": True}, "disaster"),
    ({"ira_distributions": 5000}, "more than the IRA distributions"),
    ({"ira_contributions_you": 7000, "ira_covered_you": True, "ira_age_50_you": False}, "Pub. 590-B"),
])
def test_abstentions(kb, extra, phrase):
    r = evaluate(kb.registry, 2025, {**BASIS, **extra}, ["retirement_taxable"])
    assert phrase in str(r.abstained["retirement_taxable"])


def test_uncovered_contributor_needs_no_special_computation(kb):
    f = {**BASIS, "wages": 90000, "ira_contributions_you": 7000, "ira_covered_you": False, "ira_age_50_you": False}
    assert values(kb, f)["retirement_taxable"] == 9000
