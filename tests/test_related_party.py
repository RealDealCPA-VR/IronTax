"""Related-party installment sales (Form 6252 Part III) and exchanges (Form 8824 Part II): TODO 13.15 part 3."""
from decimal import Decimal

import pytest

from irontax import form6252, form8824
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def sale(**kw):
    base = {"description": "Land to my brother", "property_type": "capital", "related_party": True,
            "buyer_can_depreciate": False, "second_disposition": False, "date_acquired": "2015-01-01",
            "date_sold": "2025-02-01", "selling_price": 100000, "cost": 40000, "payments": 20000}
    base.update(kw)
    return base


RESALE = {"amount_realized": 110000}


def test_no_second_disposition_is_an_ordinary_installment_sale():
    r = form6252.prepare([sale()], 2025)
    assert r["rows"][0]["lines"][24] == 12000 and r["rows"][0]["lines"][37] == 0
    assert r["facts"]["f6252_schedule_d_long"] == 12000


def test_second_disposition_accelerates_the_gain():
    line = form6252.prepare([sale(second_disposition=RESALE)], 2025)["rows"][0]["lines"]
    # Line 32: smaller of 110,000 or the 100,000 contract price; line 33 20,000; line 34 80,000; x 0.6 = 48,000.
    assert (line[32], line[33], line[34], line[35], line[37]) == (100000, 20000, 80000, Decimal("48000.0000"), 48000)


def test_deemed_payment_counts_as_received_next_year():
    first = sale(second_disposition=RESALE)
    carried, finished = form6252.next_year([first], form6252.prepare([first], 2025))
    assert carried == [] and finished[0]["reason"] == "contract price received"
    partial = sale(second_disposition={"amount_realized": 50000})
    carried, _ = form6252.next_year([partial], form6252.prepare([partial], 2025))
    assert carried[0]["prior_payments"] == 50000 and carried[0]["second_disposition"] is False


def test_a_line_29_exception_leaves_the_sale_alone():
    line = form6252.prepare([sale(second_disposition={**RESALE, "exception": "d"})], 2025)["rows"][0]["lines"]
    assert line[37] == 0


def test_part_iii_ends_two_years_after_the_year_of_sale():
    late = sale(date_sold="2022-02-01", payments=20000, prior_payments=20000, second_disposition=None)
    assert form6252.prepare([late], 2025)["rows"][0]["lines"][37] == 0


def test_second_disposition_on_the_return(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
                  "installment_sales": [sale(second_disposition=RESALE)]}, kb)
    assert Decimal(str(wp.calculation["values"]["agi"])) == 50000 + 12000 + 48000


@pytest.mark.parametrize("bad, message", [
    ({"related_party": None}, "related party"),
    ({"buyer_can_depreciate": None}, "buyer_can_depreciate"),
    ({"buyer_can_depreciate": True}, "can't use the installment method"),
    ({"second_disposition": None}, "second_disposition"),
    ({"second_disposition": {**RESALE, "exception": "z"}}, "line 29 box"),
    ({"second_disposition": {**RESALE, "date": "2025-06-01"}}, "keys"),
])
def test_related_party_sales_need_their_answers(bad, message):
    with pytest.raises(ValueError, match=message):
        form6252.prepare([sale(**bad)], 2025)


def test_depreciable_property_with_no_tax_avoidance_shown():
    r = form6252.prepare([sale(buyer_can_depreciate=True, no_tax_avoidance=True)], 2025)
    assert r["rows"][0]["lines"][24] == 12000


def ex(**kw):
    base = {"description": "x", "real_property": True, "property_use": "business", "related_party": True,
            "related_disposition": False, "net_investment_income": True, "date_acquired": "2015-01-01",
            "date_transferred": "2025-03-01", "date_identified": "2025-03-20", "date_received": "2025-05-01",
            "depreciation": 0, "adjusted_basis": 100000, "like_kind_received_fmv": 250000, "cash_received": 40000,
            "liabilities_relieved": 80000, "liabilities_assumed": 150000}
    base.update(kw)
    return base


def test_related_exchange_without_a_disposition_defers_as_usual():
    unrelated = form8824.prepare([ex(related_party=False)], 2025)["rows"][0]["lines"]
    assert form8824.prepare([ex()], 2025)["rows"][0]["lines"] == unrelated
    assert form8824.prepare([ex(related_disposition=True, exception="b")], 2025)["rows"][0]["lines"] == unrelated


@pytest.mark.parametrize("bad, message", [
    ({"related_disposition": True}, "as if the exchange had been a sale"),
    ({"related_party_sold_in": True}, "as if the exchange had been a sale"),
    ({"related_disposition": None}, "related_disposition"),
    ({"exception": "d"}, "line 11 box"),
    ({"related_party": "yes"}, "related party"),
])
def test_related_exchanges_that_fail_are_refused(bad, message):
    with pytest.raises(ValueError, match=message):
        form8824.prepare([ex(**bad)], 2025)
