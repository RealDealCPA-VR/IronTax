"""Schedule B (Form 1116): the foreign tax carryover by year and the carryover to next year (TODO 13.21)."""
import pytest

from irontax import carryforward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


# 2025, single: general category limitation 13,455 x 0.2 = 2,691 (Form 1116 line 21).
BASE = {"filing_status": "single", "wages": 100000, "has_foreign_taxes": True, "ftc_general_income": 20000,
        "ftc_general_gross_foreign": 20000, "ftc_gross_income_all": 100000}


def case(**facts):
    return {"tax_year": 2025, "facts": {**BASE, **facts}}


def values(wp, *names):
    v = wp.calculation["values"]
    return tuple(v.get(n) for n in names)


def test_excess_limitation_uses_the_oldest_carryover_first(kb):
    # Excess limitation 2,691 - 1,000 = 1,691: 400 (10 years) + 900 (7 years) + 391 of 600 (last year); 209 left.
    c = case(ftc_general_taxes=1000, ftc_general_carryover=1900, ftc_general_carryover_10yr=400,
             ftc_general_carryover_7yr=900, ftc_general_carryover_1yr=600)
    wp = resolve(c, kb)
    assert values(wp, "ftc_credit", "ftc_general_carryover_expired", "ftc_general_carryover_next_year") == (2691, 0, 209)
    facts = carryforward.roll_forward(c, kb)["next_year"]["facts"]
    assert {k: v for k, v in facts.items() if k.startswith("ftc_")} == {"ftc_general_carryover_2yr": 209,
                                                                        "ftc_general_carryover": 209}


def test_excess_taxes_age_the_carryover_and_the_ten_year_old_part_expires(kb):
    c = case(ftc_general_taxes=5000, ftc_general_carryover=800, ftc_general_carryover_10yr=300, ftc_general_carryover_4yr=500)
    wp = resolve(c, kb)
    assert values(wp, "ftc_credit", "ftc_general_carryover_expired", "ftc_general_carryover_next_year") == (2691, 300, 2809)
    facts = carryforward.roll_forward(c, kb)["next_year"]["facts"]
    assert (facts["ftc_general_carryover_5yr"], facts["ftc_general_carryover_1yr"], facts["ftc_general_carryover"]) == (500, 2309, 2809)
    back = resolve(case(ftc_general_taxes=5000, ftc_general_carryback=1000), kb)
    assert values(back, "ftc_general_carryover_next_year") == (1309,)


def test_no_carryover_without_foreign_taxes_or_with_the_election(kb):
    assert values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000}}, kb),
                  "ftc_general_carryover_next_year") == (None,)
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "has_foreign_taxes": True,
                                              "ftc_election": True, "ftc_passive_taxes": 250}}, kb)
    assert values(wp, "ftc_credit", "ftc_passive_carryover_next_year") == (250, 0)


@pytest.mark.parametrize("facts", [
    {"ftc_general_carryover": 800},                                     # total only: the year columns are needed
    {"ftc_general_carryover": 800, "ftc_general_carryover_3yr": 700},   # the columns do not add up to line 10
])
def test_carryover_not_given_by_year_is_refused_by_name(kb, facts):
    wp = resolve(case(ftc_general_taxes=1000, **facts), kb)
    assert values(wp, "ftc_credit") == (1800,)
    assert "by year" in str(wp.calculation["abstained"].get("ftc_general_carryover_next_year"))


def test_carryback_over_the_unused_tax_is_refused(kb):
    wp = resolve(case(ftc_general_taxes=3000, ftc_general_carryback=500), kb)
    assert "carryback" in str(wp.calculation["abstained"].get("ftc_general_carryover_next_year"))
