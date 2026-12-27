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
