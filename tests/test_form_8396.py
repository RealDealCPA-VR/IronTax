"""Form 8396: the mortgage interest credit, its 3-year carryforward and the Schedule A reduction (TODO 13.21)."""
import pytest

from irontax import carryforward
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def case(year=2025, **facts):
    return {"tax_year": year, "facts": {"filing_status": "single", "wages": 60000, **facts}}


def values(wp, *names):
    v = wp.calculation["values"]
    return tuple(v.get(n) for n in names)


CF = ("mortgage_interest_credit", "mortgage_credit_carryforward_3yr_next_year",
      "mortgage_credit_carryforward_2yr_next_year", "mortgage_credit_carryforward_1yr_next_year")


def test_line_3_is_interest_times_the_rate_and_capped_over_20_percent(kb):
    # 10,000 x 20% = 2,000; the 2025 tax on 44,250 is 5,075, so all of it is allowed.
    wp = resolve(case(mcc_interest_paid=10000, mcc_credit_rate=20), kb)
    assert values(wp, *CF, "total_tax") == (2000, 0, 0, 0, 3075)
    # 10,000 x 25% = 2,500, but over 20% line 3 is at most 2,000 (and the excess does not carry forward).
    wp = resolve(case(mcc_interest_paid=10000, mcc_credit_rate=25), kb)
    assert values(wp, *CF) == (2000, 0, 0, 0)


def test_part_ii_uses_this_years_credit_first_then_the_earliest(kb):
    # Single, wages 25,000: taxable income 9,250, Tax Table 928. Line 3 = 2,000; lines 4-6 = 300, 400, 500; line 7 =
    # 3,200; line 9 = 928. Line 12 = larger of 928 or 2,300 = 2,300; line 13 = 900; line 14 = 500; line 16 = 400;
    # line 17 = 2,000 - 928 = 1,072. The 300 from three years ago is used or expires.
    c = case(wages=25000, mcc_interest_paid=10000, mcc_credit_rate=20, mortgage_credit_carryforward_3yr=300,
             mortgage_credit_carryforward_2yr=400, mortgage_credit_carryforward_1yr=500)
    assert values(resolve(c, kb), *CF) == (928, 400, 500, 1072)
    nxt = carryforward.roll_forward(c, kb)["next_year"]["facts"]
    assert (nxt["mortgage_credit_carryforward_3yr"], nxt["mortgage_credit_carryforward_2yr"],
            nxt["mortgage_credit_carryforward_1yr"]) == (400, 500, 1072)


def test_schedule_a_interest_is_reduced_by_line_3(kb):
    facts = {"filing_status": "mfj", "wages": 200000, "mortgage_interest_form_1098": 30000, "salt_income_or_sales_taxes": 9000,
             "deduction_method": "itemize"}
    base = resolve({"tax_year": 2025, "facts": facts}, kb)
    wp = resolve({"tax_year": 2025, "facts": {**facts, "mcc_interest_paid": 10000, "mcc_credit_rate": 20}}, kb)
    assert base.calculation["values"]["deduction"] - wp.calculation["values"]["deduction"] == 2000


def test_worksheet_b_takes_the_mortgage_credit_before_the_refundable_ctc(kb):
    # 2025 MFJ, one child, wages 40,000: tax 853, Worksheet B line 14 = 500. Line 3 = 5,000 x 20% = 1,000; line 8 =
    # 853 - 500 = 353 (647 carried). Worksheet A line 4 = 353: the CTC is 500 and the ACTC 1,700.
    base = {"filing_status": "mfj", "wages": 40000, "qualifying_children_under_17": 1, "taxpayer_valid_ssn": True,
            "mcc_interest_paid": 5000, "mcc_credit_rate": 20}
    wp = resolve({"tax_year": 2025, "facts": base}, kb)
    assert values(wp, "mortgage_interest_credit", "mortgage_credit_carryforward_1yr_next_year", "ctc_odc_nonrefundable",
                  "additional_child_tax_credit") == (353, 647, 500, 1700)
    # With 3,000 of solar as well, the mortgage credit comes first and leaves no tax for the energy credit.
    wp = resolve({"tax_year": 2025, "facts": {**base, "rce_property_costs": 3000}}, kb)
    assert values(wp, "mortgage_interest_credit", "residential_energy_credit", "residential_energy_carryforward_next_year",
                  "ctc_odc_nonrefundable", "additional_child_tax_credit") == (353, 0, 900, 500, 1700)


@pytest.mark.parametrize("facts, message", [
    ({"mcc_refinanced_reissued": True}, "reissued certificate"),
    ({"mcc_credit_rate": 60}, "from 10% to 50%"),
    ({"mcc_credit_rate": 25, "mcc_other_owner": True}, "shared with another owner"),
])
def test_cases_not_figured_are_refused_by_name(kb, facts, message):
    wp = resolve(case(mcc_interest_paid=10000, **{"mcc_credit_rate": 20, **facts}), kb)
    assert message in str(wp.calculation["abstained"].get("mortgage_interest_credit"))
