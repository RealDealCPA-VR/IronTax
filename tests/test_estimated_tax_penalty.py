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


def dated(*payments):
    f = {"estimated_payments": sum(a for _, a in payments), "estimated_payments_on_due_dates": False}
    for k, (d, a) in enumerate(payments, 1):
        f |= {f"est_paid_{k}": a, f"est_paid_{k}_date": d}
    return f


def test_payments_on_their_actual_dates(kb):
    # The same four payments dated on the due dates give the Q penalty, 227.40; June 15, 2025 was a Sunday, so a
    # payment on Monday, June 16 counts as made on the due date (Form 2210 instructions, Table 1 note).
    on_time = [("2025-04-15", 5000), ("2025-06-15", 10000), ("2025-09-15", 5000), ("2026-01-15", 10000)]
    assert run(kb, 2025, S25 | PRIOR | dated(*on_time)).values["estimated_tax_penalty"] == Decimal("227.40")
    on_time[1] = ("2025-06-16", 10000)
    assert run(kb, 2025, S25 | PRIOR | dated(*on_time)).values["estimated_tax_penalty"] == Decimal("227.40")
    # The 10,000 paid July 15 instead of June 15 (Section B: payments go first to the earliest underpayment; each
    # part runs from its due date to the day paid, by rate period, 7% / 365). Installments 8,250. April 15: 5,000
    # leaves 3,250 of (a). July 15: 3,250 of (a) for 76 + 15 days (47.37 + 9.35) and 6,750 of (b) for 15 + 15 days
    # (19.42 + 19.42), leaving 1,500 of (b). September 15: 1,500 of (b) for 15 + 77 days (4.32 + 22.15) and 3,500
    # of (c), leaving 4,750 of (c). January 15: 4,750 of (c) for 15 + 92 + 15 days (13.66 + 83.81 + 13.66) and 5,250
    # of (d); 3,000 of (d) unpaid to April 15, 90 days (51.78). Penalty 284.94.
    late = [("2025-04-15", 5000), ("2025-07-15", 10000), ("2025-09-15", 5000), ("2026-01-15", 10000)]
    r = run(kb, 2025, S25 | PRIOR | dated(*late), T + ["f2210_l17a"])
    assert r.values["estimated_tax_penalty"] == Decimal("284.94")
    t = trace(r)
    assert [t[f"f2210_paid_{c}"] for c in "abcd"] == [5000, 0, 15000, 10000]
    # each date is asked once its amount is given; the amounts must add up to the estimated payments
    r = run(kb, 2025, S25 | PRIOR | {"estimated_payments": 30000, "estimated_payments_on_due_dates": False,
                                     "est_paid_1": 30000})
    assert r.missing == ["est_paid_1_date"]
    r = run(kb, 2025, S25 | PRIOR | dated(*late) | {"estimated_payments": 31000})
    assert "est_paid_1 to est_paid_8" in r.abstained["estimated_tax_penalty"]


def test_box_d_withholding_on_its_actual_dates(kb):
    # Box D: 20,000 all withheld April 15, 2025 (default: one-fourth on each due date, penalty 605.23). Installments
    # 8,250. (a) 20,000 pays 8,250 and carries 11,750 to (b), which carries 3,500 to (c): 4,750 of (c) stays unpaid
    # from September 15 to April 15, 2026, 15 + 92 + 105 days (13.66 + 83.81 + 95.65), and all 8,250 of (d) from
    # January 15 for 90 days (142.40), all at 7% / 365. Penalty 335.52.
    facts = S25 | PRIOR | {"federal_withholding": 20000, "form_2210_actual_withholding_dates": True}
    r = run(kb, 2025, facts | {"wh_paid_1": 20000, "wh_paid_1_date": "2025-04-15"}, T)
    assert r.values["estimated_tax_penalty"] == Decimal("335.52")
    assert [trace(r)[f"f2210_wh_{c}"] for c in "abcd"] == [20000, 0, 0, 0]
    # withholding dated on the due dates in equal amounts gives the default answer
    even = {f"wh_paid_{k}": 5000 for k in range(1, 5)} | {
        f"wh_paid_{k}_date": d for k, d in enumerate(["2025-04-15", "2025-06-15", "2025-09-15", "2026-01-15"], 1)}
    assert run(kb, 2025, facts | even).values["estimated_tax_penalty"] == Decimal("605.23")
    # the dated amounts must add up to the withholding on line 6
    r = run(kb, 2025, facts | {"wh_paid_1": 19000, "wh_paid_1_date": "2025-04-15"})
    assert "wh_paid_1 to wh_paid_8" in r.abstained["estimated_tax_penalty"]


@pytest.mark.parametrize("year,extra,needle", [
    (2025, {"form_2210_annualized": True}, "annualized"),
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
