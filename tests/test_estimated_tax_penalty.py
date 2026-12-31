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


def test_household_employment_taxes_count_on_line_2(kb):
    # Form 2210 line 2 includes Schedule 2 line 9 (household employment taxes). Single, wages 200,000, 20,000 withheld,
    # a household employee paid 20,000: Schedule H 3,060 (15.3%). Line 4 40,127, line 9 36,114.30 (90%; prior-year tax
    # 50,000), installments 9,028.575 against 5,000 withheld on each due date: (a) 4,028.575 for 61 days; (b) 5,000
    # paid September 15 (15 + 77 days) and 3,057.15 paid January 15 (15 + 92 + 92 + 15); (c) 1,942.85 paid January 15
    # (15 + 92 + 15) and 7,085.725 unpaid (15 + 92 + 105); (d) 9,028.575 for 90 days; at 7% / 365: 750.20.
    facts = {"filing_status": "single", "wages": 200000, "federal_withholding": 20000, "prior_year_tax_2210": 50000,
             "prior_year_agi_over_150k": True, "sch_h_ss_wages": 20000, "sch_h_medicare_wages": 20000}
    r = run(kb, 2025, facts, T + ["f2210_line4"])
    assert r.values["f2210_line4"] == Decimal("40127") and r.values["estimated_tax_penalty"] == Decimal("750.20")
    # Left out only when no income tax was withheld and estimated payments would not be required without them.
    none = facts | {"federal_withholding": 0}
    assert run(kb, 2025, none, T + ["f2210_line4"]).missing == ["f2210_estimates_required_without_household_tax"]
    out = run(kb, 2025, none | {"f2210_estimates_required_without_household_tax": False}, ["f2210_line4"])
    assert out.values["f2210_line4"] == Decimal("37067")
    inc = run(kb, 2025, none | {"f2210_estimates_required_without_household_tax": True}, ["f2210_line4"])
    assert inc.values["f2210_line4"] == Decimal("40127")


# Schedule AI (box C), 2025. Single; 120,000 of interest for the year (Tax Computation Worksheet 17,867.00, line 9
# 16,080.30 = 90%); AGI 10,000 / 20,000 / 30,000 by March 31, May 31 and August 31. Line 13 is AGI x 4 / 2.4 / 1.5 less
# the 15,750 standard deduction: 24,250 / 32,250 / 29,250 (Tax Table 2,675 / 3,635 / 3,275) and 104,250 for the year.
# Line 21 (22.5% / 45% / 67.5% / 90%): 601.88 / 1,635.75 / 2,210.63 / 16,080.30. Line 24 4,020.08. Line 27: 601.88 /
# 1,033.87 / 574.88 / 13,869.67. With nothing paid, each runs to April 15, 2026 at 7% / 365: (a) 76 + 92 + 92 + 105
# days, (b) 15 + 92 + 92 + 105, (c) 15 + 92 + 105, (d) 90. Penalty 365.16 (748.60 by the regular method).
AI = {"filing_status": "single", "taxable_interest": 120000, "prior_year_tax_2210": 30000,
      "prior_year_agi_over_150k": False, "form_2210_annualized": True,
      "f2210_ai_agi_a": 10000, "f2210_ai_agi_b": 20000, "f2210_ai_agi_c": 30000}
AI27 = ["sai_27a", "sai_27b", "sai_27c", "sai_27d"]


def test_schedule_ai_annualized_installments(kb):
    r = run(kb, 2025, AI, T + AI27)
    assert [r.values[k] for k in AI27] == [Decimal("601.88"), Decimal("1033.87"), Decimal("574.88"), Decimal("13869.67")]
    assert r.values["estimated_tax_penalty"] == Decimal("365.16")
    plain = run(kb, 2025, {k: v for k, v in AI.items() if not k.startswith(("form_2210_annualized", "f2210_ai_"))})
    assert plain.values["estimated_tax_penalty"] == Decimal("748.60")
    # dated payments go through the same installments: 600 paid April 15 on its due date either way
    q = {"estimated_payments": 600, "est_payment_q1": 600, "est_payment_q2": 0, "est_payment_q3": 0, "est_payment_q4": 0}
    dated = {"estimated_payments": 600, "estimated_payments_on_due_dates": False, "est_paid_1": 600,
             "est_paid_1_date": "2025-04-15"}
    assert run(kb, 2025, AI | q).values["estimated_tax_penalty"] == run(kb, 2025, AI | dated).values["estimated_tax_penalty"]


