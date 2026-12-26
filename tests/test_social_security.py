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
    for extra, text in [({"ss_lump_sum_election": True}, "lump-sum"), ({"files_form_2555": True}, "Pub. 915"),
                        ({"ira_contributions_you": 7000, "ira_covered_you": True, "ira_age_50_you": True}, "Pub. 590-A")]:
        r = run(kb, 2025, {**base, **extra})
        assert r.abstained and text in " ".join(map(str, r.abstained.values()))
    r = run(kb, 2025, {**base, "social_security_benefits": -4000})
    assert r.abstained  # repayments more than $3,000 over benefits
    # Not covered: the IRA deduction does not depend on income, so the worksheet runs with line 6 = 7,000.
    r = run(kb, 2025, {**base, "ira_contributions_you": 7000, "ira_covered_you": False, "ira_age_50_you": True})
    assert r.values["taxable_social_security"] == 17000  # line 7 = 53,000: line 16 = 4,500 + 19,000 x 85% = 20,650; line 17 = 17,000
    assert run(kb, 2025, {"filing_status": "mfs", "wages": 1, "social_security_benefits": 1}).missing == ["mfs_lived_apart_all_year"]
