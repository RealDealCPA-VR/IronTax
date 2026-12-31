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
    ({"files_form_8615": True, "child_unearned_income_8615": 1000}, "Form 8615"),
])
def test_abstains(kb, extra, needle):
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
    # With qualified dividends Part III needs the Form 2555 modifications, which are refused by name.
    r = run(kb, 2025, S | {"wages": 400000, "amt_iso_adjustment": 300000, "qualified_dividends": 1000,
                           "ordinary_dividends": 1000}, ["amt"])
    assert "Form 2555" in r.abstained["amt"]


def test_pipeline_challenges_pass(kb):
    # line 16 is figured at another rate on purpose: the ordinary-rate challenges do not apply
    from irontax.pipeline import resolve
    d = resolve({"tax_year": 2025, "facts": S | {"wages": 150000}}, kb).to_dict()
    assert d["challenges"] and all(c["ok"] for c in d["challenges"])
