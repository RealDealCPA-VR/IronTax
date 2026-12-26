"""Schedule D from its lines and Form 8949 from sales (TODO 12.4): netting, the §1211(b) limit, the Capital Loss
Carryover Worksheet into the year, the §1212(b) carryover out of it, and the Pub. 550 holding period.

Expected amounts are worked by hand from Schedule D, the worksheet in the stored Schedule D instructions
(irs-i1040sd-*) and Pub. 550 (irs-p550-*); the benchmark cases carry the same derivations.
"""
from datetime import date
from decimal import Decimal

import pytest

from irontax import form8949
from irontax.engine import evaluate
from irontax.pipeline import resolve

T = ("capital_gain_line7", "taxable_income", "short_term_loss_carryover_next_year",
     "long_term_loss_carryover_next_year", "regular_tax")


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, list(targets))


def test_pub550_example_carryover(kb):
    # Pub. 550 (2025): a $7,000 loss, taxable income $26,000; deduct $3,000 and carry $4,000 to 2026.
    r = run(kb, 2025, {"filing_status": "mfj", "wages": 60500, "schedule_d_short_term_transactions": -7000})
    assert r.values["capital_gain_line7"] == -3000 and r.values["taxable_income"] == 26000
    assert r.values["short_term_loss_carryover_next_year"] == 4000
    assert r.values["long_term_loss_carryover_next_year"] == 0
    r = run(kb, 2025, {"filing_status": "mfj", "wages": 60500, "schedule_d_short_term_transactions": -2000})
    assert r.values["capital_gain_line7"] == -2000
    assert r.values["short_term_loss_carryover_next_year"] == r.values["long_term_loss_carryover_next_year"] == 0


@pytest.mark.parametrize("year,facts,line7,st,lt", [
    (2024, {"filing_status": "mfs", "wages": 40000, "schedule_d_long_term_transactions": -5000}, -1500, 0, 3500),
    # short-term gain absorbs long-term loss first (§1212(b)(1)(B))
    (2025, {"filing_status": "single", "wages": 80000, "schedule_d_short_term_transactions": 2000,
            "schedule_d_long_term_transactions": -9000}, -3000, 0, 4000),
    # negative taxable income: none of the loss is used, all of it carries over
    (2025, {"filing_status": "single", "wages": 10000, "schedule_d_short_term_transactions": -1000,
            "schedule_d_long_term_transactions": -6000}, -3000, 1000, 6000),
    (2026, {"filing_status": "single", "wages": 90000, "schedule_d_line5": -4000, "capital_gain_distributions": 500},
     -3000, 500, 0),
])
def test_loss_limit_and_carryover(kb, year, facts, line7, st, lt):
    r = run(kb, year, facts)
    assert r.values["capital_gain_line7"] == line7
    assert (r.values["short_term_loss_carryover_next_year"], r.values["long_term_loss_carryover_next_year"]) == (st, lt)


def test_carryover_in_from_last_year(kb):
    prior = {"prior_year_schedule_d_line21_loss": 3000, "prior_year_taxable_income": 50000,
             "prior_year_schedule_d_line7": -2000, "prior_year_schedule_d_line15": -8000}
    r = run(kb, 2025, {"filing_status": "single", "wages": 80000, **prior},
            ["schedule_d_line6", "schedule_d_line14", "capital_gain_line7", "long_term_loss_carryover_next_year"])
    # Worksheet: line 4 = 3,000; line 8 = 2,000 - 3,000 -> 0; line 13 = 8,000 - (0 + 1,000) = 7,000
    assert r.values["schedule_d_line6"] == 0 and r.values["schedule_d_line14"] == 7000
    assert r.values["capital_gain_line7"] == -3000 and r.values["long_term_loss_carryover_next_year"] == 4000
    # last year's figures are asked for, not assumed
    r = run(kb, 2025, {"filing_status": "single", "wages": 80000, "prior_year_schedule_d_line21_loss": 3000})
    assert set(r.missing) == {"prior_year_schedule_d_line7", "prior_year_schedule_d_line15"}


def test_gain_same_tax_as_stated_line7(kb):
    lines = run(kb, 2025, {"filing_status": "single", "wages": 80000, "schedule_d_long_term_transactions": 10000,
                           "schedule_d_short_term_transactions": 1000})
    stated = run(kb, 2025, {"filing_status": "single", "wages": 80000, "capital_gain_or_loss": 11000,
                            "net_long_term_capital_gain": 10000})
    assert lines.values["regular_tax"] == stated.values["regular_tax"]
    assert lines.values["capital_gain_line7"] == 11000


