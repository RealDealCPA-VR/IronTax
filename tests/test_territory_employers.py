"""Employers in U.S. territories (TODO 13.22 part 12)."""
from decimal import Decimal

from irontax import payroll
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def employer(state):
    return {"tax_year": 2025, "employer_return": "941", "state": state,
            "employees": [{"name": "Ana", "quarters": [{"wages": 10000, "withholding": 0}] * 4}]}


def guards(wp):
    return {g["rule"] for g in wp.unsupported}


def test_territory_employer_files_form_941():
    # No U.S. income tax withheld: lines 2-3 hold only what was withheld; social security and Medicare as anywhere.
    r = payroll.figure(employer("PR"), KB)
    wp = r["returns"][0]["work_product"]
    assert Decimal(str(wp.calculation["values"]["f941_line12"])) == Decimal("1530")
    assert "fed.f941.guard.other" not in guards(wp)
    assert "fed.f940.guard.territory" not in guards(r["form_940"]["work_product"])


def test_form_940_guarded_for_american_samoa_guam_and_cnmi():
    for state in ("AS", "GU", "MP"):
        r = payroll.figure(employer(state), KB)
        assert "fed.f940.guard.territory" in guards(r["form_940"]["work_product"])
    wp = resolve({"tax_year": 2026, "return": "940", "facts": {"f940_line3": 0, "f940_employer_as_gu_mp": True}}, KB)
    assert "fed.f940.guard.territory" in guards(wp)
