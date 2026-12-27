"""International (TODO 13.13 part 1): the foreign tax credit (Form 1116) and the FBAR and Form 8938 thresholds."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def run(year=2025, **facts):
    return resolve({"tax_year": year, "facts": {"filing_status": "single", **facts}}, KB)


def value(wp, name):
    c = {x.name: x for x in wp.conclusions}.get(name)
    v = c.value if c else wp.calculation["values"][name]
    return v if isinstance(v, (bool, str)) else Decimal(str(v))


WAGES = {"wages": 100000, "has_foreign_taxes": True, "ftc_general_income": 20000, "ftc_general_gross_foreign": 20000,
         "ftc_general_taxes": 5000, "ftc_gross_income_all": 100000}


def test_general_category_limitation():
    wp = run(**WAGES)
    v = wp.calculation["values"]
    # line 3a is the standard deduction; 3f = 0.2; line 7 = 20,000 - 0.2 x standard deduction
    std = Decimal(str(v["deduction"]))
    assert Decimal(str(v["ftc_general_line7"])) == 20000 - (std * Decimal("0.2")).quantize(Decimal("0.01"))
    limit = (Decimal(str(v["ftc_line20"])) * Decimal(str(v["ftc_general_line7"])) / Decimal(str(v["ftc_line18"]))).quantize(Decimal("0.01"))
    assert value(wp, "ftc_credit") == min(Decimal(5000), limit)
    assert value(wp, "ftc_general_unused") == 5000 - value(wp, "ftc_credit")


def test_credit_reduces_total_tax():
    base = run(wages=100000)
    wp = run(**WAGES)
    assert "ftc_credit" not in base.calculation["values"]
    assert value(base, "total_tax") - value(wp, "total_tax") == value(wp, "ftc_credit") > 0


def test_small_credit_is_not_limited():
    wp = run(**{**WAGES, "ftc_general_taxes": 500})
    assert value(wp, "ftc_credit") == 500 and value(wp, "ftc_general_unused") == 0


def test_election_without_form_1116():
    wp = run(wages=60000, has_foreign_taxes=True, ftc_election=True, ftc_passive_taxes=250)
    assert value(wp, "ftc_credit") == 250
    over = run(wages=60000, has_foreign_taxes=True, ftc_election=True, ftc_passive_taxes=350)
    assert "ftc_credit" in over.calculation["abstained"]
    joint = run(filing_status="mfj", wages=60000, has_foreign_taxes=True, ftc_election=True, ftc_passive_taxes=550)
    assert value(joint, "ftc_credit") == 550


@pytest.mark.parametrize("facts", [
    {"foreign_tax_credit": 100},
    {"ftc_general_losses": 50000},
    {"ftc_general_qdcg": 25000},
])
def test_refusals(facts):
    wp = run(**{**WAGES, **facts})
    assert "ftc_credit" in wp.calculation["abstained"] or "ftc_line35" in wp.calculation["abstained"]


def test_guard():
    wp = run(**WAGES, ftc_other_situation=True)
    assert "fed.ind.guard.foreign_tax_other" in [g["rule"] for g in wp.calculation["guards_fired"]]


@pytest.mark.parametrize("year, facts, fbar, f8938", [
    (2024, {"foreign_accounts_max_aggregate": 10000, "f8938_value_year_end": 50000, "f8938_value_max": 75000}, False, False),
    (2025, {"foreign_accounts_max_aggregate": 10001, "f8938_value_year_end": 50001, "f8938_value_max": 60000}, True, True),
    (2026, {"filing_status": "mfj", "foreign_accounts_max_aggregate": 20000, "f8938_value_year_end": 90000, "f8938_value_max": 150001}, True, True),
    (2026, {"filing_status": "mfj", "f8938_lives_abroad": True, "foreign_accounts_max_aggregate": 0, "f8938_value_year_end": 390000, "f8938_value_max": 590000}, False, False),
])
def test_foreign_reporting(year, facts, fbar, f8938):
    wp = run(year=year, wages=50000, **facts)
    assert value(wp, "fbar_required") is fbar and value(wp, "form_8938_required") is f8938
