"""Multi-state wage splits on Schedule A (Form 940) (TODO 13.22 part 15)."""
from decimal import Decimal

import pytest

from irontax import payroll
from irontax.knowledge import load_knowledge

KB = load_knowledge()


def case(employees):
    return {"tax_year": 2025, "employer_return": "941", "state": "TX", "quarter_facts": [{"f941_line13": 0}] * 4,
            "futa_facts": {"f940_line13": 0}, "employees": employees}


def schedule_a(r):
    return {s["state"]: (s["futa_wages"], s["credit_reduction"]) for s in r["form_940"]["schedule_a"]}


def test_employee_who_moves_to_a_credit_reduction_state():
    # Instructions for Schedule A, Example 2: $4,000 a month; January in State B, then State C (here California,
    # 0.012 for 2025). State C's FUTA taxable wages are 7,000 - 4,000 = 3,000; 3,000 x 0.012 = 36.
    mary = {"name": "Mary Smith", "quarters": [[{"wages": 4000, "state": "TX"}, {"wages": 8000, "state": "CA"}],
                                               {"wages": 12000, "state": "CA"}, {"wages": 12000, "state": "CA"},
                                               {"wages": 12000, "state": "CA"}]}
    r = payroll.figure(case([mary]), KB)
    assert schedule_a(r) == {"CA": (Decimal("3000"), Decimal("36.00"))}
    assert r["w2s"][0]["box5"] == Decimal("48000")


def test_wages_excluded_from_state_unemployment_tax():
    # Instructions for Schedule A, Step 2: $5,000 of FUTA taxable wages in a credit reduction state, $1,000 of them
    # excluded from its unemployment tax: report $4,000 (x 0.012 = 48).
    r = payroll.figure(case([{"name": "Lee", "state": "CA", "quarters": [{"wages": 5000, "suta_excluded": 1000}]}]), KB)
    assert schedule_a(r) == {"CA": (Decimal("4000"), Decimal("48.00"))}
    with pytest.raises(ValueError, match="suta_excluded is more than"):
        payroll.figure(case([{"name": "Lee", "state": "CA", "quarters": [{"wages": 5000, "suta_excluded": 6000}]}]), KB)
    with pytest.raises(ValueError, match="list of the quarter"):
        payroll.figure(case([{"name": "Lee", "quarters": [[]]}]), KB)
