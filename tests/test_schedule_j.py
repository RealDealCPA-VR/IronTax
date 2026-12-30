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
    (dict(sj_elected_farm_income=30000, sj_base_years_schedule_d_worksheet=True, sj_base_years_form_2555=True),
     "both Form 2555 and the Schedule D Tax Worksheet"),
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


def test_schedule_j_base_years_with_qualified_dividends_and_capital_gain(kb):
    # As test_schedule_j_single (line 4 5,075, line 6 10,000) with the third base year's taxable income 50,000, and each
    # base year's tax on lines 8, 12 and 16 figured with the 2025 instructions' base-year Qualified Dividends and Capital
    # Gain Tax Worksheets ("2022 Qualified Dividends and Capital Gain Tax Worksheet—Line 8" and so on).
    # Line 8 (2022, line 7 30,000, qualified dividends 5,000): line 6 5,000, line 7 25,000, line 9 = min(30,000,
    # 41,675) = 30,000, line 11 5,000 at 0%, line 12 5,000, line 19 0, line 22 0; line 24 (2022 Schedule X on 25,000):
    # 1,027.50 + 12% x 14,725 = 2,794.50; line 26 3,394.50; line 27 2,794.50.
    # Line 12 (2023, line 11 25,000, capital gain 10,000): line 7 15,000, line 9 25,000, line 11 10,000 at 0%; line 24
    # (2023 Schedule X on 15,000): 1,100 + 12% x 4,000 = 1,580.00; line 27 1,580.00.
    # Line 16 (2024, line 15 60,000, qualified dividends 20,000): line 7 40,000, line 9 = min(60,000, 47,025) = 47,025,
    # line 11 7,025, line 12 20,000, line 14 12,975, line 18 = 60,000 - 47,025 = 12,975, line 19 12,975 (1,946.25),
    # line 22 0; line 24 (2024 Schedule X on 40,000): 1,160 + 12% x 28,400 = 4,568.00; line 25 6,514.25; line 26
    # 5,426 + 22% x 12,850 = 8,253.00; line 27 6,514.25.
    # Line 17 = 5,075 + 2,794.50 + 1,580 + 6,514.25 = 15,963.75; line 22 2,195 + 1,583 + 4,000; line 23 8,185.75.
    wp, v = run(kb, wages=90000, **BASE, sj_elected_farm_income=30000, sj_base_years_preferential=True,
                sj_base1_taxable_income=20000, sj_base2_taxable_income=15000, sj_base3_taxable_income=50000,
                sj_base1_tax=2195, sj_base2_tax=1583, sj_base3_tax=4000,
                sj_base1_qualified_dividends=5000, sj_base1_capital_gain=0,
                sj_base2_qualified_dividends=0, sj_base2_capital_gain=10000,
                sj_base3_qualified_dividends=20000, sj_base3_capital_gain=0)
    assert [v[k] for k in ("sj_line4", "sj_line8", "sj_line12", "sj_line16", "sj_line17")] == \
        [Decimal("5075"), Decimal("2794.5"), Decimal("1580"), Decimal("6514.25"), Decimal("15963.75")]
    assert (v["sjb3_l11"], v["sjb3_l19"]) == (Decimal("7025"), Decimal("12975"))
    assert v["sj_line23"] == Decimal("8185.75")
    assert not any("Schedule J" in str(u) for u in wp.unsupported)


def test_schedule_j_base_year_amounts_are_asked(kb):
    wp, _ = run(kb, wages=90000, **BASE, sj_elected_farm_income=30000, sj_base_years_preferential=True,
                sj_base1_taxable_income=20000, sj_base2_taxable_income=15000, sj_base3_taxable_income=10000,
                sj_base1_tax=2195, sj_base2_tax=1583, sj_base3_tax=1003)
    asked = set(wp.calculation["missing_facts"])
    assert {"sj_base1_qualified_dividends", "sj_base2_capital_gain", "sj_base3_qualified_dividends"} <= asked


FE = dict(wages=180000, files_form_2555=True, form_2555_line45=130000, **BASE, sj_elected_farm_income=15000,
          sj_base1_taxable_income=20000, sj_base2_taxable_income=15000, sj_base3_taxable_income=10000,
          sj_base1_tax=2195, sj_base2_tax=1583, sj_base3_tax=1003)


