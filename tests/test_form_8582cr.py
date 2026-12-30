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
    ({"box15c": 100, "low_income_housing_before_1990": True}, "Part III"),
    ({"box15l": 100}, "empowerment zone"),
    ({"box15w": 100, "active_participation": True}, "passive_credits_from_rental_real_estate"),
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


def test_line_6_with_the_schedule_d_tax_worksheet(kb):
    # A 2,000 collectibles (28%) gain puts the return on the Schedule D Tax Worksheet. Taxable income 60,000 +
    # 20,000 + 2,000 - 15,750 = 66,250. Worksheet: line 13 = 2,000 - min(2,000, 2,000) = 0, so line 21 = max(64,250,
    # min(66,250, 66,250)) = 66,250 and every rate line is zero: line 44 = Tax Table on 66,250 (midpoint 66,275:
    # 1,192.50 + 4,386 + 22% x 17,800 = 9,494.50 -> 9,495) = line 47. Without the net passive income (line D 46,250):
    # line 16 = 46,250 = line 1, so line 47 = Tax Table on 46,250 (1,192.50 + 12% x 34,350 = 5,314.50 -> 5,315).
    # Line 6 = 9,495 - 5,315 = 4,180 of a 5,000 credit.
    r = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 60000, "f8582_line1a": 20000,
                                     "schedule_d_long_term_transactions": 2000, "collectibles_gain_8949": 2000,
                                     "f8582cr_line4a_other": 5000},
                 ["f8582cr_line37", "taxable_income", "tax_method", "regular_tax", "f8582cr_unallowed_other"])
    v = r.values
    assert (v["taxable_income"], v["tax_method"], v["regular_tax"]) == (66250, "Schedule D Tax Worksheet", 9495)
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_other"]) == (4180, 820)


RENTAL = {"active_participation": True, "passive_credits_from_rental_real_estate": True, "box2": -5000, "box15w": 3000}


def test_part_ii_special_allowance_for_rental_real_estate_credits(kb):
    # Rental K-1 with active participation: a 5,000 loss (Form 8582 line 9 allows it all) and a 3,000 credit on line
    # 1a. Taxable income 60,000 - 5,000 - 15,750 = 39,250. Line 6 0 (net passive loss); lines 7-8 3,000; line 12 =
    # min(50% x (150,000 - 60,000), 25,000) = 25,000; line 14 = 25,000 - 5,000 = 20,000; line 15 = Tax Table on 39,250
    # (4,475) less on 19,250 (2,075) = 2,400; line 16 = line 37 = 2,400; 600 carries to line 1b.
    c = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000}, "partnership_k1s": [k1(**RENTAL)]}
    v = values(resolve(c, kb))
    assert v["taxable_income"] == 39250 and v["f8582_line9"] == 5000
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_other_line1"], v["f8582cr_unallowed_other_line4"]) == (2400, 600, 0)
    assert v["total_tax"] == 2075


def test_worksheets_5_and_8_with_line_1_and_line_4_credits(kb):
    # A second, non-rental passive K-1 with 2,000 of income and a 1,000 specified credit (line 4a). Form 8582: line 3
    # -3,000, line 9 3,000, so the whole 5,000 loss is allowed: taxable income 62,000 - 5,000 - 15,750 = 41,250.
    # Line 5 4,000, line 6 0, line 8 3,000; line 14 = 25,000 - 3,000 = 22,000; line 15 = 4,715 - 2,075 = 2,640 = line
    # 16 = line 37. Worksheet 5 allows 2,640 of the rental credit (column (d) 360); Worksheet 8 shares the 1,360 not
    # allowed over the 360 and the 1,000 line 4 credit (all of it unallowed).
    c = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
         "partnership_k1s": [k1(**RENTAL), k1(partnership="Q", box1=2000, box15j=1000)]}
    v = values(resolve(c, kb))
    assert v["taxable_income"] == 41250
    assert (v["f8582cr_line37"], v["general_business_credit"]) == (2640, 2640)
    assert (v["f8582cr_unallowed_other_line1"], v["f8582cr_unallowed_specified_line4"]) == (360, 1000)
    assert v["total_tax"] == 2075


def test_married_filing_separately_living_together_gets_no_special_allowance(kb):
    # Line 16 is zero (and Form 8582 line 9 too, so the loss is suspended): the whole 3,000 carries to line 1b.
    c = {"tax_year": 2025, "facts": {"filing_status": "mfs", "wages": 60000, "mfs_lived_apart_all_year": False},
         "partnership_k1s": [k1(**RENTAL)]}
    v = values(resolve(c, kb))
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_other_line1"]) == (0, 3000)


HOUSING = {"box2": -3000, "box15c": 4000, "low_income_housing_before_1990": False, "active_participation": False}


def test_part_iv_special_allowance_for_low_income_housing_credits(kb):
    # A passive rental loss without active participation (Form 8582 line 9 is zero, so the 3,000 loss is suspended)
    # and a 4,000 post-1989 low-income housing credit (a specified credit) on line 3a: no active participation or
    # modified AGI test for Part IV. Taxable income 60,000 - 15,750 = 44,250 (Tax Table 5,075). Lines 6 and 16 zero;
    # line 34 = 4,000. Line 35: C 25,000, D 0, E 25,000, F 19,250, G 2,075, H 3,000, I 0, J 3,000; line 36 = 3,000 =
    # line 37; 1,000 carries to line 3b.
    c = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000}, "partnership_k1s": [k1(**HOUSING)]}
    v = values(resolve(c, kb))
    assert v["taxable_income"] == 44250
    assert (v["f8582cr_line37"], v["general_business_credit"], v["f8582cr_unallowed_specified_line3"]) == (3000, 3000, 1000)
    assert v["total_tax"] == 2075


