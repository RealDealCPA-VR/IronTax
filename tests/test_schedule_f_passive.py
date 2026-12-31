"""A Schedule F farm without material participation (line E "No") is a passive activity: Instructions for Schedule F,
line E ("you may have to use Form 8582 to figure your allowable loss, if any, to enter on Schedule F (Form 1040),
line 34") and line 34 (prior-year unallowed losses, "PAL"). The farm goes on Form 8582 line 2 (all other passive
activities). Expected amounts are worked by hand from the Form 8582 lines."""
from decimal import Decimal

import pytest

from irontax import carryforward
from irontax.pipeline import resolve

FARM = {"schedule_f_material_participation": False, "schedule_f_all_at_risk": True}


def run(kb, year=2025, k1s=None, **facts):
    case = {"tax_year": year, "facts": {"filing_status": "single", "wages": 80000, **FARM, **facts}}
    if k1s:
        case["partnership_k1s"] = k1s
    return resolve(case, kb)


def value(wp, name):
    c = {x.name: x for x in wp.conclusions}.get(name)
    return Decimal(str(c.value if c else wp.calculation["values"][name]))


def test_passive_farm_loss_with_no_passive_income_is_not_allowed(kb):
    # Form 8582: line 2b 10,000, line 3 -10,000; no rental real estate, so no special allowance (line 9 = 0). The
    # whole loss is unallowed: Schedule F line 34 is 0 and 10,000 carries to next year.
    wp = run(kb, schedule_f_net_profit=-10000)
    assert not wp.missing_facts and not wp.calculation["abstained"]
    assert value(wp, "farm_profit") == 0
    assert value(wp, "schedule_f_unallowed_next") == 10000
    assert value(wp, "total_income") == 80000


def test_passive_farm_loss_against_passive_partnership_income(kb):
    # Form 8582 line 2a 7,000 (box 1 without material participation), line 2b 10,000: line 3 is -3,000, all unallowed
    # to the farm (the only activity with a loss). The farm's allowed loss is 7,000 (Schedule F line 34 -7,000); the
    # partnership's 7,000 is reported on Schedule E. Total income 80,000 + 7,000 - 7,000.
    k1 = {"partnership": "Alpha LP", "box1": 7000, "beginning_basis": 10000, "material_participation": False,
          "trading_business": False, "all_at_risk": True}
    wp = run(kb, k1s=[k1], schedule_f_net_profit=-10000)
    assert not wp.missing_facts and not wp.calculation["abstained"]
    assert value(wp, "farm_profit") == -7000
    assert value(wp, "schedule_f_unallowed_next") == 3000
    assert value(wp, "schedule_e_line41") == 7000
    assert value(wp, "total_income") == 80000


def test_passive_farm_profit_frees_the_prior_unallowed_loss(kb):
    # 2026: profit 15,000 with a 10,000 prior-year unallowed loss: line 2a 15,000, line 2c 10,000, line 3 +5,000, so
    # the whole prior loss is allowed and Schedule F line 34 is 15,000 - 10,000 = 5,000 ("PAL").
    wp = run(kb, year=2026, schedule_f_net_profit=15000, schedule_f_prior_unallowed=10000, ss_wages=80000)
    assert not wp.missing_facts and not wp.calculation["abstained"]
    assert value(wp, "farm_profit") == 5000
    assert value(wp, "schedule_f_unallowed_next") == 0
    assert value(wp, "total_income") == 85000


def test_the_unallowed_loss_rolls_forward(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 80000, **FARM,
                                        "schedule_f_net_profit": -10000}}
    assert carryforward.roll_forward(case, kb)["next_year"]["facts"]["schedule_f_prior_unallowed"] == 10000


@pytest.mark.parametrize("net, line34, carry, total", [
    # Instructions for Form 8582, Former Passive Activities; a 5,000 prior-year unallowed loss, material
    # participation this year, no other passive activities.
    # Net income 3,000 (not more than the prior loss): line 2a 3,000, line 2c 5,000, line 3 -2,000, so 2,000 stays
    # unallowed; 3,000 of the prior loss is allowed against the 3,000: line 34 is 0.
    (3000, 0, 2000, 80000),
    # Net income 8,000: only 5,000 (up to the prior loss) goes on Form 8582 with the 5,000 loss, line 3 is 0 and the
    # prior loss is allowed in full; the other 3,000 is not passive: line 34 is 8,000 - 5,000 = 3,000.
    (8000, 3000, 0, 83000),
    # Net loss 2,000: only the prior loss goes on Form 8582 (line 2c 5,000, line 3 -5,000, all unallowed); the
    # current-year loss is not passive and is deducted in full: line 34 is -2,000.
    (-2000, -2000, 5000, 78000),
])
def test_former_passive_farm(kb, net, line34, carry, total):
    wp = run(kb, schedule_f_net_profit=net, schedule_f_material_participation=True, schedule_f_prior_unallowed=5000,
             ss_wages=80000)
    assert not wp.missing_facts and not wp.calculation["abstained"]
    assert value(wp, "farm_profit") == line34
    assert value(wp, "schedule_f_unallowed_next") == carry
    assert value(wp, "total_income") == total


def test_farm_with_material_participation_is_unchanged(kb):
    wp = run(kb, schedule_f_net_profit=-10000, schedule_f_material_participation=True)
    assert value(wp, "farm_profit") == -10000 and value(wp, "total_income") == 70000
