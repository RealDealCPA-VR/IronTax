"""Form 3800: the general business credit, specified credits and the 20-year carryforward by year (TODO 13.21)."""
import pytest

from irontax import carryforward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


# 2025 single, wages 200,000: regular tax 37,067 (line 7 = 11 = 12); tentative minimum tax 29,094 (line 14);
# line 13 = 25% x (37,067 - 25,000) = 3,016.75; line 16 = 37,067 - 29,094 = 7,973.
def case(**facts):
    return {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000, **facts}}


def values(wp, *names):
    v = wp.calculation["values"]
    return tuple(v.get(n) for n in names)


def test_carryforwards_are_used_earliest_first_then_this_years_credit(kb):
    c = case(gbc_current_nonpassive=5000, gbc_carryforward_3yr=4000, gbc_carryforward_20yr=1000)
    wp = resolve(c, kb)
    # 7,973 allowed: 1,000 (20 years) + 4,000 (3 years) + 2,973 of this year's 5,000; 2,027 carried.
    assert values(wp, "general_business_credit", "gbc_carryforward_next_year", "gbc_carryforward_expired", "total_tax") == (
        7973, 2027, 0, 29094)
    facts = carryforward.roll_forward(c, kb)["next_year"]["facts"]
    assert {k: v for k, v in facts.items() if k.startswith("gbc_")} == {"gbc_carryforward_1yr": 2027}


def test_specified_credits_offset_the_tentative_minimum_tax_and_old_credits_expire(kb):
    wp = resolve(case(gbc_carryforward_20yr=9000, gbc_specified_current=6000), kb)
    # Line 17 = 7,973 (1,027 of the 20-year-old credit expires); line 29 = 37,067 - 3,016.75 - 7,973 = 26,077.25,
    # so all 6,000 specified credits are allowed: 13,973.
    assert values(wp, "general_business_credit", "gbc_carryforward_expired", "gbc_carryforward_next_year",
                  "gbc_specified_carryforward_next_year", "total_tax") == (13973, 1027, 0, 0, 23094)


@pytest.mark.parametrize("spouse, credit", [(True, 30925.25), (False, 34050.25)])
def test_married_filing_separately_uses_12500_when_the_spouse_has_business_credits(kb, spouse, credit):
    # MFS line 12 = 37,067: line 13 = 25% x (37,067 - 12,500) = 6,141.75, or 3,016.75 with the $25,000 amount.
    wp = resolve(case(filing_status="mfs", gbc_specified_current=40000, gbc_mfs_spouse_has_credit=spouse), kb)
    assert values(wp, "general_business_credit") == (credit,)


def test_the_general_business_credit_comes_before_the_minimum_tax_credit(kb):
    wp = resolve(case(gbc_current_nonpassive=10000, mtc_prior_amt=5000, mtc_prior_filing_status="single",
                      mtc_prior_6251_income=185400, mtc_prior_exclusion_items=14600, mtc_prior_tax_worksheet="none",
                      mtc_prior_6251_line10=37539), kb)
    # Form 3800 takes the 7,973 over the tentative minimum tax, so Form 8801 line 24 is zero.
    assert values(wp, "general_business_credit", "minimum_tax_credit", "mtc_carryforward_next_year") == (7973, 0, 5000)


def test_carryback_reduces_the_carryforward(kb):
    wp = resolve(case(gbc_current_nonpassive=10000, gbc_carryback=1000), kb)
    assert values(wp, "gbc_carryforward_next_year") == (1027,)
    wp = resolve(case(gbc_current_nonpassive=10000, gbc_carryback=3000), kb)
    assert "carryback" in str(wp.calculation["abstained"].get("gbc_carryforward_next_year"))


@pytest.mark.parametrize("facts, message", [
    ({"gbc_current_nonpassive": 1000, "gbc_epe_credit": 2000}, "gbc_epe_credit"),
    ({"gbc_current_nonpassive": 1000, "gbc_transfer_out": 2000}, "gbc_transfer_out"),
])
def test_cases_not_figured_are_refused_by_name(kb, facts, message):
    wp = resolve(case(**facts), kb)
    assert message in str(wp.calculation["abstained"].get("general_business_credit"))


# Form 3800 Section B: line 18 = 75% x 29,094 = 21,820.50 (more than line 13), line 20 = 37,067 - 21,820.50 = 15,246.50.
def test_empowerment_zone_credit_offsets_part_of_the_tentative_minimum_tax(kb):
    # Form 8844: 20% x 30,000 = 6,000. Line 17 = 5,000; line 21 = 15,246.50 - 5,000 = 10,246.50, so all 6,000 is allowed.
    wp = resolve(case(gbc_current_nonpassive=5000, ez_wages=30000), kb)
    assert values(wp, "gbc_line26", "general_business_credit", "gbc_ez_unused", "total_tax") == (
        6000, 11000, 0, 26067)


