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
    ({"replacement_cost": 114000, "replacement_from_related_person": True}, "related person"),
    ({"property_type": "1250", "additional_depreciation": 0, "replacement_cost": 114000}, "section 1250"),
    ({"replacement_cost": 1000, "replacement_other_fmv": 2000}, "replacement_other_fmv from 0"),
])
def test_condemnation_answers_are_checked(kw, message):
    with pytest.raises(ValueError, match=message):
        form4797.prepare([condemned(**kw)], 2025)
