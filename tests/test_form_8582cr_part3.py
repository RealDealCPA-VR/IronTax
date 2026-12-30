"""Form 8582-CR line 2 and Part III (TODO 13.16): rehabilitation credits from rental real estate and low-income
housing credits for property placed in service (or an interest acquired) before 1990.

Hand-worked from the 2025 Form 8582-CR and its instructions (lines 17-30, the line 27 worksheet) and the 2025 Tax
Table / Tax Computation Worksheet (single: 10% to 11,925, 12% to 48,475, 22% to 103,350, 24% to 197,300)."""
import pytest

from irontax import carryforward, schedule_k1, schedule_k1s
from irontax.pipeline import resolve

PRE_1990 = {"box2": -3000, "low_income_housing_before_1990": True, "active_participation": False}


def k1(**kw):
    base = {"partnership": "P", "beginning_basis": 50000, "material_participation": False, "trading_business": False,
            "all_at_risk": True, "credits_from_passive_activity": True}
    base.update(kw)
    return base


def values(wp):
    return {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


def test_a_pre_1990_low_income_housing_credit_goes_to_line_2a():
    f = schedule_k1.prepare([k1(box15c=4000, **PRE_1990)], 2025)["facts"]
    assert (f["f8582cr_line2a_specified"], f["f8582cr_line3a_specified"], f["gbc_specified_current"]) == (4000, 0, 0)
    s = {"corporation": "S", "beginning_stock_basis": 0, "material_participation": True, "trading_business": False,
         "all_at_risk": True, "box1": 20000, "box13c": 10, "credits_from_passive_activity": True,
         "low_income_housing_before_1990": True}
    f = schedule_k1s.prepare([s], 2025)["totals"]["facts"]
    assert f["f8582cr_line2a_specified"] == 10


def test_part_iii_special_allowance(kb):
    # Single, wages 60,000; the 3,000 rental loss is suspended (no active participation), so taxable income is 44,250
    # (Tax Table 5,075) and modified AGI 60,000. Lines 6 and 16 zero, line 7 = line 19 = line 20 = 4,000. Lines 21-26:
    # 250,000 - 60,000 = 190,000 x 50% = 95,000, limited to 25,000, less Form 8582 line 9 (0) = 25,000. Line 27:
    # A 44,250, B 5,075, C 25,000, D 19,250 (midpoint 19,275: 1,192.50 + 12% x 7,350 = 2,074.50 -> 2,075), F 3,000.
    # Line 30 = min(4,000, 3,000 - 0) = 3,000 = line 37; 1,000 carries to line 2b.
    c = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
         "partnership_k1s": [k1(box15c=4000, **PRE_1990)]}
    wp = resolve(c, kb)
    v = values(wp)
    assert v["taxable_income"] == 44250
    assert (v["f8582cr_line30"], v["f8582cr_line37"], v["f8582cr_unallowed_specified_line2"]) == (3000, 3000, 1000)
    assert v["general_business_credit"] == 3000 and v["total_tax"] == 2075
    nxt = carryforward.roll_forward(c, kb)["next_year"]
    assert nxt["facts"]["f8582cr_line2b_specified"] == 1000


@pytest.mark.parametrize("wages, allowed", [
    # Modified AGI 210,000: line 23 40,000, line 24 20,000. Taxable income 194,250 (Tax Computation Worksheet:
    # 17,651 + 24% x 90,900 = 39,467); line 27 D 174,250 (17,651 + 24% x 70,900 = 34,667), F 4,800. Line 30 =
    # min(6,000, 4,800) = 4,800.
    (210000, 4800),
    # Modified AGI 250,000 or more: no special allowance (line 22 at least line 21 -> line 30 zero).
    (260000, 0),
])
def test_part_iii_phases_out_between_200000_and_250000(kb, wages, allowed):
    c = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": wages},
         "partnership_k1s": [k1(box15c=6000, **PRE_1990)]}
    v = values(resolve(c, kb))
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_specified_line2"]) == (allowed, 6000 - allowed)


def test_married_filing_separately_living_together_gets_no_part_iii(kb):
    c = {"tax_year": 2025, "facts": {"filing_status": "mfs", "wages": 60000, "mfs_lived_apart_all_year": False},
         "partnership_k1s": [k1(box15c=4000, **PRE_1990)]}
    v = values(resolve(c, kb))
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_specified_line2"]) == (0, 4000)
