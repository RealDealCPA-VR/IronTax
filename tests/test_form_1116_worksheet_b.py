"""Form 1116 Worksheet B (Instructions for Form 1116, 2025; TODO 13.25): foreign capital gains of a Schedule D filer
who adjusts foreign qualified dividends, when Worksheet A does not apply. Worked by hand, single, 2025, wages 150,000,
every capital gain and qualified dividend taxed at 15%.
"""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def run(**facts):
    return resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 150000, "has_foreign_taxes": True,
                                                  "ftc_qdcg_schedule_d_gains": True, **facts}}, KB).calculation


def amount(c, name):
    return Decimal(str(c["values"][name])) if name in c["values"] else None


ONE = {"ordinary_dividends": 30000, "qualified_dividends": 30000, "schedule_d_short_term_transactions": 2000,
       "schedule_d_long_term_transactions": 6000, "ftc_passive_income": 42000, "ftc_passive_gross_foreign": 42000,
       "ftc_passive_taxes": 5000, "ftc_passive_qdcg": 40000, "ftc_gross_income_all": 188000}


def test_one_category_short_and_long_term():
    # Foreign: 30,000 of qualified dividends, a 10,000 long-term and a 2,000 short-term gain; a 4,000 U.S. long-term
    # loss. Schedule D line 15 6,000, line 16 8,000. Line 2 Worksheet: line 3 12,000 - 8,000 = 4,000 (line 5), split
    # 2,000 : 10,000 (line 7): 666.67 short-term, 3,333.33 long-term. Worksheet B line 3: 1,333.33 and 6,666.67;
    # line 4 4,000, line 5 3,333.33, line 6 666.67; one long-term column: line 7 6,000, line 13 2,432.40, line 14
    # 3,099.07. Line 1a = 30,000 x 0.4054 (12,162) + 1,333.33 + 3,099.07 = 16,594.40; line 3f 42,000 / 188,000 =
    # 0.2234; line 7 = 16,594.40 - 15,750 x 0.2234 (3,518.55) = 13,075.85.
    c = run(**ONE)
    assert {"ftc_passive_st_gain", "ftc_passive_lt_gain"} <= set(c["missing_facts"])
    c = run(**ONE, ftc_passive_st_gain=2000, ftc_passive_lt_gain=10000)
    assert not c["missing_facts"] and amount(c, "ftc_passive_line7") == Decimal("13075.85")


def test_two_categories_lines_8_to_12():
    # Passive: 25,000 of qualified dividends and an 8,000 long-term gain; general: a 4,000 long-term gain. U.S.: a
    # 5,000 short-term gain and a 3,000 long-term loss. Schedule D line 15 9,000, line 16 14,000: the Line 2 Worksheet
    # line 5 is less than zero, so no line 2 amounts. Line 4 3,000, line 6 3,000; both columns: line 7 12,000, line 8
    # 0.6667 and 0.3333, line 9 2,000.10 and 999.90, line 11 2,432.36 and 1,216.24, line 12 4,432.46 and 2,216.14.
    # Passive line 1a = 25,000 x 0.4054 (10,135) + 4,432.46 = 14,567.46; general 2,216.14. Line 3f: 33,000 / 192,000 =
    # 0.1719 and 4,000 / 192,000 = 0.0208; line 7: 14,567.46 - 2,707.43 = 11,860.03 and 2,216.14 - 327.60 = 1,888.54.
    c = run(ordinary_dividends=25000, qualified_dividends=25000, schedule_d_short_term_transactions=5000,
            schedule_d_long_term_transactions=9000, ftc_passive_income=33000, ftc_passive_gross_foreign=33000,
            ftc_passive_taxes=4000, ftc_passive_qdcg=33000, ftc_passive_st_gain=0, ftc_passive_lt_gain=8000,
            ftc_general_income=4000, ftc_general_gross_foreign=4000, ftc_general_taxes=500, ftc_general_qdcg=4000,
            ftc_general_st_gain=0, ftc_general_lt_gain=4000, ftc_gross_income_all=192000)
    assert not c["missing_facts"]
    assert amount(c, "ftc_passive_line7") == Decimal("11860.03")
    assert amount(c, "ftc_general_line7") == Decimal("1888.54")