def test_empowerment_zone_credit_limit_and_the_specified_credit_after_it(kb):
    # 20% x 75,000 = 15,000 plus 1,000 carried forward and 500 passive allowed = 16,500 on line 25; line 26 = 10,246.50.
    # Section C: line 29 = 37,067 - 3,016.75 - (5,000 + 10,246.50) = 18,803.75, so the 6,000 specified credit is allowed.
    wp = resolve(case(gbc_current_nonpassive=5000, ez_wages=75000, gbc_empowerment_zone=1000, gbc_ez_passive_allowed=500,
                      gbc_specified_current=6000), kb)
    assert values(wp, "gbc_line26", "gbc_ez_unused", "general_business_credit") == (
        10246.50, 6253.50, 21246.50)


def test_empowerment_zone_wages_for_2026_are_refused_but_the_carryforward_is_taken(kb):
    wp = resolve({"tax_year": 2026, "facts": {"filing_status": "single", "wages": 200000, "ez_wages": 10000}}, kb)
    assert "December 31, 2025" in str(wp.calculation["abstained"].get("general_business_credit"))
    wp = resolve({"tax_year": 2026, "facts": {"filing_status": "single", "wages": 200000, "gbc_empowerment_zone": 1000}}, kb)
    assert values(wp, "gbc_line26", "general_business_credit") == (1000, 1000)


def test_credits_sold_under_section_6418_leave_column_g(kb):
    # 10,000 earned, 4,000 sold: line 1 (column (g)) = 6,000, under the 7,973 limit, so nothing carries.
    c = case(gbc_current_nonpassive=10000, gbc_transfer_out=4000)
    assert values(resolve(c, kb), "general_business_credit", "gbc_carryforward_next_year") == (6000, 0)
    # 30,000 specified credits, 10,000 sold: line 30 = 20,000 against line 29 = 37,067 - 3,016.75 = 34,050.25.
    c = case(gbc_specified_current=30000, gbc_specified_transfer_out=10000)
    assert values(resolve(c, kb), "general_business_credit", "gbc_specified_carryforward_next_year") == (20000, 0)


def test_elective_payment_election_pays_the_credit_left_after_tax(kb):
    # 20,000 of Form 7207 credit elected for payment and a 3,000 carryforward: line 6 = 23,000, line 17 = 7,973. The
    # carryforward goes first, so column (i) = 4,973 and the net elective payment (column (j)) = 15,027 (Schedule 3
    # line 13c). Total tax 37,067 - 7,973 = 29,094; amount owed 29,094 - 15,027 = 14,067; nothing carries.
    c = case(gbc_current_nonpassive=20000, gbc_epe_credit=20000, gbc_carryforward_2yr=3000, federal_withholding=0)
    wp = resolve(c, kb)
    assert values(wp, "general_business_credit", "gbc_epe_net", "gbc_carryforward_next_year", "total_tax", "amount_owed") == (
        7973, 15027, 0, 29094, 14067)


def test_elective_payment_with_other_current_credits_is_refused(kb):
    wp = resolve(case(gbc_current_nonpassive=25000, gbc_epe_credit=20000, federal_withholding=0), kb)
    assert "order in which credits are used" in str(wp.calculation["abstained"].get("gbc_epe_net"))
    assert values(wp, "general_business_credit") == (7973,)


def test_carryback_from_next_year_on_an_amended_return_is_used_last(kb):
    # Line 6 = 5,000 + 4,000 carried back = 9,000; line 17 = 7,973. This year's 5,000 goes first, then 2,973 of the
    # carryback; 1,027 of it stays with next year's credit, and nothing of this year's credit carries.
    wp = resolve(case(gbc_current_nonpassive=5000, gbc_carryback_in=4000), kb)
    assert values(wp, "general_business_credit", "gbc_carryback_in_unused", "gbc_carryforward_next_year") == (7973, 1027, 0)
    # Line 35 = 40,000 specified credits carried back; line 37 = 37,067 - 3,016.75 = 34,050.25; 5,949.75 unused.
    wp = resolve(case(gbc_specified_carryback_in=40000), kb)
    assert values(wp, "general_business_credit", "gbc_specified_carryback_in_unused") == (34050.25, 5949.75)
