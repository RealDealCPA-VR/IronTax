"""Mixed employer-share corrections on Forms 941-X, 944-X and 943-X (TODO 13.28 part 7).

The instructions: "If you're correcting both shares of tax for some employees and only the employer share for other
employees, enter the properly calculated amount in column 4."
"""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
CASES = [("941X", "941x", "8", "12"), ("944X", "944x", "8", "12"), ("943X", "943x", "6", "9")]


def run(ret, facts, year=2025):
    return resolve({"tax_year": year, "return": ret, "facts": facts}, KB)


def val(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


@pytest.mark.parametrize("ret,f,ss,med", CASES)
def test_mixed_line_is_each_part_at_its_rate(ret, f, ss, med):
    # A 3,000 decrease, 1,000 of it for employees whose employer share only is corrected:
    # social security -2,000 x 0.124 + -1,000 x 0.062 = -248 - 62 = -310;
    # Medicare -2,000 x 0.029 + -1,000 x 0.0145 = -58 - 14.50 = -72.50.
    wp = run(ret, {f"f{f}_line{ss}": -3000, f"f{f}_line{ss}_employer_only": -1000,
                   f"f{f}_line{med}": -3000, f"f{f}_line{med}_employer_only": -1000})
    assert (val(wp, f"f{f}_line{ss}_tax"), val(wp, f"f{f}_line{med}_tax")) == (-310, Decimal("-72.50"))
    assert val(wp, f"f{f}_credit") == Decimal("382.50")
    # An increase for some employees and an employer-only decrease for others on one line: 1,000 - 2,000 = -1,000;
    # (1,000) x 0.124 + (-2,000) x 0.062 = 124 - 124 = 0.
    wp = run(ret, {f"f{f}_line{ss}": -1000, f"f{f}_line{ss}_employer_only": -2000})
    assert val(wp, f"f{f}_line{ss}_tax") == 0


@pytest.mark.parametrize("ret,f,ss,med", CASES)
def test_mixed_line_refusals(ret, f, ss, med):
    wp = run(ret, {f"f{f}_line{ss}": -3000, f"f{f}_line{ss}_employer_only": 500})
    assert "decrease" in str(wp.calculation["abstained"].get(f"f{f}_line{ss}_tax"))
    wp = run(ret, {f"f{f}_line{ss}": -3000, f"f{f}_line{ss}_employer_only": -1000, f"f{f}_employer_share_only": True})
    assert "whole line" in str(wp.calculation["abstained"].get(f"f{f}_line{ss}_tax"))


@pytest.mark.parametrize("ret,f", [("941X", "f941x"), ("944X", "f944x"), ("943X", "f943x"), ("CT1X", "ct1x")])
def test_covid_era_lines_are_for_returns_before_2024(ret, f):
    wp = run(ret, {f"{f}_other_lines": True})
    msgs = [g["message"] for g in wp.unsupported if g["rule"].endswith(".guard.other") and g["rule"].startswith(f"fed.{f}.")]
    assert msgs and "before 2024" in msgs[0]