def test_refused_by_name():
    # Gains taxed partly at 0% and partly at 15% with a U.S. capital loss are outside Worksheet B and the Pub. 514
    # cases figured (wages 40,000: 22,100 of the 36,000 at 0%).
    for facts in ({**ONE, "wages": 40000, "ftc_gross_income_all": 78000, "ftc_passive_st_gain": 2000,
                   "ftc_passive_lt_gain": 10000},):
        c = run(**facts)
        assert {"ftc_credit", "ftc_line35"} & set(c["abstained"]), facts


def test_worksheet_a_with_adjusted_dividends():
    # Foreign: 30,000 of qualified dividends and a 5,000 long-term gain; U.S.: an 8,000 long-term loss, so Schedule D
    # line 15 is -3,000 and Worksheet A applies though the dividends are adjusted. Worksheet A: line 2 5,000, line 3
    # 0, line 4 5,000, all of it the passive adjustment. Line 1a = 30,000 x 0.4054 (12,162) + 5,000 - 5,000 = 12,162;
    # line 3f 35,000 / 185,000 = 0.1892; line 7 = 12,162 - 15,750 x 0.1892 (2,979.90) = 9,182.10.
    c = run(ordinary_dividends=30000, qualified_dividends=30000, schedule_d_long_term_transactions=-3000,
            ftc_passive_income=35000, ftc_passive_gross_foreign=35000, ftc_passive_taxes=5000, ftc_passive_qdcg=35000,
            ftc_gross_income_all=185000, ftc_passive_st_gain=0, ftc_passive_lt_gain=5000)
    assert not c["missing_facts"] and amount(c, "ftc_passive_line7") == Decimal("9182.10")


def test_capital_losses_go_on_line_5():
    # Worksheet A, no adjustment: passive gains 8,000, a general capital loss of 2,000, U.S. losses 3,000 (Schedule D
    # line 16 3,000). Line 2 6,000, line 3 3,000, line 4 3,000, all the passive adjustment: passive line 1a 9,000,
    # line 7 = 9,000 - 15,750 x 0.096 = 7,488. The general loss leaves line 1a (10,000) for line 5 (2,000): line 7 =
    # 10,000 - 15,750 x 0.08 (1,260) - 2,000 = 6,740.
    c = resolve({"tax_year": 2025, "facts": {
        "filing_status": "single", "wages": 110000, "taxable_interest": 4000, "capital_gain_or_loss": 3000,
        "net_long_term_capital_gain": 3000, "has_foreign_taxes": True, "ftc_qdcg_schedule_d_gains": True,
        "ftc_passive_income": 12000, "ftc_passive_gross_foreign": 12000, "ftc_passive_taxes": 1500,
        "ftc_passive_qdcg": 8000, "ftc_passive_capital_gain": 8000, "ftc_general_income": 8000,
        "ftc_general_gross_foreign": 10000, "ftc_general_taxes": 1000, "ftc_general_capital_gain": -2000,
        "ftc_gross_income_all": 125000}}, KB).calculation
    assert amount(c, "ftc_passive_line7") == 7488 and amount(c, "ftc_general_line7") == 6740
    # Worksheet B: the one-category case with a general long-term loss of 3,000 (Schedule D line 15 3,000, line 16
    # 5,000). Passive line 1a is still 16,594.40; line 7 = 16,594.40 - 15,750 x 0.21 = 13,286.90. The loss goes on
    # line 5 times 0.4054 (1,216.20): general line 7 = 10,000 - 15,750 x 0.05 (787.50) - 1,216.20 = 7,996.30.
    c = run(**{**ONE, "wages": 160000, "schedule_d_long_term_transactions": 3000, "ftc_passive_st_gain": 2000,
               "ftc_passive_lt_gain": 10000, "ftc_general_income": 7000, "ftc_general_gross_foreign": 10000,
               "ftc_general_taxes": 1000, "ftc_general_st_gain": 0, "ftc_general_lt_gain": -3000,
               "ftc_gross_income_all": 200000})
    assert amount(c, "ftc_passive_line7") == Decimal("13286.90") and amount(c, "ftc_general_line7") == Decimal("7996.30")


