"""Qualified Dividends and Capital Gain Tax Worksheet (TY2024) and the line 16 method choice.

Hand-worked worksheet cases with Tax Table rows cited live in the benchmark; these tests cover the
abstentions and the independent check.
"""
import pytest

from irontax.engine import evaluate
from irontax.pipeline import resolve


def run(kb, targets=("regular_tax",), **facts):
    return evaluate(kb.registry, 2024, facts, list(targets))


@pytest.mark.parametrize("extra,needle", [
    ({"files_form_2555": True}, "Foreign Earned Income Tax Worksheet"),
    # Form 8615 is computed for ordinary income only; with the child's qualified dividends it abstains
    ({"files_form_8615": True, "child_unearned_income_8615": 3000}, "Form 8615"),
])
def test_other_tax_methods_make_the_engine_abstain(kb, extra, needle):
    r = run(kb, filing_status="single", wages=80000, ordinary_dividends=3000, qualified_dividends=3000, **extra)
    assert needle in r.abstained["regular_tax"]


def test_schedule_d_lines_18_19_matter_only_with_a_capital_gain(kb):
    r = run(kb, filing_status="single", wages=80000, qualified_dividends=3000, ordinary_dividends=3000,
            schedule_d_line18_or_19=True)
    assert r.values["regular_tax"] == 9897                 # no gain on line 7: the QD/CG worksheet still applies


def test_no_long_term_question_without_a_capital_gain(kb):
    r = run(kb, filing_status="single", wages=50000, capital_gain_or_loss=-1500)
    assert "regular_tax" in r.values and not r.unresolved


def test_mfs_loss_limit_is_1500(kb):
    r = run(kb, ("total_income",), filing_status="mfs", wages=50000, capital_gain_or_loss=-2000)
    assert "1211" in r.abstained["total_income"]


@pytest.mark.parametrize("facts", [
    {"filing_status": "single", "wages": 60000, "ordinary_dividends": 10000, "qualified_dividends": 8000,
     "capital_gain_or_loss": 20000, "net_long_term_capital_gain": 15000},
    {"filing_status": "hoh", "wages": 250000, "ordinary_dividends": 40000, "qualified_dividends": 40000},
    {"filing_status": "mfj", "wages": 900000, "capital_gain_or_loss": 300000, "net_long_term_capital_gain": 300000},
])
def test_independent_check_agrees_with_the_worksheet(kb, facts):
    wp = resolve({"tax_year": 2024, "facts": facts}, kb)
    checks = {c["id"]: c for c in wp.challenges}
    assert checks["regular-tax-independent"]["ok"], checks["regular-tax-independent"]["detail"]
    assert checks["preferential-not-above-ordinary"]["ok"]
    assert "IRC 1(h) ordering" in checks["regular-tax-independent"]["detail"]
