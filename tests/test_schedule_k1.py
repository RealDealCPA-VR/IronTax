"""Schedule K-1 (Form 1065): the partner's basis worksheet, the section 704(d) limit and where each box goes."""
from decimal import Decimal

import pytest

from irontax import schedule_k1
from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def k1(**kw):
    base = {"partnership": "P", "beginning_basis": 10000, "material_participation": True, "trading_business": False,
            "all_at_risk": True}
    base.update(kw)
    return base


def values(wp):
    return {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


def test_basis_worksheet_allocates_the_remaining_basis_pro_rata():
    # Worksheet: line 7 = 10,000 + 2,000 + 3,000 (3c) + 700 (4d 500 + 4l 200) = 15,700; line 10 = 4,000;
    # line 11a = 11,700; line 12 (box 18 code C) 300 leaves line 14 = 11,400 for 20,000 + 1,000 of losses:
    # 20,000 x 11,400 / 21,000 = 10,857.14 and 1,000 x 11,400 / 21,000 = 542.86.
    a = k1(contributions=2000, liabilities_begin=5000, liabilities_end=8000, box5=500, box18a=200, box18c=300,
           box19a=4000, box1=-20000, box9a=-1000)
    w = schedule_k1.basis(a)
    assert (w["line7"], w["line10"], w["line11a"], w["line14"]) == (15700, 4000, 11700, 11400)
    assert w["line15d"]["ordinary"] == Decimal("10857.14") and w["line15d"]["long_term"] == Decimal("542.86")
    assert w["line16"] == 11400 and w["line18"] == 0
    assert w["suspended"]["ordinary"] == Decimal("9142.86") and w["suspended"]["long_term"] == Decimal("457.14")
    f = schedule_k1.prepare([a], 2025)["facts"]
    assert f["k1_nonpassive_income"] == Decimal("-10857.14") and f["schedule_d_line12"] == Decimal("-542.86")
    assert (f["taxable_interest"], f["tax_exempt_interest"]) == (500, 200)
    assert f["k1_business_losses"] == Decimal("10857.14")


def test_suspended_losses_are_allowed_when_basis_returns():
    a = k1(beginning_basis=0, box1=15000, prior_suspended={"ordinary": "9142.86", "long_term": "457.14"})
    r = schedule_k1.prepare([a], 2025)
    w, f = r["rows"][0]["worksheet"], r["facts"]
    assert w["line11a"] == 15000 and w["line16"] == 9600 and w["line18"] == 5400
    assert f["k1_nonpassive_income"] == Decimal("5857.14") and f["schedule_d_line12"] == Decimal("-457.14")


def test_a_decrease_in_liabilities_is_a_distribution():
    w = schedule_k1.basis(k1(liabilities_begin=8000, liabilities_end=5000, box1=1000))
    assert (w["line3e"], w["line9c"], w["line11a"]) == (0, 3000, 8000)


@pytest.mark.parametrize("kw, message", [
    ({"material_participation": False, "box1": -100}, "Form 8582"),
    ({"box2": -100}, "Form 8582"),
    ({"box3": -100}, "Form 8582"),
    ({"box1": -100, "all_at_risk": False}, "Form 6198"),
    ({"box19a": 20000}, "line 11b"),
    ({"box13": 50}, "box13 is not supported"),
    ({"prior_suspended": {"charitable": 5}}, "charitable is not supported"),
    ({"box6a": 10, "box6b": 20}, "box6b"),
    ({"box1": -20000, "box14a": -20000}, "self-employment loss"),
    ({"box1": -20000, "qbi": {"amount": -20000}}, "QBI"),
])
def test_refusals(kw, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1.prepare([k1(**kw)], 2025)


def test_required_answers():
    with pytest.raises(ValueError, match="beginning_basis"):
        schedule_k1.prepare([{"box1": 5}], 2025)
    with pytest.raises(ValueError, match="material_participation"):
        schedule_k1.prepare([{"beginning_basis": 0, "box1": 5}], 2025)
    with pytest.raises(ValueError, match="trading_business"):
        schedule_k1.prepare([{"beginning_basis": 0, "box1": 5, "material_participation": True}], 2025)
    with pytest.raises(ValueError, match="all_at_risk"):
        schedule_k1.prepare([{"beginning_basis": 900, "box1": -5, "material_participation": True,
                              "trading_business": False}], 2025)
    with pytest.raises(ValueError, match="box4b_net_investment_income"):
        schedule_k1.prepare([{"beginning_basis": 0, "box4b": 5}], 2025)


def test_passive_and_portfolio_items_reach_form_8960_and_the_eic_worksheet():
    f = schedule_k1.prepare([k1(material_participation=False, box1=4000, box2=3000, box7=500, box10=700),
                             k1(box1=9000, box10=-200)], 2025)["facts"]
    assert f["k1_passive_income"] == 7000 and f["k1_nonpassive_income"] == 9000 and f["k1_royalties"] == 500
    assert f["f8960_line4_k1"] == 7500                      # passive boxes 1-2 and royalties; not the nonpassive box 1
    assert f["f4797_section_1231"] == 500 and f["f8960_line5b"] == 200   # the nonpassive box 10 loss comes out
    assert f["eic_ws1_passive_income"] == 7000 and f["eic_ws1_royalty_rental_income"] == 500


def test_a_trading_partnership_is_net_investment_income():
    f = schedule_k1.prepare([k1(box1=9000, trading_business=True)], 2025)["facts"]
    assert f["f8960_line4_k1"] == 9000


def test_pipeline_puts_a_general_partners_k1_on_the_return(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000, "ss_wages": 50000},
            "partnership_k1s": [k1(box1=20000, box4a=10000, box14a=30000, box5=1000, box7=500,
                                   qbi={"amount": 20000})]}
    v = values(resolve(case, kb))
    assert v["schedule_e_line41"] == 30500                    # Schedule E lines 26 (500) and 32 (30,000)
    assert v["total_income"] == 81500                        # 50,000 + 1,000 + 30,500
    # Schedule SE: 30,000 x 92.35% = 27,705; 27,705 x 12.4% = 3,435.42 and x 2.9% = 803.45 (803.445 rounded)
    assert v["se_tax"] == Decimal("4238.87")
    # QBI: box 20 code Z 20,000 less the deductible part of SE tax (2,119.44) = 17,880.56; 20% = 3,576.11
    assert v["qbi_deduction_line"] == Decimal("3576.11")


def test_the_k1_guard_now_names_other_flow_through_entities(kb):
    r = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 1000, "has_k1_income": True},
                 ["total_income"])
    fired = [g for g in r.guards_fired if g["rule"] == "fed.ind.guard.k1"]
    assert fired and "S corporation" in fired[0]["provision"]


@pytest.mark.parametrize("year, limit", [(2024, 305000), (2025, 313000), (2026, 256000)])
def test_form_461_screen_refuses_business_losses_over_the_threshold(kb, year, limit):
    facts = {"filing_status": "single", "wages": 900000, "k1_business_losses": limit - 3000,
             "k1_nonpassive_income": -(limit - 3000)}
    r = evaluate(kb.registry, year, facts, ["schedule_e_line41"])
    assert r.values["schedule_e_line41"] == -(limit - 3000)
    r = evaluate(kb.registry, year, {**facts, "k1_business_losses": limit - 2999}, ["schedule_e_line41"])
    assert "schedule_e_line41" not in r.values
