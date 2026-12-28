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


def test_stated_refund_without_claims():
    wp = resolve({"tax_year": 2026, "return": "8849", "facts": {"f8849_s1_refund": 900}}, KB)
    assert refund(wp) == 900


def test_schedule_2_registered_ultimate_vendor():
    # 1a 1,000 x .243 = 243; 3d (type of use 14) 400 x .243 = 97.20; 4b 600 x .183 = 109.80; 5a 500 x .193 = 96.50.
    # Diesel: lines 1-3 total 340.20 >= 200; kerosene: lines 2-3 total 97.20 < 100.
    rows = [{"line": "1a", "gallons": 1000}, {"line": "3d", "gallons": 400, "type_of_use": 14},
            {"line": "4b", "gallons": 600}, {"line": "5a", "gallons": 500}]
    with pytest.raises(ValueError, match=r"lines 2 and 3.*\$100"):
        claim(*rows, form_8849_schedule=2)
    rows[1]["gallons"] = 500   # 3d 500 x .243 = 121.50
    wp = claim(*rows, form_8849_schedule=2)
    # 243 + 121.50 + 109.80 + 96.50 = 570.80 (gasoline lines 4-5: 206.30 >= 200).
    assert refund(wp) == Decimal("570.80")
    assert "## Schedule 2 (Form 8849)" in wp.to_markdown()
    with pytest.raises(ValueError, match=r"lines 4a, 4b, 5a and 5b"):
        claim({"line": "4a", "gallons": 1000}, form_8849_schedule=2)   # 183.00 < 200
    with pytest.raises(ValueError, match="type_of_use"):
        claim({"line": "3f", "gallons": 1000, "type_of_use": 2}, form_8849_schedule=2)
    with pytest.raises(ValueError, match="not a line of Schedule 2"):
        claim({"line": "6a", "gallons": 1000}, form_8849_schedule=2)


def test_schedule_8_credit_card_issuer():
    # 1: 500 x .243 = 121.50; 3b 200 x .218 = 43.60; 5b 100 x .193 = 19.30. Total 184.40 < 200.
    rows = [{"line": "1", "gallons": 500}, {"line": "3b", "gallons": 200}, {"line": "5b", "gallons": 100}]
    wp = claim(*rows, form_8849_schedule=8)
    assert "at least $200" in str(wp.calculation["abstained"].get("f8849_line1a"))
    rows[0]["gallons"] = 600   # 145.80; total 208.70
    assert refund(claim(*rows, form_8849_schedule=8)) == Decimal("208.70")


def test_one_schedule_per_form_8849():
    wp = resolve({"tax_year": 2025, "return": "8849", "facts": {"f8849_s1_refund": 900, "f8849_s8_refund": 300}}, KB)
    assert "own" in str(wp.calculation["abstained"].get("f8849_line1a"))
    with pytest.raises(ValueError, match="form_8849_schedule is 1"):
        claim({"line": "1", "gallons": 1}, form_8849_schedule=7)
    with pytest.raises(ValueError, match='"return": "8849"'):
        resolve({"tax_year": 2025, "return": "720", "form_8849_schedule": 2}, KB)


def test_schedule_3_mixtures_and_alternative_fuel_2024():
    # 2a 150 x $1.00 = 150.00; 3c 100 x $.50 = 50.00 (lines 2 and 3 combined: 200.00, the minimum).
    rows = [{"line": "2a", "gallons": 150}, {"line": "3c", "gallons": 100}]
    assert refund(claim(*rows, year=2024, form_8849_schedule=3)) == Decimal("200.00")
    rows[1]["gallons"] = 99   # 49.50; total 199.50 < 200 unless filed electronically
    with pytest.raises(ValueError, match=r"\$200 the claim must be unless it is filed electronically"):
        claim(*rows, year=2024, form_8849_schedule=3)
    assert refund(claim(*rows, year=2024, form_8849_schedule=3, filed_electronically=True)) == Decimal("199.50")
    with pytest.raises(ValueError, match="line 2d"):
        claim({"line": "2d", "gallons": 500}, year=2024, form_8849_schedule=3)
    with pytest.raises(ValueError, match="before 2023"):
        claim({"line": "3d", "gallons": 500}, year=2024, form_8849_schedule=3)
    with pytest.raises(ValueError, match="filed_electronically"):
        claim({"line": "1a", "gallons": 5000}, filed_electronically=True)


