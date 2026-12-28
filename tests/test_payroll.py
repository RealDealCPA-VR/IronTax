"""Employment taxes (TODO 13.10): Forms 941, 944 and 940, Schedule A (Form 940), W-2/W-3 and Schedule H."""
import copy
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from irontax import payroll
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

ROOT = Path(__file__).resolve().parents[1]
KB = load_knowledge()

EMPLOYER = {
    "tax_year": 2025, "id": "acme", "state": "TX",
    "employees": [
        {"name": "Ann", "state": "CA", "quarters": [{"wages": 60000, "withholding": 9000}] * 4},
        {"name": "Bo", "quarters": [{"wages": 5000, "tips": 1000, "withholding": 300}] * 2 + [{}, {}]},
    ],
    "quarter_facts": [{"f941_line13": 0}] * 4,
    "futa_facts": {"f940_line13": 0},
}


def value(wp, name):
    c = {x.name: x for x in wp.conclusions}.get(name)
    return Decimal(str(c.value if c else wp.calculation["values"][name]))


@pytest.fixture(scope="module")
def employer():
    return payroll.figure(copy.deepcopy(EMPLOYER), KB)


def test_wage_base_and_additional_medicare_by_quarter(employer):
    q = [r["case"]["facts"] for r in employer["returns"]]
    assert [f["f941_line5a"] for f in q] == [Decimal(65000), Decimal(65000), Decimal(56100), Decimal(0)]
    assert [f["f941_line5d"] for f in q] == [0, 0, 0, Decimal(40000)]
    assert q[0]["f941_line5b"] == 1000 and q[0]["f941_line5c"] == 66000
    assert all(f["f941_line7"] == 0 for f in q)
    wps = [r["work_product"] for r in employer["returns"]]
    assert value(wps[0], "f941_line12") == Decimal("19398")
    assert value(wps[2], "f941_line5e") == Decimal("8696.40")
    assert value(wps[3], "f941_line12") == Decimal("11100")


EXAMPLE_940 = {"f940_line3": 82000, "f940_line5": 61000, "f940_line13": 0, "f940_line10_worksheet": True,
               "f940_suta_paid_on_time": 100, "f940_suta_experience_rate": 0.041, "f940_suta_rate_wages": 8000,
               "f940_suta_paid_late": 78}


def test_form_940_line_10_worksheet_reproduces_the_instructions_example():
    # Instructions for Form 940 (2025), Example for Using the Worksheet: line 1 = 21,000 x 0.054 = 1,134; line 4 =
    # 100 + 8,000 x 0.013 = 204; line 5d = 78 x 0.9 = 70.20; line 6 = 274.20; line 7 = 859.80 (Form 940 line 10).
    wp = resolve({"tax_year": 2025, "return": "940", "facts": EXAMPLE_940}, KB)
    assert value(wp, "f940_line10") == Decimal("859.80") and value(wp, "f940_line12") == Decimal("985.80")
    # Paid on time in full: line 2 is not less than line 1, so line 10 is blank.
    wp = resolve({"tax_year": 2025, "return": "940", "facts": {**EXAMPLE_940, "f940_suta_paid_on_time": 1134}}, KB)
    assert value(wp, "f940_line10") == 0
    # Not with line 9.
    wp = resolve({"tax_year": 2025, "return": "940", "facts": {**EXAMPLE_940, "f940_all_excluded": True}}, KB)
    assert "line 9 applies" in str(wp.calculation["abstained"].get("f940_line12"))


SUCCESSOR = {"tax_year": 2025, "id": "succ", "state": "TX", "quarter_facts": [{"f941_line13": 0}] * 4,
             "futa_facts": {"f940_line13": 0},
             "employees": [{"name": "Susan Jones", "predecessor_wages": 5000, "quarters": [{}, {}, {"wages": 3000}, {}]}]}


