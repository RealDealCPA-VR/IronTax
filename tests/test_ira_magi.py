"""IRA deduction modified AGI (TODO 12.10): the IRA Deduction Worksheet line 4 and Pub. 590-A Worksheet 1-1.

Expected amounts are worked by hand from the stored Instructions for Form 1040 (IRA Deduction Worksheet, line 4:
Schedule 1 lines 11 through 19a, 23 and 25) and Pub. 590-A (2024, 2025) Worksheets 1-1 and 1-2.
"""
from irontax.engine import evaluate

IRA = ["ira_deduction", "agi", "taxable_social_security"]
BASE = {"filing_status": "single", "ira_contributions_you": 7000, "ira_covered_you": True, "ira_age_50_you": False}


def run(kb, year, facts):
    return evaluate(kb.registry, year, facts, IRA)


def test_hsa_deduction_is_on_worksheet_line_4(kb):
    # Wages 90,000, HSA deduction (Schedule 1 line 13) 4,000: line 5 86,000; 2025 single 89,000 - 86,000 = 3,000;
    # x 70% = 2,100. AGI 90,000 - 4,000 - 2,100 = 83,900.
    r = run(kb, 2025, BASE | {"wages": 90000, "hsa_coverage": "self_only", "hsa_age_55": False, "hsa_contributions": 4000})
    assert r.values["ira_deduction"] == 2100 and r.values["agi"] == 83900


def test_pub_590a_worksheet_1_1_add_backs(kb):
    # Form 8815 line 14 of 6,000 (line 5): wages 80,000, modified AGI 86,000, deduction (89,000 - 86,000) x 70% = 2,100.
    f = BASE | {"wages": 80000, "ira_8815_or_adoption_exclusion": True}
    assert "form_8815_exclusion" in run(kb, 2025, f).missing
    assert run(kb, 2025, f | {"form_8815_exclusion": 6000}).values["ira_deduction"] == 2100
    # Form 2555 line 45 of 30,000 (line 3), 2024: wages 84,000, modified AGI 84,000 (not 54,000); 2024 single
    # 87,000 - 84,000 = 3,000; x 70% = 2,100.
    r = run(kb, 2024, BASE | {"wages": 84000, "files_form_2555": True, "form_2555_line45": 30000})
    assert r.values["ira_deduction"] == 2100
    # Excluded adoption benefits (Form 8839 line 30, line 6): wages 80,000 and 5,000 excluded: 85,000;
    # 89,000 - 85,000 = 4,000; x 70% = 2,800.
    r = run(kb, 2025, BASE | {"wages": 80000, "adoption_employer_benefits": 5000, "adoption_child1_benefits": 5000})
    assert r.values["ira_deduction"] == 2800
    # 2026: the 2026 Pub. 590-A is not published, so the case is refused by name.
    r = run(kb, 2026, BASE | {"wages": 80000, "ira_8815_or_adoption_exclusion": True, "form_8815_exclusion": 6000})
    assert "2026 Pub. 590-A" in " ".join(r.abstained.values())


def test_pub_590a_appendix_b_social_security_recipients(kb):
    # Pub. 590-A (2025) Appendix B Comprehensive Example, with wages equal to its worksheet line 1 and line 5
    # (118,000): joint, 65, covered, spouse not covered, benefits 12,000, contribution 8,000. Worksheet 1: line 6
    # 124,000, line 8 92,000, line 17 10,200, line 19 128,200. Worksheet 2: (146,000 - 128,200) x 40% = 7,120.
    # Worksheet 3 line 19: 10,200. AGI 118,000 - 7,120 + 10,200 = 121,080.
    r = run(kb, 2025, {"filing_status": "mfj", "wages": 118000, "social_security_benefits": 12000,
                       "ira_contributions_you": 8000, "ira_covered_you": True, "ira_covered_spouse": False,
                       "ira_age_50_you": True})
    assert (r.values["ira_deduction"], r.values["taxable_social_security"], r.values["agi"]) == (7120, 10200, 121080)
    # Single, wages 75,000, benefits 10,000: Worksheet 1 line 6 80,000, line 8 55,000, line 17 8,500, line 19
    # 83,500; (89,000 - 83,500) x 70% = 3,850. Worksheet 3: 71,150 + 5,000 = 76,150; 8,500. AGI 79,650.
    r = run(kb, 2025, BASE | {"wages": 75000, "social_security_benefits": 10000})
    assert (r.values["ira_deduction"], r.values["taxable_social_security"], r.values["agi"]) == (3850, 8500, 79650)