def test_stated_line7_unchanged_and_carryover_abstains(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 80000, "capital_gain_or_loss": -3000})
    assert r.values["capital_gain_line7"] == -3000
    assert "short_term_loss_carryover_next_year" in r.abstained
    r = run(kb, 2025, {"filing_status": "single", "wages": 80000, "capital_gain_or_loss": -5000}, ["taxable_income"])
    assert "capital_gain_line7" in r.abstained or "taxable_income" in r.abstained


@pytest.mark.parametrize("acquired,sold,term", [
    ("2024-01-31", date(2025, 1, 29), "short"),   # Pub. 550 example
    ("2024-01-31", date(2025, 2, 6), "long"),     # Pub. 550 example
    ("2024-01-31", date(2025, 1, 31), "short"),   # exactly 1 year is not more than 1 year
    ("2024-01-31", date(2025, 2, 1), "long"),
    ("INHERITED", date(2025, 3, 1), "long"),
])
def test_holding_period(acquired, sold, term):
    assert form8949.holding_term(acquired, sold) == term


def test_holding_period_needs_a_stated_term():
    for acquired in ("VARIOUS", "2024-02-29"):
        with pytest.raises(ValueError):
            form8949.holding_term(acquired, date(2025, 3, 1))
        assert form8949.holding_term(acquired, date(2025, 3, 1), "long") == "long"


def test_boxes_by_year():
    assert form8949.box("short", "1099-B", True, False, 2025) == "A"
    assert form8949.box("long", "1099-B", False, False, 2024) == "E"
    assert form8949.box("long", "1099-DA", True, False, 2025) == "J"
    assert form8949.box("short", "none", False, True, 2025) == "I"
    assert form8949.box("short", "none", False, True, 2024) == "C"
    with pytest.raises(ValueError):
        form8949.box("short", "1099-DA", True, False, 2024)


def test_prepare_totals_and_lines():
    sales = [
        {"description": "100 sh XYZ", "date_acquired": "2024-01-31", "date_sold": "2025-01-29", "proceeds": 5000, "cost": 6000},
        {"description": "50 sh ABC", "date_acquired": "2020-05-01", "date_sold": "2025-06-01", "proceeds": 9000,
         "cost": 4000, "reported_on": "1099-B", "basis_reported": False},
        {"description": "Coin", "date_acquired": "2019-01-01", "date_sold": "2025-07-01", "proceeds": 3000, "cost": 1000,
         "reported_on": "none", "collectible": True},
        {"description": "20 sh DEF", "date_acquired": "2025-02-01", "date_sold": "2025-03-01", "proceeds": 1000,
         "cost": 1500, "adjustment": 200, "code": "W"},
    ]
    p = form8949.prepare(sales, 2025)
    assert p["facts"] == {"schedule_d_short_term_transactions": Decimal(-1300),
                          "schedule_d_long_term_transactions": Decimal(7000), "collectibles_gain_8949": Decimal(2000)}
    assert [(b["box"], b["schedule_d_line"], b["count"], b["gain_or_loss"]) for b in p["boxes"]] == [
        ("A", "1b", 2, Decimal(-1300)), ("E", "9", 1, Decimal(5000)), ("F", "10", 1, Decimal(2000))]
    with pytest.raises(ValueError):
        form8949.prepare([{**sales[0], "date_sold": "2024-12-31"}], 2025)


def test_pipeline_runs_form_8949(kb):
    sales = [{"description": "100 sh XYZ", "date_acquired": "2023-03-01", "date_sold": "2025-04-01",
              "proceeds": 2000, "cost": 9000}]
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "mfj", "wages": 60500}, "transactions": sales}, kb)
    got = {c.name: c.value for c in wp.conclusions}
    assert got["capital_gain_line7"] == -3000 and got["long_term_loss_carryover_next_year"] == 4000
    assert wp.form_8949["boxes"][0]["box"] == "D"
    assert {"f8949-2025-boxes", "p550-2025-holding"} <= {a["id"] for a in wp.authorities}
    assert "Form 8949" in wp.to_markdown()
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "mfj", "wages": 60500,
                                              "schedule_d_long_term_transactions": -1000}, "transactions": sales}, kb)
    assert "transactions-and-schedule-d-lines" in [c["id"] for c in wp.conflicts]


