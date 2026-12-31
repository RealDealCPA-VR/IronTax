"""Form 6252: installment sale income per sale, the year-of-sale recapture, and where line 26 goes."""
from decimal import Decimal

import pytest

from irontax import form6252
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def sale(**kw):
    base = {"description": "x", "property_type": "capital", "related_party": False, "date_acquired": "2015-01-01",
            "date_sold": "2025-04-01", "selling_price": 25000, "debt_assumed": 15000, "cost": 19000, "expenses": 1000,
            "payments": 2000}
    base.update(kw)
    return base


def test_pub_537_mortgage_example_lines():
    line = form6252.prepare([sale()], 2025)["rows"][0]["lines"]
    assert (line[13], line[14], line[17], line[18], line[19], line[24]) == (20000, 5000, 0, 10000, Decimal("0.5000"), 1000)


def test_debt_over_basis_is_a_payment_in_the_year_of_sale_only():
    first = form6252.prepare([sale(selling_price=9000, debt_assumed=6000, cost=4400, expenses=600, payments=0)], 2025)
    assert first["rows"][0]["lines"][20] == 1000 and first["facts"]["f6252_schedule_d_long"] == 1000
    later = form6252.prepare([sale(selling_price=9000, debt_assumed=6000, cost=4400, expenses=600, payments=1000,
                                   prior_payments=1000)], 2026)
    assert later["rows"][0]["lines"][20] == 0 and later["facts"]["f6252_schedule_d_long"] == 1000


def test_section_1245_recapture_is_ordinary_in_the_year_of_sale_and_raises_the_basis():
    s = sale(property_type="1245", net_investment_income=False, selling_price=80000, debt_assumed=0, cost=60000,
             expenses=0, depreciation=40000, payments=10000, date_acquired="2021-01-01", date_sold="2025-03-01")
    r = form6252.prepare([s], 2025)
    line = r["rows"][0]["lines"]
    assert (line[12], line[13], line[16], line[18], line[19], line[26]) == (40000, 60000, 20000, 80000, Decimal("0.25"), 2500)
    assert r["facts"]["f4797_ordinary"] == 40000 and r["facts"]["f4797_section_1231"] == 2500
    assert r["facts"]["f8960_line5b"] == -42500
    later = form6252.prepare([{**s, "date_sold": "2025-03-01", "prior_payments": 10000}], 2026)
    assert later["facts"]["f4797_ordinary"] == 0  # the recapture is not reported again


def test_unrecaptured_1250_gain_is_reported_first():
    s = sale(property_type="1250", macrs_real_property=True, net_investment_income=True, selling_price=300000,
             debt_assumed=0, cost=200000, expenses=0, depreciation=60000, date_sold="2023-07-01", payments=50000,
             pledged=False, section_453a_interest=False)
    first = form6252.prepare([{**s, "date_sold": "2025-07-01"}], 2025)
    assert first["facts"]["f6252_unrecaptured_1250"] == Decimal("26665.0000")  # all of line 26 (60,000 not yet used)
    later = form6252.prepare([{**s, "prior_payments": 100000}], 2025)
    assert later["facts"]["f6252_unrecaptured_1250"] == Decimal("6670.0000")    # 60,000 - 53,330 left
    done = form6252.prepare([{**s, "prior_payments": 200000}], 2025)
    assert done["facts"]["f6252_unrecaptured_1250"] == 0


def test_placement_by_property_and_holding_period():
    r = form6252.prepare([sale(date_acquired="2024-12-01"),
                          sale(property_type="nondepreciable", net_investment_income=True, date_acquired="2025-01-02",
                               date_sold="2025-06-01")], 2025)
    assert [x["to"] for x in r["rows"]] == ["Schedule D line 4", "Form 4797 line 10"]
    assert r["facts"]["f6252_schedule_d_short"] == 1000 and r["facts"]["f4797_ordinary"] == 1000


