"""Form 1116 line 1a by Pub. 514 (2025; TODO 13.25): foreign capital gains of a Schedule D filer taxed at 0% or 20%,
which Worksheets A and B do not cover, with no capital loss from any source. The foreign qualified dividends and
long-term gain in the 0% rate group are left out, in the 15% group times 0.4054 and in the 20% group times 0.5405;
short-term gains are not adjusted. Worked by hand, single, 2025, standard deduction 15,750.
"""
from decimal import Decimal

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def run(year=2025, **facts):
    return resolve({"tax_year": year, "facts": {"filing_status": "single", "has_foreign_taxes": True,
                                                  "ftc_qdcg_schedule_d_gains": True, "ftc_passive_st_gain": 1000,
                                                  **facts}}, KB).calculation


def amount(c, name):
    if name in c["values"]:
        return Decimal(str(c["values"][name]))
    found = [t["result"] for t in c["trace"] if t["step"] == name]
    return Decimal(str(found[-1])) if found else None


def test_gains_taxed_at_20_percent():
    # Wages 700,000; foreign: 30,000 of qualified dividends, a 1,000 short-term and a 10,000 long-term gain. Taxable
    # income 741,000 - 15,750 = 725,250; ordinary income 685,250 is over 533,400, so every gain is at 20%. Line 1a =
    # 1,000 + 40,000 x 0.5405 (21,620) = 22,620; line 3f 41,000 / 741,000 = 0.0553; line 7 = 22,620 - 15,750 x 0.0553
    # (870.98) = 21,749.02.
    c = run(wages=700000, ordinary_dividends=30000, qualified_dividends=30000,
            schedule_d_short_term_transactions=1000, schedule_d_long_term_transactions=10000,
            ftc_passive_income=41000, ftc_passive_gross_foreign=41000, ftc_passive_taxes=6000,
            ftc_passive_qdcg=40000, ftc_passive_lt_gain=10000, ftc_gross_income_all=741000)
    assert not c["missing_facts"], c["missing_facts"]
    assert amount(c, "ftc_passive_line1a") == Decimal("22620")
    assert amount(c, "ftc_passive_line7") == Decimal("21749.02")


def test_gains_taxed_at_0_percent():
    # Wages 30,000; foreign: 5,000 of qualified dividends, a 1,000 short-term and a 20,000 long-term gain. Taxable
    # income 56,000 - 15,750 = 40,250, all of the 25,000 at 0% (under 48,350); the foreign amounts are 25,000, so the
    # adjustment exception is not met. Line 1a = the 1,000 short-term gain.
    c = run(wages=30000, ordinary_dividends=5000, qualified_dividends=5000, schedule_d_short_term_transactions=1000,
            schedule_d_long_term_transactions=20000, ftc_passive_income=26000, ftc_passive_gross_foreign=26000,
            ftc_passive_taxes=1000, ftc_passive_qdcg=25000, ftc_passive_lt_gain=20000, ftc_gross_income_all=56000)
    assert not c["missing_facts"], c["missing_facts"]
    assert amount(c, "ftc_passive_line1a") == Decimal("1000")


def test_gains_at_0_and_15_percent():
    # As above with a 40,000 long-term gain: taxable income 60,250, ordinary 15,250, so 33,100 of the 45,000 is at 0%
    # (stated) and 11,900 at 15%. Line 1a = 1,000 + 11,900 x 0.4054 (4,824.26) = 5,824.26.
    facts = dict(wages=30000, ordinary_dividends=5000, qualified_dividends=5000,
                 schedule_d_short_term_transactions=1000, schedule_d_long_term_transactions=40000,
                 ftc_passive_income=46000, ftc_passive_gross_foreign=46000, ftc_passive_taxes=1000,
                 ftc_passive_qdcg=45000, ftc_passive_lt_gain=40000, ftc_gross_income_all=76000)
    assert "ftc_passive_qdcg_at_0" in run(**facts)["missing_facts"]
    c = run(**facts, ftc_passive_qdcg_at_0=33100, ftc_passive_qdcg_at_20=0)
    assert not c["missing_facts"], c["missing_facts"]
    assert amount(c, "ftc_passive_line1a") == Decimal("5824.26")


def test_2026_is_refused_by_name():
    # Pub. 514 for 2026 is not out: the same gains at 20% are refused by name.
    c = run(year=2026, wages=700000, ordinary_dividends=30000, qualified_dividends=30000,
            schedule_d_short_term_transactions=1000, schedule_d_long_term_transactions=10000,
            ftc_passive_income=41000, ftc_passive_gross_foreign=41000, ftc_passive_taxes=6000,
            ftc_passive_qdcg=40000, ftc_passive_lt_gain=10000, ftc_gross_income_all=741000)
    assert any("Pub. 514" in str(m) for m in c["abstained"].values()), c["abstained"]


def test_a_us_long_term_loss_at_20_percent():
    # Worksheet B's one-category case at 20%: wages 700,000; foreign 30,000 of qualified dividends, a 2,000 short-term
    # and a 10,000 long-term gain; a 4,000 U.S. long-term loss (Schedule D line 15 6,000, line 16 8,000). Foreign
    # capital gain 12,000 over the worldwide 8,000: the U.S. capital loss adjustment is 4,000, 666.67 to the
    # short-term group and 3,333.33 to the long-term group. The U.S. long-term loss adjustment amount is 4,000 -
    # 3,333.33 = 666.67, not adjusted; the other 6,000 times 0.5405 = 3,243. Line 1a = 30,000 x 0.5405 (16,215) +
    # 1,333.33 + 666.67 + 3,243 = 21,458; line 3f 42,000 / 738,000 = 0.0569; line 7 = 21,458 - 896.18 = 20,561.82.
    # (At 15% the same steps give Worksheet B's 16,594.40.)
    c = run(wages=700000, ordinary_dividends=30000, qualified_dividends=30000,
            schedule_d_short_term_transactions=2000, schedule_d_long_term_transactions=6000,
            ftc_passive_income=42000, ftc_passive_gross_foreign=42000, ftc_passive_taxes=6000,
            ftc_passive_qdcg=40000, ftc_passive_st_gain=2000, ftc_passive_lt_gain=10000, ftc_gross_income_all=738000)
    assert not c["missing_facts"], c["missing_facts"]
    assert amount(c, "ftc_passive_line1a") == Decimal("21458")
    assert amount(c, "ftc_passive_line7") == Decimal("20561.82")


def test_a_us_long_term_loss_at_0_percent():
    # Wages 30,000; foreign 5,000 of qualified dividends, a 1,000 short-term and a 20,000 long-term gain; a 5,000 U.S.
    # long-term loss (line 15 15,000, line 16 16,000); all at 0%. Adjustment 21,000 - 16,000 = 5,000: 238.10
    # short-term, 4,761.90 long-term; the U.S. long-term loss adjustment amount 238.10 stays, the rest is left out.
    # Line 1a = 1,000 - 238.10 + 238.10 = 1,000.
    c = run(wages=30000, ordinary_dividends=5000, qualified_dividends=5000, schedule_d_short_term_transactions=1000,
            schedule_d_long_term_transactions=15000, ftc_passive_income=26000, ftc_passive_gross_foreign=26000,
            ftc_passive_taxes=1000, ftc_passive_qdcg=25000, ftc_passive_lt_gain=20000, ftc_gross_income_all=51000)
    assert not c["missing_facts"], c["missing_facts"]
    assert amount(c, "ftc_passive_line1a") == Decimal("1000")
    assert amount(c, "ftc_p514_passive_st_red") == Decimal("238.10")
