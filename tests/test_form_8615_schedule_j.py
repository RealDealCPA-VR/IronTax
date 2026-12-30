"""Form 8615 with Schedule J (TODO 13.32 part 14), worked by hand from the stored 2025 Instructions for Form 8615
("Using Schedule J (Form 1040) for line 9 tax", "Using Schedule J (Form 1040) for line 15 tax", line 17), the 2025
Schedule J instructions (the 2022-2024 Tax Rate Schedules) and the 2025 Tax Table and Tax Computation Worksheet."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def run(kb, **facts):
    wp = resolve({"tax_year": 2025, "facts": facts}, kb)
    merged = {**{t["step"]: t["result"] for t in wp.calculation["trace"]}, **wp.calculation["values"]}
    return wp, {k: Decimal(str(x)) if isinstance(x, (int, float)) and not isinstance(x, bool) else x
                for k, x in merged.items()}


# A single child who can be claimed as a dependent: 30,000 of wages as a fishing crew member paid a share of the catch
# and 10,000 of interest. Standard deduction 15,750 (earned income + 450 is more); taxable income 24,250. Form 8615:
# line 3 = 10,000 - 2,700 = 7,300; line 5 7,300; parent married filing jointly, taxable income 150,000; line 8 157,300.
CHILD = dict(filing_status="single", can_be_claimed_as_dependent=True, wages=30000, taxable_interest=10000,
             files_form_8615=True, child_unearned_income_8615=10000, parent_filing_status_8615="mfj",
             parent_taxable_income_8615=150000, parent_qualified_dividends_8615=0, parent_net_capital_gain_8615=0)
SJ = dict(schedule_j_elected=True, sj_elected_farm_income=15000, sj_base1_filing_status="single",
          sj_base2_filing_status="single", sj_base3_filing_status="single", sj_base1_taxable_income=2000,
          sj_base2_taxable_income=1000, sj_base3_taxable_income=0, sj_base1_tax=200, sj_base2_tax=100, sj_base3_tax=0)


def test_child_elects_schedule_j(kb):
    # Line 13 1,606 (24,434 - 22,828, as without Schedule J). Line 6 of Schedule J = 15,000 / 3 = 5,000: line 8 (2022,
    # 7,000) 700; line 12 (2023, 6,000) 600; line 16 (2024, 5,000) 500; line 22 = 200 + 100 + 0 = 300.
    # Line 15: worksheet Schedule J on line 14 (24,250 - 7,300 = 16,950): line 3 1,950, line 4 (Tax Table 1,950-1,975,
    # 10% of 1,962.50) 196; line 23 = 196 + 1,800 - 300 = 1,696. Line 16 = 1,606 + 1,696 = 3,302.
    # Line 17: the child's actual Schedule J: line 3 = 24,250 - 15,000 = 9,250, line 4 (Tax Table 9,250-9,300, 10% of
    # 9,275) 928; line 23 = 928 + 1,800 - 300 = 2,428. Line 18 = 3,302.
    # Without Schedule J: line 15 (Tax Table 16,950-17,000: 1,192.50 + 12% x 5,050) 1,799; line 16 3,405; line 17
    # (24,250-24,300: 1,192.50 + 12% x 12,350) 2,675; line 18 3,405.
    wp, v = run(kb, **CHILD, **SJ)
    assert v["taxable_income"] == Decimal("24250") and v["tax_method"] == "Form 8615"
    assert (v["f8615_line13"], v["f8615_line14"], v["f8615_sj_line4"]) == (Decimal("1606"), Decimal("16950"), Decimal("196"))
    assert (v["sj_8615_line15"], v["sj_line4"], v["sj_line23"]) == (Decimal("1696"), Decimal("928"), Decimal("2428"))
    assert v["sj_8615_line18"] == Decimal("3302") and v["sj_tax"] == Decimal("3302")
    assert v["tax_line16"] == Decimal("3302") and v["regular_tax"] == Decimal("3405")
    assert not any("Schedule J" in str(u) for u in wp.unsupported)


def test_parent_used_schedule_j(kb):
    # The parent elected 80,000 of farm income on Schedule J (lines 8, 12 and 16: 30,000; line 22: 25,000).
    # Line 9: worksheet Schedule J line 3 = 157,300 - 80,000 = 77,300, line 4 (Tax Table, married filing jointly,
    # 77,300-77,350: 2,385 + 12% x 53,475) 8,802; line 23 = 8,802 + 30,000 - 25,000 = 13,802.
    # Line 10: the parent's Schedule J tax: line 3 70,000 (70,000-70,050: 2,385 + 12% x 46,175 = 7,926); 12,926.
    # Line 13 = 876 (7,300 at 12% instead of 22%); line 15 1,799; line 16 2,675; line 17 2,675; line 18 2,675.
    wp, v = run(kb, **CHILD, parent_uses_schedule_j_8615=True, parent_sj_elected_farm_income_8615=80000,
                parent_sj_lines_8_12_16_8615=30000, parent_sj_line22_8615=25000)
    assert (v["f8615_line9"], v["f8615_line10"], v["f8615_line13"]) == (Decimal("13802"), Decimal("12926"), Decimal("876"))
    assert v["regular_tax"] == Decimal("2675")


def test_parent_schedule_j_amounts_are_asked(kb):
    wp, _ = run(kb, **CHILD, parent_uses_schedule_j_8615=True)
    assert {"parent_sj_elected_farm_income_8615", "parent_sj_lines_8_12_16_8615",
            "parent_sj_line22_8615"} <= set(wp.calculation["missing_facts"])


@pytest.mark.parametrize("extra, words", [
    (dict(parent_uses_schedule_j_8615=True, parent_sj_elected_farm_income_8615=80000, parent_sj_lines_8_12_16_8615=0,
          parent_sj_line22_8615=0, parent_sj_net_capital_gain_8615=1000), "line 2b"),
    (dict(**SJ | {"sj_elected_farm_income": 20000}), "more than Form 8615 line 14"),
])
def test_refusals(kb, extra, words):
    wp, _ = run(kb, **CHILD, **extra)
    assert any(words in str(u) for u in wp.unsupported), wp.unsupported
