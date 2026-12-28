"""Form 8849 with Schedule 1, Nontaxable Use of Fuels (TODO 13.29 part 5)."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def claim(*rows, year=2025, **extra):
    return resolve({"tax_year": year, "return": "8849", "fuel_claims": list(rows), **extra}, KB)


def refund(wp):
    return Decimal(str(wp.calculation["values"]["f8849_line1a"]))


def test_bus_example_from_the_instructions():
    # Type of use 5 example: 10,000 gallons of LPG / 1.353 = 7,391 GGE x $0.109 = $805.62.
    wp = claim({"line": "6a", "gallons": 7391, "type_of_use": 5})
    assert refund(wp) == Decimal("805.62")
    md = wp.to_markdown()
    assert "## Schedule 1 (Form 8849)" in md and "Bus (5)" in md


def test_printed_rates_and_total():
    # 3a nontaxable use 2,000 x .243 = 486; 3b farm 1,000 x .243 = 243; 2a commercial aviation
    # 500 x .15 = 75; 4f 100 x .218 = 21.80; 7a bus 400 x .124 = 49.60. Total 875.40.
    for year in (2024, 2025, 2026):
        wp = claim({"line": "3a", "gallons": 2000, "type_of_use": 2}, {"line": "3b", "gallons": 1000},
                   {"line": "2a", "gallons": 500}, {"line": "4f", "gallons": 100, "type_of_use": 2},
                   {"line": "7a", "gallons": 400, "type_of_use": 5}, year=year)
        assert refund(wp) == Decimal("875.40")
        assert {r["line"]: r["rate"] for r in wp.form_720_claims}["7a"] == Decimal("0.124")


def test_minimum_and_refusals():
    wp = claim({"line": "3a", "gallons": 1000, "type_of_use": 2})   # 243.00, under $750
    assert "annual claim" in str(wp.calculation["abstained"].get("f8849_line1a"))
    for row, words in (({"line": "3a", "gallons": 1000, "type_of_use": 3}, "type_of_use"),
                       ({"line": "3b", "gallons": 1000, "type_of_use": 2}, "names its use"),
                       ({"line": "9a", "gallons": 1000}, "not a line"),
                       ({"line": "3a", "amount": 500, "type_of_use": 2}, "unknown keys"),
                       ({"line": "3a", "type_of_use": 2}, "give gallons")):
        with pytest.raises(ValueError, match=words):
            claim(row)
    with pytest.raises(ValueError, match="fuel_claims"):
        resolve({"tax_year": 2025, "return": "1040", "fuel_claims": [{"line": "3a", "gallons": 1}]}, KB)
    wp = claim({"line": "3a", "gallons": 4000, "type_of_use": 2}, facts={"f8849_other_schedules": True})
    assert any(g["rule"] == "fed.f8849.guard.other" for g in wp.unsupported)


def test_stated_refund_without_claims():
    wp = resolve({"tax_year": 2026, "return": "8849", "facts": {"f8849_s1_refund": 900}}, KB)
    assert refund(wp) == 900