def test_successor_employer_counts_the_predecessors_wages_toward_futa():
    # Instructions for Form 940, Example for Successor Employers: line 3 8,000; line 5 1,000 + 5,000 = 6,000.
    f = payroll.figure(copy.deepcopy(SUCCESSOR), KB)["form_940"]
    facts = f["case"]["facts"]
    assert (facts["f940_line3"], facts["f940_line5"]) == (Decimal(8000), Decimal(6000))
    assert value(f["work_product"], "f940_line7") == Decimal(2000) and value(f["work_product"], "f940_line8") == Decimal(12)
    assert facts["f940_line16c"] == Decimal("12.00")
    big = copy.deepcopy(SUCCESSOR)
    big["employees"][0].update(predecessor_wages=150000, quarters=[{}, {}, {"wages": 60000}, {}])
    with pytest.raises(ValueError, match="social security wage base"):
        payroll.figure(big, KB)
    # With the predecessor's Medicare wages (Pub. 15, section 9): 150,000 + 60,000 passes the $200,000 threshold by 10,000,
    # and social security stops at 176,100 - 150,000 = 26,100.
    big["employees"][0]["predecessor_medicare_wages"] = 150000
    r = payroll.figure(big, KB)
    assert (r["w2s"][0]["box3"], r["w2s"][0]["box5"]) == (Decimal("26100"), Decimal("60000"))
    q3 = r["returns"][2]["case"]["facts"]
    assert (q3["f941_line5a"], q3["f941_line5d"]) == (Decimal("26100"), Decimal("10000"))
    assert "p15-2025-successor" in r["authorities"]
    hh = {"tax_year": 2025, "household": True, "employees": [{"name": "Kim", "predecessor_wages": 1, "quarters": [{"wages": 5000}]}]}
    with pytest.raises(ValueError, match="successor employer"):
        payroll.figure(hh, KB)


def test_w2_boxes_and_reconciliation(employer):
    ann = next(w for w in employer["w2s"] if w["name"] == "Ann")
    assert ann["box3"] == Decimal("176100") and ann["box4"] == Decimal("10918.20") and ann["box6"] == Decimal("3840")
    assert employer["w3_figured"]["box1"] == Decimal("252000")
    assert payroll.reconciled(employer)


def test_form_940_with_credit_reduction_and_quarterly_liability(employer):
    f = employer["form_940"]
    assert f["schedule_a"] == [{"state": "CA", "futa_wages": Decimal("7000"), "rate": Decimal("0.012"),
                                "credit_reduction": Decimal("84.00")}]
    facts = f["case"]["facts"]
    assert facts["f940_line3"] == 252000 and facts["f940_line5"] == 252000 - 14000
    assert (facts["f940_line16a"], facts["f940_line16b"], facts["f940_line16c"]) == (Decimal("78.00"), Decimal("6.00"), 0)
    wp = f["work_product"]
    assert value(wp, "f940_line12") == Decimal("168") and value(wp, "f940_line16d") == Decimal("84")
    assert value(wp, "f940_line17") == value(wp, "f940_line12")


def test_filed_w3_that_differs_is_not_reconciled():
    case = copy.deepcopy(EMPLOYER)
    case["w3"] = {"box2": 36600, "box3": 186000, "box4": 11662.20, "box5": 252000, "box6": 4014, "box7": 2000}
    r = payroll.figure(case, KB)
    assert r["reconciliation"]["recon_box3"] == Decimal("-100") and not payroll.reconciled(r)
    assert "Not reconciled" in payroll.render_markdown(r)


def test_withholding_that_differs_goes_to_line_7():
    case = copy.deepcopy(EMPLOYER)
    case["employees"][1]["quarters"][0] = {"wages": 5000, "tips": 1000, "withholding": 300, "ss_withheld": 372.03}
    r = payroll.figure(case, KB)
    assert r["returns"][0]["case"]["facts"]["f941_line7"] == Decimal("0.03")
    assert payroll.reconciled(r)


def test_form_944_annual_filer():
    case = {"tax_year": 2026, "employer_return": "944", "state": "CA",
            "employees": [{"name": "Cy", "quarters": [{"wages": 3000.10, "withholding": 200, "ss_withheld": 186.01},
                                                      {"wages": 3000}, {"wages": 3000}, {"wages": 3000}]}],
            "annual_facts": {"f944_line10": 1800}, "futa_facts": {"f940_line13": 0}}
    r = payroll.figure(case, KB)
    wp = r["returns"][0]["work_product"]
    assert value(wp, "f944_line4e") == Decimal("1836.01") and value(wp, "f944_line11") == Decimal("236.01")
    assert r["form_940"]["schedule_a"][0]["credit_reduction"] == Decimal("105.00")
    assert value(r["form_940"]["work_product"], "f940_line16d") == Decimal("105")
    assert payroll.reconciled(r)


