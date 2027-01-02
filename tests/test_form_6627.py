"""Form 6627 Parts I and II (TODO 13.26 part 4)."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def excise(year=2025, chemicals=None, lists=None, **facts):
    case = {"tax_year": year, "return": "720", "facts": facts, **(lists or {})}
    if chemicals is not None:
        case["chemicals"] = chemicals
    return resolve(case, KB)


def value(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


@pytest.mark.parametrize("year, tax", [(2024, "26.00"), (2025, "26.00"), (2026, "18.00")])
def test_petroleum_rates_by_year(year, tax):
    # 100 barrels: $0.17 superfund + $0.09 oil spill (2024-2025); $0.18 superfund only (2026, oil spill expired).
    wp = excise(year=year, env_crude_received=100)
    assert value(wp, "ex_line1") == Decimal(tax)


def test_crude_taxed_before_receipt_and_imports():
    wp = excise(env_crude_received=1000, env_crude_taxed_before=400, env_crude_used_before=50.5, env_imported_barrels=10)
    # line 3 = 600; superfund (600 + 50.5 + 10) x 0.17 and oil spill x 0.09, each line rounded to the cent
    assert value(wp, "ex_line1") == Decimal("102.00") + Decimal("8.59") + Decimal("54.00") + Decimal("4.55") + Decimal("1.70") + Decimal("0.90")


def test_chemicals_by_the_ton():
    wp = excise(year=2026, chemicals=[{"line": 8, "chemical": "Benzene", "tons": 10}, {"line": 29, "tons": 2.5}])
    assert value(wp, "ex_line1") == Decimal("97.40") + Decimal("1.20")


def test_crude_taxed_before_more_than_received_is_refused():
    wp = excise(env_crude_received=10, env_crude_taxed_before=20)
    assert "ex_line1" not in wp.calculation["values"]


@pytest.mark.parametrize("bad, msg", [({"line": 43, "tons": 1}, "1 to 42"), ({"line": 8}, "needs tons"),
                                      ({"line": 8, "tons": -1}, "negative"), ({"line": 8, "tons": 1, "odp": 1}, "unknown keys")])
def test_bad_chemicals_are_refused(bad, msg):
    with pytest.raises(ValueError, match=msg):
        excise(chemicals=[bad])


def test_chemicals_only_on_form_720():
    with pytest.raises(ValueError, match='"return": "720"'):
        resolve({"tax_year": 2025, "chemicals": [{"line": 8, "tons": 1}]}, KB)
    with pytest.raises(ValueError, match='"return": "720"'):
        resolve({"tax_year": 2025, "odcs": [{"odc": "CFC-11", "pounds": 1}]}, KB)


@pytest.mark.parametrize("year, odc, rate", [(2024, "CFC-11", "18.4"), (2025, "Halon-1301", "188.5"),
                                             (2026, "Carbon tetrachloride", "21.225"), (2026, "CFC-215", "19.3")])
def test_odc_tax_per_pound_by_year(year, odc, rate):
    wp = excise(year=year, lists={"odcs": [{"odc": odc, "pounds": 10}]})
    assert value(wp, "ex_line1") == (Decimal(rate) * 10).quantize(Decimal("0.01"))


def test_odc_on_imported_products_exact_and_value_methods():
    wp = excise(year=2025, lists={"odc_products": [{"product": "Chiller", "odc": "CFC-12", "count": 3, "pounds_each": 4},
                                                   {"product": "Foam", "odc": "CFC-11", "entry_value": 1234.5}]})
    assert value(wp, "ex_line1") == Decimal("226.20") + Decimal("12.35")


@pytest.mark.parametrize("stocks, tax", [
    ([{"odc": "CFC-11", "pounds": 400}], "180.00"),
    ([{"odc": "CFC-11", "pounds": 399}], "0"),
    ([{"odc": "Halon-1301", "pounds": 50}, {"odc": "Halon-1211", "pounds": 10}], "238.50"),
    ([{"odc": "Methyl chloroform", "pounds": 1000}], "45.00"),
])
def test_floor_stocks_amounts(stocks, tax):
    wp = excise(year=2026, lists={"odc_floor_stocks": stocks})
    assert value(wp, "ex_line2") == Decimal(tax)


@pytest.mark.parametrize("stocks, tax", [
    # 26 CFR 52.4682-4(e)(5) and Example 5: one kind meeting its amount makes every kind held taxable.
    # 2026: CFC-11 $0.45, CFC-113 $0.36, Halon-1301 $4.50 a pound.
    ([{"odc": "CFC-11", "pounds": 500}, {"odc": "Halon-1301", "pounds": 10}], "270.00"),     # 225 + 45
    ([{"odc": "CFC-113", "pounds": 300}, {"odc": "Halon-1301", "pounds": 60}], "378.00"),    # 108 + 270
    ([{"odc": "CFC-113", "pounds": 300}, {"odc": "Halon-1301", "pounds": 40}], "0"),         # neither amount met
])
def test_floor_stocks_with_one_kind_below_its_amount(stocks, tax):
    assert value(excise(year=2026, lists={"odc_floor_stocks": stocks}), "ex_line2") == Decimal(tax)


@pytest.mark.parametrize("kind, bad, msg", [
    ("odcs", {"odc": "CFC-11"}, "needs pounds"), ("odcs", {"pounds": 1}, "needs odc"),
    ("odcs", {"odc": "Freon", "pounds": 1}, "expected one of"),
    ("odc_products", {"odc": "CFC-11", "count": 1}, "pounds_each"),
    ("odc_products", {"odc": "CFC-11", "count": 1, "pounds_each": 1, "entry_value": 5}, "value method"),
    ("odc_floor_stocks", {"odc": "CFC-11", "pounds": -5}, "negative"),
])
def test_bad_odc_entries_are_refused(kind, bad, msg):
    with pytest.raises(Exception, match=msg):
        excise(lists={kind: [bad]})


def test_imported_substances_three_methods():
    # Part III (IRS No. 17). Conversion factor: 50 tons x .65 x $9.74 (Part II line 8) = 316.55 and
    # 50 x .35 x $0.48 (line 29) = 8.40. IRS-provided rate (stated): 10 tons x $20.06 = 200.60.
    # Entry value: $12,000 x 10% = 1,200.00.
    subs = [{"substance": "Cumene", "tons": 50, "chemicals": [{"line": 8, "conversion_factor": 0.65},
                                                              {"line": 29, "conversion_factor": 0.35}]},
            {"substance": "Acetone", "tons": 10, "irs_rate": 20.06},
            {"substance": "Other", "entry_value": 12000}]
    wp = excise(year=2026, lists={"imported_substances": subs})
    assert value(wp, "ex_line1") == Decimal("316.55") + Decimal("8.40") + Decimal("200.60") + Decimal("1200.00")
    fact = wp.facts["provided"]["ex_imported_substances_tax"]
    assert Decimal(str(fact["value"])) == Decimal("1725.55") and "as stated for Acetone" in fact["ref"]


@pytest.mark.parametrize("bad, msg", [
    ({"substance": "X", "tons": 1, "irs_rate": 5, "entry_value": 9}, "give one of"),
    ({"substance": "X", "tons": 1}, "give one of"),
    ({"substance": "X", "tons": 1, "entry_value": 9}, "not the tons"),
    ({"substance": "X", "irs_rate": 5}, "needs tons"),
    ({"substance": "X", "tons": 1, "chemicals": [{"line": 43, "conversion_factor": 0.5}]}, "1 to 42"),
    ({"substance": "X", "tons": 1, "chemicals": [{"line": 8, "conversion_factor": 0}]}, "greater than zero"),
    ({"substance": "X", "tons": 1, "chemicals": [{"line": 8}]}, "needs conversion_factor"),
    ({"substance": "X", "tons": 1, "chemicals": []}, "non-empty"),
])
def test_bad_imported_substances_are_refused(bad, msg):
    with pytest.raises(ValueError, match=msg):
        excise(lists={"imported_substances": [bad]})
    with pytest.raises(ValueError, match="return"):
        resolve({"tax_year": 2025, "imported_substances": [{"entry_value": 1}]}, KB)


def test_imported_substance_conversion_factor_over_one_allowed():
    # Official IRS Form 6627 conversion factors can exceed 1.0 (e.g., chlorine in CCl4 ~1.97).
    wp = excise(year=2026, lists={"imported_substances": [
        {"substance": "Carbon tetrachloride", "tons": 2, "chemicals": [{"line": 14, "conversion_factor": 1.97}]}
    ]})
    assert value(wp, "ex_line1") > 0
