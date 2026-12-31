"""Taxable social security benefits (TODO 12.11): the Social Security Benefits Worksheet, Form 1040 lines 6a-6b.

Expected amounts are worked by hand from the stored Form 1040 instructions (irs-i1040gi-*-raw) and the Tax Tables;
the social security benchmark cases carry the same derivations.
"""
import pytest

from irontax.engine import evaluate

T = ["taxable_social_security", "agi"]


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, targets)


@pytest.mark.parametrize("year,facts,taxable", [
    (2024, {"filing_status": "mfj", "wages": 30000, "social_security_benefits": 24000}, 5000),
    (2025, {"filing_status": "single", "pensions_annuities": 30000, "pensions_taxable_amount": 30000,
            "social_security_benefits": 20000}, 9600),
    (2025, {"filing_status": "single", "wages": 10000, "social_security_benefits": 20000}, 0),
    (2025, {"filing_status": "single", "wages": 15000, "social_security_benefits": 20000}, 0),   # line 7 exactly 25,000
    (2025, {"filing_status": "single", "wages": 200000, "social_security_benefits": 30000}, 25500),  # 85% cap
    (2025, {"filing_status": "hoh", "wages": 30000, "social_security_benefits": 10000}, 5350),
    (2026, {"filing_status": "qss", "wages": 30000, "social_security_benefits": 10000}, 5350),
    (2025, {"filing_status": "mfs", "wages": 20000, "social_security_benefits": 12000,
            "mfs_lived_apart_all_year": True}, 500),
    (2026, {"filing_status": "mfs", "wages": 20000, "social_security_benefits": 12000,
            "mfs_lived_apart_all_year": False}, 10200),
    (2025, {"filing_status": "mfj", "wages": 60000, "tax_exempt_interest": 5000, "social_security_benefits": 30000}, 25500),  # line 16 = 36,600; 85% cap
    (2025, {"filing_status": "single", "wages": 30000, "social_security_benefits": -500}, 0),
])
def test_worksheet(kb, year, facts, taxable):
    r = run(kb, year, facts)
    assert r.values["taxable_social_security"] == taxable
    assert r.values["agi"] == facts.get("wages", 0) + facts.get("pensions_taxable_amount", 0) + taxable


def test_adjustments_reduce_line_7(kb):
    # Schedule C 40,000: SE tax 4,580.56 + 1,071.26 = 5,651.82, deduction 2,825.91 (line 6);
    # line 7 = 10,000 + 40,000 - 2,825.91 = 47,174.09; line 9 = 22,174.09; line 14 = 4,500;
    # line 15 = 13,174.09 x 85% = 11,197.98; line 16 = 15,697.98; line 17 = 17,000
    r = run(kb, 2025, {"filing_status": "single", "schedule_c_net_profit": 40000, "social_security_benefits": 20000})
    assert str(r.values["taxable_social_security"]) == "15697.98"


def test_exceptions(kb):
    base = {"filing_status": "single", "wages": 50000, "social_security_benefits": 20000}
    for year, extra, text in [(2025, {"ss_lump_sum_election": True, "ss_ls1_year": 1993}, "before 1994"),
                              (2026, {"ira_contributions_you": 7000, "ira_covered_you": True, "ira_age_50_you": True},
                               "Pub. 590-A")]:
        r = run(kb, year, {**base, **extra})
        assert r.abstained and text in " ".join(map(str, r.abstained.values()))
    r = run(kb, 2025, {**base, "social_security_benefits": -4000})
    assert r.abstained  # repayments more than $3,000 over benefits
    # Not covered: the IRA deduction does not depend on income, so the worksheet runs with line 6 = 7,000.
    r = run(kb, 2025, {**base, "ira_contributions_you": 7000, "ira_covered_you": False, "ira_age_50_you": True})
    assert r.values["taxable_social_security"] == 17000  # line 7 = 53,000: line 16 = 4,500 + 19,000 x 85% = 20,650; line 17 = 17,000
    assert run(kb, 2025, {"filing_status": "mfs", "wages": 1, "social_security_benefits": 1}).missing == ["mfs_lived_apart_all_year"]


def test_lump_sum_election_pub_915_example(kb):
    # Pub. 915 (2025), Terry Jackson: single; 2025 benefits 11,000, of which 2,000 is a lump-sum payment for 2024;
    # 2025 other income 25,500 (wages 3,500, interest 2,500, dividends 1,500, pension 18,000); 2024 AGI 23,000.
    # Worksheet 1 line 19: 3,000. Worksheet 2 (2024): line 8 24,000, not more than 25,000, line 21 -0-. Worksheet 4:
    # line 1 9,000, line 8 30,000, line 19 2,500; line 21 2,500, smaller, so Terry elects it.
    terry = {"filing_status": "single", "wages": 3500, "taxable_interest": 2500, "ordinary_dividends": 1500,
             "pensions_annuities": 18000, "pensions_taxable_amount": 18000, "social_security_benefits": 11000}
    assert run(kb, 2025, terry).values["taxable_social_security"] == 3000
    elect = {"ss_lump_sum_election": True, "ss_lump_sum_earlier": 2000, "ss_ls1_year": 2024, "ss_ls1_benefits": 2000,
             "ss_ls1_agi": 23000, "ss_ls1_prior_taxable": 0, "ss_ls1_status": "other"}
    r = run(kb, 2025, terry | elect)
    assert r.values["taxable_social_security"] == 2500 and r.values["agi"] == 28000


