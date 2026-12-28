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


def test_no_form_940_without_futa_employment():
    # IRC 3306(c), (j): service in American Samoa, Guam or the CNMI is FUTA employment only when a U.S. citizen
    # performs it for an American employer. A local employer (not an American employer) has no Form 940.
    for state in ("AS", "GU", "MP"):
        r = payroll.figure({**employer(state), "american_employer": False}, KB)
        assert "No Form 940" in r["form_940"]["not_required"] and r["form_940"]["work_product"] is None
        assert "irc-3306-c-j" in r["authorities"]
        # Forms 941 are still figured: social security and Medicare tax apply as anywhere.
        assert Decimal(str(r["returns"][0]["work_product"].calculation["values"]["f941_line12"])) == Decimal("1530")
        assert len(payroll.work_products(r)) == 4
        assert payroll.to_dict(r)["form_940"] == {"not_required": r["form_940"]["not_required"]}
        text = payroll.render_markdown(r)
        assert "## Form 940" in text and "No Form 940" in text and "# Form 940" not in text.replace("## Form 940", "")
    # An American employer whose employees there are not U.S. citizens: no FUTA employment either.
    case = {**employer("GU"), "american_employer": True}
    case["employees"] = [{**case["employees"][0], "us_citizen": False}]
    assert payroll.figure(case, KB)["form_940"]["not_required"]


def test_form_940_still_guarded_with_futa_employment_or_missing_facts():
    case = {**employer("GU"), "american_employer": True}
    case["employees"] = [{**case["employees"][0], "us_citizen": True}]   # a U.S. citizen for an American employer
    assert "fed.f940.guard.territory" in guards(payroll.figure(case, KB)["form_940"]["work_product"])
    # Not told whether the employer is an American employer.
    assert "fed.f940.guard.territory" in guards(payroll.figure(employer("GU"), KB)["form_940"]["work_product"])
    # Pay also for service in a State.
    case = {**employer("GU"), "american_employer": False}
    case["employees"] = case["employees"] + [{"name": "Ben", "state": "CA", "quarters": [{"wages": 5000}]}]
    assert "fed.f940.guard.territory" in guards(payroll.figure(case, KB)["form_940"]["work_product"])


def test_no_form_940_refusals():
    import pytest
    with pytest.raises(ValueError, match="no Form 940"):
        payroll.figure({**employer("GU"), "american_employer": False, "futa_facts": {"f940_line13": 10}}, KB)
    case = {**employer("GU"), "american_employer": False}
    case["employees"] = [{**case["employees"][0], "predecessor_wages": 1000}]
    with pytest.raises(ValueError, match="no Form 940"):
        payroll.figure(case, KB)
    with pytest.raises(ValueError, match="true or false"):
        payroll.figure({**employer("GU"), "american_employer": "no"}, KB)
