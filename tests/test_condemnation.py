"""Condemnations of business property on Form 4797 and postponing the gain under section 1033 (TODO 13.15 part 17)."""
from decimal import Decimal

import pytest

from irontax import form4797
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def condemned(**kw):
    s = {"description": "Office machinery", "property_type": "1245", "date_acquired": "2023-01-10",
         "date_sold": "2025-06-01", "gross_sales_price": 117000, "cost": 116000, "depreciation": 91640,
         "net_investment_income": False, "condemnation": True}
    s.update(kw)
    return s


def test_pub_544_example_2_recapture_limit():
    # Pub. 544 chapter 3, Example 2: gain 92,640; 114,000 spent on replacement property (9,000 of it stock), so the
    # gain reported under the involuntary conversion rules is 3,000, and the ordinary income is the lesser of
    # 91,640 or 3,000 + 9,000 = 12,000.
    row = form4797.prepare([condemned(replacement_cost=114000, replacement_other_fmv=9000)], 2025)["rows"][0]
    assert row["gain"] == Decimal("92640") and row["recapture"] == 12000 and row["section_1231"] == 0
    assert row["postponed_gain"] == Decimal("80640") and row["replacement_basis"] == Decimal("33360")


def test_pub_544_example_1_all_depreciable_replacement():
    # Example 1: basis 1,500, depreciation 780, 1,200 received, 1,000 replacement machinery: 200 reported, all ordinary.
    row = form4797.prepare([condemned(gross_sales_price=1200, cost=1500, depreciation=780, replacement_cost=1000)],
                           2025)["rows"][0]
    assert (row["gain"], row["recapture"], row["section_1231"], row["postponed_gain"]) == (480, 200, 0, 280)


def test_land_partly_replaced_is_section_1231_gain():
    land = condemned(description="Land", property_type="nondepreciable", depreciation=0, gross_sales_price=250000,
                     cost=100000, replacement_cost=200000)
    out = form4797.prepare([land], 2025)
    row = out["rows"][0]
    assert (row["part"], row["section_1231"], row["postponed_gain"], row["replacement_basis"]) == ("I, line 2", 50000, 100000, 100000)
    assert out["facts"]["f4797_section_1231"] == 50000 and out["facts"]["f8960_line5b"] == -50000


def test_without_replacement_a_condemnation_is_reported_like_a_sale():
    a = form4797.prepare([condemned()], 2025)["rows"][0]
    b = form4797.prepare([{**condemned(), "condemnation": False}], 2025)["rows"][0]
    assert (a["recapture"], a["section_1231"]) == (b["recapture"], b["section_1231"]) == (91640, 1000)


def test_short_term_condemnation_is_ordinary():
    row = form4797.prepare([condemned(date_acquired="2025-01-02", replacement_cost=114000)], 2025)["rows"][0]
    assert row["part"] == "II, line 10" and row["ordinary"] == 3000 and row["postponed_gain"] == Decimal("89640")


def test_condemned_land_on_the_return(kb):
    land = condemned(description="Land", property_type="nondepreciable", depreciation=0, gross_sales_price=250000,
                     cost=100000, replacement_cost=200000)
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000}, "property_sales": [land]}, kb)
    assert Decimal(str(wp.calculation["values"]["agi"])) == 110000


@pytest.mark.parametrize("kw, message", [
    ({"condemnation": False, "replacement_cost": 1}, "go with condemnation"),
    ({"replacement_other_fmv": 1}, "give replacement_cost"),
    ({"gross_sales_price": 20000, "replacement_cost": 30000}, "only a gain can be postponed"),
    ({"replacement_cost": 114000, "replacement_from_related_person": "yes"}, "replacement_from_related_person is true or false"),
    ({"replacement_cost": 114000, "related_acquired_from_unrelated": True}, "goes with replacement_from_related_person"),
    ({"property_type": "1250", "additional_depreciation": 0, "replacement_cost": 114000, "replacement_stock_fmv": 1},
     "replacement_stock_fmv must be from 0"),
    ({"replacement_cost": 114000, "replacement_other_fmv": 9000, "replacement_stock_fmv": 1}, "for section 1250 property"),
    ({"replacement_cost": 1000, "replacement_other_fmv": 2000}, "replacement_other_fmv from 0"),
])
def test_condemnation_answers_are_checked(kw, message):
    with pytest.raises(ValueError, match=message):
        form4797.prepare([condemned(**kw)], 2025)


LAND = dict(description="Land", property_type="nondepreciable", depreciation=0, gross_sales_price=250000, cost=100000,
            replacement_cost=300000, replacement_from_related_person=True)


