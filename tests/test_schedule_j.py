"""Schedule J (Form 1040), income averaging, worked by hand from the stored 2025 Schedule J and its instructions (the
2022-2024 Tax Rate Schedules printed there) and the 2025 Tax Table rule (tax on the midpoint of a $50 row)."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def run(kb, year=2025, **facts):
    wp = resolve({"tax_year": year, "facts": {"filing_status": "single", **facts}}, kb)
    merged = {**{t["step"]: t["result"] for t in wp.calculation["trace"]}, **wp.calculation["values"]}
    return wp, {k: Decimal(str(x)) if isinstance(x, (int, float)) and not isinstance(x, bool) else x
                for k, x in merged.items()}


BASE = dict(schedule_j_elected=True, sj_base1_filing_status="single", sj_base2_filing_status="single",
            sj_base3_filing_status="single")


def test_schedule_j_single(kb):
    # A fishing crew member paid a share of the catch (wages, fishing income under the instructions): wages 90,000,
    # taxable income 90,000 - 15,750 = 74,250. Line 2a 30,000; line 3 44,250; line 4 (Tax Table, 44,250-44,300,
    # midpoint 44,275): 1,192.50 + 12% x 32,350 = 5,074.50 -> 5,075. Line 6 10,000.
    # Line 7: 2022 taxable income 20,000 + 10,000 = 30,000; 2022 Schedule X: 1,027.50 + 12% x 19,725 = 3,394.50.
    # Line 11: 15,000 + 10,000 = 25,000; 2023 Schedule X: 1,100 + 12% x 14,000 = 2,780.00.
    # Line 15: 10,000 + 10,000 = 20,000; 2024 Schedule X: 1,160 + 12% x 8,400 = 2,168.00.
    # Line 17 13,417.50; lines 19-21 (stated) 2,195 + 1,583 + 1,003 = 4,781; line 23 8,636.50.
    # Without Schedule J (Form 6251 line 10): Tax Table 74,250-74,300, midpoint 74,275: 5,578.50 + 22% x 25,800 =
    # 11,254.50 -> 11,255.
    wp, v = run(kb, wages=90000, **BASE, sj_elected_farm_income=30000,
                sj_base1_taxable_income=20000, sj_base2_taxable_income=15000, sj_base3_taxable_income=10000,
                sj_base1_tax=2195, sj_base2_tax=1583, sj_base3_tax=1003)
    assert v["taxable_income"] == Decimal("74250")
    assert [v[k] for k in ("sj_line4", "sj_line8", "sj_line12", "sj_line16", "sj_line17")] == \
        [Decimal("5075"), Decimal("3394.5"), Decimal("2780"), Decimal("2168"), Decimal("13417.5")]
    assert v["sj_line23"] == Decimal("8636.5") and v["tax_line16"] == Decimal("8636.5")
    assert v["regular_tax"] == Decimal("11255") and v["tax_line16_without_schedule_j"] == Decimal("11255")


def test_schedule_j_married_uses_base_year_rates(kb):
    # 2025, married filing jointly: wages 250,000, taxable income 218,500. Line 2a 3,000, line 3 215,500; line 4 (Tax
    # Computation Worksheet): 2,385 + 8,772 + 24,145 + 24% x 8,800 = 37,414.00. Line 6 1,000.
    # Line 8: 2022 Schedule Y-1, 101,000: 9,615 + 22% x 17,450 = 13,454.00.
    # Line 12: 2023 Schedule Y-1, 201,000: 32,580 + 24% x 10,250 = 35,040.00 (the 2025 instructions misprint the
    # 190,750 base as 32,528; the 2024 and 2026 instructions print 32,580, which the brackets give).
    # Line 16: 2024 Schedule Y-1, 1,000: 100.00. Line 17 86,008; lines 19-21 13,234 + 34,800 + 0; line 23 37,974.
    wp, v = run(kb, filing_status="mfj", wages=250000, schedule_j_elected=True, sj_elected_farm_income=3000,
                sj_base1_filing_status="mfj", sj_base2_filing_status="qss", sj_base3_filing_status="mfj",
                sj_base1_taxable_income=100000, sj_base2_taxable_income=200000, sj_base3_taxable_income=0,
                sj_base1_tax=13234, sj_base2_tax=34800, sj_base3_tax=0)
    assert [v[k] for k in ("sj_line4", "sj_line8", "sj_line12", "sj_line16")] == \
        [Decimal("37414"), Decimal("13454"), Decimal("35040"), Decimal("100")]
    assert v["sj_line23"] == Decimal("37974")


@pytest.mark.parametrize("extra, words", [
    (dict(sj_elected_farm_income=80000), "can't be more than line 1"),
    (dict(sj_elected_farm_income=30000, sj_elected_net_capital_gain=5000), "net capital gain"),
    (dict(sj_elected_farm_income=30000, sj_base_years_preferential=True), "base years"),
])
def test_schedule_j_refusals(kb, extra, words):
    wp, _ = run(kb, wages=90000, **BASE, sj_base1_taxable_income=20000, sj_base2_taxable_income=15000,
                sj_base3_taxable_income=10000, sj_base1_tax=2195, sj_base2_tax=1583, sj_base3_tax=1003, **extra)
    assert any(words in str(u) for u in wp.unsupported), wp.unsupported


def test_schedule_j_line4_with_the_qualified_dividends_worksheet(kb):
    # As test_schedule_j_single with 10,000 of qualified dividends: taxable income 84,250; line 3 54,250. Line 4 is the
    # 2025 Qualified Dividends and Capital Gain Tax Worksheet with line 3 on its line 1: line 4 10,000; line 5 44,250;
    # line 7 48,350; line 9 4,100; line 10 10,000; line 12 5,900; line 16 54,250 - 48,350 = 5,900; line 17 5,900;
    # line 18 885.00; line 21 0; line 22 (Tax Table on 44,250) 5,075; line 24 5,960; line 23 (Tax Table on 54,250,
    # midpoint 54,275: 5,578.50 + 22% x 5,800) 6,855; line 25 5,960. Line 17 = 5,960 + 3,394.50 + 2,780 + 2,168 =
    # 14,302.50; line 23 14,302.50 - 4,781 = 9,521.50.
    # Without Schedule J: the worksheet on 84,250: line 5 74,250, line 9 0, line 17 10,000, line 18 1,500, line 22
    # 11,255; line 25 12,755.
    wp, v = run(kb, wages=90000, ordinary_dividends=10000, qualified_dividends=10000, **BASE,
                sj_elected_farm_income=30000, sj_base1_taxable_income=20000, sj_base2_taxable_income=15000,
                sj_base3_taxable_income=10000, sj_base1_tax=2195, sj_base2_tax=1583, sj_base3_tax=1003)
    assert v["taxable_income"] == Decimal("84250")
    assert (v["sjqd_line9"], v["sjqd_line17"], v["sjqd_line22"]) == (Decimal("4100"), Decimal("5900"), Decimal("5075"))
    assert v["sj_line4"] == Decimal("5960") and v["sj_line23"] == Decimal("9521.5")
    assert v["tax_line16_without_schedule_j"] == Decimal("12755")


def test_schedule_j_line4_with_the_schedule_d_tax_worksheet(kb):
    # As the qualified dividends test with a 2,000 collectibles (28%) gain too: taxable income 86,250, line 3 56,250.
    # Line 4 is the 2025 Schedule D Tax Worksheet with line 3 on its line 1 ("The Schedule D Tax Worksheet in the 2025
    # Instructions for Schedule D"): line 9 2,000, line 10 12,000, line 13 10,000, line 14 46,250, line 16 48,350,
    # line 17 46,250, line 21 = max(44,250, 46,250) = 46,250, line 22 2,100, line 23 10,000, line 30 = min(7,900,
    # 56,250 - 48,350) = 7,900 (1,185.00), line 32 10,000, lines 33 and 42 0, line 44 (Tax Table on 46,250) 5,315;
    # line 47 = min(6,500, Tax Table on 56,250 = 7,295) = 6,500. Line 17 = 6,500 + 8,342.50 = 14,842.50; line 23 =
    # 14,842.50 - 4,781 = 10,061.50.
    # Without Schedule J, the worksheet on 86,250: line 21 76,250, line 30 10,000 (1,500), line 44 (Tax Table on 76,250,
    # midpoint 76,275: 5,578.50 + 22% x 27,800) 11,695; line 47 13,195.
    wp, v = run(kb, wages=90000, ordinary_dividends=10000, qualified_dividends=10000,
                schedule_d_long_term_transactions=2000, collectibles_gain_8949=2000, **BASE,
                sj_elected_farm_income=30000, sj_base1_taxable_income=20000, sj_base2_taxable_income=15000,
                sj_base3_taxable_income=10000, sj_base1_tax=2195, sj_base2_tax=1583, sj_base3_tax=1003)
    assert v["taxable_income"] == Decimal("86250") and v["tax_method"] == "Schedule D Tax Worksheet"
    assert (v["sjsd_l21"], v["sjsd_l22"], v["sjsd_l30"]) == (Decimal("46250"), Decimal("2100"), Decimal("7900"))
    assert v["sj_line4"] == Decimal("6500") and v["sj_line23"] == Decimal("10061.5")
    assert v["tax_line16_without_schedule_j"] == Decimal("13195")