def test_schedule_j_line4_with_the_foreign_earned_income_tax_worksheet(kb):
    # 2025 single: wages 180,000 less the 130,000 exclusion = AGI 50,000; taxable income 34,250. Line 2a 15,000, line 3
    # 19,250. Line 4 ("The 2025 Foreign Earned Income Tax Worksheet") with line 3 on its line 1, as the instructions'
    # base-year worksheets take Schedule J line 7: line 3 = 19,250 + 130,000 = 149,250; line 4 (Tax Computation
    # Worksheet) 17,651 + 24% x 45,900 = 28,667; line 5 (130,000) 17,651 + 24% x 26,650 = 24,047; line 6 4,620.
    # Line 6 5,000: line 8 (2022, 25,000) 1,027.50 + 12% x 14,725 = 2,794.50; line 12 (2023, 20,000) 1,100 + 12% x 9,000
    # = 2,180; line 16 (2024, 15,000) 1,160 + 12% x 3,400 = 1,568. Line 17 11,162.50; line 23 = 11,162.50 - 4,781 =
    # 6,381.50. Without Schedule J the worksheet on 34,250: 164,250 -> 32,267 - 24,047 = 8,220.
    wp, v = run(kb, **FE)
    assert v["taxable_income"] == Decimal("34250") and v["tax_method"] == "Foreign Earned Income Tax Worksheet"
    assert (v["sj_line4"], v["sj_line17"], v["sj_line23"]) == (Decimal("4620"), Decimal("11162.5"), Decimal("6381.5"))
    assert v["regular_tax"] == Decimal("8220")


def test_schedule_j_base_year_with_form_2555(kb):
    # As above, with Form 2555 for the 2023 base year (line 2c 100,000; the other base years 0): the 2023 Foreign Earned
    # Income Tax Worksheet for line 12: line 3 = 20,000 + 100,000 = 120,000; line 4 (2023 Schedule X) 16,290 + 24% x
    # 24,625 = 22,200; line 5 (100,000) 16,290 + 24% x 4,625 = 17,400; line 6 4,800. Lines 8 and 16 are unchanged (line
    # 2c 0). Line 17 = 4,620 + 2,794.50 + 4,800 + 1,568 = 13,782.50; line 23 9,001.50.
    wp, v = run(kb, **FE, sj_base_years_form_2555=True, sj_base1_form_2555_excluded=0,
                sj_base2_form_2555_excluded=100000, sj_base3_form_2555_excluded=0)
    assert (v["sj_line8"], v["sj_line12"], v["sj_line16"]) == (Decimal("2794.5"), Decimal("4800"), Decimal("1568"))
    assert v["sj_line23"] == Decimal("9001.5")


def test_schedule_j_foreign_earned_income_with_dividends_and_a_capital_gain_excess(kb):
    # As the Foreign Earned Income test with 10,000 of qualified dividends and 35,000 of elected farm income: AGI 60,000,
    # taxable income 44,250, line 3 9,250. The worksheet footnote's capital gain excess, measured against line 1 (here
    # Schedule J line 3, as the base-year worksheets subtract "your 2025 Schedule J, line 7"): 10,000 - 9,250 = 750, so
    # the QD/CG worksheet's line 2 is 9,250 (line 3 is 0). Worksheet line 3 = 9,250 + 130,000 = 139,250; QD/CG line 5
    # 130,000, line 9 0, line 17 9,250 (1,387.50), line 22 24,047; line 25 = min(25,434.50, 26,267) = 25,434.50; line 6 =
    # 25,434.50 - 24,047 = 1,387.50 = line 4.
    # Line 6 11,666.67: line 8 (2022, 31,666.67) 3,594.50; line 12 (2023, 26,666.67) 2,980.00; line 16 (2024, 21,666.67)
    # 2,368.00. Line 17 = 1,387.50 + 8,942.50 = 10,330; line 23 = 10,330 - 4,781 = 5,549.
    # Without Schedule J (no excess: 10,000 < 44,250): line 3 174,250, QD/CG line 17 10,000 (1,500) + 32,267 = 33,767;
    # line 6 = 33,767 - 24,047 = 9,720.
    wp, v = run(kb, **{**FE, "sj_elected_farm_income": 35000}, ordinary_dividends=10000, qualified_dividends=10000)
    assert v["taxable_income"] == Decimal("44250") and v["sjfe_cg_excess"] == Decimal("750")
    assert (v["sj_line4"], v["sj_line17"], v["sj_line23"]) == (Decimal("1387.5"), Decimal("10330"), Decimal("5549"))
    assert v["regular_tax"] == Decimal("9720")


def test_schedule_j_base_year_with_form_2555_and_qualified_dividends(kb):
    # The Form 2555 base-year case with 30,000 of 2023 qualified dividends (the other base years 0): line 11 20,000; the
    # 2023 worksheet's line 6 (30,000) less Schedule J line 11 is a 10,000 capital gain excess, so its line 2 is 20,000.
    # Foreign Earned Income Tax Worksheet line 3 120,000 on the 2023 QD/CG worksheet: line 7 100,000, line 9 44,625,
    # line 11 0, line 12 20,000, line 19 = min(20,000, 120,000 - 100,000) = 20,000 (3,000), line 24 (2023 Schedule X on
    # 100,000) 17,400; line 27 = min(20,400, 22,200) = 20,400. Line 6 = 20,400 - 17,400 = 3,000 = line 12.
    # Line 17 = 4,620 + 2,794.50 + 3,000 + 1,568 = 11,982.50; line 23 7,201.50.
    wp, v = run(kb, **FE, sj_base_years_form_2555=True, sj_base1_form_2555_excluded=0,
                sj_base2_form_2555_excluded=100000, sj_base3_form_2555_excluded=0, sj_base_years_preferential=True,
                sj_base1_qualified_dividends=0, sj_base1_capital_gain=0, sj_base2_qualified_dividends=30000,
                sj_base2_capital_gain=0, sj_base3_qualified_dividends=0, sj_base3_capital_gain=0)
    assert (v["sjb2_cg_excess"], v["sjb2_l19"]) == (Decimal("10000"), Decimal("20000"))
    assert (v["sj_line8"], v["sj_line12"], v["sj_line16"]) == (Decimal("2794.5"), Decimal("3000"), Decimal("1568"))
    assert v["sj_line23"] == Decimal("7201.5")