def test_part_iv_takes_what_part_ii_left(kb):
    # The rental K-1 of the Part II test (line 16 2,400 of its 3,000) and the housing K-1: Form 8582 allows the 5,000
    # rental loss (line 9 5,000) but not the 3,000 loss without active participation. Taxable income 39,250 (4,475).
    # Line 34 = min(4,000, 7,000 - 2,400) = 4,000. Line 35: E = 25,000 - 5,000 = 20,000, F 19,250 (2,075), H 2,400,
    # J = 2,400 - 2,400 = 0. Line 37 2,400; 600 of the rental credit and all 4,000 of the housing credit carry forward.
    c = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
         "partnership_k1s": [k1(**RENTAL), k1(partnership="H", **HOUSING)]}
    v = values(resolve(c, kb))
    assert v["taxable_income"] == 39250
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_other_line1"], v["f8582cr_unallowed_specified_line3"]) == (2400, 600, 4000)


def test_part_iv_is_refused_for_2024(kb):
    c = {"tax_year": 2024, "facts": {"filing_status": "single", "wages": 60000}, "partnership_k1s": [k1(**HOUSING)]}
    assert "Part IV for 2024" in resolve(c, kb).calculation["abstained"]["total_tax"]


def test_line_15_with_the_schedule_d_tax_worksheet(kb):
    # The Part II rental case with a 2,000 collectibles gain: taxable income 41,250, below the 0% line (48,350), so
    # Schedule D Tax Worksheet line 16 is line 1 and line 47 is the Tax Table on 41,250 (4,715); line 14 20,000 leaves
    # 21,250 (midpoint 21,275: 1,192.50 + 12% x 9,350 = 2,314.50 -> 2,315). Line 15 = 2,400 = line 16 = line 37.
    c = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "schedule_d_long_term_transactions": 2000,
                                     "collectibles_gain_8949": 2000},
         "partnership_k1s": [k1(**RENTAL)]}
    v = values(resolve(c, kb))
    assert v["taxable_income"] == 41250
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_other_line1"]) == (2400, 600)


# 20% bracket (2025 single: 0% to 48,350, 15% to 533,400; 24% bracket to 197,300; the 35% bracket starts at 250,525,
# where the Tax Rate Schedule tax is 57,231). Wages 500,000, qualified dividends 50,000 and a 1,000 collectibles gain:
# Schedule D Tax Worksheet lines 9 1,000, 10 51,000, 13 50,000. Each copy of the worksheet for another line 1 must
# use its own line 32 (line 22 + line 30) for lines 33 and 42.
HIGH = {"filing_status": "single", "wages": 500000, "ordinary_dividends": 50000, "qualified_dividends": 50000,
        "schedule_d_long_term_transactions": 1000, "collectibles_gain_8949": 1000}


def test_line_6_with_the_schedule_d_tax_worksheet_in_the_20_percent_bracket(kb):
    # 20,000 of net passive income: taxable income 555,250. Worksheet on 555,250: line 21 504,250, line 30 = min(50,000,
    # 533,400 - 504,250) = 29,150 (4,372.50), line 32 29,150, line 33 20,850 (4,170), line 42 1,000 (280), line 44 =
    # 57,231 + 35% x 253,725 = 146,034.75; line 47 154,857.25 (line 46 163,884.75).
    # Line D, worksheet on 535,250: line 21 484,250, line 30 = min(50,000, 49,150) = 49,150 (7,372.50), line 32 49,150,
    # line 33 850 (170), line 42 1,000 (280), line 44 = 57,231 + 35% x 233,725 = 139,034.75; line 47 146,857.25.
    # Line 6 = 8,000 of a 10,000 credit.
    r = evaluate(kb.registry, 2025, {**HIGH, "f8582_line1a": 20000, "f8582cr_line4a_other": 10000},
                 ["f8582cr_line37", "taxable_income", "tax_method", "regular_tax", "f8582cr_unallowed_other"])
    v = r.values
    assert (v["taxable_income"], v["tax_method"], v["regular_tax"]) == (555250, "Schedule D Tax Worksheet", 154857.25)
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_other"]) == (8000, 2000)


def test_line_35_with_the_schedule_d_tax_worksheet_in_the_20_percent_bracket(kb):
    # The housing K-1 (its 3,000 loss suspended) with a 40,000 credit: taxable income 535,250, worksheet line 47
    # 146,857.25 (above). Part IV has no modified AGI test: line 35 E 25,000, F 510,250. Worksheet on 510,250: line 21
    # 459,250, line 30 = min(50,000, 51,000) = 50,000 (7,500), line 32 50,000, line 33 0, line 42 1,000 (280), line 44 =
    # 57,231 + 35% x 208,725 = 130,284.75; line 47 138,064.75. H = J = 8,792.50 = line 37; 31,207.50 carries to line 3b.
    c = {"tax_year": 2025, "facts": dict(HIGH),
         "partnership_k1s": [k1(partnership="H", **{**HOUSING, "box15c": 40000})]}
    v = values(resolve(c, kb))
    assert (v["taxable_income"], v["regular_tax"]) == (535250, 146857.25)
    assert (v["f8582cr_line37"], v["f8582cr_unallowed_specified_line3"]) == (8792.5, 31207.5)
