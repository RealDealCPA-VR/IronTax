"""Form 6197 gas guzzler tax (TODO 13.26 part 3)."""
from decimal import Decimal

import pytest

from irontax.form6197 import line
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def excise(autos, year=2025, **facts):
    return resolve({"tax_year": year, "return": "720", "facts": facts, "automobiles": autos}, KB)


def value(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


@pytest.mark.parametrize("mpg, expected", [(30, "1"), (22.5, "1"), (22.4, "2"), (21.5, "2"), (20, "4"), (19.7, "4"),
                                           (15, "9"), (12.5, "11"), (12.4, "12"), (8, "12")])
def test_line_by_fuel_economy(mpg, expected):
    assert line(Decimal(str(mpg))) == expected


def test_two_models_in_one_category():
    # Form 6197 instructions example: 6 of model A (20 mpg) and 8 of model B (19.7 mpg), line 4, $23,800.
    wp = excise([{"model": "A", "mpg": 20, "sold": 6}, {"model": "B", "mpg": 19.7, "sold": 8}])
    assert value(wp, "ex_line1") == 23800


def test_one_time_filing_import_and_a_fuel_efficient_model():
    # One-Time Filing example: a 15 mpg car is line 9, $4,500; a 25 mpg model owes nothing.
    wp = excise([{"mpg": 15, "sold": 1}, {"mpg": 25, "sold": 3}], year=2024, ex_deposits=0)
    assert (value(wp, "ex_line1"), value(wp, "ex_line10")) == (4500, 4500)


@pytest.mark.parametrize("bad, msg", [
    ({"mpg": 15}, "needs sold"),
    ({"sold": 1}, "needs mpg"),
    ({"mpg": 0, "sold": 1}, "more than zero"),
    ({"mpg": 15, "sold": 1.5}, "whole number"),
    ({"mpg": 15, "sold": 1, "weight": 5000}, "unknown keys"),
])
def test_bad_automobiles_are_refused(bad, msg):
    with pytest.raises(ValueError, match=msg):
        excise([bad])


def test_automobiles_only_on_form_720():
    with pytest.raises(ValueError, match='"return": "720"'):
        resolve({"tax_year": 2025, "automobiles": [{"mpg": 15, "sold": 1}]}, KB)
    with pytest.raises(ValueError, match="leave it out of the facts"):
        excise([{"mpg": 15, "sold": 1}], ex_gas_guzzler_tax=10)
