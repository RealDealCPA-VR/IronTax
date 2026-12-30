"""Form 8582-CR (TODO 13.16): passive activity credits on line 4a, limited to the tax attributable to net passive income.

Hand-worked figures (2025 single, wages 60,000; a passive partnership with 20,000 of ordinary income; standard
deduction 15,750, so taxable income 64,250):
- Tax Table on 64,250 (row 64,250-64,300, midpoint 64,275): 1,192.50 + 12% x 36,550 + 22% x 15,800 = 9,054.50 -> 9,055.
- Tax Table on 44,250 (without the net passive income; midpoint 44,275): 1,192.50 + 12% x 32,350 = 5,074.50 -> 5,075.
- Line 6 (Instructions for Form 8582-CR, line 6, lines A-E): 9,055 - 5,075 = 3,980.
"""
import pytest

from irontax import schedule_k1
from irontax.engine import evaluate
from irontax.pipeline import resolve


def k1(**kw):
    base = {"partnership": "P", "beginning_basis": 50000, "material_participation": False, "trading_business": False,
            "all_at_risk": True, "credits_from_passive_activity": True}
    base.update(kw)
    return base


def values(wp):
    return {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


def case(credit, box1=20000, **facts):
    return {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, **facts},
            "partnership_k1s": [k1(box1=box1, box15j=credit)]}


@pytest.mark.parametrize("credit, allowed, unallowed, total_tax", [
    (1000, 1000, 0, 8055),       # line 7 is zero: all of line 5 is allowed
    (5000, 3980, 1020, 5075),    # line 37 is line 6
])
def test_line_37_is_the_smaller_of_line_5_or_line_6(kb, credit, allowed, unallowed, total_tax):
    v = values(resolve(case(credit), kb))
    assert v["taxable_income"] == 64250
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_specified"]) == (allowed, unallowed)
    assert v["general_business_credit"] == allowed and v["total_tax"] == total_tax


def test_a_net_passive_loss_allows_no_credit(kb):
    # Line 6: "If you had a net passive activity loss, enter -0- on line 6"; the whole credit carries forward.
    v = values(resolve(case(500, box1=-1000), kb))
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_specified"]) == (0, 500)
    assert v.get("general_business_credit", 0) == 0


def test_prior_year_unallowed_credits_join_line_5(kb):
    # Line 4b: 1,020 carried from last year plus 3,000 this year = 4,020; line 6 3,980 allows 3,980, 40 carried on.
    v = values(resolve(case(3000, f8582cr_line4b_specified=1020), kb))
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_specified"]) == (3980, 40)


def test_worksheets_8_and_9_share_line_37_between_credit_types(kb):
    # 3,000 specified (code J) and 3,000 other (code W): line 5 6,000, line 37 = line 6 3,980; Worksheet 8 puts the
    # 2,020 unallowed half and half (ratios 0.5), so 1,990 of each is allowed (Worksheet 9). The tentative minimum tax
    # is zero (AMTI 64,250 under the 88,100 exemption), so Form 3800 allows all 3,980: total tax 9,055 - 3,980.
    c = case(3000)
    c["partnership_k1s"][0]["box15w"] = 3000
    v = values(resolve(c, kb))
    assert (v["f8582cr_unallowed_other"], v["f8582cr_unallowed_specified"]) == (1010, 1010)
    assert v["general_business_credit"] == 3980 and v["total_tax"] == 5075


def test_k1_credits_from_a_passive_activity_go_to_line_4a():
    f = schedule_k1.prepare([k1(box1=20000, box15j=300, box15w=200, box15m=50,
                                research_credit_eligible_small_business=False)], 2025)["facts"]
    assert (f["f8582cr_line4a_specified"], f["f8582cr_line4a_other"]) == (300, 250)
    assert (f["gbc_specified_current"], f["gbc_current_nonpassive"]) == (0, 0)


@pytest.mark.parametrize("extra, message", [
    ({"box15c": 100}, "low-income housing"),
    ({"box15l": 100}, "empowerment zone"),
    ({"box15w": 100, "active_participation": True}, "active participation"),
])
def test_k1_refusals(extra, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1.prepare([k1(box1=20000, **extra)], 2025)


@pytest.mark.parametrize("facts, message", [
    ({"f8582cr_line4a_other": 100, "gbc_passive_allowed": 50}, "also stated"),
    ({"f8582cr_line4a_other": 100, "f8582cr_entire_disposition_loss": True}, "entire disposition"),
])
def test_form_8582cr_refusals(kb, facts, message):
    r = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 60000, "f8582_line1a": 20000, **facts},
                 ["f8582cr_line37"])
    assert message in r.abstained["f8582cr_line37"]


def test_line_6_with_the_qualified_dividends_and_capital_gain_tax_worksheet(kb):
    # "use ... other appropriate method you used to figure your tax": 5,000 of qualified dividends make taxable income
    # 69,250 and the worksheet the method (2025 single: 0% up to 48,350).
    # Line B, worksheet on 69,250: line 5 64,250, line 9 0, lines 12 and 17 5,000 -> line 18 750; line 22 Tax Table on
    # 64,250 = 9,055; line 25 = min(9,805, Tax Table on 69,250 = 10,155) = 9,805.
    # Line D, worksheet on 49,250: line 5 44,250, line 9 4,100, line 17 900 -> line 18 135; line 22 = 5,075; line 25 =
    # min(5,210, 5,755) = 5,210. Line 6 = 9,805 - 5,210 = 4,595, so a 5,000 credit leaves 405 unallowed.
    c = case(5000, ordinary_dividends=5000, qualified_dividends=5000)
    v = values(resolve(c, kb))
    assert v["taxable_income"] == 69250 and v["regular_tax"] == 9805
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_specified"]) == (4595, 405)
    assert v["total_tax"] == 5210


def test_line_6_with_the_schedule_d_tax_worksheet_is_refused(kb):
    r = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 60000, "f8582_line1a": 20000,
                                     "schedule_d_long_term_transactions": 2000, "collectibles_gain_8949": 2000,
                                     "f8582cr_line4a_other": 100},
                 ["f8582cr_line37"])
    assert "Schedule D Tax Worksheet" in r.abstained["f8582cr_line37"]
