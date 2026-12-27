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


def test_household_needs_the_line_c_answer_and_refuses_family():
    small = {"tax_year": 2025, "household": True, "employees": [{"name": "Sitter", "quarters": [{"wages": 900}]}]}
    with pytest.raises(ValueError, match="prior_year_quarter_1000"):
        payroll.figure(small, KB)
    r = payroll.figure({**small, "prior_year_quarter_1000": False}, KB)
    assert r["schedule_h_facts"] == {}
    with pytest.raises(ValueError, match="13.22"):
        payroll.figure({**small, "employees": [{"name": "Son", "family": True, "quarters": [{"wages": 5000}]}]}, KB)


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


def test_schedule_h_section_b_is_guarded():
    wp = resolve({"tax_year": 2026, "facts": {"filing_status": "single", "wages": 80000,
                                              "sch_h_futa_wages": 7000, "sch_h_section_b": True}}, KB)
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
