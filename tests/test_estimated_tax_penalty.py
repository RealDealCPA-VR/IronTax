"""Estimated tax penalty (TODO 12.13): Form 2210 Part I, Part III and the Penalty Worksheet for 2024-2025.

Expected amounts are worked by hand from the stored Form 2210, its instructions (irs-f2210-*, irs-i2210-*) and
26 U.S.C. 6654; the estimated-tax-penalty benchmark cases carry the same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

T = ["estimated_tax_penalty", "balance_due_with_penalty", "refund_after_penalty"]
S25 = {"filing_status": "single", "wages": 200000}          # 2025 total tax 37,067
PRIOR = {"prior_year_tax_2210": 30000, "prior_year_agi_over_150k": True}   # line 8 = 33,000
Q = {"estimated_payments": 30000, "est_payment_q1": 5000, "est_payment_q2": 10000, "est_payment_q3": 5000,
     "est_payment_q4": 10000}


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, targets)


def trace(r):
    return {e["step"]: e["result"] for e in r.to_dict()["trace"]}


def guards(r):
    return [g["rule"] for g in r.to_dict()["guards_fired"]]


@pytest.mark.parametrize("year,facts,penalty,balance", [
    (2025, S25 | {"federal_withholding": 20000} | PRIOR, "605.23", "17672.23"),
    (2025, S25 | Q | PRIOR, "227.40", "7294.40"),
    (2024, {"filing_status": "single", "wages": 150000, "prior_year_tax_2210": 20000, "prior_year_agi_over_150k": False},
     "1006.93", "26545.43"),
    (2025, S25 | {"federal_withholding": 30000, "prior_year_tax_2210": 25000, "prior_year_agi_over_150k": False},
     "0", "7067"),
])
def test_penalty(kb, year, facts, penalty, balance):
    r = run(kb, year, facts)
    assert r.values["estimated_tax_penalty"] == Decimal(penalty)
    assert r.values["balance_due_with_penalty"] == Decimal(balance)
    assert r.values["refund_after_penalty"] == 0


def test_section_a_columns(kb):
    # withholding 20,000 is paid 5,000 on each due date and goes first to the earliest underpayment
    t = trace(run(kb, 2025, S25 | {"federal_withholding": 20000} | PRIOR))
    assert t["f2210_line9"] == 33000
    assert [t[f"f2210_l17{c}"] for c in "abcd"] == [3250, 6500, 8250, 8250]
    assert (t["f2210_l16b"], t["f2210_l16c"]) == (0, 1500)
    assert (t["pen_paid_a_b"], t["pen_paid_b_c"], t["pen_paid_b_d"], t["pen_paid_c_d"]) == (3250, 5000, 1500, 3500)


def test_penalty_more_than_refund(kb):
    # line 34 = 933; penalty 966.70: lines 35a and 36 are zero and line 37 = 33.70
    f = S25 | PRIOR | {"estimated_payments": 38000, "est_payment_q1": 0, "est_payment_q2": 0, "est_payment_q3": 0,
                       "est_payment_q4": 38000}
    r = run(kb, 2025, f, T + ["refund", "amount_owed"])
    assert r.values["refund"] == 933 and r.values["amount_owed"] == 0
    assert r.values["estimated_tax_penalty"] == Decimal("966.70")
    assert r.values["refund_after_penalty"] == 0
    assert r.values["balance_due_with_penalty"] == Decimal("33.70")


def test_penalty_less_than_refund(kb):
    # same payments plus 2,000 on 01/15: line 34 = 2,933, still 966.70 of penalty (column (d) is overpaid)
    f = S25 | PRIOR | {"estimated_payments": 40000, "est_payment_q1": 0, "est_payment_q2": 0, "est_payment_q3": 0,
                       "est_payment_q4": 40000}
    r = run(kb, 2025, f)
    assert r.values["estimated_tax_penalty"] == Decimal("966.70")
    assert r.values["refund_after_penalty"] == Decimal("1966.30")
    assert r.values["balance_due_with_penalty"] == 0


def test_asks_prior_year_tax_and_quarters(kb):
    r = run(kb, 2025, S25 | {"federal_withholding": 20000})
    assert set(r.missing) == {"prior_year_tax_2210", "prior_year_agi_over_150k"}
    r = run(kb, 2025, S25 | PRIOR | {"estimated_payments": 30000})
    assert set(r.missing) == {"est_payment_q1", "est_payment_q2", "est_payment_q3", "est_payment_q4"}


@pytest.mark.parametrize("facts", [
    {"filing_status": "single", "wages": 25000},                      # line 4 = 925: under 1,000
    S25 | {"federal_withholding": 36500},                              # line 7 = 567: under 1,000
])
def test_small_balance_needs_no_prior_year(kb, facts):
    r = run(kb, 2025, facts)
    assert not r.missing
    assert r.values["estimated_tax_penalty"] == 0


def test_no_prior_year_tax_exception(kb):
    # no tax for the prior year: line 8 = 0, so line 9 = 0 and there is no penalty
    r = run(kb, 2025, S25 | {"prior_year_tax_2210": 0, "prior_year_agi_over_150k": False})
    assert r.values["estimated_tax_penalty"] == 0


def test_no_prior_year_return_uses_line_5(kb):
    r = run(kb, 2025, S25 | {"federal_withholding": 20000, "prior_year_return_12_months": False})
    assert not r.missing
    assert trace(r)["f2210_line9"] == 33360.3


def test_guard_only_without_prior_year_tax(kb):
    f = S25 | {"federal_withholding": 20000}
    assert "fed.ind.guard.estimated_tax_penalty" in guards(run(kb, 2025, f, ["amount_owed"]))
    assert "fed.ind.guard.estimated_tax_penalty" not in guards(run(kb, 2025, f | PRIOR, ["amount_owed"]))


@pytest.mark.parametrize("year,extra,needle", [
    (2025, {"form_2210_annualized": True}, "annualized"),
    (2025, {"form_2210_actual_withholding_dates": True}, "box D"),
    (2025, {"estimated_payments_on_due_dates": False}, "after their due dates"),
    (2025, {"other_taxes": 500}, "other_taxes"),
    (2026, {}, "2026 Penalty Worksheet rates"),
])
def test_abstains(kb, year, extra, needle):
    r = run(kb, year, S25 | {"federal_withholding": 20000} | PRIOR | extra)
    assert "estimated_tax_penalty" in r.abstained
    assert needle in r.abstained["estimated_tax_penalty"]


def test_quarters_must_add_up(kb):
    r = run(kb, 2025, S25 | PRIOR | Q | {"est_payment_q4": 9000})
    assert "estimated_tax_penalty" in r.abstained


def test_waiver_flag_ignored_without_underpayment(kb):
    r = run(kb, 2025, S25 | {"federal_withholding": 30000, "prior_year_tax_2210": 25000,
                             "prior_year_agi_over_150k": False, "form_2210_waiver": True})
    assert r.values["estimated_tax_penalty"] == 0


@pytest.mark.parametrize("waiver, penalty, balance", [
    # Box B: the 605.23 penalty less the 200 asked to be waived (Instructions for Form 2210, Waiver of Penalty).
    ({"form_2210_waiver_entire": False, "form_2210_waiver_amount": 200}, "405.23", "17472.23"),
    ({"form_2210_waiver_entire": False, "form_2210_waiver_amount": 1000}, "0", "17067"),
    # Box A: the whole penalty; only page 1 is completed and line 38 shows none.
    ({"form_2210_waiver_entire": True}, "0", "17067"),
])
def test_waiver_request(kb, waiver, penalty, balance):
    r = run(kb, 2025, S25 | {"federal_withholding": 20000} | PRIOR | {"form_2210_waiver": True} | waiver,
            T + ["estimated_tax_penalty_before_waiver"])
    assert r.values["estimated_tax_penalty_before_waiver"] == Decimal("605.23")
    assert r.values["estimated_tax_penalty"] == Decimal(penalty)
    assert r.values["balance_due_with_penalty"] == Decimal(balance)