def test_household_schedule_h_into_form_1040():
    case = {"tax_year": 2025, "household": True,
            "employees": [{"name": "Nanny", "quarters": [{"wages": 6000}] * 3 + [{"wages": 6000, "withholding": 500}]},
                          {"name": "Gardener", "quarters": [{"wages": 600}] * 4}],
            "case": {"facts": {"filing_status": "single", "wages": 150000, "federal_withholding": 25000}}}
    r = payroll.figure(case, KB)
    assert r["schedule_h_facts"] == {"sch_h_ss_wages": Decimal("24000"), "sch_h_medicare_wages": Decimal("24000"),
                                     "sch_h_withholding": Decimal("500"), "sch_h_futa_wages": Decimal("9400")}
    assert value(r["work_product"], "schedule_h_tax") == Decimal("4228.40")
    assert "fed.ind.household_employment" in {i["id"] for i in r["work_product"].issues}


def test_household_family_employees_follow_lines_a_and_c():
    nanny = {"name": "Nanny", "quarters": [{"wages": 6000}] * 4}
    son = {"name": "Son", "family": "child_under_21", "quarters": [{"wages": 5000}]}
    mother = {"name": "Mother", "family": "parent", "parent_exception": False, "quarters": [{}, {"wages": 4000}]}
    teen = {"name": "Teen", "family": "under_18", "under_18_exception": False, "quarters": [{}, {}, {"wages": 3000}]}
    base = {"tax_year": 2025, "household": True}
    # Line A leaves the son, the mother and the teen out of social security and Medicare wages; line 15 leaves the son
    # and the mother out of FUTA, but the teen counts: 7,000 + 3,000.
    r = payroll.figure({**base, "employees": [nanny, son, mother, teen]}, KB)
    assert r["schedule_h_facts"] == {"sch_h_ss_wages": Decimal("24000"), "sch_h_medicare_wages": Decimal("24000"),
                                     "sch_h_futa_wages": Decimal("10000")}
    assert r["authorities"] == ["f1040sh-2025", "i1040sh-2025"]
    # The Exception for parents and the exception for employees under 18 put their wages back for line A.
    r = payroll.figure({**base, "employees": [nanny, son, {**mother, "parent_exception": True},
                                               {**teen, "under_18_exception": True}]}, KB)
    assert r["schedule_h_facts"]["sch_h_ss_wages"] == Decimal("31000")
    assert r["schedule_h_facts"]["sch_h_futa_wages"] == Decimal("10000")
    # Line C counts no family wages: a 900 sitter and the son's 5,000 leave no quarter of 1,000.
    with pytest.raises(ValueError, match="prior_year_quarter_1000"):
        payroll.figure({**base, "employees": [{"name": "Sitter", "quarters": [{"wages": 900}]}, son]}, KB)


def test_household_needs_the_line_c_answer_and_refuses_family():
    small = {"tax_year": 2025, "household": True, "employees": [{"name": "Sitter", "quarters": [{"wages": 900}]}]}
    with pytest.raises(ValueError, match="prior_year_quarter_1000"):
        payroll.figure(small, KB)
    r = payroll.figure({**small, "prior_year_quarter_1000": False}, KB)
    assert r["schedule_h_facts"] == {}
    with pytest.raises(ValueError, match="family is one of"):
        payroll.figure({**small, "employees": [{"name": "Son", "family": True, "quarters": [{"wages": 5000}]}]}, KB)
    with pytest.raises(ValueError, match="parent_exception true or false"):
        payroll.figure({**small, "employees": [{"name": "Mom", "family": "parent", "quarters": [{"wages": 5000}]}]}, KB)
    with pytest.raises(ValueError, match="parent_exception is for family: parent"):
        payroll.figure({**small, "employees": [{"name": "Al", "parent_exception": True, "quarters": [{}]}]}, KB)


