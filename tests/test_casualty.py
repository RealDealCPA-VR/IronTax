"""Form 4684 Section A (TODO 13.15 part 1): personal casualty and theft losses and gains."""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

ROOT = Path(__file__).resolve().parents[1]
KB = load_knowledge()
BASE = {"filing_status": "single", "wages": 100000, "salt_real_estate_taxes": 6000, "mortgage_interest_form_1098": 9000}


def run(casualties, year=2025, **facts):
    return resolve({"tax_year": year, "facts": {**BASE, **facts}, "casualties": casualties}, KB)


def v(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


HURRICANE = {"event": "Hurricane", "declared_disaster": True, "long_term": True, "properties": [
    {"description": "Home", "basis": 300000, "insurance": 40000, "fmv_before": 450000, "fmv_after": 380000},
    {"description": "Car", "basis": 20000, "insurance": 20000, "fmv_before": 15000, "fmv_after": 0}]}


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_declared_disaster_loss_on_schedule_a(year):
    wp = run([HURRICANE], year=year)
    # Home: smaller of basis 300,000 or the 70,000 drop, less 40,000 insurance = 30,000; car: 15,000 - 20,000 -> 0.
    assert wp.form_4684["line14"] == Decimal("29900")
    assert v(wp, "agi") == 100000
    assert v(wp, "deduction") == 6000 + 9000 + 29900 - 10000


def test_loss_below_ten_percent_of_agi_is_lost():
    small = {**HURRICANE, "properties": [{"basis": 50000, "insurance": 0, "fmv_before": 60000, "fmv_after": 52000}]}
    with_loss, without = run([small]), resolve({"tax_year": 2025, "facts": BASE}, KB)
    assert with_loss.form_4684["line14"] == Decimal("7900")
    assert v(with_loss, "deduction") == v(without, "deduction")


def test_undeclared_loss_only_offsets_casualty_gains():
    theft = {"event": "Burglary", "declared_disaster": False, "long_term": True,
             "properties": [{"description": "Jewelry", "basis": 8000, "fmv_before": 9000, "fmv_after": 0}]}
    gain = {"event": "Fire", "declared_disaster": True, "long_term": True,
            "properties": [{"description": "Boat", "basis": 10000, "insurance": 13000}]}
    wp = run([theft, gain])
    # Theft line 12 = 7,900, limited to the 3,000 gain on line 13 (Worksheet 1-1): line 14 = 3,000, no net gain or loss.
    assert (wp.form_4684["line13"], wp.form_4684["line14"]) == (3000, 3000)
    assert wp.form_4684["schedule_d"] == {}
    assert v(wp, "agi") == 100000


def test_net_gain_goes_to_schedule_d_by_holding_period():
    events = [{"event": "Fire", "declared_disaster": True, "long_term": True,
               "properties": [{"description": "Cabin", "basis": 50000, "insurance": 80000}]},
              {"event": "Theft", "declared_disaster": False, "long_term": False,
               "properties": [{"description": "Bike", "basis": 1000, "insurance": 3000}]}]
    wp = run(events)
    assert wp.form_4684["schedule_d"] == {"schedule_d_line11": Decimal("30000"), "schedule_d_line4": Decimal("2000")}
    assert v(wp, "agi") == 132000


def test_net_gain_adds_to_a_stated_schedule_d_line():
    events = [{"event": "Fire", "declared_disaster": True, "long_term": True,
               "properties": [{"basis": 50000, "insurance": 55000}]}]
    assert v(run(events, schedule_d_line11=1000), "agi") == 106000


@pytest.mark.parametrize("bad, msg", [
    ({**HURRICANE, "qualified_disaster": 1}, "qualified_disaster is true or false"),
    ({k: x for k, x in HURRICANE.items() if k != "declared_disaster"}, "declared_disaster"),
    ({**HURRICANE, "properties": [{"basis": 1000, "insurance": 0}]}, "fmv_before and fmv_after"),
    ({**HURRICANE, "properties": [{"insurance": 0, "fmv_before": 1, "fmv_after": 0}]}, "basis"),
    ({**HURRICANE, "properties": [{"basis": -1, "fmv_before": 1, "fmv_after": 0}]}, "not negative"),
    ({**HURRICANE, "propertys": []}, "unknown keys"),
    ({"declared_disaster": True, "properties": []}, "event"),
])
def test_bad_events_are_refused(bad, msg):
    with pytest.raises(ValueError, match=msg):
        run([bad])


def test_gain_without_holding_period_is_refused():
    with pytest.raises(ValueError, match="long_term"):
        run([{"event": "Fire", "declared_disaster": True, "properties": [{"basis": 1, "insurance": 5}]}])


def test_stated_line_15_with_casualties_is_refused():
    with pytest.raises(ValueError, match="casualty_theft_losses"):
        run([HURRICANE], casualty_theft_losses=500)


def test_casualties_only_on_a_1040():
    with pytest.raises(ValueError):
        resolve({"tax_year": 2025, "return": "1041", "facts": {}, "casualties": [HURRICANE]}, KB)


def test_work_product_shows_form_4684():
    wp = run([HURRICANE])
    assert "Section A: personal-use property" in wp.to_markdown()
    assert Decimal(str(wp.to_dict()["form_4684"]["line14"])) == 29900


def test_example_resolves():
    wp = resolve(json.loads((ROOT / "examples" / "casualty-4684.json").read_text()), KB)
    assert not wp.calculation["abstained"] and not wp.missing_facts


# ---- Section B (TODO 13.15 part 2): business and income-producing property
VAN = {"description": "Delivery van", "use": "business", "long_term": True, "basis": 30000, "insurance": 18000,
       "destroyed": True, "depreciation": 20000, "net_investment_income": False}
PAINTING = {"description": "Painting held for investment", "use": "income_producing", "long_term": True,
            "basis": 5000, "destroyed": True}


def test_section_b_losses_go_to_form_4797_and_schedule_a():
    wp = run([{"event": "Theft and fire", "declared_disaster": False, "properties": [VAN, PAINTING]}], wages=90000)
    b = wp.form_4684["section_b"]
    assert (b["line38a"], b["line38b"], b["line39"]) == (-12000, 5000, 0)
    assert v(wp, "agi") == 78000          # the 12,000 ordinary loss on Form 4797 line 14
    assert wp.form_4684["events"] == []    # no personal-use property: no Section A and no $100 reduction


def test_section_b_net_gain_is_section_1231():
    art = {"description": "Office art", "use": "business", "long_term": True, "basis": 10000, "insurance": 25000,
           "net_investment_income": False}
    tools = {"description": "Equipment", "use": "business", "long_term": True, "basis": 8000, "insurance": 1000,
             "fmv_before": 9000, "fmv_after": 3000, "depreciation": 2000, "net_investment_income": False}
    wp = run([{"event": "Flood", "declared_disaster": True, "properties": [art, tools]}], year=2026, wages=150000)
    assert wp.form_4684["section_b"]["line39"] == 10000
    assert v(wp, "agi") == 160000


def test_section_b_short_term_gain_is_ordinary():
    coin = {"description": "Rare coin", "use": "income_producing", "long_term": False, "basis": 4000, "insurance": 6000}
    wp = run([{"event": "Theft", "declared_disaster": False, "properties": [coin]}], year=2024, wages=50000)
    assert wp.form_4684["section_b"]["line31"] == 2000
    assert v(wp, "agi") == 52000


def test_sections_a_and_b_in_one_event():
    wp = run([{**HURRICANE, "properties": HURRICANE["properties"] + [PAINTING]}])
    assert wp.form_4684["line14"] == Decimal("29900")
    assert wp.form_4684["section_b"]["line38b"] == 5000
    assert v(wp, "deduction") == 6000 + 9000 + 19900 + 5000
    assert "Section B" in wp.to_markdown()


@pytest.mark.parametrize("bad, msg", [
    ({**VAN, "insurance": 40000}, "Part III"),
    ({k: x for k, x in VAN.items() if k != "long_term"}, "long_term"),
    ({k: x for k, x in VAN.items() if k != "net_investment_income"}, "net_investment_income"),
    ({**VAN, "use": "employee"}, "use is one of"),
    ({**VAN, "destroyed": False}, "fmv_before and fmv_after"),
    ({**VAN, "colour": "red"}, "unknown keys"),
    ({"description": "Home", "basis": 1, "fmv_before": 1, "fmv_after": 0, "destroyed": True}, "business keys"),
])
def test_bad_business_property_is_refused(bad, msg):
    with pytest.raises(ValueError, match=msg):
        run([{"event": "Fire", "declared_disaster": False, "properties": [bad]}])