@pytest.mark.parametrize("year", [2025, 2026])
def test_schedule_3_credits_expired_after_2024(year):
    with pytest.raises(ValueError, match="expired"):
        claim({"line": "2a", "gallons": 500}, year=year, form_8849_schedule=3)


def test_schedule_5_examples_from_the_instructions():
    # Section 4081(e): 10,000 gallons of gasoline, second tax at $.184 = 1,840.00 (Caroline's claim).
    wp = claim({"line": 1, "gallons": 10000, "date": "2026-06-09"}, year=2026, form_8849_schedule=5)
    assert refund(wp) == Decimal("1840.00")
    # Section 6435: 5,000 gallons of dyed diesel fuel removed August 10, 2026, prior tax at $.244 = 1,220.00.
    wp = claim({"line": 9, "gallons": 5000, "date": "2026-08-10"}, year=2026, form_8849_schedule=5)
    assert refund(wp) == Decimal("1220.00")
    assert "## Schedule 5 (Form 8849)" in wp.to_markdown()


def test_schedule_5_lines_add_and_refusals():
    rows = [{"line": 1, "gallons": 1000, "date": "2025-03-01"}, {"line": 1, "gallons": 500, "date": "2025-04-01"},
            {"line": 7, "gallons": 1000, "date": "2025-05-01"}, {"line": 6, "tax_paid": 61.00, "date": "2025-06-01"}]
    # 184.00 + 92.00 + 219.00 (IRS No. 69, $.219) + 61.00 stated
    assert refund(claim(*rows, form_8849_schedule=5)) == Decimal("556.00")
    with pytest.raises(ValueError, match="check only one type of claim"):
        claim({"line": 1, "gallons": 10, "date": "2026-01-05"}, {"line": 9, "gallons": 10, "date": "2026-01-05"},
              year=2026, form_8849_schedule=5)
    with pytest.raises(ValueError, match="December 31, 2025"):
        claim({"line": 10, "gallons": 10, "date": "2025-12-30"}, form_8849_schedule=5)
    assert refund(claim({"line": 10, "gallons": 10, "date": "2025-12-31"}, form_8849_schedule=5)) == Decimal("2.44")
    with pytest.raises(ValueError, match="tax_paid"):
        claim({"line": 6, "gallons": 10, "date": "2025-01-05"}, form_8849_schedule=5)
    with pytest.raises(ValueError, match="not in the case's tax year"):
        claim({"line": 1, "gallons": 10, "date": "2024-01-05"}, form_8849_schedule=5)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        claim({"line": 1, "gallons": 10}, form_8849_schedule=5)


def test_schedule_6_other_claims():
    # CRN 310: 20,000 gallons x $.046 = 920.00; CRN 326 stated 1,250.50; CRN 365 stated 330.00.
    rows = [{"crn": 310, "gallons": 20000}, {"crn": 326, "amount": 1250.50}, {"crn": 365, "amount": 330}]
    wp = claim(*rows, year=2026, form_8849_schedule=6)
    assert refund(wp) == Decimal("2500.50")
    assert "## Schedule 6 (Form 8849)" in wp.to_markdown()
    with pytest.raises(ValueError, match=r"\$750"):
        claim({"crn": 310, "gallons": 10000}, form_8849_schedule=6)   # 460.00
    with pytest.raises(ValueError, match="after December 31, 2025"):
        claim({"crn": 475, "amount": 12}, form_8849_schedule=6)
    assert refund(claim({"crn": 475, "amount": 12}, year=2026, form_8849_schedule=6)) == Decimal("12")
    with pytest.raises(ValueError, match="CRN the Schedule 6 instructions list"):
        claim({"crn": 999, "amount": 1}, form_8849_schedule=6)
    with pytest.raises(ValueError, match="give amount"):
        claim({"crn": 326, "gallons": 1}, form_8849_schedule=6)
    wp = resolve({"tax_year": 2025, "return": "8849", "facts": {"f8849_s1_refund": 900, "f8849_s6_refund": 50}}, KB)
    assert "Schedule 6 beside" in str(wp.calculation["abstained"].get("f8849_line1a"))
