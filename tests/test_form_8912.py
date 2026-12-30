"""Form 8912, credit to holders of tax credit bonds, from Schedule K-1 codes AP-AU (TODO 13.16 part 70), worked by hand
from the stored Form 8912 and its instructions (Rev. December 2024), the 2025 Tax Table, and the Instructions for
Form 1065 (the partnership reports the credit as box 5 interest, so nothing more is added to income)."""
from decimal import Decimal

import pytest

from irontax import carryforward, schedule_k1
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def k1(**kw):
    return {"partnership": "P", "beginning_basis": 10000, "material_participation": True, "trading_business": False,
            "all_at_risk": True, "box5": 1000, **kw}


def run(kb, wages, facts=None, **k1s):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": wages, **(facts or {})},
                  "partnership_k1s": [k1(**k1s)]}, kb)
    merged = {**{t["step"]: t["result"] for t in wp.calculation["trace"]}, **wp.calculation["values"]}
    return wp, {k: Decimal(str(x)) if isinstance(x, (int, float)) and not isinstance(x, bool) else x
                for k, x in merged.items()}


def test_new_clean_renewable_energy_bond_credit(kb):
    # Wages 100,000 and 1,000 of box 5 interest: taxable income 101,000 - 15,750 = 85,250. Form 8912 lines 7-9: Tax
    # Table 85,250-85,300 (85,275: 5,578.50 + 22% x 36,800 = 13,674.50) 13,675; no other credits, so line 11 13,675.
    # Code AQ 1,000: line 2 and line 4 1,000; line 12 = min(1,000, 13,675) = 1,000 on Schedule 3 line 6k.
    _, base = run(kb, 100000)
    wp, v = run(kb, 100000, box15aq=1000)
    assert v["taxable_income"] == Decimal("85250") == base["taxable_income"]
    assert (v["f8912_line4"], v["f8912_line11"], v["bond_credit"]) == (Decimal("1000"), Decimal("13675"), Decimal("1000"))
    assert base["total_tax"] - v["total_tax"] == Decimal("1000")
    nxt = carryforward.roll_forward({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000},
                                     "partnership_k1s": [k1(box15aq=1000)]}, kb)["next_year"]["facts"]
    assert "f8912_carryforward" not in nxt


def test_credit_limited_by_tax_carries_forward(kb):
    # Wages 16,000: taxable income 17,000 - 15,750 = 1,250; Tax Table 1,250-1,275 (10% of 1,262.50) 126 = line 11.
    # A build America bond credit (code AU) of 1,000: line 12 126; the other 874 carries to next year.
    wp, v = run(kb, 16000, box15au=1000)
    assert (v["f8912_line11"], v["bond_credit"], v["total_tax"]) == (Decimal("126"), Decimal("126"), 0)
    nxt = carryforward.roll_forward({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 16000},
                                     "partnership_k1s": [k1(box15au=1000)]}, kb)["next_year"]["facts"]
    assert Decimal(str(nxt["f8912_carryforward"])) == Decimal("874")
    # Next year line 3 takes it: with the same return, 126 more is allowed and 748 carries on.
    wp, v = run(kb, 16000, facts={"f8912_carryforward": 874})
    assert (v["f8912_line4"], v["bond_credit"]) == (Decimal("874"), Decimal("126"))


def test_creb_limited_to_the_interests_share_of_tax(kb):
    # As the first test with a CREB credit (code AP) of 100 and 1,000 of taxable income from the interest: limit
    # 13,675 x 1,000 / 85,250 = 160.41, so the whole 100 is allowed.
    wp, v = run(kb, 100000, box15ap=100, creb_taxable_income=1000)
    assert v["bond_credit"] == Decimal("100")
    # A CREB credit of 1,000: line 12 = 160.41, and the unused 839.59 may be deducted (by trial and error): refused.
    wp, v = run(kb, 100000, box15ap=1000, creb_taxable_income=1000)
    assert v["f8912_line12"] == Decimal("160.41")
    assert any("unused clean renewable energy bond" in str(u) for u in wp.unsupported), wp.unsupported


def test_s_corporation_box_13_code_au(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000},
            "s_corporation_k1s": [{"corporation": "S", "beginning_stock_basis": 0, "material_participation": True,
                                   "trading_business": False, "all_at_risk": True, "box4": 1000, "box13au": 500}]}
    # Box 13 code AU 500 (box 4 interest 1,000 already reported): the tax of the first test, 13,675, less 500.
    wp = resolve(case, kb)
    trace = {t["step"]: t["result"] for t in wp.calculation["trace"]}
    assert Decimal(str(trace["bond_credit"])) == Decimal("500")
    assert Decimal(str(wp.calculation["values"]["total_tax"])) == Decimal("13175")


def test_creb_needs_its_taxable_income_and_stated_credit_is_not_doubled(kb):
    with pytest.raises(ValueError, match="creb_taxable_income"):
        schedule_k1.prepare([k1(box15ap=100)], 2025)
    wp, _ = run(kb, 100000, facts={"schedule3_nonrefundable_credits": 300, "mtc_schedule3_line6k": 300}, box15aq=1000)
    assert any("count the credit twice" in str(u) for u in wp.unsupported), wp.unsupported
