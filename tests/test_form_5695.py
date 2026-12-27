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


def test_fuel_cell_property_is_refused_by_name(kb):
    wp = resolve(case(rce_fuel_cell_costs=4000), kb)
    assert "TODO 13.21" in str(wp.calculation["abstained"].get("residential_energy_credit"))


def test_other_credits_given_as_one_amount_are_reported_when_the_credit_is_limited(kb):
    wp = resolve(case(rce_property_costs=20000, schedule3_nonrefundable_credits=1000), kb)
    assert values(wp, "residential_energy_credit", "residential_energy_carryforward_next_year") == (4075, 1925)
    assert "fed.ind.guard.schedule_3_credit_order" in [g["rule"] for g in wp.calculation["guards_fired"]]
