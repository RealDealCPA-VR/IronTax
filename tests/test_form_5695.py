"""Form 5695 Part I: the residential clean energy credit, its carryforward and Schedule 8812 Credit Limit Worksheet B
(TODO 13.21)."""
import pytest

from irontax import carryforward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def case(year=2025, **facts):
    return {"tax_year": year, "facts": {"filing_status": "single", "wages": 60000, **facts}}


def values(wp, *names):
    v = wp.calculation["values"]
    return tuple(v.get(n) for n in names)


def test_a_credit_over_the_tax_carries_forward(kb):
    # 2025 single: 60,000 - 15,750 = 44,250 of taxable income; Tax Table 5,075. 30% x 20,000 = 6,000, of which the
    # 5,075 of tax allows 5,075 (Form 5695 line 15) and 925 carries to 2026 (line 16).
    wp = resolve(case(rce_property_costs=20000), kb)
    assert values(wp, "residential_energy_credit", "residential_energy_carryforward_next_year", "total_tax") == (
        5075, 925, 0)
    nxt = carryforward.roll_forward(case(rce_property_costs=20000), kb)
    assert nxt["next_year"]["facts"]["residential_energy_carryforward"] == 925


def test_credit_limit_worksheet_b_puts_the_energy_credit_before_the_refundable_ctc(kb):
    # 2025 MFJ, one child, wages 40,000: taxable income 8,500, Tax Table 853; Schedule 8812 line 12 = 2,200.
    base = {"filing_status": "mfj", "wages": 40000, "qualifying_children_under_17": 1, "taxpayer_valid_ssn": True,
            "eic_qualifying_children": 0}
    wp = resolve({"tax_year": 2025, "facts": base}, kb)
    assert values(wp, "ctc_odc_nonrefundable", "additional_child_tax_credit") == (853, 1347)
    # With 3,000 of solar (900): Worksheet B line 13 = min(1,700, 15% x 37,500) = 1,700, line 14 = 500; the energy
    # credit is limited to 853 - 500 = 353 (547 carried). Worksheet A line 4 = 353, so the CTC is 500 and the ACTC 1,700.
    wp = resolve({"tax_year": 2025, "facts": {**base, "rce_property_costs": 3000}}, kb)
    assert values(wp, "residential_energy_credit", "residential_energy_carryforward_next_year", "ctc_odc_nonrefundable",
                  "additional_child_tax_credit", "total_tax") == (353, 547, 500, 1700, 0)


def test_2026_takes_only_the_carryforward(kb):
    wp = resolve(case(2026, residential_energy_carryforward=1000), kb)
    assert values(wp, "residential_energy_credit", "residential_energy_carryforward_next_year") == (1000, 0)
    wp = resolve(case(2026, rce_property_costs=5000), kb)
    assert "only the carryforward" in str(wp.calculation["abstained"].get("residential_energy_credit"))


FUEL_CELL = {"rce_fuel_cell_costs": 6000, "rce_fuel_cell_main_home": True, "rce_fuel_cell_kw": 1.2}


def test_fuel_cell_property_is_limited_by_its_capacity(kb):
    # Form 5695 lines 8-11: 30% x 6,000 = 1,800; 2025 in half kW increments: 1.2 kW is 1.0 kW, x $1,000 = 1,000.
    wp = resolve(case(**FUEL_CELL), kb)
    assert values(wp, "residential_energy_credit", "residential_energy_carryforward_next_year") == (1000, 0)
    # 2024's line 10 is the capacity x $1,000 with no increments: 1,200.
    wp = resolve(case(2024, **FUEL_CELL), kb)
    assert values(wp, "residential_energy_credit", "residential_energy_carryforward_next_year") == (1200, 0)
    # Under 0.5 kW the property does not qualify.
    wp = resolve(case(**{**FUEL_CELL, "rce_fuel_cell_kw": 0.4}), kb)
    assert values(wp, "residential_energy_credit") == (0,)


def test_fuel_cell_property_adds_to_the_other_property(kb):
    # Line 13 = line 6b (30% x 10,000 = 3,000) + line 11 (1,000) = 4,000, within the 5,075 of tax.
    wp = resolve(case(rce_property_costs=10000, **FUEL_CELL), kb)
    assert values(wp, "residential_energy_credit", "total_tax") == (4000, 1075)


def test_fuel_cell_joint_occupants_share_the_cost_limit(kb):
    # Instructions for Form 5695, Joint occupancy example: 5 kW, $1,667 x 10 = 16,670 x 12,000 / 20,000 = 10,002
    # allocable to Ava; 30% = 3,000.60, under the 5 kW x $1,000 = 5,000 of line 10.
    wp = resolve(case(rce_fuel_cell_costs=12000, rce_fuel_cell_main_home=True, rce_fuel_cell_kw=5,
                      rce_fuel_cell_joint_occupancy=True, rce_fuel_cell_all_occupants_paid=20000), kb)
    assert values(wp, "residential_energy_credit") == (3000.6,)


def test_fuel_cell_questions_and_refusals(kb):
    wp = resolve(case(rce_fuel_cell_costs=6000), kb)
    assert wp.calculation["missing_facts"] == ["rce_fuel_cell_main_home"]
    wp = resolve(case(rce_fuel_cell_costs=6000, rce_fuel_cell_main_home=False), kb)
    assert values(wp, "residential_energy_credit") == (0,)
    wp = resolve(case(2026, **FUEL_CELL), kb)
    assert "after 2025" in str(wp.calculation["abstained"].get("residential_energy_credit"))
    wp = resolve(case(**FUEL_CELL, rce_fuel_cell_joint_occupancy=True, rce_fuel_cell_all_occupants_paid=5000), kb)
    assert "cannot be less than" in str(wp.calculation["abstained"].get("residential_energy_credit"))


def test_other_credits_given_as_one_amount_are_reported_when_the_credit_is_limited(kb):
    wp = resolve(case(rce_property_costs=20000, schedule3_nonrefundable_credits=1000), kb)
    assert values(wp, "residential_energy_credit", "residential_energy_carryforward_next_year") == (4075, 1925)
    assert "fed.ind.guard.schedule_3_credit_order" in [g["rule"] for g in wp.calculation["guards_fired"]]
