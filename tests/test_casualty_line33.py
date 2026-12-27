"""Casualty gains on depreciated property: Form 4797 Part III and Form 4684 line 33 (TODO 13.15 part 13)."""
from decimal import Decimal

import pytest

from irontax import casualty, form4797
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def fire(**prop):
    return [{"event": "Fire", "declared_disaster": False, "long_term": True,
             "properties": [{"description": "x", "use": "business", "destroyed": True, "net_investment_income": False,
                             **prop}]}]


def agi(kb, events):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000}, "casualties": events}, kb)
    return Decimal(str(wp.calculation["values"]["agi"])), wp


def test_equipment_gain_is_all_recapture(kb):
    events = fire(description="Machine", basis=10000, insurance=25000, depreciation=30000, property_type="1245")
    r = casualty.prepare({"casualties": events}, 2025, kb.registry)
    p = r["section_b"]["properties"][0]
    # Line 22 gain 15,000; section 1245 recapture is the smaller of the gain or the 30,000 depreciation: all of it.
    assert (p["line22"], p["recapture"], p["line33"]) == (15000, 15000, 0)
    assert r["form_4797"]["f4797_ordinary"] == 15000 and r["form_4797"]["f4797_section_1231"] == 0
    assert agi(kb, events)[0] == 65000


def test_building_gain_goes_to_line_33_with_unrecaptured_1250_gain(kb):
    events = fire(description="Building", basis=200000, insurance=280000, depreciation=50000, property_type="1250",
                  additional_depreciation=0)
    r = casualty.prepare({"casualties": events}, 2025, kb.registry)
    p = r["section_b"]["properties"][0]
    # Gain 80,000: no additional depreciation, so no recapture; 50,000 is unrecaptured section 1250 gain; line 33 is
    # 80,000, line 36 80,000, line 39 80,000 to Form 4797 line 3 (section 1231 gain).
    assert (p["recapture"], p["unrecaptured_1250"], p["line33"]) == (0, 50000, 80000)
    assert r["form_4797"]["f4797_section_1231"] == 80000 and r["form_4797"]["f4797_unrecaptured_1250_property"] == 50000
    assert agi(kb, events)[0] == 130000


@pytest.mark.parametrize("prop, message", [
    ({"property_type": "x"}, "property_type 1245 or 1250"),
    ({"property_type": "1250"}, "additional_depreciation"),
    ({"property_type": "1250", "additional_depreciation": 99999}, "more than the depreciation"),
])
def test_line_33_answers_are_checked(kb, prop, message):
    with pytest.raises(ValueError, match=message):
        casualty.prepare({"casualties": fire(basis=10000, insurance=25000, depreciation=30000, **prop)}, 2025,
                         kb.registry)


def test_part3_split_matches_sales():
    assert form4797.part3_split("1245", Decimal(100), Decimal(40)) == (40, 0)
    assert form4797.part3_split("1250", Decimal(100), Decimal(40), Decimal(10)) == (10, 30)


# ---- property used as an employee (TODO 13.15 part 14)
def test_employee_property_loss_is_not_deducted_or_netted(kb):
    art = {"description": "Office art", "use": "business", "basis": 10000, "insurance": 25000,
           "net_investment_income": False}
    laptop = {"description": "Laptop used as an employee", "use": "employee", "basis": 2000, "destroyed": True}
    events = [{"event": "Fire", "declared_disaster": False, "long_term": True, "properties": [art, laptop]}]
    r = casualty.prepare({"casualties": events}, 2025, kb.registry)
    # The 2,000 employee loss is not netted: line 39 is the whole 15,000 gain.
    assert r["section_b"]["line39"] == 15000 and r["employee_property"][0]["line27"] == 2000
    assert r["employee_property"][0]["deductible"] is False
    assert agi(kb, events)[0] == 65000


def test_employee_property_gain_is_a_gain(kb):
    # Form 4684 line 22: a gain goes on line 29 or 34, column (c) (gains includible in income), whatever the use; only
    # an employee property loss is kept out of the netting. 1,000 gain on the laptop, 400 loss on a rental's fence.
    laptop = {"description": "Laptop", "use": "employee", "basis": 2000, "insurance": 3000}
    fence = {"description": "Rental fence", "use": "business", "basis": 400, "destroyed": True,
             "net_investment_income": True}
    events = [{"event": "Storm", "declared_disaster": False, "long_term": True, "properties": [laptop, fence]}]
    r = casualty.prepare({"casualties": events}, 2025, kb.registry)
    assert r["employee_property"] == [] and r["section_b"]["line39"] == 600
    assert r["form_4797"]["f4797_section_1231"] == 600 and r["form_4797"]["f8960_line5b"] == 0
    assert agi(kb, events)[0] == 50600


# ---- collectibles (TODO 13.15 part 16)
PAINTING = {"event": "Theft of a painting", "declared_disaster": False, "long_term": True,
            "properties": [{"description": "Painting", "basis": 10000, "insurance": 50000, "collectible": True}]}


def test_collectible_gain_goes_to_the_28_percent_worksheet(kb):
    r = casualty.prepare({"casualties": [PAINTING]}, 2025, kb.registry)
    assert r["schedule_d"] == {"schedule_d_line11": 40000, "collectibles_gain_other_forms": 40000}


def test_collectible_gain_is_taxed_at_28_percent_not_15(kb):
    def tax(event):
        wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000}, "casualties": [event]}, kb)
        return Decimal(str(wp.calculation["values"]["total_tax"]))
    plain = {**PAINTING, "properties": [{**PAINTING["properties"][0], "collectible": False}]}
    # the same 40,000 long-term gain: at 15% as an ordinary capital gain, at up to 28% as collectibles gain
    assert tax(PAINTING) > tax(plain)


def test_short_term_collectible_is_refused(kb):
    with pytest.raises(ValueError, match="one year or less"):
        casualty.prepare({"casualties": [{**PAINTING, "long_term": False}]}, 2025, kb.registry)
