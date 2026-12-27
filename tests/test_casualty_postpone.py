"""Postponing a casualty or theft gain with replacement property (section 1033; TODO 13.15 part 18)."""
from decimal import Decimal

import pytest

from irontax import casualty
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def prepare(kb, events, year=2025):
    return casualty.prepare({"casualties": events}, year, kb.registry)


COTTAGE = {"event": "Storm", "declared_disaster": False, "long_term": True,
           "properties": [{"description": "Oceanfront cottage", "basis": 18000, "insurance": 146000,
                           "replacement_cost": 144000}]}


def test_pub_547_cottage(kb):
    # Pub. 547: gain 128,000; 144,000 spent rebuilding, so 2,000 (146,000 - 144,000) is included in income.
    r = prepare(kb, [COTTAGE])
    x = r["rows"][0]["properties"][0]
    assert (x["realized_gain"], x["line4"], x["postponed_gain"], x["replacement_basis"]) == (128000, 2000, 126000, 18000)
    assert r["schedule_d"] == {"schedule_d_line11": 2000}
    assert "p547-2025-postpone" in r["authorities"] and "i4684-2025-postpone" in r["authorities"]


def test_postponed_personal_gain_does_not_offset_a_loss(kb):
    # Pub. 547: a postponed gain is not considered when figuring the loss deduction (line 4 holds only the reported gain).
    full = {**COTTAGE["properties"][0], "replacement_cost": 200000}
    loss = {"description": "Car", "basis": 9000, "fmv_before": 8000, "fmv_after": 0}
    r = prepare(kb, [{**COTTAGE, "properties": [full]},
                     {"event": "Theft", "declared_disaster": True, "long_term": True, "properties": [loss]}])
    assert r["summary"]["line13"] == 0 and r["schedule_d"] == {}


def test_pub_547_rental_home_fully_replaced(kb):
    home = {"description": "Rental home", "use": "business", "basis": 62000, "insurance": 67000, "destroyed": True,
            "net_investment_income": True, "replacement_cost": 110000}
    r = prepare(kb, [{"event": "Fire", "declared_disaster": False, "long_term": True, "properties": [home]}])
    b = r["section_b"]["properties"][0]
    assert (b["line22"], b["postponed_gain"], b["replacement_basis"]) == (0, 5000, 105000)


def machinery(**kw):
    p = {"description": "Office machinery", "use": "business", "basis": 24360, "insurance": 117000, "destroyed": True,
         "depreciation": 91640, "property_type": "1245", "net_investment_income": False,
         "replacement_cost": 114000, "replacement_other_fmv": 9000}
    p.update(kw)
    return [{"event": "Fire", "declared_disaster": False, "long_term": True, "properties": [p]}]


def test_pub_544_fire_examples_recapture_limit(kb):
    # Pub. 544 chapter 3, Example 2 (a fire): 12,000 ordinary income, nothing more reported.
    b = prepare(kb, machinery())["section_b"]["properties"][0]
    assert (b["line22"], b["recapture"], b["line33"], b["postponed_gain"]) == (12000, 12000, 0, Decimal("80640"))
    # Example 1: adjusted basis 720, depreciation 780, 1,200 received, 1,000 replacement machinery: 200 ordinary.
    b = prepare(kb, machinery(basis=720, insurance=1200, depreciation=780, replacement_cost=1000,
                              replacement_other_fmv=0))["section_b"]["properties"][0]
    assert (b["line22"], b["recapture"], b["postponed_gain"]) == (200, 200, 280)


def test_postponed_machinery_on_the_return(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000}, "casualties": machinery()}, kb)
    assert Decimal(str(wp.calculation["values"]["agi"])) == 62000


@pytest.mark.parametrize("kw, message", [
    ({"replacement_from_related_person": 1}, "replacement_from_related_person is true or false"),
    ({"related_acquired_from_unrelated": True}, "goes with replacement_from_related_person"),
    ({"insurance": 20000}, "only a gain can be postponed"),
    ({"property_type": "1250", "additional_depreciation": 0, "replacement_stock_fmv": 10000}, "replacement_stock_fmv must"),
    ({"replacement_stock_fmv": 1}, "for section 1250 property"),
    ({"property_type": None}, "property_type 1245 or 1250"),
    ({"replacement_other_fmv": 200000}, "replacement_other_fmv from 0"),
])
def test_postponement_answers_are_checked(kb, kw, message):
    events = machinery(**kw)
    events[0]["properties"][0] = {k: v for k, v in events[0]["properties"][0].items() if v is not None}
    with pytest.raises(ValueError, match=message):
        prepare(kb, events)


def test_replacement_keys_need_replacement_cost(kb):
    p = {k: v for k, v in machinery()[0]["properties"][0].items() if k != "replacement_cost"}
    with pytest.raises(ValueError, match="go with replacement_cost"):
        prepare(kb, [{"event": "Fire", "declared_disaster": False, "long_term": True, "properties": [p]}])



def test_related_person_rule_counts_condemnations(kb):
    # The machinery's 92,640 casualty gain alone is not more than 100,000, so it is postponed; with a condemned lot's
    # 10,000 gain in property_sales the year's realized gain is 102,640, and nothing is postponed.
    events = machinery(replacement_from_related_person=True)
    b = casualty.prepare({"casualties": events}, 2025, kb.registry)["section_b"]["properties"][0]
    assert b["postponed_gain"] == Decimal("80640")
    lot = {"description": "Lot", "property_type": "nondepreciable", "date_acquired": "2020-01-01",
           "date_sold": "2025-06-01", "gross_sales_price": 20000, "cost": 10000, "net_investment_income": False,
           "condemnation": True}
    out = casualty.prepare({"casualties": events, "property_sales": [lot]}, 2025, kb.registry)
    b = out["section_b"]["properties"][0]
    assert (b["line22"], b["postponed_gain"], b["replacement_basis"]) == (Decimal("92640"), 0, 114000)
    assert out["realized_gains"] == Decimal("92640") and "irc-1033-i" in out["authorities"]



def test_section_1250_d4_casualty(kb):
    # A building: adjusted basis 200,000, insurance 280,000, depreciation 50,000 (straight line). 270,000 rebuilds:
    # 10,000 recognized, all unrecaptured section 1250 gain, on line 33.
    events = [{"event": "Fire", "declared_disaster": False, "long_term": True, "properties": [
        {"description": "Building", "use": "business", "basis": 200000, "insurance": 280000, "destroyed": True,
         "depreciation": 50000, "property_type": "1250", "additional_depreciation": 0, "net_investment_income": False,
         "replacement_cost": 270000}]}]
    out = prepare(kb, events)
    b = out["section_b"]["properties"][0]
    assert (b["line22"], b["recapture"], b["unrecaptured_1250"], b["line33"], b["postponed_gain"]) == \
        (10000, 0, 10000, 10000, 70000)
    assert "irc-1250-d-4" in out["authorities"]
    # Rebuilt with land only (not section 1250 property) and 30,000 of additional depreciation: 30,000 recaptured.
    events[0]["properties"][0].update(additional_depreciation=30000, replacement_cost=280000, replacement_other_fmv=280000)
    b = prepare(kb, events)["section_b"]["properties"][0]
    assert (b["line22"], b["recapture"], b["line33"], b["postponed_gain"]) == (30000, 30000, 0, 50000)