@pytest.mark.parametrize("bad, message", [
    ({"related_party": True}, "related party"),
    ({"related_party": None}, "related party"),
    ({"property_type": "stock"}, "property_type"),
    ({"selling_price": 19000, "debt_assumed": 0}, "zero or less"),
    ({"date_sold": "2026-01-01"}, "after 2025"),
    ({"prior_payments": 500}, "year of sale"),
    ({"depreciation": 10}, "no depreciation"),
    ({"property_type": "1250", "net_investment_income": True}, "macrs_real_property"),
    ({"property_type": "1245"}, "net_investment_income"),
    ({"property_type": "1245", "net_investment_income": True, "excluded_home_gain": 5}, "main home"),
    ({"reduced_selling_price": True}, "reduced selling price"),
    ({"reduced_selling_price": {"selling_price": 20000, "year": 2025, "prior_income": 0, "future_installments": 1}},
     "after the year of sale"),
    ({"payments": 20000}, "contract price"),
    ({"selling_price": 250000, "debt_assumed": 0}, "pledged"),
    ({"selling_price": 250000, "debt_assumed": 0, "pledged": True, "section_453a_interest": False}, "pledge_proceeds"),
    ({"selling_price": 250000, "debt_assumed": 0, "pledged": False, "section_453a_interest": True}, "453a"),
])
def test_unsupported_or_incomplete_sales_are_refused(bad, message):
    with pytest.raises(ValueError, match=message):
        form6252.prepare([sale(**bad)], 2025)


def test_section_453a_test_counts_this_years_obligations():
    big = sale(selling_price=6000000, debt_assumed=0, cost=1000000, expenses=0, payments=500000, pledged=False,
               section_453a_interest=False)
    with pytest.raises(ValueError, match="more than \\$5 million"):
        form6252.prepare([big], 2025)
    assert form6252.prepare([{**big, "payments": 1000000}], 2025)["facts"]["f6252_schedule_d_long"] > 0


def test_pipeline_combines_forms_4797_and_6252(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 40000},
                  "property_sales": [{"description": "lot", "property_type": "nondepreciable", "date_acquired": "2010-01-01",
                                      "date_sold": "2025-02-01", "gross_sales_price": 15000, "cost": 10000,
                                      "net_investment_income": True}],
                  "installment_sales": [sale(), sale(date_acquired="2025-01-01", date_sold="2025-09-01")]}, kb)
    f = wp.facts["provided"]
    assert Decimal(str(f["schedule_d_line11"]["value"])) == 5000 + 1000   # Form 4797 line 9 and Form 6252 long term
    assert Decimal(str(f["schedule_d_line4"]["value"])) == 1000           # Form 6252 short term
    assert {c.name: c.value for c in wp.conclusions}["total_income"] == 47000


def test_pub_537_selling_price_reduced_example():
    land = {"description": "land", "property_type": "capital", "related_party": False, "date_acquired": "2010-05-01",
            "date_sold": "2023-06-01", "selling_price": 100000, "cost": 40000, "prior_payments": 40000, "payments": 15000,
            "reduced_selling_price": {"selling_price": 85000, "year": 2025, "prior_income": 24000,
                                      "future_installments": 45000}}
    prepared = form6252.prepare([land], 2025)
    row = prepared["rows"][0]
    assert row["worksheet_b"][8] == 21000 and row["lines"][24] == Decimal("7000.00")   # 46.67% of $15,000
    assert prepared["facts"]["f6252_schedule_d_long"] == Decimal("7000.00")
    later = dict(land, prior_payments=55000)                                    # 2026 is not stored; 2025 again
    with pytest.raises(ValueError, match="future_installments should be"):
        form6252.prepare([later], 2025)
    with pytest.raises(ValueError, match="not stored"):
        form6252.prepare([dict(land, reduced_selling_price=dict(land["reduced_selling_price"], year=2026))], 2026)
    carried, finished = form6252.next_year([dict(land, prior_payments=70000)],
                                           form6252.prepare([dict(land, prior_payments=70000, reduced_selling_price=dict(
                                               land["reduced_selling_price"], year=2024))], 2025))
    assert finished and not carried                                             # 85,000 received: the note is paid


def test_line_25_recapture_is_capped_at_line_24_and_carried():
    farm = sale(property_type="nondepreciable", net_investment_income=False, selling_price=120000, debt_assumed=0,
                cost=40000, expenses=0, payments=30000, line_25_recapture=8000)
    prepared = form6252.prepare([farm], 2025)
    line = prepared["rows"][0]["lines"]
    assert (line[24], line[25], line[26]) == (Decimal("20001.0000"), 8000, Decimal("12001.0000"))
    assert prepared["facts"]["f4797_ordinary"] == 8000 and prepared["facts"]["f4797_section_1231"] == line[26]
    big = form6252.prepare([dict(farm, line_25_recapture=25000)], 2025)
    assert big["rows"][0]["lines"][25] == line[24] and big["rows"][0]["lines"][26] == 0
    carried, _ = form6252.next_year([dict(farm, line_25_recapture=25000)], big)
    assert carried[0]["line_25_recapture"] == Decimal("4999.0000")          # the excess waits for next year
    with pytest.raises(ValueError, match="line 25 recapture with a related party"):
        form6252.prepare([dict(farm, property_type="1250", macrs_real_property=True, depreciation=1000)], 2025)