@pytest.mark.parametrize("change, message", [
    ({"quarter_facts": [{"f941_line5a": 1}, {}, {}, {}]}, "figured from the employees"),
    ({"futa_facts": {"f940_line11": 1}}, "figured from the employees"),
    ({"employer_return": "943"}, "employer_return"),
    ({"employees": [{"name": "A", "quarters": [{"salary": 1}]}]}, "unknown keys"),
    ({"employees": [{"name": "A", "quarters": [{"wages": -1}]}]}, "negative"),
    ({"employees": [{"name": "A", "quarters": [{"wages": 1, "futa_exempt": 2}]}]}, "futa_exempt"),
    ({"w3": {"box2": 1}}, "W-3 as filed"),
])
def test_refusals(change, message):
    case = {**copy.deepcopy(EMPLOYER), **change}
    with pytest.raises(ValueError, match=message):
        payroll.figure(case, KB)


def test_stated_941_and_guard():
    wp = resolve({"tax_year": 2024, "return": "941", "facts": {
        "f941_line2": 10000, "f941_line3": 1000, "f941_line5a": 10000, "f941_line5c": 10000, "f941_line13": 2530,
        "f941_other_situation": True}}, KB)
    assert value(wp, "f941_line12") == Decimal("2530") and value(wp, "f941_line14") == 0
    assert any(g["rule"] == "fed.f941.guard.other" for g in wp.unsupported)


def test_schedule_h_section_b_two_states():
    # Line 17: a 0% rate on 7,000 gives column (g) 7,000 x 0.054 = 378; the second state at 5.4% gives none; column (h)
    # 100. Line 19 = 478; line 21 = 6.0% x 10,000 = 600; line 22 = 540; line 23 = 478; line 24 = 122.
    facts = {"filing_status": "single", "wages": 80000, "sch_h_futa_wages": 10000, "sch_h_section_b": True,
             "sch_h_b1_wages": 7000, "sch_h_b1_rate": 0, "sch_h_b2_wages": 3000, "sch_h_b2_contributions": 100}
    wp = resolve({"tax_year": 2025, "facts": facts}, KB)
    assert value(wp, "schedule_h_tax") == Decimal("122")
    # Column (g) 7,000 x (0.054 - 0.034) = 140 plus 400 of contributions = 540, the full 5.4%: line 24 = 60, as Section A.
    facts.update(sch_h_b1_rate=0.034, sch_h_b1_contributions=238, sch_h_b2_contributions=162)
    assert value(resolve({"tax_year": 2025, "facts": facts}, KB), "schedule_h_tax") == Decimal("60")


def test_schedule_h_worksheets_1_and_2():
    base = {"filing_status": "single", "wages": 80000, "sch_h_section_b": True}
    # Worksheet 1: line 19 = 378 + 100 = 478, line 22 = 540, line 3 = 62, line 5 = 62, line 6 = 55.80, line 8 = 533.80;
    # line 24 = 600 - 533.80 = 66.20.
    late = {**base, "sch_h_futa_wages": 10000, "sch_h_b1_wages": 7000, "sch_h_b1_rate": 0, "sch_h_b2_wages": 3000,
            "sch_h_b2_contributions": 100, "sch_h_late_contributions": True, "sch_h_paid_late": 100}
    assert value(resolve({"tax_year": 2025, "facts": late}, KB), "schedule_h_tax") == Decimal("66.20")
    # Worksheet 2 (2025, California 0.012): line 1 = 378, line 4 = 84, line 23 = 294, line 24 = 420 - 294 = 126.
    ca = {**base, "sch_h_futa_wages": 7000, "sch_h_b1_wages": 7000, "sch_h_b1_contributions": 378,
          "sch_h_credit_reduction_state": True, "sch_h_cr1_state": "CA", "sch_h_cr1_wages": 7000}
    assert value(resolve({"tax_year": 2025, "facts": ca}, KB), "schedule_h_tax") == Decimal("126")
    # 2024, New York 0.009: 7,000 x 0.009 = 63; line 24 = 420 - (378 - 63) = 105. A 0.000 state adds nothing.
    ny = {**ca, "sch_h_cr1_state": "NY", "sch_h_cr2_state": "TX", "sch_h_cr2_wages": 1000}
    assert value(resolve({"tax_year": 2024, "facts": ny}, KB), "schedule_h_tax") == Decimal("105")
    # Both, Worksheet 1 first: contributions 300 on time, 78 late: line 8 = 300 + 70.20 = 370.20; Worksheet 2 line 5 =
    # 370.20 - 84 = 286.20; line 24 = 420 - 286.20 = 133.80.
    both = {**ca, "sch_h_b1_contributions": 300, "sch_h_late_contributions": True, "sch_h_paid_late": 78}
    assert value(resolve({"tax_year": 2025, "facts": both}, KB), "schedule_h_tax") == Decimal("133.80")
    with pytest.raises(Exception, match="expected one of"):
        resolve({"tax_year": 2025, "facts": {**ca, "sch_h_cr1_state": "California"}}, KB)


