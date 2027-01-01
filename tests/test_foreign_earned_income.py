"""Foreign Earned Income Tax Worksheet (TODO 12.15): Form 2555 exclusions on Schedule 1 and the line 16 worksheet.

Expected amounts are worked by hand from the stored Form 1040 instructions (the worksheet and its capital gain
excess footnote), Schedule 1 lines 8d and 24j, and the Tax Computation Worksheets; the foreign-earned-income
benchmark cases carry the same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

T = ["regular_tax", "tax_method", "agi", "taxable_income"]
S = {"filing_status": "single", "files_form_2555": True, "form_2555_line45": 130000}


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, targets)


def trace(r):
    return {e["step"]: e["result"] for e in r.to_dict()["trace"]}


@pytest.mark.parametrize("year,facts,agi,tax", [
    (2025, S | {"wages": 150000}, 20000, "1020"),                                   # 25,067 - 24,047
    (2025, S | {"wages": 150000, "ordinary_dividends": 10000, "qualified_dividends": 10000}, 30000, "2520"),
    (2025, S | {"wages": 140000, "ordinary_dividends": 20000, "qualified_dividends": 20000}, 30000, "2137.50"),
    (2024, S | {"wages": 150000, "form_2555_line45": 126500}, 23500, "2136"),       # 25,538.50 - 23,402.50
    (2026, {"filing_status": "mfj", "wages": 300000, "files_form_2555": True, "form_2555_line45": 200000,
            "form_2555_line50": 10000}, 90000, "13844"),                            # 49,468 - 35,624
])
def test_worksheet(kb, year, facts, agi, tax):
    r = run(kb, year, facts)
    assert r.values["tax_method"] == "Foreign Earned Income Tax Worksheet"
    assert r.values["agi"] == agi
    assert r.values["regular_tax"] == Decimal(tax)


def test_capital_gain_excess(kb):
    # QDCG worksheet line 4 (20,000) exceeds taxable income (14,250) by 5,750: line 2 is cut to 14,250
    t = trace(run(kb, 2025, S | {"wages": 140000, "ordinary_dividends": 20000, "qualified_dividends": 20000}))
    assert (t["fe_cg_excess"], t["fe_qd"], t["fe_ncg"], t["fe_line4"]) == (5750, 14250, 0, 26184.5)


def test_disallowed_deductions_reduce_line_2c(kb):
    t = trace(run(kb, 2025, S | {"wages": 150000, "form_2555_disallowed": 5000}))
    assert (t["fe_line2c"], t["fe_line3"]) == (125000, 129250)


def test_zero_taxable_income(kb):
    r = run(kb, 2024, S | {"wages": 140000, "form_2555_line45": 126500})
    assert r.values["taxable_income"] == 0 and r.values["regular_tax"] == 0


def test_asks_exclusion(kb):
    assert run(kb, 2025, {"filing_status": "single", "wages": 150000, "files_form_2555": True}).missing == [
        "form_2555_line45"]


def test_magi_adds_exclusions_back(kb):
    # Schedule 8812 / Form 8863 / Schedule 1-A modified AGI includes Form 2555 lines 45 and 50
    r = run(kb, 2025, S | {"wages": 150000, "form_2555_line50": 2000}, ["agi", "form_2555_exclusions"])
    assert (r.values["agi"], r.values["form_2555_exclusions"]) == (18000, 132000)


def test_niit_magi_add_back(kb):
    # asked only with net investment income; MAGI 30,000 + 180,000 = 210,000 over 200,000: NIIT on 10,000
    f = S | {"wages": 150000, "ordinary_dividends": 10000, "qualified_dividends": 10000}
    assert run(kb, 2025, f, ["niit"]).missing == ["form_2555_niit_addback"]
    assert run(kb, 2025, f | {"form_2555_niit_addback": 180000}, ["niit"]).values["niit"] == 380
    assert run(kb, 2025, S | {"wages": 150000}, ["niit"]).values["niit"] == 0


def test_eic_needs_no_exclusion(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 9000, "files_form_2555": True}, ["earned_income_credit"])
    assert r.values["earned_income_credit"] == 0 and not r.missing


@pytest.mark.parametrize("extra,needle", [
    ({"files_form_8615": True, "child_unearned_income_8615": 3000, "taxable_interest": 0, "ordinary_dividends": 3000,
      "qualified_dividends_line3a": 3000, "parent_filing_status_8615": "single", "parent_taxable_income_8615": 50000,
      "parent_qualified_dividends_8615": 0, "parent_net_capital_gain_8615": 0}, "line 14 capital gain excess"),
])
def test_abstains(kb, extra, needle):
    # Form 8615 with the worksheet is figured for ordinary income (tests/test_feitw_form_8615.py); with the child's
    # qualified dividends it is refused by name.
    r = run(kb, 2025, S | {"wages": 150000} | extra)
    assert needle in r.abstained["regular_tax"]


def test_amt_foreign_earned_income_tax_worksheet(kb):
    # AMT line 4 = 4,250 + 15,750 = 20,000, under the exemption: no AMT and no question
    assert run(kb, 2025, S | {"wages": 150000}, ["amt"]).values["amt"] == 0
    # TODO 12.12: Instructions for Form 6251 (2025), Foreign Earned Income Tax Worksheet—Line 7. Wages 400,000 less the
    # 130,000 exclusion: taxable income 254,250; AMT line 4 = 254,250 + 15,750 + 300,000 = 570,000; line 6 = 570,000 -
    # 88,100 = 481,900. Worksheet line 3 = 481,900 + 130,000 = 611,900: 28% less 4,782 = 166,550; line 5 = 26% of
    # 130,000 = 33,800; line 7 = 132,750. Regular tax (Foreign Earned Income Tax Worksheet) = 104,034.75 (tax on
    # 384,250) - 24,047 (tax on 130,000) = 79,987.75. AMT 52,762.25.
    r = run(kb, 2025, S | {"wages": 400000, "amt_iso_adjustment": 300000}, ["amt"])
    assert r.values["amt"] == Decimal("52762.25")
    # The same with 1,000 of qualified dividends: Part III (worksheet line 4). Taxable income 255,250. Regular tax: the
    # Foreign Earned Income Tax Worksheet line 3 is 385,250; its QDCG worksheet line 5 is 384,250, line 17 1,000 at
    # 15% = 150 plus tax on 384,250 (104,034.75) = 104,184.75, less 24,047 = 80,137.75. AMT line 4 = 255,250 +
    # 15,750 + 300,000 = 571,000; line 6 482,900; line 12 = worksheet line 3 = 612,900; AMT capital gain excess
    # 1,000 - 482,900 is not above zero, so line 13 is 1,000; line 16 1,000; line 17 611,900: line 18 = 28% less
    # 4,782 = 166,550. Line 20 (the regular QDCG worksheet line 5, as figured inside the Foreign Earned Income Tax
    # Worksheet) 384,250: line 21 0; line 22 1,000; line 30 1,000 at 15% = 150; line 38 166,700; line 39 = 28% of
    # 612,900 less 4,782 = 166,830; line 40 166,700. Worksheet line 6 = 166,700 - 33,800 = 132,900; AMT 52,762.25.
    f = S | {"wages": 400000, "amt_iso_adjustment": 300000, "qualified_dividends": 1000, "ordinary_dividends": 1000}
    r = run(kb, 2025, f, ["amt", "regular_tax"])
    assert (r.values["regular_tax"], trace(r)["amt_line7"], r.values["amt"]) == (
        Decimal("80137.75"), 132900, Decimal("52762.25"))
    # An AMT capital gain excess (modifications 1 and 2): wages 140,000 (10,000 after the exclusion) and 100,000 of
    # qualified dividends: taxable income 94,250. Regular: capital gain excess 100,000 - 94,250 = 5,750; the QDCG
    # worksheet line 4 is 94,250 and line 5 130,000 (224,250 - 94,250): 94,250 at 15% = 14,137.50 + 24,047 =
    # 38,184.50, less 24,047 = 14,137.50. AMT, ISO adjustment 70,000: line 4 180,000, line 6 91,900; line 12
    # 221,900; AMT capital gain excess 100,000 - 91,900 = 8,100, so line 13 is 91,900; line 17 130,000 at 26% =
    # 33,800; line 20 130,000, line 21 0; line 30 91,900 at 15% = 13,785; line 38 47,585; line 39 26% of 221,900 =
    # 57,694. Worksheet line 6 = 47,585 - 33,800 = 13,785, under the regular tax: no AMT.
    f = S | {"wages": 140000, "qualified_dividends": 100000, "ordinary_dividends": 100000, "amt_iso_adjustment": 70000}
    r = run(kb, 2025, f, ["amt", "regular_tax"])
    assert (r.values["regular_tax"], trace(r)["amt_line7"], r.values["amt"]) == (Decimal("14137.50"), 13785, 0)
    r = run(kb, 2025, f | {"amt_gains_refigured": True}, ["amt"])
    assert "Form 2555" in r.abstained["amt"]


def test_pipeline_challenges_pass(kb):
    # line 16 is figured at another rate on purpose: the ordinary-rate challenges do not apply
    from irontax.pipeline import resolve
    d = resolve({"tax_year": 2025, "facts": S | {"wages": 150000}}, kb).to_dict()
    assert d["challenges"] and all(c["ok"] for c in d["challenges"])