def test_related_person_replacement_over_100000_postpones_nothing():
    # Section 1033(i)(2)(C): a 150,000 realized gain is more than 100,000, so replacement land bought from a related
    # person postpones nothing; the replacement basis is its cost.
    row = form4797.prepare([condemned(**LAND)], 2025)["rows"][0]
    assert (row["section_1231"], row["postponed_gain"], row["replacement_basis"], row["related_person_rule"]) == \
        (150000, 0, 300000, True)
    # The exception: the related person bought it from an unrelated person within the replacement period.
    row = form4797.prepare([condemned(**LAND, related_acquired_from_unrelated=True)], 2025)["rows"][0]
    assert (row["section_1231"], row["postponed_gain"]) == (0, 150000)


def test_related_person_replacement_at_or_under_100000_postpones():
    row = form4797.prepare([condemned(replacement_cost=114000, replacement_other_fmv=9000,
                                      replacement_from_related_person=True)], 2025)["rows"][0]
    assert (row["recapture"], row["postponed_gain"]) == (12000, Decimal("80640"))
    # Another condemnation's gain counts toward the 100,000 (losses do not offset it): 92,640 + 10,000.
    other = condemned(description="Lot", property_type="nondepreciable", depreciation=0, gross_sales_price=20000,
                      cost=10000)
    loss = condemned(description="Shed", property_type="nondepreciable", depreciation=0, gross_sales_price=1000,
                     cost=50000)
    rows = form4797.prepare([condemned(replacement_cost=114000, replacement_other_fmv=9000,
                                       replacement_from_related_person=True), other, loss], 2025)["rows"]
    assert rows[0]["postponed_gain"] == 0 and rows[0]["recapture"] == 91640 and rows[0]["section_1231"] == 1000
    # A casualty gain counts too (other_involuntary_gain from Form 4684).
    row = form4797.prepare([condemned(replacement_cost=114000, replacement_from_related_person=True)], 2025,
                           Decimal("7361"))["rows"][0]
    assert row["postponed_gain"] == 0


def test_related_person_rule_on_the_return(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
                  "property_sales": [condemned(**LAND)]}, kb)
    assert Decimal(str(wp.calculation["values"]["agi"])) == 210000
    assert any(a["id"] == "irc-1033-i" for a in wp.authorities)



def building(**kw):
    # Adjusted basis 300,000 (cost 400,000 less 100,000 depreciation), award 500,000: a 200,000 gain.
    return condemned(description="Building", property_type="1250", date_acquired="1985-01-01", gross_sales_price=500000,
                     cost=400000, depreciation=100000, **kw)


def test_section_1250_d4_straight_line_building():
    # 450,000 spent on a new building: 50,000 recognized, no recapture (no additional depreciation), all of it
    # unrecaptured section 1250 gain (section 1(h)(6)); 150,000 postponed.
    row = form4797.prepare([building(macrs_real_property=True, replacement_cost=450000)], 2025)["rows"][0]
    assert (row["recapture"], row["unrecaptured_1250"], row["section_1231"], row["postponed_gain"],
            row["replacement_basis"]) == (0, 50000, 50000, 150000, 300000)


def test_section_1250_d4_recapture_beyond_the_gain_recognized():
    # Additional depreciation 30,000. All 500,000 spent on land (not section 1250 property): section 1033 alone would
    # recognize nothing, but (A)(ii) and (C) take 30,000 - 0 into account, so 30,000 is recognized as recapture.
    row = form4797.prepare([building(additional_depreciation=30000, replacement_cost=500000,
                                     replacement_other_fmv=500000)], 2025)["rows"][0]
    assert (row["reported_gain"], row["recapture"], row["unrecaptured_1250"], row["section_1231"],
            row["postponed_gain"], row["replacement_basis"]) == (30000, 30000, 0, 0, 170000, 330000)
    # All 500,000 spent on a building: (C) is 30,000 - 500,000, so nothing is recaptured and the 30,000 carries over.
    row = form4797.prepare([building(additional_depreciation=30000, replacement_cost=500000)], 2025)["rows"][0]
    assert (row["reported_gain"], row["recapture"], row["additional_depreciation_carried"]) == (0, 0, 30000)
    # 400,000 building and 100,000 of stock (section 1033(a)(2)(A)): (B) adds the stock, so 30,000 is recaptured.
    row = form4797.prepare([building(additional_depreciation=30000, replacement_cost=500000, replacement_other_fmv=100000,
                                     replacement_stock_fmv=100000)], 2025)["rows"][0]
    assert (row["reported_gain"], row["recapture"]) == (30000, 30000)
    # Land costing 450,000: 50,000 recognized; recapture 30,000, unrecaptured 20,000.
    row = form4797.prepare([building(additional_depreciation=30000, replacement_cost=450000,
                                     replacement_other_fmv=450000)], 2025)["rows"][0]
    assert (row["recapture"], row["unrecaptured_1250"], row["section_1231"]) == (30000, 20000, 20000)


def test_section_1250_d4_on_the_return(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
                  "property_sales": [building(additional_depreciation=30000, replacement_cost=500000,
                                              replacement_other_fmv=500000)]}, kb)
    assert Decimal(str(wp.calculation["values"]["agi"])) == 90000