CONTINGENT = {"stated_maximum": True, "adequate_stated_interest": True, "maximum_reduced": False}


@pytest.mark.parametrize("facts, gain", [
    # Temporary Regulations section 15a.453-1(c)(2)(i), Example (1): stock sold for 100,000 at closing plus 5% of net
    # profits for nine years, at most 2,000,000; basis with selling expenses 200,000; gross profit ratio 9/10, so
    # 90,000 of the 100,000 received in the year of sale is gain.
    ({"property_type": "capital", "selling_price": 2000000, "cost": 200000}, 90000),
    # Example (2): Blackacre, a 100,000 mortgage assumed, at most 2,100,000; basis with selling expenses 300,000;
    # contract price 2,000,000, gross profit 1,800,000, ratio 9/10: 90,000 of the 100,000 cash is gain.
    ({"property_type": "nondepreciable", "net_investment_income": True, "selling_price": 2100000,
      "debt_assumed": 100000, "cost": 300000}, 90000),
])
def test_contingent_payment_sale_with_a_stated_maximum(facts, gain):
    s = {"description": "contingent sale", "date_acquired": "2010-01-01", "date_sold": "2025-01-15",
         "related_party": False, "payments": 100000, "pledged": False, "section_453a_interest": False,
         "contingent_payments": CONTINGENT, **facts}
    line = form6252.prepare([s], 2025)["rows"][0]["lines"]
    assert (line[19], line[24]) == (Decimal("0.9"), gain)


@pytest.mark.parametrize("contingent, message", [
    ({**CONTINGENT, "stated_maximum": False}, "fixed_period_years"),
    ({**CONTINGENT, "maximum_reduced": True}, "reduced_maximum and prior_income"),
    ({**CONTINGENT, "adequate_stated_interest": False}, "test rate"),
    (True, "contingent_payments is"),
])
def test_other_contingent_payment_sales_are_refused(contingent, message):
    s = {"description": "x", "property_type": "capital", "date_acquired": "2010-01-01", "date_sold": "2025-01-15",
         "related_party": False, "selling_price": 100000, "cost": 10000, "contingent_payments": contingent}
    with pytest.raises(ValueError, match=message):
        form6252.prepare([s], 2025)


def _reduced(year, payment, prior_payments, reduced_maximum, prior_income, **kw):
    return {"description": "X stock", "property_type": "capital", "date_acquired": "1975-01-01",
            "date_sold": "2023-07-01", "related_party": False, "selling_price": 60000000, "cost": 20000000,
            "payments": payment, "prior_payments": prior_payments, "pledged": False, "section_453a_interest": False,
            "contingent_payments": {**CONTINGENT, "maximum_reduced": True, "reduced_maximum": reduced_maximum,
                                    "prior_income": prior_income}, **kw}


@pytest.mark.parametrize("year, payment, prior_payments, reduced_maximum, prior_income, ratio, gain", [
    # Temporary Regulations section 15a.453-1(c)(2)(iii), Example (2): stock with a basis of 20,000,000 sold for at
    # most 60,000,000; 3,000,000 received in the year of sale, 2,000,000 of it gain. (ii) The maximum is recomputed to
    # 50,957,700: adjusted selling price 47,957,700 (less the 3,000,000), adjusted gross profit 28,957,700 (30,957,700
    # less the 2,000,000), 60.38175%, so 3,622,905 of the 6,000,000 received is gain. (iii) Recomputed to 47,822,020:
    # 38,822,020 and 22,199,115 (less 9,000,000 and 5,622,905), 57.18176%, so 4,704,343 of the 8,227,000 principal.
    # (In the example the reductions are section 483 interest; here the same arithmetic follows a reduced maximum.)
    (2024, 6000000, 3000000, 50957700, 2000000, "0.6038175", 3622905),
    (2025, 8227000, 9000000, 47822020, 5622905, "0.5718176", 4704343),
])
def test_reduced_stated_maximum_recomputes_the_gross_profit_ratio(year, payment, prior_payments, reduced_maximum,
                                                                    prior_income, ratio, gain):
    prepared = form6252.prepare([_reduced(year, payment, prior_payments, reduced_maximum, prior_income)], year)
    line = prepared["rows"][0]["lines"]
    assert line[19] == Decimal(ratio) and round(line[24]) == gain
    assert round(prepared["facts"]["f6252_schedule_d_long"]) == gain


