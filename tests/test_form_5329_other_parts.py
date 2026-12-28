"""Form 5329 Parts II-VIII: the 10% tax on education and ABLE distributions and the 6% taxes on excess contributions."""
from decimal import Decimal

import pytest

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase

BASE = {"filing_status": "single", "wages": 50000}


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def tax(kb, facts, year=2025):
    return evaluate(kb.registry, year, {**BASE, **facts}, ["retirement_additional_tax"]).values["retirement_additional_tax"]


# (part, lines: prior, under-max, distributions..., current, value input)
PARTS = [
    ("part3", 9, 10, [11, 12], 15, "trad"),
    ("part4", 18, 19, [20], 23, "roth"),
    ("part5", 26, 27, [28], 31, "coverdell"),
    ("part6", 34, 35, [36], 39, "archer"),
    ("part7", 42, 43, [44], 47, "hsa"),
]


@pytest.mark.parametrize("part, prior, under, dists, current, value", PARTS)
@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_excess_contribution_parts(kb, part, prior, under, dists, current, value, year):
    f = {f"f5329_{part}": True, f"f5329_line{prior}": 5000, f"f5329_line{under}": 1000,
         f"f5329_line{current}": 2000, f"f5329_{value}_value": 100000}
    for d in dists:
        f[f"f5329_line{d}"] = 500
    carried = 5000 - (1000 + 500 * len(dists))
    assert tax(kb, f, year) == Decimal("0.06") * (carried + 2000)
    # the year-end value caps the base; prior excess fully absorbed leaves only the current year's
    assert tax(kb, {**f, f"f5329_{value}_value": 1000}, year) == 60
    assert tax(kb, {**f, f"f5329_line{under}": 9000}, year) == 120


def test_part2_and_part8(kb):
    assert tax(kb, {"f5329_part2": True, "f5329_line5": 4000, "f5329_line6": 1000}) == 300
    assert tax(kb, {"f5329_part8": True, "f5329_line50": 3000, "f5329_able_value": 2500}) == 150


def test_asks_only_what_the_part_needs(kb):
    r = evaluate(kb.registry, 2025, {**BASE, "f5329_part4": True}, ["total_tax"])
    assert r.missing == ["f5329_line23", "f5329_roth_value"]
    assert evaluate(kb.registry, 2025, BASE, ["total_tax"]).missing == []


def test_form_2210_counts_only_the_distribution_tax(kb):
    # Form 2210 line 2 takes Schedule 2 line 8 "additional tax on distributions only": Part II, not Part III
    f = {**BASE, "prior_year_tax_2210": 1, "prior_year_agi_over_150k": False}

    def line4(extra):
        r = evaluate(kb.registry, 2025, {**f, **extra}, ["f2210_may_owe"])
        return {e["step"]: e["result"] for e in r.to_dict()["trace"]}["f2210_line4"]
    plain = line4({})
    assert line4({"f5329_part2": True, "f5329_line5": 4000}) == plain + 400
    assert line4({"f5329_part3": True, "f5329_line15": 1000, "f5329_trad_value": 50000}) == plain


def test_schedule_3a_keeps_the_excess_contribution_tax_payable(kb):
    f = {"filing_status": "hoh", "wages": 25000, "qualifying_children_under_17": 2, "taxpayer_valid_ssn": True,
         "eic_qualifying_children": 2, "eic_valid_ssn": True, "eic_qualifying_child_of_another": False,
         "federal_public_benefit_eligible": False, "f5329_part3": True, "f5329_line15": 1000, "f5329_trad_value": 50000}
    v = evaluate(kb.registry, 2026, f, ["line_32b", "amount_owed"]).values
    assert (v["line_32b"], v["amount_owed"]) == (7077 + 3375, 60)  # Schedule 2 line 18 is in line 4, not offset


def test_trump_account_parts_x_and_xi_from_2026(kb):
    f = {"trump_account_excess": True, "f5329_line57": 2000, "f5329_line59": 500, "f5329_trump_value": 10000}
    assert tax(kb, f, 2026) == 90                      # 6% of (0 + 2,000 - 500)
    assert tax(kb, {**f, "f5329_trump_value": 1000}, 2026) == 60  # final 2026 form: 6% of the smaller of 1,500 or 1,000
    assert tax(kb, {"f5329_line62": 120}, 2026) == 120  # Part XI: 100% of the distributed earnings
    assert tax(kb, {**f, "f5329_line62": 120}, 2025) == 0  # no Trump accounts before 2026
    r = evaluate(kb.registry, 2026, {**BASE, "f5329_line62": 120, "prior_year_tax_2210": 1,
                                     "prior_year_agi_over_150k": False}, ["f2210_may_owe"])
    assert "Part XI" in str(r.abstained["f2210_may_owe"])