def test_line7_and_schedule_d_conflict(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000, "capital_gain_or_loss": 500,
                                              "schedule_d_long_term_transactions": 500}}, kb)
    assert "capital-gain-line-and-schedule-d" in [c["id"] for c in wp.conflicts]


# Schedule D Tax Worksheet (TODO 12.21). Each amount is worked line by line from the stored worksheet; the Tax
# Table and Tax Computation Worksheet amounts are figured from the year's rate schedule as the instructions say.

def sdtw(kb, year, facts):
    return evaluate(kb.registry, year, facts, ["regular_tax", "regular_tax_check", "tax_method",
                                               "schedule_d_line18", "schedule_d_line19"])


def test_form_4952_line4g_election(kb):
    # 2024 single: TI 68,400; QD 3,000 less 500 elected = 2,500 at 15% (375); line 21 = 65,900 -> Tax Table 9,557.
    r = sdtw(kb, 2024, {"filing_status": "single", "wages": 80000, "ordinary_dividends": 3000,
                        "qualified_dividends": 3000, "form_4952_line4g": 500})
    assert r.values["tax_method"] == "Schedule D Tax Worksheet" and r.values["regular_tax"] == 9932


def test_unrecaptured_1250_gain(kb):
    # 2025 single: TI 74,250; line 19 = 8,000; line 21 = 52,250 (Tax Table 6,415); line 30 = 22,000 at 15%
    # (3,300); line 39 = 0 because the 1250 gain fits below the 25% rate.
    r = sdtw(kb, 2025, {"filing_status": "single", "wages": 60000, "schedule_d_long_term_transactions": 30000,
                        "unrecaptured_1250_reported": 8000})
    assert r.values["schedule_d_line19"] == 8000 and r.values["regular_tax"] == 9715


def test_28_and_25_percent_groups(kb):
    # 2026 single: TI 338,900; line 18 = 20,000, line 19 = 30,000; line 21 = 233,900 (TCW 51,304); 15% on 55,000
    # (8,250); 25% on 30,000 (7,500); 28% on 20,000 (5,600): 72,654. IRC 1(h) gives the same.
    r = sdtw(kb, 2026, {"filing_status": "single", "wages": 250000, "ordinary_dividends": 5000,
                        "qualified_dividends": 5000, "schedule_d_long_term_transactions": 100000,
                        "collectibles_gain_8949": 20000, "unrecaptured_1250_form_4797": 30000})
    assert (r.values["schedule_d_line18"], r.values["schedule_d_line19"]) == (20000, 30000)
    assert r.values["regular_tax"] == r.values["regular_tax_check"] == 72654


def test_28_percent_worksheet_nets_losses(kb):
    # Line 6: a short-term loss reduces 28% rate gain; line 5: so does a long-term carryover (Schedule D line 14).
    r = sdtw(kb, 2025, {"filing_status": "single", "wages": 60000, "schedule_d_short_term_transactions": -4000,
                        "schedule_d_long_term_transactions": 30000, "collectibles_gain_8949": 10000,
                        "schedule_d_line14": 1000})
    assert r.values["schedule_d_line18"] == 5000


@pytest.mark.parametrize("facts,needle", [
    ({"capital_gain_or_loss": 30000, "net_long_term_capital_gain": 30000, "schedule_d_line18_or_19": True},
     "need the Schedule D lines"),
    ({"capital_gain_or_loss": 30000, "net_long_term_capital_gain": 30000, "unrecaptured_1250_reported": 8000},
     "need the Schedule D lines"),
    ({"schedule_d_long_term_transactions": 30000, "schedule_d_line18_or_19": True}, "give the 28% Rate Gain"),
])
def test_rate_gain_without_what_it_needs_abstains(kb, facts, needle):
    r = sdtw(kb, 2025, {"filing_status": "single", "wages": 60000, **facts})
    assert needle in r.abstained["regular_tax"]


def test_collectible_sale_reaches_line_18(kb):
    sales = [{"description": "Gold coins", "date_acquired": "2015-01-05", "date_sold": "2025-09-09",
              "proceeds": 25000, "cost": 10000, "collectible": True}]
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "mfj", "wages": 150000}, "transactions": sales}, kb)
    trace = {s["step"]: s["result"] for s in wp.calculation["trace"]}
    assert trace["schedule_d_line18"] == 15000 and trace["tax_method"] == "Schedule D Tax Worksheet"