SDTW = dict(wages=90000, **BASE, sj_elected_farm_income=30000, sj_base_years_schedule_d_worksheet=True,
            sj_base1_taxable_income=20000, sj_base2_taxable_income=15000, sj_base3_taxable_income=290000,
            sj_base1_tax=2195, sj_base2_tax=1583, sj_base3_tax=60000,
            sj_base1_qualified_dividends=0, sj_base1_capital_gain=0, sj_base1_schedule_d_line18=0,
            sj_base1_schedule_d_line19=0, sj_base2_qualified_dividends=5000, sj_base2_capital_gain=0,
            sj_base2_schedule_d_line18=0, sj_base2_schedule_d_line19=0, sj_base3_qualified_dividends=0,
            sj_base3_capital_gain=60000, sj_base3_schedule_d_line18=5000, sj_base3_schedule_d_line19=20000)


def test_schedule_j_base_years_with_the_schedule_d_tax_worksheet(kb):
    # As test_schedule_j_single (line 4 5,075, line 6 10,000), each base year on its own Schedule D Tax Worksheet (the
    # stored 2022-2024 Instructions for Schedule D), with the base year's Tax Rate Schedules on lines 44 and 46.
    # Line 8 (2022, line 1 30,000, no gains): line 10 0, line 14 30,000, line 16 = min(30,000, 41,675) = 30,000 = line 1,
    # so lines 23-43 are skipped; line 21 = max(30,000, min(30,000, 170,050)) = 30,000; line 44 (2022 Schedule X)
    # 3,394.50 = line 46; line 47 3,394.50 (as without the worksheet).
    # Line 12 (2023, line 1 25,000, qualified dividends 5,000): line 6 5,000, line 10 5,000, line 13 5,000, line 14
    # 20,000, line 16 25,000 (= line 1), line 17 20,000, line 22 5,000 at 0%; line 21 = max(20,000, 20,000) = 20,000;
    # line 44 (2023 Schedule X) 1,100 + 12% x 9,000 = 2,180; line 46 2,780; line 47 2,180.
    # Line 16 (2024, line 1 300,000; Schedule D smaller of lines 15/16 60,000, line 18 5,000, line 19 20,000): line 9
    # 60,000, line 10 60,000, line 11 25,000, line 12 25,000, line 13 35,000, line 14 265,000, line 16 47,025, line 17
    # 47,025, line 18 240,000, line 19 191,950, line 20 191,950, line 21 240,000, line 22 0; line 23 35,000, line 25
    # 35,000, line 27 300,000, line 28 240,000, line 29 60,000, line 30 35,000 (5,250.00), line 32 35,000, line 33 0;
    # line 35 = min(60,000, 20,000) = 20,000, line 36 300,000, line 38 0, line 39 20,000 (5,000.00); line 41 295,000,
    # line 42 5,000 (1,400.00); line 44 (2024 Schedule X on 240,000) 39,110.50 + 32% x 48,050 = 54,486.50; line 45
    # 66,136.50; line 46 (300,000) 55,678.50 + 35% x 56,275 = 75,374.75; line 47 66,136.50.
    # Line 17 = 5,075 + 3,394.50 + 2,180 + 66,136.50 = 76,786; line 22 2,195 + 1,583 + 60,000 = 63,778; line 23 13,008.
    wp, v = run(kb, **SDTW)
    assert [v[k] for k in ("sj_line4", "sj_line8", "sj_line12", "sj_line16", "sj_line17")] == \
        [Decimal("5075"), Decimal("3394.5"), Decimal("2180"), Decimal("66136.5"), Decimal("76786")]
    assert [v[k] for k in ("sdb3_l21", "sdb3_l30", "sdb3_l39", "sdb3_l42", "sdb3_l44", "sdb3_l46")] == \
        [Decimal("240000"), Decimal("35000"), Decimal("20000"), Decimal("5000"), Decimal("54486.5"), Decimal("75374.75")]
    assert v["sj_line23"] == Decimal("13008")
    assert not any("Schedule J" in str(u) for u in wp.unsupported)


def test_schedule_j_base_year_schedule_d_amounts_are_asked(kb):
    facts = {k: x for k, x in SDTW.items() if not k.endswith(("_line18", "_line19"))}
    wp, _ = run(kb, **facts)
    asked = set(wp.calculation["missing_facts"])
    assert {"sj_base1_schedule_d_line18", "sj_base2_schedule_d_line19", "sj_base3_schedule_d_line18"} <= asked