def test_reduced_stated_maximum_carries_the_gain_reported():
    s = _reduced(2024, 6000000, 3000000, 50957700, 2000000)
    carried, finished = form6252.next_year([s], form6252.prepare([s], 2024))
    assert not finished and carried[0]["prior_payments"] == 9000000
    assert round(carried[0]["contingent_payments"]["prior_income"]) == 5622905


@pytest.mark.parametrize("kw, message", [
    ({"reduced_maximum": 20000000, "prior_income": 2000000}, "loss"),             # nothing left to gain
    ({"reduced_maximum": 70000000, "prior_income": 2000000}, "less than selling_price"),
    ({"date_sold": "2024-07-01", "prior_payments": 0}, "year of sale"),
    ({"debt_assumed": 1000}, "capital or nondepreciable property without debt"),
])
def test_reduced_stated_maximum_refusals(kw, message):
    s = _reduced(2024, 6000000, 3000000, 50957700, 2000000)
    s["contingent_payments"] = {**s["contingent_payments"], **{k: v for k, v in kw.items()
                                                               if k in ("reduced_maximum", "prior_income")}}
    s.update({k: v for k, v in kw.items() if k not in ("reduced_maximum", "prior_income")})
    with pytest.raises(ValueError, match=message):
        form6252.prepare([s], 2024)


def _no_max(year, payment, recovered, period=5, cost=5000000, **kw):
    return {"description": "Blackacre", "property_type": "capital", "date_acquired": "2010-01-01",
            "date_sold": "2025-03-01", "related_party": False, "cost": cost, "payments": payment,
            "prior_payments": 0 if year == 2025 else 1, **kw,
            "contingent_payments": {"stated_maximum": False, "fixed_period_years": period,
                                    "basis_recovered": recovered}}


@pytest.mark.parametrize("year, payment, recovered, gain", [
    # Temporary Regulations section 15a.453-1(c)(3)(ii), Example (1): 10% of gross yield for 5 years, basis $5 million
    # recovered 1,000,000 a year: year 1 gain 300,000, year 5 1,100,000.
    (2025, 1300000, 0, 300000),
    (2029, 2100000, 4000000, 1100000),
    # Example (2): year 1 pays only 900,000; the unrecovered 100,000 is carried to year 2: 1,100,000 recovered, gain
    # 400,000.
    (2025, 900000, 0, 0),
    (2026, 1500000, 900000, 400000),
])
def test_contingent_payment_sale_over_a_fixed_period(year, payment, recovered, gain):
    row = form6252.prepare([_no_max(year, payment, recovered)], year)["rows"][0]
    assert row["lines"][24] == gain and row["to"] == "Schedule D line 11"


def test_contingent_payment_sale_with_no_fixed_period_recovers_basis_over_15_years():
    # Hand-worked from 15a.453-1(c)(4): basis 150,000, 10,000 a year; year 1 pays 4,000 (no gain, 6,000 unrecovered),
    # so year 2 recovers (150,000 - 4,000) / 14 = 10,428.57 and a payment of 20,000 gives 9,571.43 of gain.
    one = form6252.prepare([_no_max(2025, 4000, 0, period=None, cost=150000)], 2025)
    assert one["rows"][0]["lines"][24] == 0
    carried, done = form6252.next_year([_no_max(2025, 4000, 0, period=None, cost=150000)], one)
    assert carried[0]["contingent_payments"]["basis_recovered"] == 4000 and carried[0]["prior_payments"] == 4000
    two = form6252.prepare([{**carried[0], "payments": 20000}], 2026)["rows"][0]
    assert two["lines"][24] == Decimal("9571.43")


def test_fixed_period_ends_and_refusals():
    s = _no_max(2029, 2100000, 4000000)
    _, done = form6252.next_year([s], form6252.prepare([s], 2029))
    assert done[0]["reason"] == "fixed payment period ended"
    with pytest.raises(ValueError, match="loss in the final payment year"):
        form6252.prepare([_no_max(2029, 500000, 4000000)], 2029)
    with pytest.raises(ValueError, match="after the 5-year fixed period"):
        form6252.prepare([_no_max(2030, 500000, 5000000)], 2030)
    with pytest.raises(ValueError, match="no selling_price"):
        form6252.prepare([_no_max(2025, 1, 0, selling_price=10)], 2025)
