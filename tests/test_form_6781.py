"""Form 6781 Part I: section 1256 contracts marked to market, 40% short-term and 60% long-term on Schedule D."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

BASE = {"filing_status": "single", "wages": 100000}


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def values(wp):
    return {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_net_gain_is_split_40_60(kb, year):
    # Line 3 = 10,000 - 2,000 = 8,000 = line 5 = line 7; line 8 = 3,200 (Schedule D line 4), line 9 = 4,800 (line 11).
    facts = {**BASE, "f6781_line1_gains": 10000, "f6781_line1_losses": 2000}
    v = values(resolve({"tax_year": year, "facts": facts}, kb))
    assert (v["form_6781_line8"], v["form_6781_line9"]) == (3200, 4800)
    assert (v["schedule_d_line16"], v["capital_gain_line7"]) == (8000, 8000)


def test_net_loss_with_other_schedule_d_lines(kb):
    # Line 7 = -10,000 + 1,000 (line 4) = -9,000: line 8 -3,600, line 9 -5,400. Schedule D line 7 = 2,000 - 3,600 =
    # -1,600; line 15 = 1,000 - 5,400 = -4,400; line 16 -6,000; line 21 -3,000. Capital Loss Carryover Worksheet:
    # line 4 3,000; short-term 1,600 - 3,000 -> 0; long-term 4,400 - (3,000 - 1,600) = 3,000.
    facts = {**BASE, "f6781_line1_losses": 10000, "f6781_line4": 1000, "schedule_d_short_term_transactions": 2000,
             "schedule_d_long_term_transactions": 1000}
    v = values(resolve({"tax_year": 2025, "facts": facts}, kb))
    assert (v["form_6781_line8"], v["form_6781_line9"]) == (-3600, -5400)
    assert (v["schedule_d_line16"], v["capital_gain_line7"]) == (-6000, -3000)
    assert (v["short_term_loss_carryover_next_year"], v["long_term_loss_carryover_next_year"]) == (0, 3000)


def test_box_d_carryback_is_taken_out_of_line_7(kb):
    # Line 5 -10,000; line 6 4,000 carried back; line 7 -6,000: line 8 -2,400, line 9 -3,600.
    facts = {**BASE, "f6781_line1_losses": 10000, "f6781_line6": 4000}
    v = values(resolve({"tax_year": 2025, "facts": facts}, kb))
    assert (v["form_6781_line8"], v["form_6781_line9"]) == (-2400, -3600)


@pytest.mark.parametrize("extra, message", [
    ({"f6781_line1_losses": 1000, "f6781_line6": 1001}, "line 6"),
    ({"f6781_line1_gains": 1000, "f6781_line6": 1}, "line 6"),
    ({"f6781_line1_gains": -5}, "positive amounts"),
])
def test_refused_by_name(kb, extra, message):
    abstained = resolve({"tax_year": 2025, "facts": {**BASE, **extra}}, kb).calculation["abstained"]
    assert any(message in reason for reason in abstained.values())


def test_without_form_6781_schedule_d_is_unchanged(kb):
    v = values(resolve({"tax_year": 2025, "facts": {**BASE, "schedule_d_line4": 500, "schedule_d_line11": 700}}, kb))
    assert v["schedule_d_line16"] == Decimal(1200) and "form_6781_line8" not in v
