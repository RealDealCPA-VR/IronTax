"""Form 8962 Part V, the alternative calculation for year of marriage (Instructions for Form 8962, line 9, Table 4
and Worksheet 3; Pub. 974, Alternative Calculation for Year of Marriage, Worksheets I-V).

The 2025 case is Pub. 974's example of Paulette and Quentin (benchmark p974-paulette-quentin-year-of-marriage); the
example prints only the monthly totals of the two pre-marriage Forms 1095-A, so the split between them is chosen to
give those totals. The 2024 case is worked by hand from the 2024 tables.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

M = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
T = ["net_ptc", "excess_aptc_repayment", "ptc_partv_elected"]


def case(you_slcsp=650, sp_slcsp=616, **extra):
    facts = {"filing_status": "mfj", "wages": 117000, "received_form_1095a": True, "ptc_tax_family_size": 4,
             "ptc_same_every_month": False, "ptc_annual_aptc": 8423, "ptc_allocation_or_marriage": True,
             "ptc_marriage_month": 7, "ptc_both_unmarried_jan1": True, "ptc_alt_you_family_size": 1,
             "ptc_alt_sp_family_size": 3}
    for i, m in enumerate(M):
        facts[f"ptc_{m}_premium"] = 1500 if i < 7 else 1350
        facts[f"ptc_{m}_slcsp"] = 1266 if i < 7 else 1167
        if i < 7:
            facts.update({f"ptc_alt_you_{m}_premium": 500, f"ptc_alt_you_{m}_slcsp": you_slcsp,
                          f"ptc_alt_sp_{m}_premium": 1000, f"ptc_alt_sp_{m}_slcsp": sp_slcsp})
    return {**facts, **extra}


def run(kb, year, facts):
    return evaluate(kb.registry, year, facts, T)


def test_pub_974_example(kb):
    # Household income 117,000 (375%, 0.0788): line 8b 768. Worksheets I and III: half of household income 58,500;
    # Paulette 388% of 15,060 -> 0.0820 -> 400 a month; Quentin 226% of 25,820 -> 0.0304 -> 148. Worksheet V:
    # column A 7 x (250 + 468) = 5,026, column B 7 x 498 = 3,486. Line 24 5,026 + 5 x 399 = 7,021; line 25 8,423;
    # line 29 1,402 (the limit is 3,250). Without Part V: 5,481 and 2,942.
    r = run(kb, 2025, case())
    assert r.values == {"net_ptc": 0, "excess_aptc_repayment": Decimal("1402.00"), "ptc_partv_elected": True}
    facts = {k: v for k, v in case().items() if not k.startswith("ptc_alt_") and k not in
             ("ptc_allocation_or_marriage", "ptc_marriage_month", "ptc_both_unmarried_jan1")}
    assert run(kb, 2025, facts).values["excess_aptc_repayment"] == Decimal("2942.00")


@pytest.mark.parametrize("extra,why", [
    ({"you_slcsp": 450, "sp_slcsp": 500}, "column A 7 x (50 + 352) = 2,814 is not more than column B 3,486"),
    ({"ptc_both_unmarried_jan1": False}, "Table 4 question 1"),
    ({"filing_status": "mfs", "ptc_mfs_exception": True}, "Table 4 question 3: not a joint return"),
])
def test_regular_calculation_when_part_v_does_not_apply(kb, extra, why):
    r = run(kb, 2025, case(**extra))
    assert r.values["ptc_partv_elected"] is False, why
    if extra.get("filing_status") != "mfs":
        assert r.values["excess_aptc_repayment"] == Decimal("2942.00")


def test_2024(kb):
    # 2024: poverty line 14,580 + 5,140 each: 30,000 for 4, 117,000 is 390%, 0.0825, line 8a 9,653, 8b 804.
    # Paulette: 58,500 is more than 4 x 14,580 -> 401, 0.085, 4,973, 414. Quentin: 24,860, 235%, 0.0340, 1,989, 166.
    # Regular: 7 x 462 + 5 x 363 = 5,049. Worksheet V: 7 x (236 + 450) = 4,802 > 3,234, so line 24 is
    # 4,802 + 1,815 = 6,617 and line 27 is 8,423 - 6,617 = 1,806.
    r = run(kb, 2024, case())
    assert r.values["ptc_partv_elected"] is True and r.values["excess_aptc_repayment"] == Decimal("1806.00")


@pytest.mark.parametrize("year,extra,why", [
    (2026, {}, "Pub. 974 for 2026"),
    (2025, {"ptc_same_every_month": True, "ptc_annual_premiums": 17250, "ptc_annual_slcsp": 14697}, "month by month"),
    (2025, {"ptc_allocation": True}, "Part IV"),
])
def test_refusals(kb, year, extra, why):
    r = run(kb, year, case(**extra))
    assert why in r.abstained["excess_aptc_repayment"]