def test_schedule_h_more_than_six_rows_is_guarded():
    wp = resolve({"tax_year": 2026, "facts": {"filing_status": "single", "wages": 80000, "sch_h_futa_wages": 7000,
                                              "sch_h_section_b": True, "sch_h_section_b_more_rows": True}}, KB)
    assert any(g["rule"] == "fed.ind.guard.schedule_h_section_b" for g in wp.unsupported)


def test_credit_reduction_rates_match_schedule_a():
    rates = KB.registry.rules["fed.f940.schedule_a"].params["credit_reduction_rates"].by_year
    text = {y: " ".join((ROOT / f"src/irontax/knowledge/sources/irs-f940sa-{y}.txt").read_text(encoding="utf-8").split())
            for y in (2024, 2025, 2026)}
    for y, table in rates.items():
        for state, rate in table.items():
            assert f"{rate} (" in text[y], (y, state)


def test_cli_payroll(tmp_path):
    p = tmp_path / "pay.json"
    p.write_text(json.dumps(EMPLOYER), encoding="utf-8")
    out = subprocess.run([sys.executable, "-m", "irontax", "payroll", str(p), "--json"], capture_output=True,
                         text=True, cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")})
    data = json.loads(out.stdout)
    assert data["reconciled"] is True and len(data["returns"]) == 4


def test_schedule_h_section_b_rows_4_to_6_from_the_attached_statement():
    # Rows 1-3: rates of 5.4% or more, 100 of contributions each (300). Row 4: 0% on 7,000 -> column (g) 378.
    # Row 5: 3.4% on 7,000 -> 378 - 238 = 140, with 238 paid. Row 6: 50 paid. Line 19 = 378 + 140 + 300 + 238 + 50
    # = 1,106; line 21 = 6.0% x 35,000 = 2,100; line 22 = 1,890; line 23 = 1,106; line 24 = 994.
    facts = {"filing_status": "single", "wages": 80000, "sch_h_futa_wages": 35000, "sch_h_section_b": True,
             "sch_h_b1_contributions": 100, "sch_h_b2_contributions": 100, "sch_h_b3_contributions": 100,
             "sch_h_b4_wages": 7000, "sch_h_b4_rate": 0, "sch_h_b5_wages": 7000, "sch_h_b5_rate": 0.034,
             "sch_h_b5_contributions": 238, "sch_h_b6_contributions": 50}
    assert value(resolve({"tax_year": 2026, "facts": facts}, KB), "schedule_h_tax") == Decimal("994")


FAMILY_EMPLOYER = {
    "tax_year": 2025, "id": "shop", "state": "TX",
    "employees": [
        {"name": "Son", "family": "child_under_18", "family_business": True, "turned_18_or_21_in_year": False,
         "quarters": [{"wages": 5000, "withholding": 0}]},
        {"name": "Wife", "family": "spouse", "family_business": True, "quarters": [{}, {"wages": 10000}]},
        {"name": "Ann", "quarters": [{}, {}, {"wages": 6000}]},
    ],
    "quarter_facts": [{"f941_line13": 0}] * 4,
    "futa_facts": {"f940_line13": 0},
}


def test_family_employees_of_a_business_follow_pub_15_section_3():
    # Pub. 15 section 3: a child under 18 in the parent's sole proprietorship is exempt from social security, Medicare
    # and FUTA tax; a spouse in the other spouse's business is exempt from FUTA tax only. Their pay stays in line 2.
    r = payroll.figure(copy.deepcopy(FAMILY_EMPLOYER), KB)
    q = [x["case"]["facts"] for x in r["returns"]]
    assert (q[0]["f941_line2"], q[0]["f941_line5a"], q[0]["f941_line5c"]) == (5000, 0, 0)
    assert (q[1]["f941_line2"], q[1]["f941_line5a"], q[1]["f941_line5c"]) == (10000, 10000, 10000)
    w2 = {w["name"]: w for w in r["w2s"]}
    assert (w2["Son"]["box1"], w2["Son"]["box3"], w2["Son"]["box5"]) == (5000, 0, 0)
    assert w2["Wife"]["box3"] == 10000
    f = r["form_940"]["case"]["facts"]
    assert (f["f940_line3"], f["f940_line4"], f["f940_line5"]) == (21000, 15000, 0)   # Ann's 6,000 is all FUTA wages
    assert "p15-2025-family" in r["authorities"]


def test_family_employees_of_a_corporation_are_covered():
    case = copy.deepcopy(FAMILY_EMPLOYER)
    for e in case["employees"][:2]:
        e["family_business"] = False
    r = payroll.figure(case, KB)
    q = [x["case"]["facts"] for x in r["returns"]]
    assert q[0]["f941_line5a"] == 5000 and r["form_940"]["case"]["facts"]["f940_line4"] == 0


@pytest.mark.parametrize("change, match", [
    ({"turned_18_or_21_in_year": True}, "birthday"),
    ({"family": "child_under_21"}, "for a business employer family is one of"),
    ({"family_business": None}, "give family_business"),
    ({"turned_18_or_21_in_year": None}, "give turned_18_or_21_in_year"),
    ({"parent_exception": True}, "household employee"),
])
def test_family_employee_refusals(change, match):
    case = copy.deepcopy(FAMILY_EMPLOYER)
    son = case["employees"][0]
    for k, v in change.items():
        if v is None:
            del son[k]
        else:
            son[k] = v
    with pytest.raises(ValueError, match=match):
        payroll.figure(case, KB)


def test_wages_exempt_from_social_security_and_medicare_under_pub_15_section_15():
    # A student working for the school (Pub. 15 section 15) in quarter 1 and a covered employee in quarter 2. The
    # exempt wages stay on line 2 and W-2 box 1 but are left out of lines 5a-5d and boxes 3-6; quarter 1 has no
    # wages subject to the taxes, so line 4 is checked.
    case = {"tax_year": 2025, "employees": [
        {"name": "Student", "quarters": [{"wages": 4000, "fica_exempt": 4000, "withholding": 100}]},
        {"name": "Clerk", "quarters": [{}, {"wages": 5000, "withholding": 400}]}]}
    r = payroll.figure(case, KB)
    q1, q2 = (x["case"]["facts"] for x in r["returns"][:2])
    assert (q1["f941_line2"], q1["f941_line5a"], q1["f941_line5c"]) == (4000, 0, 0)
    assert (q2["f941_line5a"], q2["f941_line5c"]) == (5000, 5000)
    assert [x["no_wages_subject"] for x in r["returns"]] == [True, False, False, False]
    student = r["w2s"][0]
    assert (student["box1"], student["box3"], student["box5"], student["box4"], student["box6"]) == (4000, 0, 0, 0, 0)
    assert payroll.reconciled(r) and "p15-2025-exempt" in r["authorities"] and "i941-2025-line4" in r["authorities"]
    assert "Line 4 is checked" in payroll.render_markdown(r)
    part = payroll.figure({**case, "employees": [{"name": "Student", "quarters": [{"wages": 4000, "fica_exempt": 1000}]}]}, KB)
    assert part["returns"][0]["case"]["facts"]["f941_line5a"] == 3000 and not part["returns"][0]["no_wages_subject"]
    annual = payroll.figure({**case, "employer_return": "944"}, KB)
    assert not annual["returns"][0]["no_wages_subject"]
    alone = payroll.figure({**case, "employer_return": "944", "employees": case["employees"][:1]}, KB)
    assert alone["returns"][0]["no_wages_subject"] and "i944-2025-line3" in alone["authorities"]


@pytest.mark.parametrize("employee, message", [
    ({"name": "A", "quarters": [{"wages": 100, "fica_exempt": 200}]}, "fica_exempt is more than the wages"),
    ({"name": "Son", "family": "child_under_18", "family_business": True, "turned_18_or_21_in_year": False,
      "quarters": [{"wages": 100, "fica_exempt": 100}]}, "leave it out"),
])
def test_fica_exempt_is_checked(employee, message):
    with pytest.raises(ValueError, match=message):
        payroll.figure({"tax_year": 2025, "employees": [employee]}, KB)
