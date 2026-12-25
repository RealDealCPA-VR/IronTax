"""Earned income credit (TY2024): the table method, the eligibility steps and the combat pay election.

Expected amounts are read from the 2024 EIC Table (irs-i1040gi-2024-raw); the full table is checked
cell by cell in the benchmark (eic_table_accuracy).
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate
from irontax.errors import Missing
from irontax.expr import compile_expr, eic_table
from irontax.planner import plan

ONE = ({"credit": Decimal("0.34"), "phaseout": Decimal("0.1598")},
       {"earned_income_amount": 12390, "maximum_credit": 4213},
       {"threshold": 22720, "completed": 49084})
OK = {"eic_valid_ssn": True, "eic_qualifying_child_of_another": False}


def credit(kb, **facts):
    r = evaluate(kb.registry, 2024, facts, ["earned_income_credit"])
    return r.values.get("earned_income_credit"), r.unresolved.get("earned_income_credit"), r.abstained


def test_every_reports_all_missing_facts_at_once():
    expr = compile_expr("every(a, b, c)")

    def resolve(name):
        if name == "b":
            return True
        raise Missing({name})
    with pytest.raises(Missing) as exc:
        expr.evaluate(resolve)
    assert exc.value.names == {"a", "c"}


def test_eic_table_rows():
    assert eic_table(Decimal("0.99"), *ONE) == 0
    assert eic_table(Decimal(1), *ONE) == 9                 # $1-$50 row valued at $25: 34% x 25 = 8.50
    assert eic_table(Decimal(12350), *ONE) == 4213          # row straddles the earned income amount
    assert eic_table(Decimal(22700), *ONE) == 4213          # row straddles the threshold phaseout amount
    assert eic_table(Decimal(26000), *ONE) == 3685          # printed row 26,000-26,050
    assert eic_table(Decimal(49050), *ONE) == 3             # footnote: at least 49,050 but less than 49,084
    assert eic_table(Decimal(49084), *ONE) == 0


def test_no_questions_when_income_is_past_the_phaseout(kb):
    assert credit(kb, filing_status="single", wages=60000) == (0, None, {})


def test_joint_filers_without_children_skip_the_dependent_question(kb):
    value, missing, _ = credit(kb, filing_status="mfj", wages=12000, can_be_claimed_as_dependent=True,
                               eic_age_25_to_64=True, eic_main_home_us=True, eic_valid_ssn=True)
    assert value == 632 and missing is None


def test_dependent_without_children_gets_no_credit(kb):
    value, _, _ = credit(kb, filing_status="single", wages=9000, can_be_claimed_as_dependent=True,
                         eic_age_25_to_64=True, eic_main_home_us=True, **OK)
    assert value == 0


def test_married_head_of_household_needs_the_separated_spouse_rule(kb):
    value, missing, _ = credit(kb, filing_status="hoh", wages=20000, eic_qualifying_children=1,
                               married_at_year_end=True, **OK)
    assert value is None and missing == ["eic_separated_spouse_rule"]
    value, _, _ = credit(kb, filing_status="hoh", wages=20000, married_at_year_end=True, eic_age_25_to_64=True,
                         eic_main_home_us=True, eic_separated_spouse_rule=True, **OK)
    assert value == 0                                       # Step 4, question 1: no credit without a child


def test_disqualifiers_with_defaults_need_no_questions(kb):
    for flag in ("nonresident_alien", "files_form_2555", "eic_barred"):
        assert credit(kb, filing_status="single", wages=9000, **{flag: True}) == (0, None, {})


def test_combat_pay_election_and_planner(kb):
    facts = {"filing_status": "single", "wages": 5000, "nontaxable_combat_pay": 10000, "eic_qualifying_children": 1, **OK}
    assert credit(kb, **facts)[0] == 1709                   # row 5,000-5,050: 34% x 5,025
    assert credit(kb, **facts, eic_include_combat_pay=True)[0] == 4213
    res = plan({"tax_year": 2024, "facts": facts}, kb, objective="maximize_refund")
    best = res.ranked[0]
    assert [a["id"] for a in best["actions"]] == ["elect-eic-combat-pay"]