def test_short_term_losses_line_15_worksheet():
    # The one-category case with a general short-term loss of 1,500 (Schedule D line 7 500, line 16 6,500): passive
    # unchanged (line 7 13,286.90). Line 15 Worksheet: line 1 0, line 3 1,333.33; one category with a loss: line 7
    # 166.67, line 8 67.57, line 9 1,333.33, line 10 1,400.90 on line 5. General line 7 = 10,000 - 787.50 - 1,400.90.
    base = {**ONE, "wages": 160000, "ftc_passive_st_gain": 2000, "ftc_passive_lt_gain": 10000,
            "ftc_general_gross_foreign": 10000, "ftc_general_taxes": 1000, "ftc_general_qdcg": 0,
            "ftc_general_lt_gain": 0, "ftc_gross_income_all": 200000}
    c = run(**{**base, "schedule_d_short_term_transactions": 500, "ftc_general_income": 8500,
               "ftc_general_st_gain": -1500})
    assert amount(c, "ftc_passive_line7") == Decimal("13286.90") and amount(c, "ftc_general_line7") == Decimal("7811.60")
    # Both categories with short-term losses: passive -1,000 (and a 10,000 long-term gain), general -2,000; U.S. a
    # 1,200 short-term gain and a 4,000 long-term loss (Schedule D line 7 -1,800, line 15 6,000, line 16 4,200).
    # Line 2 Worksheet: 9,000 + (-2,000) = 7,000 less 4,200: 2,800 of passive long-term gain. Worksheet B: line 3
    # 7,200, line 6 1,200, line 7 6,000, line 14 3,632.40; passive line 1a = 39,000 - 40,000 + 1,000 + 12,162 +
    # 3,632.40 = 15,794.40. Line 15 Worksheet: line 1 1,200, line 14 3,000, line 16 1,800, line 18 1,929.72: passive
    # 643.24, general 1,286.48 on line 5. Line 7: 15,794.40 - 3,150 - 643.24 = 12,001.16; 10,000 - 787.50 - 1,286.48.
    c = run(**{**base, "schedule_d_short_term_transactions": -1800, "ftc_passive_income": 39000,
               "ftc_passive_gross_foreign": 40000, "ftc_passive_st_gain": -1000, "ftc_general_income": 8000,
               "ftc_general_st_gain": -2000})
    assert amount(c, "ftc_passive_line7") == Decimal("12001.16") and amount(c, "ftc_general_line7") == Decimal("7926.02")


def test_worksheet_a_with_adjusted_dividends_and_a_line_4g_election():
    # Foreign: 30,000 of qualified dividends and a 5,000 long-term gain; U.S.: an 8,000 long-term loss and a 6,000
    # short-term gain (Schedule D line 15 -3,000, line 16 3,000). 10,000 of the foreign dividends elected on Form 4952
    # line 4g (line 4e 0): they go on line 1a without adjustment. Worksheet A: line 1 5,000, line 3 3,000, line 4
    # 2,000, line 5 3,000. Line 1a = 20,000 x 0.4054 (8,108) + 10,000 + 3,000 = 21,108; line 3f 35,000 / 191,000 =
    # 0.1832; line 7 = 21,108 - 15,750 x 0.1832 (2,885.40) = 18,222.60.
    facts = dict(ordinary_dividends=30000, qualified_dividends=30000, schedule_d_long_term_transactions=-3000,
                 schedule_d_short_term_transactions=6000, ftc_passive_income=35000, ftc_passive_gross_foreign=35000,
                 ftc_passive_taxes=5000, ftc_passive_qdcg=35000, ftc_gross_income_all=191000, ftc_passive_st_gain=0,
                 ftc_passive_lt_gain=5000, form_4952_line4g=10000, form_4952_line4e=0, ftc_passive_qdcg_4g=10000)
    assert "ftc_passive_lt_gain_4g" in run(**facts)["missing_facts"]
    c = run(**facts, ftc_passive_lt_gain_4g=0)
    assert not c["missing_facts"] and amount(c, "ftc_passive_line7") == Decimal("18222.60")
    assert "ftc_passive_line7" not in run(**facts, ftc_passive_lt_gain_4g=6000)["values"]
