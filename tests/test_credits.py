"""Schedule 3 nonrefundable credits IronTax computes (TODO 12.9): the saver's credit (Form 8880) so far.

Expected amounts are worked by hand from the stored Forms 8880 (irs-f8880-*), whose page 2 carries the
instructions and the Credit Limit Worksheet, and the stored Tax Tables; the savers-credit-* benchmark cases carry the
same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

T = ["saver_line10", "savers_credit", "total_tax"]


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, targets)


@pytest.mark.parametrize("year,status,agi,rate", [
    (2024, "single", 23000, "0.5"), (2024, "single", 23001, "0.2"), (2024, "single", 38250, "0.1"),
    (2024, "single", 38251, "0"), (2024, "hoh", 57375, "0.1"), (2024, "mfj", 46000, "0.5"),
    (2025, "single", 23750, "0.5"), (2025, "hoh", 35626, "0.2"), (2025, "mfj", 51001, "0.1"), (2025, "mfj", 79001, "0"),
    (2026, "single", 24250, "0.5"), (2026, "hoh", 39375, "0.2"), (2026, "mfj", 80500, "0.1"), (2026, "mfs", 26250, "0.2"),
])
def test_line_9_table(kb, year, status, agi, rate):
    r = run(kb, year, {"filing_status": status, "wages": agi, "saver_contributions_you": 2000}, ["saver_line10"])
    assert r.values["saver_line10"] == Decimal(rate) * 2000


def test_hand_worked(kb):
    r = run(kb, 2024, {"filing_status": "mfj", "wages": 45000, "saver_contributions_you": 3000,
                       "saver_contributions_spouse": 1000, "saver_distributions_spouse": 400})
    assert r.values["savers_credit"] == 1300 and r.values["total_tax"] == 283
    r = run(kb, 2025, {"filing_status": "single", "wages": 20000, "saver_contributions_you": 2000})
    assert r.values["saver_line10"] == 1000 and r.values["savers_credit"] == 428 and r.values["total_tax"] == 0


def test_eligibility_and_spouse_column(kb):
    base = {"filing_status": "single", "wages": 30000, "saver_contributions_you": 2000}
    assert run(kb, 2025, {**base, "saver_you_ineligible": True}).values["savers_credit"] == 0
    # column (b) only on a joint return
    r = run(kb, 2025, {**base, "saver_contributions_spouse": 2000})
    assert r.values["saver_line10"] == 200
    # distributions in the testing period reduce the contribution
    r = run(kb, 2025, {**base, "saver_distributions_you": 1500})
    assert r.values["saver_line10"] == 50


def test_order_guard(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 20000, "saver_contributions_you": 2000,
                       "schedule3_nonrefundable_credits": 100})
    assert r.values["savers_credit"] == 328
    assert "fed.ind.guard.schedule_3_credit_order" in {g["rule"] for g in r.guards_fired}
