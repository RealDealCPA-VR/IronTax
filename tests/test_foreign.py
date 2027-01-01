"""International (TODO 13.13 part 1): the foreign tax credit (Form 1116) and the FBAR and Form 8938 thresholds."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def run(year=2025, **facts):
    return resolve({"tax_year": year, "facts": {"filing_status": "single", **facts}}, KB)


def value(wp, name):
    c = {x.name: x for x in wp.conclusions}.get(name)
    v = c.value if c else wp.calculation["values"][name]
    return v if isinstance(v, (bool, str)) else Decimal(str(v))


WAGES = {"wages": 100000, "has_foreign_taxes": True, "ftc_general_income": 20000, "ftc_general_gross_foreign": 20000,
         "ftc_general_taxes": 5000, "ftc_gross_income_all": 100000}


def test_general_category_limitation():
    wp = run(**WAGES)
    v = wp.calculation["values"]
    # line 3a is the standard deduction; 3f = 0.2; line 7 = 20,000 - 0.2 x standard deduction
    std = Decimal(str(v["deduction"]))
    assert Decimal(str(v["ftc_general_line7"])) == 20000 - (std * Decimal("0.2")).quantize(Decimal("0.01"))
    limit = (Decimal(str(v["ftc_line20"])) * Decimal(str(v["ftc_general_line7"])) / Decimal(str(v["ftc_line18"]))).quantize(Decimal("0.01"))
    assert value(wp, "ftc_credit") == min(Decimal(5000), limit)
    assert value(wp, "ftc_general_unused") == 5000 - value(wp, "ftc_credit")


def test_credit_reduces_total_tax():
    base = run(wages=100000)
    wp = run(**WAGES)
    assert "ftc_credit" not in base.calculation["values"]
    assert value(base, "total_tax") - value(wp, "total_tax") == value(wp, "ftc_credit") > 0


def test_small_credit_is_not_limited():
    wp = run(**{**WAGES, "ftc_general_taxes": 500})
    assert value(wp, "ftc_credit") == 500 and value(wp, "ftc_general_unused") == 0


def test_election_without_form_1116():
    wp = run(wages=60000, has_foreign_taxes=True, ftc_election=True, ftc_passive_taxes=250)
    assert value(wp, "ftc_credit") == 250
    over = run(wages=60000, has_foreign_taxes=True, ftc_election=True, ftc_passive_taxes=350)
    assert "ftc_credit" in over.calculation["abstained"]
    joint = run(filing_status="mfj", wages=60000, has_foreign_taxes=True, ftc_election=True, ftc_passive_taxes=550)
    assert value(joint, "ftc_credit") == 550


@pytest.mark.parametrize("facts", [
    {"foreign_tax_credit": 100},
    {"ftc_general_qdcg": 25000},
])
def test_refusals(facts):
    wp = run(**{**WAGES, **facts})
    assert "ftc_credit" in wp.calculation["abstained"] or "ftc_line35" in wp.calculation["abstained"]


def test_guard():
    wp = run(**WAGES, ftc_other_situation=True)
    assert "fed.ind.guard.foreign_tax_other" in [g["rule"] for g in wp.calculation["guards_fired"]]


@pytest.mark.parametrize("year, facts, fbar, f8938", [
    (2024, {"foreign_accounts_max_aggregate": 10000, "f8938_value_year_end": 50000, "f8938_value_max": 75000}, False, False),
    (2025, {"foreign_accounts_max_aggregate": 10001, "f8938_value_year_end": 50001, "f8938_value_max": 60000}, True, True),
    (2026, {"filing_status": "mfj", "foreign_accounts_max_aggregate": 20000, "f8938_value_year_end": 90000, "f8938_value_max": 150001}, True, True),
    (2026, {"filing_status": "mfj", "f8938_lives_abroad": True, "foreign_accounts_max_aggregate": 0, "f8938_value_year_end": 390000, "f8938_value_max": 590000}, False, False),
])
def test_foreign_reporting(year, facts, fbar, f8938):
    wp = run(year=year, wages=50000, **facts)
    assert value(wp, "fbar_required") is fbar and value(wp, "form_8938_required") is f8938


# TODO 13.25: foreign qualified dividends (line 1a x 0.4054 at 15%, x 0.5405 at 20%, left out at 0%) and the
# Worksheet for Line 18. Hand-worked, 2025 single (standard deduction 15,750; 35% bracket over 250,525: 57,231).
FQD = {"wages": 300000, "ordinary_dividends": 50000, "qualified_dividends": 50000, "has_foreign_taxes": True,
       "ftc_passive_income": 50000, "ftc_passive_gross_foreign": 50000, "ftc_passive_taxes": 7500,
       "ftc_passive_qdcg": 50000, "ftc_gross_income_all": 350000}


def test_foreign_qualified_dividends_are_adjusted_and_line_18_uses_the_worksheet():
    # TI 334,250; QD/CG worksheet line 5 284,250 (more than 197,300: no exception), all 50,000 at 15%.
    # Line 1a 50,000 x 0.4054 = 20,270; line 7 = 20,270 - 15,750 x 0.1429 (line 3f to four places: 2,250.68)
    # = 18,019.32. Worksheet for Line 18: 334,250 - 50,000 x 0.5946 (29,730) = 304,520. Tax 69,034.75 + 7,500.
    wp = run(**FQD)
    assert (value(wp, "ftc_passive_line7"), value(wp, "ftc_line18")) == (Decimal("18019.32"), 304520)
    assert value(wp, "ftc_line20") == Decimal("76534.75") and value(wp, "ftc_credit") == Decimal("4528.78")


def test_line_18_worksheet_without_foreign_dividends():
    # U.S. qualified dividends still call for the worksheet: TI 344,250, line 5 294,250, 15% on 50,000.
    # Line 18 = 344,250 - 29,730 = 314,520; line 7 = 10,000 - 15,750 x 0.0278; tax 80,034.75; credit 2,433.25.
    wp = run(wages=300000, taxable_interest=10000, ordinary_dividends=50000, qualified_dividends=50000,
             has_foreign_taxes=True, ftc_passive_income=10000, ftc_passive_gross_foreign=10000, ftc_passive_taxes=3000,
             ftc_gross_income_all=360000)
    assert value(wp, "ftc_line18") == 314520 and value(wp, "ftc_credit") == Decimal("2433.25")


def test_foreign_dividends_taxed_at_two_rates_are_asked_for():
    # TI 549,250: line 5 499,250, so 34,150 at 15% and 15,850 at 20% (2025 single 15% limit 533,400).
    facts = {**FQD, "wages": 515000, "ftc_gross_income_all": 565000}
    assert "ftc_passive_qdcg_at_0" in {m["name"] for m in run(**facts).missing_facts}
    wp = run(**facts, ftc_passive_qdcg_at_0=0, ftc_passive_qdcg_at_20=15850)
    # Line 1a: 34,150 x 0.4054 + 15,850 x 0.5405 = 13,844.41 + 8,566.93 = 22,411.34; line 3f 50,000 / 565,000 =
    # 0.0885 (15,750 x 0.0885 = 1,393.88); line 18 = 549,250 - 7,283.08 - 20,305.59.
    assert value(wp, "ftc_passive_line7") == Decimal("21017.46") and value(wp, "ftc_line18") == Decimal("521661.33")
    over = run(**facts, ftc_passive_qdcg_at_0=40000, ftc_passive_qdcg_at_20=20000)
    assert {"ftc_credit", "ftc_line35"} & set(over.calculation["abstained"])


def test_line_18_worksheet_with_the_schedule_d_tax_worksheet():
    # 20,000 of collectibles gain (28%): Schedule D Tax Worksheet line 18 = 414,250 - 20,000 = 394,250, line 42
    # 20,000. Line 18 = 414,250 - 20,000 x 0.2432 = 409,386; tax 107,534.75 + 5,600; line 7 = 10,000 - 15,750 x
    # 0.0233 = 9,633.02.
    wp = run(wages=400000, taxable_interest=10000, schedule_d_long_term_transactions=20000,
             collectibles_gain_8949=20000, has_foreign_taxes=True, ftc_passive_income=10000,
             ftc_passive_gross_foreign=10000, ftc_passive_taxes=3000, ftc_gross_income_all=430000)
    assert value(wp, "ftc_line18") == 409386 and value(wp, "ftc_credit") == Decimal("2662.11")


def test_foreign_dividend_adjustments_with_schedule_d_gains():
    # With Schedule D gains among the foreign amounts, Worksheet A or B needs each category's short- and long-term
    # gains (TODO 13.25 parts 11-12). None here: Schedule D line 15 is zero, so Worksheet A, and line 1a is the same.
    wp = run(**{**FQD, "ftc_qdcg_schedule_d_gains": True})
    assert "ftc_passive_lt_gain" in wp.calculation["missing_facts"]
    wp = run(**{**FQD, "ftc_qdcg_schedule_d_gains": True, "ftc_passive_st_gain": 0, "ftc_passive_lt_gain": 0})
    assert value(wp, "ftc_credit") == value(run(**FQD), "ftc_credit")


# TODO 13.25 part 10: Form 1116 Worksheet A, the U.S. capital loss adjustment to foreign capital gains (2025).
WSA = {"wages": 100000, "taxable_interest": 4000, "capital_gain_or_loss": 5000, "net_long_term_capital_gain": 5000,
       "has_foreign_taxes": True, "ftc_passive_income": 12000, "ftc_passive_gross_foreign": 12000,
       "ftc_passive_taxes": 1500, "ftc_passive_qdcg": 8000, "ftc_qdcg_schedule_d_gains": True,
       "ftc_gross_income_all": 109000}


def test_worksheet_a_one_category():
    # Foreign gains 8,000 (passive), U.S. losses 3,000: Schedule D line 16 is 5,000. TI 93,250 and 8,000 < 20,000: the
    # adjustment exception, so Worksheet A. Line 2 8,000, line 3 5,000, line 4 3,000; one category positive, so line 5
    # = 8,000 - 3,000 = 5,000 and line 1a = 12,000 - 3,000 = 9,000. Line 3f 12,000 / 109,000 = 0.1101; line 7 = 9,000 -
    # 15,750 x 0.1101 (1,734.08) = 7,265.92.
    assert "ftc_passive_capital_gain" in {m["name"] for m in run(**WSA).missing_facts}
    wp = run(**WSA, ftc_passive_capital_gain=8000)
    assert value(wp, "ftc_passive_line7") == Decimal("7265.92")


def test_worksheet_a_two_categories():
    # Add 4,000 of general category gains (U.S. losses 7,000, line 16 still 5,000): line 2 12,000, line 4 7,000. Line 6
    # 8,000 / 12,000 = 0.6667 and 0.3333; line 7 4,666.90 and 2,333.10; line 1a 12,000 - 4,666.90 = 7,333.10 and 6,000 -
    # 2,333.10 = 3,666.90.
    facts = {**WSA, "ftc_passive_capital_gain": 8000, "ftc_general_income": 6000, "ftc_general_gross_foreign": 6000,
             "ftc_general_taxes": 300, "ftc_general_qdcg": 4000, "ftc_general_capital_gain": 4000}
    wp = run(**facts)
    step = {t["step"]: t["result"] for t in wp.calculation["trace"] if t.get("rule") == "fed.ind.form_1116"}
    assert (step["ftc_wsa_line4"], step["ftc_wsa_passive_adjustment"], step["ftc_wsa_general_adjustment"]) == \
        (7000, 4666.9, 2333.1)
    assert (step["ftc_passive_line1a"], step["ftc_general_line1a"]) == (7333.1, 3666.9)


def test_worksheet_a_with_a_form_4952_line_4g_election():
    # TODO 13.25: 500 elected on Form 4952 line 4g, with 2,000 on line 4e. The line 4g amount is attributable first to
    # net capital gain (Form 4952, line 4g Note), so Worksheet A line 3 = 5,000 - 500 = 4,500; line 4 = 8,000 - 4,500 =
    # 3,500; line 5 = 4,500; line 1a = 12,000 - 3,500 = 8,500; line 7 = 8,500 - 1,734.08 = 6,765.92. With line 4e at
    # 300 (the smaller amount on its dotted line), only 300 is net capital gain: line 3 4,700, line 4 3,300, line 1a
    # 8,700 and line 7 6,965.92.
    facts = {**WSA, "ftc_passive_capital_gain": 8000, "form_4952_line4g": 500, "ftc_passive_qdcg_4g": 0}
    step = {t["step"]: t["result"] for t in run(**facts, form_4952_line4e=2000).calculation["trace"]
            if t.get("rule") == "fed.ind.form_1116"}
    assert (step["ftc_wsa_line4"], step["ftc_passive_line1a"]) == (3500, 8500)
    assert value(run(**facts, form_4952_line4e=2000), "ftc_passive_line7") == Decimal("6765.92")
    assert value(run(**facts, form_4952_line4e=300), "ftc_passive_line7") == Decimal("6965.92")


# TODO 13.25 part 9: foreign qualified dividends elected on Form 4952 line 4g are not adjusted (Instructions for
# Form 1116, line 1a: "Don't adjust the amount of any foreign source qualified dividends that you elected to include
# on Form 4952, line 4g").
def test_foreign_dividends_elected_on_form_4952_line_4g_are_not_adjusted():
    facts = {**FQD, "form_4952_line4g": 10000}
    assert "ftc_passive_qdcg_4g" in {m["name"] for m in run(**facts).missing_facts}
    # Line 1a: 10,000 elected, unadjusted, + 40,000 x 0.4054 (16,216) = 26,216; line 3f stays 0.1429, so line 7 =
    # 26,216 - 2,250.68 = 23,965.32 (without the election, 18,019.32).
    wp = run(**facts, ftc_passive_qdcg_4g=10000)
    assert value(wp, "ftc_passive_line7") == Decimal("23965.32")
    over = run(**facts, ftc_passive_qdcg_4g=12000)
    assert {"ftc_credit", "ftc_line35"} & set(over.calculation["abstained"])


# TODO 13.25: Form 1116 line 34, the reduction for international boycott operations (Instructions for Form 1116,
# line 12; Schedule C (Form 5713) line 2a): line 33 times the boycott factor from Schedule A (Form 5713) line 3.
def test_boycott_factor_reduces_the_credit_on_line_34():
    # Same facts as the foreign qualified dividends case: line 33 4,528.78. Factor 0.25: line 34 = 1,132.195,
    # rounded 1,132.20; line 35 = 3,396.58.
    wp = run(**FQD, ftc_boycott_factor=Decimal("0.25"))
    assert value(wp, "ftc_line33") == Decimal("4528.78") and value(wp, "ftc_line34") == Decimal("1132.20")
    assert value(wp, "ftc_credit") == Decimal("3396.58")
    assert value(run(**FQD), "ftc_line34") == 0


@pytest.mark.parametrize("facts", [
    {**WAGES, "ftc_boycott_factor": Decimal("1.2")},
    {"wages": 60000, "has_foreign_taxes": True, "ftc_election": True, "ftc_passive_taxes": 250, "ftc_boycott_factor": Decimal("0.1")},
])
def test_boycott_factor_refusals(facts):
    wp = run(**facts)
    assert {"ftc_credit", "ftc_line34", "ftc_line35"} & set(wp.calculation["abstained"])


HTKO = {**WAGES, "ftc_passive_income": 10000, "ftc_passive_gross_foreign": 10000, "ftc_passive_taxes": 3000,
        "ftc_gross_income_all": 110000, "ftc_htko_income": 6000, "ftc_htko_deductions": 900}


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_high_tax_kickout_moves_the_group_to_general(year):
    # Group: 6,000 of passive income less 900 of deductions = 5,100; 37% of it is 1,887. Foreign tax of 2,400 exceeds
    # that, so the group is high-taxed: line 1a and line 6 move to the general form (HTKO column), and line 13 moves
    # the 2,400 of taxes (passive line 14 = 3,000 - 2,400; general line 14 = 5,000 + 2,400).
    base = run(year=year, **{**HTKO, "ftc_htko_income": 0, "ftc_htko_deductions": 0})
    wp = run(year=year, **HTKO, ftc_htko_taxes=2400)
    assert value(wp, "ftc_htko_high") is True and value(wp, "ftc_htko_line13") == 2400
    assert value(wp, "ftc_passive_line7") == value(base, "ftc_passive_line7") - 5100
    assert value(wp, "ftc_general_line7") == value(base, "ftc_general_line7") + 5100
    assert (value(wp, "ftc_passive_line14"), value(wp, "ftc_general_line14")) == (600, 7400)


def test_high_tax_kickout_group_taxed_at_or_below_37_percent_stays_passive():
    base = run(**{**HTKO, "ftc_htko_income": 0, "ftc_htko_deductions": 0})
    wp = run(**HTKO, ftc_htko_taxes=1887)   # exactly 37% of 5,100 does not exceed it
    assert value(wp, "ftc_htko_high") is False and value(wp, "ftc_htko_line13") == 0
    assert value(wp, "ftc_passive_line7") == value(base, "ftc_passive_line7")
    assert value(wp, "ftc_credit") == value(base, "ftc_credit")


def test_high_tax_kickout_only_into_general_with_no_general_taxes():
    # All the foreign tax is on the high-taxed group: the general form's credit comes from line 13 alone.
    facts = {**HTKO, "ftc_general_income": 0, "ftc_general_gross_foreign": 0, "ftc_general_taxes": 0,
             "ftc_gross_income_all": 110000, "ftc_passive_taxes": 2400, "ftc_htko_taxes": 2400}
    wp = run(**facts)
    assert value(wp, "ftc_general_line14") == 2400 and value(wp, "ftc_general_line24") > 0
    assert value(wp, "ftc_passive_line14") == 0


@pytest.mark.parametrize("facts, words", [
    ({"ftc_htko_deductions": 6000, "ftc_htko_taxes": 2400}, "Reg. 1.904-4(c)(2)(ii)"),
    ({"ftc_htko_income": 12000, "ftc_htko_taxes": 2400}, "part of the passive category"),
    ({"ftc_htko_taxes": 3500}, "part of the passive category"),
])
def test_high_tax_kickout_refusals(facts, words):
    wp = run(**{**HTKO, **facts})
    assert words in str(wp.calculation["abstained"].get("ftc_htko_high"))
    assert "ftc_credit" in wp.calculation["abstained"]


PASSIVE_LOSS = {**WAGES, "ftc_passive_income": 3000, "ftc_passive_gross_foreign": 3000, "ftc_gross_income_all": 103000}


def test_passive_loss_reduces_general_income():
    # Line 16 adjustment 2: the passive loss on line 15 reduces the general category's income; that amount is a
    # separate limitation loss (passive, with respect to general) to recapture in later years, and no U.S. income is used.
    wp = run(**PASSIVE_LOSS, ftc_passive_losses=10000)
    p15, g15 = value(wp, "ftc_passive_line7"), value(wp, "ftc_general_line7")
    assert p15 < 0 < g15 + p15
    assert value(wp, "ftc_general_line16") == p15 and value(wp, "ftc_general_line17") == g15 + p15
    assert value(wp, "ftc_passive_sll_new") == -p15 and value(wp, "ftc_passive_ofl_new") == 0
    assert value(wp, "ftc_passive_line24") == 0 and value(wp, "ftc_credit") > 0


def test_passive_loss_beyond_general_income_is_an_overall_foreign_loss():
    wp = run(**PASSIVE_LOSS, ftc_passive_losses=40000)
    p15, g15 = value(wp, "ftc_passive_line7"), value(wp, "ftc_general_line7")
    assert value(wp, "ftc_general_line17") == 0 and value(wp, "ftc_passive_sll_new") == g15
    assert value(wp, "ftc_passive_ofl_new") == -p15 - g15
    assert value(wp, "ftc_credit") == 0 and value(wp, "ftc_general_unused") == 5000


def test_us_loss_is_allocated_by_foreign_income():
    # 2025, single: foreign wages 40,000 (general) and foreign interest 10,000 (passive), a U.S. Schedule C loss of
    # 10,000. Taxable income 40,000 - 15,750 = 24,250 (line 18). Line 3f: 0.8 and 0.2 of the 15,750 deduction, so
    # line 15 is 27,400 general and 6,850 passive = 34,250. The U.S. loss 34,250 - 24,250 = 10,000 is allocated
    # 6,850/34,250 = 2,000 to passive and 8,000 to general (line 16), the overall domestic loss accounts created.
    wp = run(wages=40000, taxable_interest=10000, schedule_c_net_profit=-10000, has_foreign_taxes=True,
             ftc_general_income=40000, ftc_general_gross_foreign=40000, ftc_general_taxes=8000,
             ftc_passive_income=10000, ftc_passive_gross_foreign=10000, ftc_passive_taxes=1000, ftc_gross_income_all=50000)
    assert value(wp, "ftc_line18") == 24250
    assert (value(wp, "ftc_passive_line7"), value(wp, "ftc_general_line7")) == (6850, 27400)
    assert (value(wp, "ftc_passive_line16"), value(wp, "ftc_general_line16")) == (-2000, -8000)
    assert (value(wp, "ftc_passive_line17"), value(wp, "ftc_general_line17")) == (4850, 19400)
    assert (value(wp, "ftc_passive_odl_new"), value(wp, "ftc_general_odl_new")) == (2000, 8000)


# WAGES (2025, single): general line 15 = 20,000 - 0.2 x 15,750 = 16,850; line 18 = 100,000 - 15,750 = 84,250.
@pytest.mark.parametrize("pct, recapture", [(None, 8425), (1, 12000)])
def test_overall_foreign_loss_recapture(pct, recapture):
    # Adjustment 4: the maximum potential recapture is the lesser of 16,850 or the 12,000 balance; the recapture is
    # the lesser of that or 50% of foreign taxable income (8,425), or all 12,000 when the taxpayer elects 100%.
    extra = {} if pct is None else {"ftc_ofl_recapture_pct": pct}
    wp = run(**WAGES, ftc_general_ofl_balance=12000, **extra)
    assert value(wp, "ftc_general_line16") == -recapture
    assert value(wp, "ftc_general_line17") == 16850 - recapture
    assert value(wp, "ftc_general_ofl_balance_next") == 12000 - recapture


def test_overall_foreign_loss_balance_rolls_forward():
    from irontax import carryforward
    case = {"tax_year": 2025, "facts": {"filing_status": "single", **WAGES, "ftc_general_ofl_balance": 12000}}
    assert carryforward.roll_forward(case, KB)["next_year"]["facts"]["ftc_general_ofl_balance"] == 3575


SLL = {**WAGES, "ftc_passive_income": 5000, "ftc_passive_gross_foreign": 5000, "ftc_passive_taxes": 500,
       "ftc_gross_income_all": 105000}


@pytest.mark.parametrize("balance", [2000, 6000])
def test_separate_limitation_loss_recapture(balance):
    # Adjustment 5: passive income, up to the passive account's balance, is recharacterized as general income.
    wp = run(**SLL, ftc_passive_sll_balance=balance)
    p15 = value(wp, "ftc_passive_line7")
    moved = min(balance, p15)
    assert (value(wp, "ftc_passive_line16"), value(wp, "ftc_general_line16")) == (-moved, moved)
    assert value(wp, "ftc_passive_line17") == p15 - moved
    assert value(wp, "ftc_passive_sll_balance_next") == balance - moved


@pytest.mark.parametrize("balance, recapture", [(30000, 30000), (40000, 33700)])
def test_overall_domestic_loss_recapture(balance, recapture):
    # Adjustment 6: U.S. source taxable income is 84,250 - 16,850 = 67,400; up to 50% of it (33,700), and no more than
    # the balance, is treated as general category foreign income.
    wp = run(**WAGES, ftc_general_odl_balance=balance)
    assert value(wp, "ftc_general_line16") == recapture
    assert value(wp, "ftc_general_line17") == 16850 + recapture
    assert value(wp, "ftc_general_odl_balance_next") == balance - recapture


@pytest.mark.parametrize("pct, recapture", [(0.8, 53920), (1, 60000)])
def test_section_904g5_election_for_a_pre_2018_overall_domestic_loss(pct, recapture):
    # 26 U.S.C. 904(g)(5): for a pre-2018 unused overall domestic loss, an elected percentage up to 100% replaces 50%.
    # U.S. source taxable income 67,400: 80% is 53,920 (less than the 60,000 balance); 100% is 67,400, so the whole
    # 60,000 balance is recaptured.
    wp = run(**WAGES, ftc_general_odl_balance=60000, ftc_odl_recapture_pct=pct, ftc_odl_all_pre2018=True)
    assert value(wp, "ftc_general_line16") == recapture
    assert value(wp, "ftc_general_line17") == 16850 + recapture
    assert value(wp, "ftc_general_odl_balance_next") == 60000 - recapture


def test_section_904g5_election_asks_whether_the_balances_are_pre_2018():
    wp = run(**WAGES, ftc_general_odl_balance=60000, ftc_odl_recapture_pct=0.8)
    assert "ftc_odl_all_pre2018" in str(wp.missing_facts)


@pytest.mark.parametrize("facts, step, words", [
    ({"ftc_general_ofl_balance": 1000, "ftc_ofl_recapture_pct": 0.4}, "ftc_ofl_recapture", "50% or more"),
    ({"ftc_ofl_disposition": True}, "ftc_ofl_recapture", "section 904(f)(3)"),
    ({"ftc_general_odl_balance": 1000, "ftc_odl_recapture_pct": 0.8, "ftc_odl_all_pre2018": False}, "ftc_odl_recapture",
     "only to a pre-2018"),
    ({"ftc_general_odl_balance": 1000, "ftc_odl_recapture_pct": 1.2}, "ftc_odl_recapture", "up to 1"),
])
def test_loss_account_refusals(facts, step, words):
    wp = run(**{**WAGES, **facts})
    assert "ftc_credit" in wp.calculation["abstained"]
    assert words in str(wp.calculation["abstained"]["ftc_credit"])


# Treas. Reg. 1.904(g)-3(d)(1) and the Form 1116 line 16 instructions: when a loss in one category reduces income in a
# second category that has a separate limitation loss account with respect to the first, the two accounts are netted
# before the second category's recapture is figured. 2025, single, standard deduction 15,750 on line 3a.
NET_PG = {**WAGES, "ftc_passive_income": 3000, "ftc_passive_gross_foreign": 3000, "ftc_passive_losses": 10000,
          "ftc_gross_income_all": 103500, "ftc_general_sll_balance": 500}


def test_passive_loss_nets_the_general_account():
    # General: line 3f = 20,000 / 103,500 = 0.1932; line 6 = 15,750 x 0.1932 = 3,042.90; line 15 = 16,957.10.
    # Passive: line 3f = 3,000 / 103,500 = 0.0290; line 6 = 456.75 + 10,000 = 10,456.75; line 15 = -7,456.75.
    # The passive loss reduces general income by 7,456.75 (a new passive account of 7,456.75 with respect to the
    # general category); the prior 500 general account with respect to the passive category nets against it, leaving
    # a 6,956.75 passive account and no general account, so nothing is recaptured: line 17 = 16,957.10 - 7,456.75.
    wp = run(**NET_PG)
    assert value(wp, "ftc_general_line16") == Decimal("-7456.75")
    assert value(wp, "ftc_general_line17") == Decimal("9500.35")
    assert value(wp, "ftc_passive_sll_new") == Decimal("6956.75")
    assert value(wp, "ftc_passive_sll_balance_next") == Decimal("6956.75")
    assert value(wp, "ftc_general_sll_balance_next") == 0


def test_general_loss_nets_the_passive_account():
    # General: line 3f = 2,000 / 110,000 = 0.0182; line 6 = 286.65 + 6,000 = 6,286.65; line 15 = -4,286.65.
    # Passive: line 3f = 20,000 / 110,000 = 0.1818; line 6 = 2,863.35; line 15 = 17,136.65.
    # The general loss reduces passive income by 4,286.65; the prior 1,000 passive account nets against the new general
    # account, leaving a 3,286.65 general account; nothing is recaptured, so line 17 = 17,136.65 - 4,286.65 = 12,850
    # (without netting 1,000 would have been recharacterized as general income).
    wp = run(wages=100000, has_foreign_taxes=True, ftc_general_income=2000, ftc_general_gross_foreign=2000,
             ftc_general_losses=6000, ftc_general_taxes=100, ftc_passive_income=20000, ftc_passive_gross_foreign=20000,
             ftc_passive_taxes=2000, ftc_gross_income_all=110000, ftc_passive_sll_balance=1000)
    assert value(wp, "ftc_passive_line16") == Decimal("-4286.65")
    assert value(wp, "ftc_passive_line17") == Decimal("12850.00")
    assert value(wp, "ftc_general_sll_new") == Decimal("3286.65")
    assert value(wp, "ftc_general_sll_balance_next") == Decimal("3286.65")
    assert value(wp, "ftc_passive_sll_balance_next") == 0


def test_rest_of_a_netted_account_is_recaptured_into_the_loss_category():
    # NET_PG with a 10,000 general account: 7,456.75 of it nets against the new passive account, and the other
    # 2,543.25 is recaptured out of the 9,500.35 of general income left (Step Six) into the passive category. The passive
    # loss was allocated to general income, so the passive category starts from zero (Treas. Reg. 1.904(g)-3(k)(6)
    # Example 6) and ends with 2,543.25: line 16 = 7,456.75 + 2,543.25. General: 16,957.10 - 7,456.75 - 2,543.25.
    wp = run(**{**NET_PG, "ftc_general_sll_balance": 10000})
    assert value(wp, "ftc_general_line16") == Decimal("-10000.00")
    assert value(wp, "ftc_general_line17") == Decimal("6957.10")
    assert value(wp, "ftc_passive_line16") == Decimal("10000.00")
    assert value(wp, "ftc_passive_line17") == Decimal("2543.25")
    assert value(wp, "ftc_passive_sll_new") == 0
    assert value(wp, "ftc_general_sll_balance_next") == 0 and value(wp, "ftc_passive_sll_balance_next") == 0


def test_overall_domestic_loss_recaptured_into_the_loss_category():
    # The NET_PG passive loss (no separate limitation loss accounts) with a 5,000 passive overall domestic loss
    # account. U.S. source taxable income is 84,250 - 9,500.35 = 74,749.65; half is more than 5,000, so all 5,000 is
    # passive income (Step Seven). The passive loss went to general income, so the passive category starts from zero
    # and line 17 is 5,000 (line 16 = 7,456.75 + 5,000).
    wp = run(**{**NET_PG, "ftc_general_sll_balance": 0, "ftc_passive_odl_balance": 5000})
    assert value(wp, "ftc_passive_line16") == Decimal("12456.75")
    assert value(wp, "ftc_passive_line17") == Decimal("5000.00")
    assert value(wp, "ftc_general_line17") == Decimal("9500.35")
    assert value(wp, "ftc_passive_odl_balance_next") == 0
    assert value(wp, "ftc_passive_sll_balance_next") == Decimal("7456.75")


AMT_FTC = {"wages": 200000, "has_foreign_taxes": True, "ftc_general_income": 50000, "ftc_general_gross_foreign": 50000,
           "ftc_general_taxes": 15000, "ftc_gross_income_all": 200000, "amt_iso_adjustment": 300000}


def test_amt_foreign_tax_credit_simplified_limitation():
    # 2025, single. Regular: taxable income 184,250, tax 37,067; Form 1116 line 17 = 50,000 - 0.25 x 15,750 = 46,062.50,
    # line 19 = 0.25, credit 9,266.75, so Form 6251 line 10 = 27,800.25. AMT: line 4 = 184,250 + 15,750 + 300,000 =
    # 500,000; line 6 = 500,000 - 88,100 = 411,900; line 7 = 411,900 x 28% - 4,782 = 110,550. AMT Form 1116 (simplified
    # election): line 17 = 46,062.50, line 18 = 500,000, line 21 = 110,550 x 0.092125 = 10,184.42 (under the 15,000 of
    # taxes) = line 8. AMT = 110,550 - 10,184.42 - 27,800.25 = 72,565.33; 4,815.58 of AMTFTC is left to carry.
    wp = run(**AMT_FTC, amt_ftc_simplified=True)
    assert value(wp, "ftc_credit") == Decimal("9266.75")
    assert value(wp, "amt_line8") == Decimal("10184.42")
    assert value(wp, "amt") == Decimal("72565.33")
    assert value(wp, "amt1116_general_unused") == Decimal("4815.58")


def test_amt_foreign_tax_credit_without_the_simplified_election_is_refused():
    wp = run(**AMT_FTC)
    assert "simplified limitation election" in str(wp.calculation["abstained"].get("amt"))


def test_amt_foreign_tax_credit_with_a_high_tax_kickout_group_is_refused():
    wp = run(**AMT_FTC, amt_ftc_simplified=True, ftc_passive_income=6000, ftc_passive_gross_foreign=6000,
             ftc_passive_taxes=2400, ftc_htko_income=6000)
    assert "AMT rate" in str(wp.calculation["abstained"].get("amt"))


def test_amt_worksheet_for_line_18_with_qualified_dividends():
    # U.S. qualified dividends make Part III's tax (line 38) less than the flat tax (line 39): the AMT Form 1116 line 18
    # is line 4 less line 36 x 0.1071, line 33 x 0.2857, line 30 x 0.4643 and line 23.
    wp = run(**{**AMT_FTC, "ftc_gross_income_all": 260000}, amt_ftc_simplified=True, ordinary_dividends=60000,
             qualified_dividends=60000)
    steps = {t["step"]: t["result"] for t in wp.calculation["trace"] if t["rule"] == "fed.ind.form_6251"}
    assert steps["amt1116_ws18_needed"] is True and steps["amt_l38"] < steps["amt_l39"]
    reduce = (round(Decimal(str(steps["amt_l36"])) * Decimal("0.1071"), 2) + round(Decimal(str(steps["amt_l33"])) * Decimal("0.2857"), 2)
              + round(Decimal(str(steps["amt_l30"])) * Decimal("0.4643"), 2) + Decimal(str(steps["amt_l23"])))
    assert Decimal(str(steps["amt1116_line18"])) == Decimal(str(steps["amt_line4"])) - reduce
    assert Decimal(str(steps["amt_l30"])) > 0 and value(wp, "amt_line8") > 0
