"""Selling a section 197 intangible (TODO 13.15 part 7)."""
from decimal import Decimal

import pytest

from irontax import form4562
from irontax.knowledge import KnowledgeBase


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def goodwill(price, **disposed):
    return {"description": "Customer list", "property_class": "197", "cost": 18000, "placed_in_service": "2023-07-01",
            "disposed": {"date": "2025-04-15", "gross_sales_price": price, "net_investment_income": False,
                         "amortization": 400, "retained_same_transaction": False, **disposed}}


def test_amortization_is_recaptured_as_section_1245(kb):
    r = form4562.prepare([goodwill(20000)], 2025, kb.registry)
    sale = r["sales"][0]
    # Prior amortization: 18 months (July 2023-December 2024) x 18,000 / 180 = 1,800; this year 400 (stated).
    assert (sale["property_type"], sale["depreciation"], sale["cost"]) == ("1245", Decimal("2200.00"), Decimal("18000.00"))
    assert r["lines"]["43"] == 400


def test_loss_with_retained_intangibles_not_given_is_refused(kb):
    with pytest.raises(ValueError, match="197\\(f\\)\\(1\\)"):
        form4562.prepare([goodwill(5000, retained_same_transaction=True)], 2025, kb.registry)
    assert form4562.prepare([goodwill(5000)], 2025, kb.registry)["sales"][0]["gross_sales_price"] == 5000


@pytest.mark.parametrize("bad, message", [
    ({"amortization": 2000}, "from 0 to"),
    ({"retained_same_transaction": None}, "retained_same_transaction"),
])
def test_197_answers_are_checked(kb, bad, message):
    a = goodwill(20000, **bad)
    if bad.get("retained_same_transaction", 0) is None:
        del a["disposed"]["retained_same_transaction"]
    with pytest.raises(ValueError, match=message):
        form4562.prepare([a], 2025, kb.registry)


def test_amortization_must_be_stated(kb):
    a = goodwill(20000)
    del a["disposed"]["amortization"]
    with pytest.raises(ValueError, match="disposed.amortization"):
        form4562.prepare([a], 2025, kb.registry)


def test_intangibles_sold_together_need_a_sale_label(kb):
    with pytest.raises(ValueError, match="disposed.sale"):
        form4562.prepare([goodwill(20000), {**goodwill(1000), "description": "Trade name"}], 2025, kb.registry)


def test_intangibles_sold_in_one_transaction_are_one_section_1245_property(kb):
    # Section 1245(b)(8). Customer list: cost 18,000, amortization 1,800 + 300 = 2,100, sold for 25,000. Trade name:
    # cost 9,000, 900 + 150 = 1,050, sold for 8,000 (adjusted basis 7,950: a gain of 50). One property: price 33,000,
    # cost 27,000, depreciation 3,150 (all recaptured: the gain is 9,150). Covenant: cost 9,000, 1,050, sold for
    # 2,000: adjusted basis 7,950 exceeds the price, so the exception keeps it a separate sale.
    def sold(desc, cost, price, amort):
        return {"description": desc, "property_class": "197", "cost": cost, "placed_in_service": "2023-07-01",
                "disposed": {"date": "2025-04-15", "gross_sales_price": price, "net_investment_income": False,
                             "amortization": amort, "retained_same_transaction": False, "sale": "S"}}
    r = form4562.prepare([sold("Customer list", 18000, 25000, 300), sold("Trade name", 9000, 8000, 150),
                          sold("Covenant", 9000, 2000, 150)], 2025, kb.registry)
    one = [s for s in r["sales"] if "1245(b)(8)" in s["description"]]
    other = [s for s in r["sales"] if s["description"] == "Covenant"]
    assert len(r["sales"]) == 2 and len(one) == 1 and len(other) == 1
    assert (one[0]["gross_sales_price"], one[0]["cost"], one[0]["depreciation"]) == (33000, 27000, Decimal("3150"))
    assert (other[0]["gross_sales_price"], other[0]["depreciation"]) == (2000, Decimal("1050"))