def test_lump_sum_election_for_one_and_two_earlier_years(kb):
    # 2025: wages 40,000; benefits 12,000, of which 6,000 is for 2024. Worksheet 1: line 8 46,000, line 19 10,200.
    # Worksheet 2 (2024: benefits 6,000, AGI 26,000, single): line 8 29,000, line 10 4,000, line 14 2,000, line 19
    # 2,000, line 21 2,000. Worksheet 4: line 1 6,000, line 8 43,000, lines 15 3,000 and 16 7,650, line 19 the
    # smaller of 10,650 or 5,100. Line 21 5,100 + 2,000 = 7,100.
    base = {"filing_status": "single", "wages": 40000, "social_security_benefits": 12000, "ss_lump_sum_election": True,
            "ss_lump_sum_earlier": 6000, "ss_ls1_year": 2024, "ss_ls1_benefits": 6000, "ss_ls1_agi": 26000,
            "ss_ls1_prior_taxable": 0, "ss_ls1_status": "other"}
    assert run(kb, 2025, base).values["taxable_social_security"] == 7100
    # A second earlier year (2023: benefits 4,000, AGI 30,000): line 8 32,000, line 14 3,500, line 15 2,000, line 21
    # 2,000. Benefits 16,000 (10,000 for earlier years): Worksheet 4 still 5,100; total 9,100 against Worksheet 1's
    # 13,600 (line 17 16,400, line 18 13,600).
    two = base | {"social_security_benefits": 16000, "ss_lump_sum_earlier": 10000, "ss_lump_sum_two_years": True,
                  "ss_ls2_year": 2023, "ss_ls2_benefits": 4000, "ss_ls2_agi": 30000, "ss_ls2_prior_taxable": 0,
                  "ss_ls2_status": "other"}
    assert run(kb, 2025, two).values["taxable_social_security"] == 9100
    # Not lower: 2024 AGI 40,000 and 10,000 of benefits for it (line 21 8,500) against Worksheet 1's 5,350 with
    # 2025 wages 30,000: the election is not used.
    worse = {"filing_status": "single", "wages": 30000, "social_security_benefits": 10000, "ss_lump_sum_election": True,
             "ss_lump_sum_earlier": 10000, "ss_ls1_year": 2024, "ss_ls1_benefits": 10000, "ss_ls1_agi": 40000,
             "ss_ls1_prior_taxable": 0, "ss_ls1_status": "other"}
    assert run(kb, 2025, worse).values["taxable_social_security"] == 5350


def test_pub_915_worksheet_1_exclusions(kb):
    # Form 8815: line 3 uses Schedule B line 2 (2,000 taxable + 3,000 excluded). Single, wages 20,000, benefits
    # 12,000: line 8 6,000 + 25,000 = 31,000, line 10 6,000, line 14 3,000; taxable 3,000 (1,500 without the add-back).
    f = {"filing_status": "single", "wages": 20000, "taxable_interest": 2000, "social_security_benefits": 12000,
         "ira_8815_or_adoption_exclusion": True}
    assert "form_8815_exclusion" in run(kb, 2025, f).missing
    assert run(kb, 2025, f | {"form_8815_exclusion": 3000}).values["taxable_social_security"] == 3000
    # Form 2555 lines 45 and 50 on line 5: 100,000 excluded wages, benefits 20,000: line 8 110,000, line 12 76,000;
    # 4,500 + 64,600 = 69,100, held to 85% of benefits, 17,000.
    r = run(kb, 2025, {"filing_status": "single", "wages": 100000, "files_form_2555": True, "form_2555_line45": 100000,
                       "social_security_benefits": 20000})
    assert r.values["taxable_social_security"] == 17000
    # Excluded Puerto Rico income 30,000 and benefits 20,000: line 8 40,000, line 10 15,000, line 12 6,000;
    # 4,500 + 5,100 = 9,600.
    r = run(kb, 2025, {"filing_status": "single", "social_security_benefits": 20000, "magi_additions": 30000})
    assert r.values["taxable_social_security"] == 9600


def test_worksheet_1_line_6_includes_hsa_and_form_2555_line_50(kb):
    # Line 6 is Schedule 1 lines 11 through 20, 23 and 25: the HSA deduction (line 13) of 3,000 comes off.
    # Wages 30,000, benefits 12,000: 27,000 + 6,000 = 33,000; 8,000 over 25,000, under 9,000: 4,000.
    r = run(kb, 2025, {"filing_status": "single", "wages": 30000, "social_security_benefits": 12000,
                       "hsa_coverage": "self_only", "hsa_age_55": False, "hsa_contributions": 3000})
    assert r.values["taxable_social_security"] == 4000
    # Form 2555 line 50 (2,000) is added on line 5 and subtracted on line 6 (line 24j): wages 30,000 less the 20,000
    # exclusion is 10,000; + 22,000 - 2,000 + 5,000 = 35,000; 1,000 over 9,000: 4,500 + 850 = 5,350.
    r = run(kb, 2025, {"filing_status": "single", "wages": 30000, "files_form_2555": True, "form_2555_line45": 20000,
                       "form_2555_line50": 2000, "social_security_benefits": 10000})
    assert r.values["taxable_social_security"] == 5350