def test_schedule_ai_with_self_employment(kb):
    # Schedule C 80,000 for 2025: net earnings 73,880, SE tax 11,303.64, AGI 74,348.18, QBI deduction 11,719.64,
    # taxable income 46,878.54 (Tax Table 5,387). Periods: profit 10,000 / 20,000 / 40,000, AGI 9,300 / 18,600 /
    # 37,200, QBI deduction 1,860 / 3,720 / 7,440 (as stated). Line 13 19,590 / 25,170 / 32,610: Tax Table 2,111 /
    # 2,783 / 3,677. Part II: line 28 9,235 / 18,470 / 36,940; line 36 = 0.496 x 9,235 + 0.116 x 9,235 = 5,651.82, then
    # 6,782.18 and 8,477.73; column (d) 11,303.64. Line 21 1,746.63 / 4,304.33 / 8,204.44 / 15,021.58; line 9 15,021.58
    # (prior-year tax 20,000); line 24 3,755.40. Line 27 1,746.63 / 2,557.70 / 3,900.11 / 6,817.14. Penalty 547.63.
    facts = {"filing_status": "single", "schedule_c_net_profit": 80000, "prior_year_tax_2210": 20000,
             "prior_year_agi_over_150k": False, "form_2210_annualized": True,
             "f2210_ai_agi_a": 9300, "f2210_ai_agi_b": 18600, "f2210_ai_agi_c": 37200}
    r = run(kb, 2025, facts, T + AI27)
    assert set(r.missing) == {f"f2210_ai_{k}_{c}" for k in ("qbi", "se_profit") for c in "abc"}
    r = run(kb, 2025, facts | {"f2210_ai_qbi_a": 1860, "f2210_ai_qbi_b": 3720, "f2210_ai_qbi_c": 7440,
                               "f2210_ai_se_profit_a": 10000, "f2210_ai_se_profit_b": 20000,
                               "f2210_ai_se_profit_c": 40000}, T + AI27)
    assert [r.values[k] for k in AI27] == [Decimal("1746.63"), Decimal("2557.70"), Decimal("3900.11"), Decimal("6817.14")]
    assert r.values["estimated_tax_penalty"] == Decimal("547.63")


def test_schedule_ai_with_qualified_dividends(kb):
    # 2025 single: interest 60,000 and qualified dividends 40,000; AGI 10,000 / 30,000 / 50,000 and qualified dividends
    # 4,000 / 10,000 / 20,000 by period. Line 13 24,250 / 56,250 / 59,250 / 84,250; Pub. 505 Worksheet 2-8 annualizes the
    # dividends: 16,000 / 24,000 / 30,000 / 40,000. QDCG Worksheet (0% up to 48,350, 15% up to 533,400): (a) line 5
    # 8,250, all 16,000 at 0%, Tax Table on 8,250 = 828; (b) line 5 32,250 (3,635), 16,100 at 0%, 7,900 at 15% (1,185):
    # 4,820; (c) line 5 29,250 (3,275), 19,100 at 0%, 10,900 at 15% (1,635): 4,910; (d) line 5 44,250 (5,075), 4,100 at
    # 0%, 35,900 at 15% (5,385): 10,460, the year's tax. Line 21 186.30 / 2,169.00 / 3,314.25 / 9,414.00; line 9 9,414;
    # line 24 2,353.50; line 27 186.30 / 1,982.70 / 1,145.25 / 6,099.75. Nothing paid: penalty 280.48.
    facts = {"filing_status": "single", "taxable_interest": 60000, "ordinary_dividends": 40000,
             "qualified_dividends": 40000, "prior_year_tax_2210": 30000, "prior_year_agi_over_150k": False,
             "form_2210_annualized": True, "f2210_ai_agi_a": 10000, "f2210_ai_agi_b": 30000, "f2210_ai_agi_c": 50000}
    r = run(kb, 2025, facts, T + AI27)
    assert set(r.missing) == {f"f2210_ai_{k}_{c}" for k in ("qd", "cg") for c in "abc"}
    facts |= {"f2210_ai_qd_a": 4000, "f2210_ai_qd_b": 10000, "f2210_ai_qd_c": 20000,
              "f2210_ai_cg_a": 0, "f2210_ai_cg_b": 0, "f2210_ai_cg_c": 0}
    r = run(kb, 2025, facts, T + AI27)
    assert [r.values[k] for k in AI27] == [Decimal("186.30"), Decimal("1982.70"), Decimal("1145.25"), Decimal("6099.75")]
    assert r.values["estimated_tax_penalty"] == Decimal("280.48")


@pytest.mark.parametrize("year,extra,needle", [
    (2025, {"f2210_ai_period_rate_gains": True}, "Schedule AI with a 28% rate gain"),
    (2026, {}, "Schedule AI for 2026"),
])
def test_schedule_ai_refusals(kb, year, extra, needle):
    r = run(kb, year, AI | extra)
    assert needle in r.abstained["estimated_tax_penalty"]


@pytest.mark.parametrize("year,extra,needle", [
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
