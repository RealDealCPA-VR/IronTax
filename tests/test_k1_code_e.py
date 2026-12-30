"""Schedule K-1 box 15 code E and box 20 code D (S corporation box 13 code E and box 17 code C): qualified
rehabilitation expenditures on Form 3468 Part VII (TODO 13.16).

Line 1j is line 1g times 4% (f3468-YYYY; "the 4% credit ... allowed ratably over a 5-year period", i3468-2025), a
specified credit (Form 3800 Part III line 4k). Hand-worked figures; the Form 8582-CR Part III arithmetic is the one in
tests/test_form_8582cr_part3.py."""
import pytest

from irontax import schedule_k1, schedule_k1s
from irontax.pipeline import resolve


def k1(**kw):
    base = {"partnership": "P", "beginning_basis": 50000, "material_participation": False, "trading_business": False,
            "all_at_risk": True, "credits_from_passive_activity": True, "rehabilitation_credit_period": True,
            "active_participation": False}
    base.update(kw)
    return base


def values(wp):
    return {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


def test_code_e_is_four_percent_on_form_8582_cr_line_2a():
    # 100,000 x 4% = 4,000 from a passive rental real estate activity: Form 8582-CR line 2a (specified).
    f = schedule_k1.prepare([k1(box2=-3000, box15e=100000)], 2025)["facts"]
    assert (f["f8582cr_line2a_specified"], f["gbc_specified_current"]) == (4000, 0)
    # Box 20 code D from a passive non-rental activity: line 4a; not passive: Form 3800 Part III line 4k directly.
    f = schedule_k1.prepare([k1(box1=1000, box20d=50000)], 2025)["facts"]
    assert f["f8582cr_line4a_specified"] == 2000
    f = schedule_k1.prepare([k1(box1=1000, box20d=50000, credits_from_passive_activity=False)], 2025)["facts"]
    assert f["gbc_specified_current"] == 2000
    # Outside the 5-year period: no credit this year.
    f = schedule_k1.prepare([k1(box2=-3000, box15e=100000, rehabilitation_credit_period=False)], 2025)["facts"]
    assert (f["f8582cr_line2a_specified"], f["gbc_specified_current"]) == (0, 0)


def test_s_corporation_codes_map_to_the_partnership_ones():
    base = {"corporation": "S", "beginning_stock_basis": 0, "material_participation": False, "trading_business": False,
            "all_at_risk": True, "credits_from_passive_activity": True, "rehabilitation_credit_period": True}
    f = schedule_k1s.prepare([{**base, "box1": 1000, "box13e": 25000, "box17c": 10000}], 2025)["totals"]["facts"]
    assert (f["f8582cr_line2a_specified"], f["f8582cr_line4a_specified"]) == (1000, 400)


def test_the_rehabilitation_credit_through_part_iii(kb):
    # Single, wages 60,000, the 3,000 rental loss suspended: taxable income 44,250. Line 2a 4,000; Part III allows
    # 3,000 (line 27 = 5,075 - 2,075), the rest carries to line 2b; total tax 5,075 - 3,000 = 2,075.
    c = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
         "partnership_k1s": [k1(box2=-3000, box15e=100000)]}
    v = values(resolve(c, kb))
    assert (v["f8582cr_line30"], v["f8582cr_unallowed_specified_line2"]) == (3000, 1000)
    assert v["general_business_credit"] == 3000 and v["total_tax"] == 2075


def test_the_2024_transition_rule_is_refused():
    with pytest.raises(ValueError, match="transition rule"):
        schedule_k1.prepare([k1(box2=-3000, box15e=100000, rehabilitation_transition_rule=True)], 2024)
