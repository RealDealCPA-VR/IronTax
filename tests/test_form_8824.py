"""Form 8824: like-kind exchanges of real property, lines 15-25, recapture and where line 22 goes."""
from decimal import Decimal

import pytest

from irontax import form8824
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def ex(**kw):
    base = {"description": "x", "real_property": True, "property_use": "business", "related_party": False,
            "net_investment_income": True, "date_acquired": "2015-01-01", "date_transferred": "2025-03-01",
            "date_identified": "2025-03-20", "date_received": "2025-05-01", "depreciation": 0,
            "adjusted_basis": 100000, "like_kind_received_fmv": 250000, "cash_received": 40000,
            "liabilities_relieved": 80000, "liabilities_assumed": 150000}
    base.update(kw)
    return base


def lines(**kw):
    return form8824.prepare([ex(**kw)], 2025)["rows"][0]["lines"]


def test_instructions_example_taylor_and_finley():
    t = lines()
    assert (t[15], t[16], t[17], t[18], t[19], t[20]) == (40000, 250000, 290000, 170000, 120000, 40000)
    f = lines(adjusted_basis=175000, like_kind_received_fmv=220000, cash_received=0, liabilities_relieved=150000,
              liabilities_assumed=80000, cash_paid=40000)
    assert (f[15], f[17], f[18], f[19], f[20]) == (30000, 250000, 175000, 75000, 30000)


def test_section_1245_real_property_recapture():
    t = lines(section_1245_depreciation=35000)
    assert (t[21], t[22], t[23], t[24], t[25]) == (35000, 5000, 40000, 80000, 170000)
    t = lines(section_1245_depreciation=50000)
    assert (t[21], t[22], t[23], t[24]) == (50000, 0, 50000, 70000)


def test_exchange_expenses_reduce_line_15_first_and_a_loss_is_deferred():
    t = lines(property_use="investment", net_investment_income=None, cash_received=2000, liabilities_relieved=0,
              liabilities_assumed=0, exchange_expenses=3000, adjusted_basis=60000, like_kind_received_fmv=90000)
    assert (t[15], t[18], t[19], t[20]) == (0, 61000, 29000, 0)
    t = lines(adjusted_basis=400000, cash_received=0, liabilities_relieved=0, liabilities_assumed=0)
    assert (t[19], t[20], t[23], t[24], t[25]) == (-150000, 0, 0, -150000, 400000)


def test_placement_and_form_8960():
    r = form8824.prepare([ex(net_investment_income=False),
                          ex(date_acquired="2024-12-01", net_investment_income=True),
                          ex(property_use="investment", net_investment_income=None)], 2025)
    assert [x["to"] for x in r["rows"]] == ["Form 4797 line 5", "Form 4797 line 16", "Schedule D line 11"]
    assert r["facts"]["f4797_section_1231"] == 40000 and r["facts"]["f4797_ordinary"] == 40000
    assert r["facts"]["f8824_schedule_d_long"] == 40000 and r["facts"]["f8960_line5b"] == -40000
    assert form8824.prepare([ex(date_acquired="2025-06-01", date_transferred="2026-03-01", date_identified="2026-03-05",
                                date_received="2026-04-01")], 2026)["rows"][0]["to"] == "Form 4797 line 17"


def test_unrecaptured_1250_gain_follows_section_1_h_6():
    r = form8824.prepare([ex(adjusted_basis=150000, depreciation=50000, like_kind_received_fmv=270000,
                             received_section_1250_fmv=200000, cash_received=30000, liabilities_relieved=0,
                             liabilities_assumed=0)], 2025)
    assert r["facts"]["f8824_unrecaptured_1250"] == 30000
    r = form8824.prepare([ex(adjusted_basis=150000, depreciation=10000, like_kind_received_fmv=270000,
                             received_section_1250_fmv=200000, cash_received=30000, liabilities_relieved=0,
                             liabilities_assumed=0)], 2025)
    assert r["facts"]["f8824_unrecaptured_1250"] == 10000   # no more than the depreciation


@pytest.mark.parametrize("bad, message", [
    ({"real_property": False}, "real property"),
    ({"property_use": "personal"}, "property_use"),
    ({"related_party": True}, "related party"),
    ({"date_identified": "2025-04-20"}, "45 days"),
    ({"date_received": "2025-09-01"}, "180"),
    ({"date_transferred": "2024-12-01"}, "not 2025"),
    ({"multi_asset": True}, "multi asset"),
    ({"partly_home": True}, "partly home"),
    ({"section_121_exclusion": 500000}, "not more than the realized gain"),
    ({"section_121_exclusion": 1000, "related_party": True, "related_disposition": False}, "section 121 exclusion with"),
    ({"other_property_given": True}, "other_property_given keys"),
    ({"additional_depreciation": 5}, "from 0 to the depreciation"),
    ({"depreciation": 20000, "additional_depreciation": 5000}, "received_section_1250_fmv"),
    ({"depreciation": 20000, "additional_depreciation": 5000, "section_1245_depreciation": 100}, "additional depreciation with"),
    ({"net_investment_income": "yes"}, "net_investment_income"),
    ({"property_use": "investment", "depreciation": 5}, "business property"),
    ({"depreciation": 20000}, "received_section_1250_fmv"),
    ({"adjusted_basis": "abc"}, "not an amount"),
])
def test_unsupported_or_incomplete_exchanges_are_refused(bad, message):
    with pytest.raises(ValueError, match=message):
        form8824.prepare([ex(**bad)], 2025)


def test_business_exchange_needs_its_depreciation():
    x = ex()
    del x["depreciation"]
    with pytest.raises(ValueError, match="give depreciation"):
        form8824.prepare([x], 2025)