def test_loss_with_retained_intangibles_increases_their_bases(kb):
    # Customer list: 18,000 placed July 2023, sold April 15, 2025 for 5,000; amortization 1,800 before 2025 and 300
    # stated for January-March (none in the month of disposition, Regulations section 1.197-2(f)(1)(iii)). Adjusted
    # basis 15,900, so the loss not recognized is 10,900. The retained trade name (36,000) and covenant (9,000), from
    # the same transaction and placed in service the same month, take it by their adjusted bases (4:1): 8,720 and
    # 2,180, each amortized over the rest of the 15-year period from April 2025: 180 - 21 = 159 months, 9 in 2025:
    # 8,720 x 9 / 159 = 493.58 and 2,180 x 9 / 159 = 123.40. Line 43: 300 + 2,400 + 493.58 + 600 + 123.40 = 3,916.98.
    sold = {**goodwill(5000, retained_same_transaction=True, amortization=300), "transaction": "A"}
    kept = [{"description": d, "property_class": "197", "cost": c, "placed_in_service": "2023-07-01", "transaction": "A"}
            for d, c in (("Trade name", 36000), ("Covenant not to compete", 9000))]
    r = form4562.prepare([sold, *kept], 2025, kb.registry)
    assert r["sales"] == [] and r["rows"][0]["loss_not_recognized"] == 10900
    assert [x["basis_increase"]["amount"] for x in r["rows"][1:]] == [8720, 2180]
    assert [x["amortization"] for x in r["rows"]] == [300, Decimal("2893.58"), Decimal("723.40")]
    assert r["lines"]["43"] == Decimal("3916.98")
    carried, finished = form4562.next_year([sold, *kept], r, 2025, kb.registry)
    assert carried[0]["basis_increases"] == [{"amount": "8720.00", "month": "2025-04", "months": 159}]
    # A carried increase: 1,710 from April 2024 over 171 months is 120 a year.
    a = {**kept[0], "basis_increases": [{"amount": "1710", "month": "2024-04", "months": 171}]}
    assert form4562.prepare([a], 2025, kb.registry)["lines"]["43"] == 2520


def test_retained_intangibles_with_different_periods_need_their_adjusted_bases(kb):
    sold = {**goodwill(5000, retained_same_transaction=True, amortization=300), "transaction": "A"}
    kept = [{"description": d, "property_class": "197", "cost": 9000, "placed_in_service": p, "transaction": "A"}
            for d, p in (("Trade name", "2023-07-01"), ("Covenant", "2023-09-01"))]
    with pytest.raises(ValueError, match="adjusted_basis_on_disposition"):
        form4562.prepare([sold, *kept], 2025, kb.registry)


def test_retained_intangibles_with_different_periods_take_the_loss_by_adjusted_basis(kb):
    # The loss not recognized is 10,900 (as above). Retained, from the same series of related transactions: a trade
    # name, 30,000 placed January 2021 (adjusted basis on April 15, 2025 stated as 21,000), and a covenant, 12,000
    # placed July 2022 with an earlier increase of 1,620 from January 2024 (stated 10,000). Shares: 10,900 x 21,000 / 31,000 =
    # 7,383.87 and 10,900 x 10,000 / 31,000 = 3,516.13. Rest of each 15-year period from April 2025: trade name
    # 180 - 51 = 129 months, covenant 180 - 33 = 147; 9 months in 2025: 7,383.87 x 9 / 129 = 515.15 and
    # 3,516.13 x 9 / 147 = 215.27.
    sold = {**goodwill(5000, retained_same_transaction=True, amortization=300), "transaction": "A"}
    name = {"description": "Trade name", "property_class": "197", "cost": 30000, "placed_in_service": "2021-01-01",
            "transaction": "A", "adjusted_basis_on_disposition": 21000}
    cov = {"description": "Covenant", "property_class": "197", "cost": 12000, "placed_in_service": "2022-07-01",
           "transaction": "A", "adjusted_basis_on_disposition": 10000,
           "basis_increases": [{"amount": "1620", "month": "2024-01", "months": 162}]}
    r = form4562.prepare([sold, name, cov], 2025, kb.registry)
    assert [x["basis_increase"] for x in r["rows"][1:]] == [
        {"amount": Decimal("7383.87"), "month": "2025-04", "months": 129},
        {"amount": Decimal("3516.13"), "month": "2025-04", "months": 147}]
    # Trade name 2,000 + 515.15; covenant 800 + 1,620 / 162 x 12 = 120, + 215.27.
    assert [x["amortization"] for x in r["rows"][1:]] == [Decimal("2515.15"), Decimal("1135.27")]
    with pytest.raises(ValueError, match="between 0"):
        form4562.prepare([sold, {**name, "adjusted_basis_on_disposition": 31000}, cov], 2025, kb.registry)


def test_an_intangible_with_a_basis_increase_is_sold(kb):
    # The trade name (36,000, placed July 2023) took a 1,710 basis increase in April 2024 over 171 months (10 a month).
    # Sold June 10, 2025 for 40,000 with 1,050 of 2025 amortization stated (January-May: 1,000 + 50). Amortization
    # before 2025: 18 months x 200 = 3,600 plus the increase's 9 months x 10 = 90. Cost 36,000 + 1,710 = 37,710;
    # depreciation 3,600 + 90 + 1,050 = 4,740: section 1245 property, gain 40,000 - 32,970 = 7,030.
    a = {"description": "Trade name", "property_class": "197", "cost": 36000, "placed_in_service": "2023-07-01",
         "basis_increases": [{"amount": "1710", "month": "2024-04", "months": 171}],
         "disposed": {"date": "2025-06-10", "gross_sales_price": 40000, "net_investment_income": False,
                      "amortization": 1050, "retained_same_transaction": False}}
    sale = form4562.prepare([a], 2025, kb.registry)["sales"][0]
    assert (sale["cost"], sale["depreciation"], sale["property_type"]) == (Decimal("37710"), Decimal("4740"), "1245")
