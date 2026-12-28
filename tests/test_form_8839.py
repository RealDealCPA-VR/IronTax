"""Form 8839 Part II: the adoption credit, its refundable part (from 2025) and its 5-year carryforward (TODO 13.21)."""
import pytest

from irontax import carryforward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def case(year=2025, **facts):
    return {"tax_year": year, "facts": {"filing_status": "single", "wages": 80000, **facts}}


def values(wp, *names):
    v = wp.calculation["values"]
    return tuple(v.get(n) for n in names)


NEXT = tuple(f"adoption_credit_carryforward_{n}yr_next_year" for n in (5, 4, 3, 2, 1))


def test_2025_refundable_part_then_the_nonrefundable_part_with_a_carryforward(kb):
    # 20,000 paid, final in 2025: line 6 = 17,280; line 11b = 5,000 refundable (Form 1040 line 30); line 14 = 12,280.
    # Taxable income 64,250, Tax Table 9,055: 9,055 allowed, 3,225 carried to 2026.
    wp = resolve(case(adoption_child1_expenses=20000), kb)
    assert values(wp, "adoption_refundable_credit", "adoption_credit", "adoption_credit_carryforward_1yr_next_year",
                  "total_tax", "refund") == (5000, 9055, 3225, 0, 5000)
    assert carryforward.roll_forward(case(adoption_child1_expenses=20000), kb)["next_year"]["facts"][
        "adoption_credit_carryforward_1yr"] == 3225


def test_2024_has_no_refundable_part(kb):
    # Line 6 = 16,810; taxable income 65,400, Tax Table 9,447; 16,810 - 9,447 = 7,363 carried.
    wp = resolve(case(2024, adoption_child1_expenses=20000), kb)
    assert values(wp, "adoption_refundable_credit", "adoption_credit", "adoption_credit_carryforward_1yr_next_year") == (
        0, 9447, 7363)


def test_the_phaseout_over_modified_agi(kb):
    # MFJ, MAGI 279,190: (279,190 - 259,190) / 40,000 = 0.500; 17,280 x 0.5 = 8,640 left; 5,000 refundable, 3,640 not.
    wp = resolve(case(filing_status="mfj", wages=279190, adoption_child1_expenses=25000), kb)
    assert values(wp, "adoption_refundable_credit", "adoption_credit") == (5000, 3640)


def test_special_needs_child_gets_the_full_limit_without_expenses(kb):
    wp = resolve(case(adoption_child1_special_needs_final=True, adoption_child2_expenses=3000), kb)
    # Child 1: 17,280 -> 5,000 refundable; child 2: 3,000 all refundable. Line 14 = 12,280; tax 9,055.
    assert values(wp, "adoption_refundable_credit", "adoption_credit") == (8000, 9055)


def test_the_oldest_carryforward_is_used_first_and_the_five_year_old_part_expires(kb):
    # Single, wages 30,000: taxable income 14,250, Tax Table 1,475. Carryforwards 500 (5 years), 700 (4), 1,000 (1).
    wp = resolve(case(wages=30000, adoption_credit_carryforward_5yr=500, adoption_credit_carryforward_4yr=700,
                      adoption_credit_carryforward_1yr=1000), kb)
    assert values(wp, "adoption_credit", *NEXT) == (1475, 0, 0, 0, 725, 0)
    # 2,000 five years old: 1,475 used from it, 525 expires; last year's 1,000 moves to next year's line 5.
    wp = resolve(case(wages=30000, adoption_credit_carryforward_5yr=2000, adoption_credit_carryforward_1yr=1000), kb)
    assert values(wp, "adoption_credit", *NEXT) == (1475, 0, 0, 0, 1000, 0)


def test_worksheet_b_takes_the_adoption_credit_before_the_refundable_ctc(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "mfj", "wages": 40000, "qualifying_children_under_17": 1,
                                              "taxpayer_valid_ssn": True, "adoption_credit_carryforward_1yr": 1000}}, kb)
    assert values(wp, "adoption_credit", "adoption_credit_carryforward_2yr_next_year", "ctc_odc_nonrefundable",
                  "additional_child_tax_credit") == (353, 647, 500, 1700)


def test_a_limit_divided_with_another_person_is_your_share_on_line_2(kb):
    # Instructions for Form 8839, line 2: the 17,280 divided as agreed; your share 8,000. Line 6 = min(8,000, 20,000) =
    # 8,000; line 11b = 5,000 refundable; line 14 = 3,000, within the 9,055 of tax.
    wp = resolve(case(adoption_child1_expenses=20000, adoption_limit_shared=True, adoption_child1_limit_share=8000), kb)
    assert values(wp, "adoption_refundable_credit", "adoption_credit", "adoption_credit_carryforward_1yr_next_year") == (
        5000, 3000, 0)
    # Only the children claimed are asked for a share.
    wp = resolve(case(adoption_child1_expenses=20000, adoption_limit_shared=True), kb)
    assert wp.calculation["missing_facts"] == ["adoption_child1_limit_share"]


@pytest.mark.parametrize("facts, message", [
    ({"adoption_employer_benefits": 4000}, "Part III"),
    ({"adoption_more_than_six_children": True}, "more than six children"),
    ({"adoption_limit_shared": True, "adoption_child1_limit_share": 20000}, "from 0 up to the limit"),
])
def test_cases_not_figured_are_refused_by_name(kb, facts, message):
    wp = resolve(case(adoption_child1_expenses=10000, **facts), kb)
    assert message in str(wp.calculation["abstained"].get("adoption_credit"))


def test_more_than_three_children_on_a_second_form(kb):
    # Four children, $10,000 of expenses each (2025): line 6 is 10,000 per child and line 12 their total, 40,000;
    # up to $5,000 per child is refundable (4 x 5,000 = 20,000); the other 20,000 is nonrefundable or carried forward.
    facts = {f"adoption_child{n}_expenses": 10000 for n in (1, 2, 3, 4)}
    wp = resolve(case(adoption_more_than_three_children=True, **facts), kb)
    refundable, credit, carry = values(wp, "adoption_refundable_credit", "adoption_credit",
                                       "adoption_credit_carryforward_1yr_next_year")
    assert refundable == 20000 and credit + carry == 20000
    # Claiming more than three children without a fourth child's amounts is refused by name.
    wp = resolve(case(adoption_child1_expenses=10000, adoption_more_than_three_children=True), kb)
    assert "children 4 to 6" in str(wp.calculation["abstained"].get("adoption_credit"))
    wp = resolve(case(adoption_child1_expenses=10000, adoption_child4_expenses=10000), kb)
    assert values(wp, "adoption_refundable_credit") == (10000,)


def test_employer_benefits_without_a_credit_are_reported_not_ignored(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "adoption_employer_benefits": 4000}}, kb)
    assert any(i["id"] == "fed.ind.guard.adoption_employer_benefits" for i in wp.issues)
