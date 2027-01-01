"""A passenger automobile past its recovery period (Pub. 946, Deductions After the Recovery Period; TODO 13.15):
each year the lesser of the limit for later years or the unrecovered basis, times the business-use share, with the
unrecovered basis reduced by the full amount. Worked by hand from the 2019 limit for later years, 5,760."""
import pytest

from irontax import form4562
from irontax.knowledge import KnowledgeBase


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


CAR = {"description": "car", "property_class": "5", "cost": 45000, "placed_in_service": "2019-05-01",
       "convention": "HY", "special_allowance_percent": 0, "passenger_auto": True}


def run(kb, **kw):
    assets = [{**CAR, **kw}]
    r = form4562.prepare(assets, 2025, kb.registry)
    carried, finished = form4562.next_year(assets, r, 2025, kb.registry)
    return r["rows"][0], carried, finished


def test_full_business_use(kb):
    # 2025 is recovery year 7 of 6: the lesser of 5,760 or 30,000; 24,240 left for 2026.
    row, carried, _ = run(kb, unrecovered_basis=30000)
    assert row["depreciation"] == 5760
    assert carried[0]["unrecovered_basis"] == "24240"


def test_partial_business_use(kb):
    # 60%: 5,760 x 0.6 = 3,456; the unrecovered basis still goes down by 5,760 (Pub. 946's 60% example).
    row, carried, _ = run(kb, unrecovered_basis=30000, business_use=0.6)
    assert row["depreciation"] == 3456
    assert carried[0]["unrecovered_basis"] == "24240"


def test_the_last_of_the_unrecovered_basis(kb):
    row, carried, finished = run(kb, unrecovered_basis=3000)
    assert row["depreciation"] == 3000 and not carried
    assert finished[0]["reason"] == "its unrecovered basis deducted"


def test_unrecovered_basis_is_asked(kb):
    with pytest.raises(ValueError, match="give unrecovered_basis"):
        run(kb)


def test_the_last_recovery_year_names_the_carry(kb):
    # Placed in service in 2020: 2025 is recovery year 6 of 6, so 2026 is past it.
    _, carried, finished = run(kb, placed_in_service="2020-05-01")
    assert not carried and "give unrecovered_basis" in finished[0]["reason"]