def test_pipeline_sends_line_22_through_form_4797(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
                  "like_kind_exchanges": [ex(section_1245_depreciation=35000)]}, kb)
    f = wp.facts["provided"]
    assert Decimal(str(f["schedule_d_line11"]["value"])) == 5000
    assert Decimal(str(f["form_4797_other_gains"]["value"])) == 35000
    assert {c.name: c.value for c in wp.conclusions}["total_income"] == 90000


def test_former_home_exchanged_with_a_section_121_exclusion():
    home = dict(property_use="investment", adjusted_basis=200000, like_kind_received_fmv=400000, cash_received=300000,
                liabilities_relieved=0, liabilities_assumed=0, section_121_exclusion=250000)
    line = lines(**home)
    assert (line[15], line[19], line[20], line[22], line[24], line[25]) == (300000, 500000, 50000, 50000, 450000, 200000)
    assert lines(**dict(home, cash_received=50000, like_kind_received_fmv=650000))[20] == 0   # boot under the exclusion
    with pytest.raises(ValueError, match="depreciation and recognized gain"):
        lines(**dict(home, property_use="business", depreciation=10000, net_investment_income=False))


def test_additional_depreciation_follows_the_section_1250_rule_on_line_21():
    bldg = dict(net_investment_income=False, adjusted_basis=100000, depreciation=100000, additional_depreciation=30000,
                like_kind_received_fmv=250000, received_section_1250_fmv=150000, cash_received=50000,
                liabilities_relieved=0, liabilities_assumed=0)
    row = form8824.prepare([ex(**bldg)], 2025)["rows"][0]
    line = row["lines"]
    assert (line[19], line[20], line[21], line[22], line[25]) == (200000, 50000, 30000, 20000, 100000)
    assert row["unrecaptured_1250"] == 20000 and row["additional_depreciation_carried"] == 0
    small = form8824.prepare([ex(**dict(bldg, cash_received=10000, like_kind_received_fmv=290000))], 2025)["rows"][0]
    assert small["lines"][21] == 10000 and small["lines"][22] == 0          # limited by line 20 (the boot)
    assert small["additional_depreciation_carried"] == 20000


def _note_exchange(**kw):
    x = {"description": "Real property", "real_property": True, "property_use": "investment", "related_party": False,
         "date_acquired": "2015-01-01", "date_transferred": "2025-03-01", "date_identified": "2025-03-20",
         "date_received": "2025-05-01", "adjusted_basis": 400000, "like_kind_received_fmv": 200000,
         "installment_note": {"face": 800000, "payments": 0, "pledged": False, "section_453a_interest": False}}
    x.update(kw)
    return x


def test_installment_note_publication_537_example():
    # Pub. 537 (2025), Like-Kind Exchange: real property with an installment sale basis of 400,000 traded for like-kind
    # property worth 200,000 and an 800,000 note (100,000 due in 2026, 700,000 in 2027). Selling price 1,000,000,
    # gross profit 600,000, contract price 800,000, gross profit percentage 75%; no gain in 2025, 75,000 in 2026 and
    # 525,000 in 2027.
    from irontax import form6252
    r = form8824.prepare([_note_exchange()], 2025)
    line = r["rows"][0]["lines"]
    assert (line[15], line[19], line[20], line[24], line[25]) == (800000, 600000, 600000, 0, 200000)
    assert r["rows"][0]["to"] == "Form 6252" and r["facts"]["f8824_schedule_d_long"] == 0
    sales = r["installment_sales"]
    six = form6252.prepare(sales, 2025)["rows"][0]["lines"]
    assert (six[5], six[16], six[18], six[19], six[24]) == (1000000, 600000, 800000, Decimal("0.75"), 0)
    carried, _ = form6252.next_year(sales, form6252.prepare(sales, 2025))
    assert form6252.prepare([{**carried[0], "payments": 100000}], 2026)["rows"][0]["lines"][24] == 75000
    assert form6252.prepare([{**carried[0], "payments": 700000, "prior_payments": 100000}], 2026
                            )["rows"][0]["lines"][24] == 525000   # the 2027 payment, figured with the 2026 form


def test_installment_note_with_postponed_gain(kb):
    # Basis 500,000 for like-kind property worth 600,000 and a 200,000 note: realized 300,000, recognized (line 20)
    # 200,000, postponed (line 24) 100,000. Form 6252: selling price 800,000, gross profit 300,000 - 100,000 = 200,000,
    # contract price 800,000 - 600,000 = 200,000, so 100%: the 50,000 of principal received in 2025 is all gain.
    x = _note_exchange(adjusted_basis=500000, like_kind_received_fmv=600000,
                       installment_note={"face": 200000, "payments": 50000, "pledged": False,
                                         "section_453a_interest": False})
    r = form8824.prepare([x], 2025)
    assert (r["rows"][0]["lines"][20], r["rows"][0]["lines"][24], r["rows"][0]["lines"][25]) == (200000, 100000, 500000)
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000}, "like_kind_exchanges": [x]}, kb)
    v = {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}
    assert v["agi"] == 100000, wp.calculation["missing_facts"]


@pytest.mark.parametrize("bad, message", [
    ({"installment_note": {"face": 1000, "rate": 5}}, "installment_note is"),
    ({"installment_note": {"face": 0}}, "more than 0"),
    ({"installment_note": {"face": 1000}, "property_use": "business", "net_investment_income": True,
      "depreciation": 5000}, "installment note with"),
])
def test_installment_note_refusals(bad, message):
    with pytest.raises(ValueError, match=message):
        form8824.prepare([_note_exchange(**bad)], 2025)
