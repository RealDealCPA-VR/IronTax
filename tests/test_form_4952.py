"""Form 4952: investment interest expense limited to net investment income, then Schedule A line 9."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

BASE = {"filing_status": "single", "wages": 100000, "salt_income_or_sales_taxes": 10000,
        "mortgage_interest_form_1098": 9000}


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def values(wp):
    return {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_investment_interest_is_limited_to_net_investment_income(kb, year):
    # Line 3 = 8,000; line 4c = 5,000 - 1,000 = 4,000 = line 4h = line 6; line 8 = 4,000, line 7 = 4,000.
    # Schedule A = 10,000 + 9,000 + 4,000 = 23,000.
    wp = resolve({"tax_year": year, "facts": {**BASE, "f4952_line1": 8000, "f4952_line4a": 5000, "f4952_line4b": 1000}}, kb)
    v = values(wp)
    assert (v["form_4952_line8"], v["form_4952_line7"], v["schedule_a_total"]) == (4000, 4000, 23000)


def test_carryover_gain_election_and_expenses(kb):
    # Line 3 = 3,000 + 2,500 = 5,500; line 4c 2,000; line 4f = 6,000 - 4,000 = 2,000; line 4g 1,500 (at most 1,000 +
    # 4,000); line 4h 5,500; line 5 500; line 6 5,000; line 8 5,000; line 7 500.
    facts = {**BASE, "f4952_line1": 3000, "f4952_line2": 2500, "f4952_line4a": 3000, "f4952_line4b": 1000,
             "f4952_line4d": 6000, "form_4952_line4e": 4000, "form_4952_line4g": 1500, "f4952_line5": 500}
    v = values(resolve({"tax_year": 2025, "facts": facts}, kb))
    assert (v["form_4952_line8"], v["form_4952_line7"]) == (5000, 500)


def test_line_4a_is_asked(kb):
    wp = resolve({"tax_year": 2025, "facts": {**BASE, "f4952_line1": 8000}}, kb)
    assert "f4952_line4a" in [m["name"] for m in wp.missing_facts]


@pytest.mark.parametrize("extra, message", [
    ({"investment_interest": 100}, "not both"),
    ({"f4952_line4b": 6000}, "line 4b"),
    ({"form_4952_line4e": 1}, "line 4e"),
    ({"form_4952_line4g": 1001}, "line 4g"),
])
def test_refused_by_name(kb, extra, message):
    facts = {**BASE, "f4952_line1": 8000, "f4952_line4a": 5000, "f4952_line4b": 1000, **extra}
    abstained = resolve({"tax_year": 2025, "facts": facts}, kb).calculation["abstained"]
    assert any(message in reason for reason in abstained.values())


def test_without_form_4952_lines_schedule_a_line_9_is_as_stated(kb):
    v = values(resolve({"tax_year": 2025, "facts": {**BASE, "investment_interest": 700}}, kb))
    assert v["schedule_a_total"] == Decimal(19700)


def test_form_4952_lines_stated_as_zero_leave_line_9_as_stated(kb):
    # An organizer that answers every line: Form 4952 lines 1 and 2 at zero do not displace Schedule A line 9.
    facts = {**BASE, "investment_interest": 700, "f4952_line1": 0, "f4952_line2": 0}
    assert values(resolve({"tax_year": 2025, "facts": facts}, kb))["schedule_a_total"] == Decimal(19700)
