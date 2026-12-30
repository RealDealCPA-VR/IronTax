"""An installment sale of a main home with a home office inside the dwelling unit (TODO 13.30): Pub. 523, Property
Used Partly for Business or Rental ("you can't exclude the portion of gain equal to any section 1250(b)(3)
depreciation adjustments allowed or allowable after May 6, 1997"; "You may be able to report any nonexcludable gain on
an installment basis"), and the Instructions for Schedule D, Unrecaptured Section 1250 Gain Worksheet line 12,
Installment sales ("the amount of capital gain on each installment payment is treated as unrecaptured section 1250
gain until the total unrecaptured section 1250 gain ... has been used in full").

Hand-worked: cost 200,000, depreciation 10,000 (straight-line), selling price 520,000, expenses 20,000. Form 6252
line 13 = 190,000 + 20,000 = 210,000; line 14 = 310,000; at most 300,000 (line 14 less the depreciation) could be
excluded, the single limit is 250,000: line 15 250,000, line 16 60,000, line 19 60,000 / 520,000 = 0.1154.
2025: 52,000 received: line 24 = 6,000.80, all unrecaptured section 1250 gain (worksheet line 12).
2026: 52,000 more: 6,000.80, of which 10,000 - 6,000.80 = 3,999.20 is unrecaptured section 1250 gain."""
from decimal import Decimal

import pytest

from irontax import form6252
from irontax.pipeline import resolve

SALE = {"description": "Main home with a home office", "property_type": "capital", "date_acquired": "2015-03-01",
        "date_sold": "2025-02-01", "related_party": False, "selling_price": 520000, "cost": 200000,
        "depreciation": 10000, "expenses": 20000, "excluded_home_gain": 250000, "home_office_within_dwelling": True,
        "macrs_real_property": True, "payments": 52000, "pledged": False, "section_453a_interest": False}


def test_the_depreciation_is_reported_first_as_unrecaptured_gain():
    out = form6252.prepare([SALE], 2025)
    row = out["rows"][0]
    assert (row["lines"][16], row["lines"][19], row["lines"][24]) == (60000, Decimal("0.1154"), Decimal("6000.80"))
    assert row["to"] == "Schedule D line 11" and row["unrecaptured_1250"] == Decimal("6000.80")
    assert out["facts"]["unrecaptured_1250_other"] == Decimal("6000.80")
    # Next year: 52,000 more; the gain reported in 2025 has used 6,000.80 of the 10,000.
    nxt, done = form6252.next_year([SALE], out)
    assert not done and nxt[0]["prior_payments"] == 52000
    out = form6252.prepare([{**nxt[0], "payments": 52000}], 2026)
    assert out["rows"][0]["lines"][24] == Decimal("6000.80")
    assert out["facts"]["unrecaptured_1250_other"] == Decimal("3999.20")


def test_the_return():
    # Single, wages 60,000: taxable income 60,000 + 6,000.80 - 15,750 = 50,250.80. Schedule D Tax Worksheet: line 19
    # (Schedule D) 6,000.80 is all of the gain; lines 36-39 leave none at 25% (line 38 6,000.80), so line 21 is all
    # of taxable income at ordinary rates: Tax Table 50,250-50,300 = 1,192.50 + 4,386 + 22% x 1,800 = 5,974.50,
    # 5,975.
    c = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "taxpayer_valid_ssn": True},
         "installment_sales": [SALE]}
    v = resolve(c).calculation["values"]
    assert (v["schedule_d_line16"], v["taxable_income"], v["regular_tax"]) == (6000.8, 50250.8, 5975)


@pytest.mark.parametrize("change, words", [
    ({"excluded_home_gain": 300001}, "can't be excluded"),
    ({"home_office_within_dwelling": False}, "has no depreciation"),
    ({"macrs_real_property": False}, "straight-line"),
    ({"property_type": "1250", "net_investment_income": True}, "home_office_within_dwelling is for a main home"),
])
def test_refusals(change, words):
    with pytest.raises(ValueError, match=words):
        form6252.prepare([{**SALE, **change}], 2025)
