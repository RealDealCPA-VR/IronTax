"""Form 6627 Parts I and II (TODO 13.26 part 4)."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()


def excise(year=2025, chemicals=None, **facts):
    case = {"tax_year": year, "return": "720", "facts": facts}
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
