"""Kiddie tax (TODO 12.14): Form 8615 for 2024-2026, with qualified dividends and net capital gain.

Expected amounts are worked by hand from the stored Form 8615 and its instructions (irs-f8615-*, irs-i8615-*),
the Tax Tables, the Tax Computation Worksheets and the QDCG worksheet thresholds; the kiddie-tax benchmark cases carry the same derivations.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate

T = ["regular_tax", "tax_method"]
P0 = {"parent_qualified_dividends_8615": 0, "parent_net_capital_gain_8615": 0}
P = {"parent_filing_status_8615": "mfj", "parent_taxable_income_8615": 150000} | P0


def kid(interest, **extra):
    return {"filing_status": "single", "can_be_claimed_as_dependent": True, "taxable_interest": interest,
            "files_form_8615": True, "child_unearned_income_8615": interest} | extra


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, targets)


def trace(r):
    return {e["step"]: e["result"] for e in r.to_dict()["trace"]}


@pytest.mark.parametrize("year,facts,tax", [
    (2025, kid(10000) | P, "1742"),                                                    # 1,606 + 136
    (2025, kid(10000) | P | {"other_children_net_unearned_8615": 5000, "other_children_qd_8615": 0,
                               "other_children_ncg_8615": 0}, "1740.66"),   # 2,706 x 0.593 + 136
    (2024, kid(6000) | {"parent_filing_status_8615": "single", "parent_taxable_income_8615": 40000,
                        } | P0, "539"),                    # 4,979 - 4,571 + 131
    (2026, kid(20000) | {"parent_filing_status_8615": "hoh", "parent_taxable_income_8615": 300000,
                         } | P0, "6191"),                  # 6,055 + 136
])
def test_form_8615(kb, year, facts, tax):
    r = run(kb, year, facts)
    assert r.values["tax_method"] == "Form 8615"
    assert r.values["regular_tax"] == Decimal(tax)


def test_lines(kb):
    t = trace(run(kb, 2025, kid(10000) | P))
    assert (t["f8615_line3"], t["f8615_line5"], t["f8615_line8"]) == (7300, 7300, 157300)
    assert (t["f8615_line9"], t["f8615_line10"], t["f8615_line13"], t["f8615_line15"]) == (24434, 22828, 1606, 136)


def test_qualifying_surviving_spouse_parent_uses_joint_rates(kb):
    a = run(kb, 2025, kid(10000) | P).values["regular_tax"]
    b = run(kb, 2025, kid(10000) | P | {"parent_filing_status_8615": "qss"}).values["regular_tax"]
    assert a == b


def test_line_17_when_larger(kb):
    # parent with no taxable income (10% rate); the child also has 52,700 of wages: taxable income
    # 52,700 + 10,000 - 15,750 = 46,950. Line 13 = Tax Table on 7,300 = 733; line 15 = Tax Table on 39,650 =
    # 4,523; line 16 = 5,256 is below line 17 = Tax Table on 46,950 = 5,399, so line 18 takes line 17
    f = kid(10000, wages=52700) | P | {"parent_taxable_income_8615": 0, "parent_filing_status_8615": "single"}
    r = run(kb, 2025, f)
    t = trace(r)
    assert (t["f8615_line13"], t["f8615_line15"]) == (733, 4523)
    assert r.values["regular_tax"] == 5399


def test_itemizing_child_line_2(kb):
    # 2025: line 2 = larger of 1,350 + directly connected deductions or 2,700
    f = kid(10000) | P | {"deduction_method": "itemize", "itemized_deductions": 2000,
                          "directly_connected_itemized_8615": 1500}
    assert trace(run(kb, 2025, f))["f8615_line3"] == 10000 - 2850
    f["directly_connected_itemized_8615"] = 300
    assert trace(run(kb, 2025, f))["f8615_line3"] == 10000 - 2700


def test_unearned_income_under_threshold_is_taxed_normally(kb):
    r = run(kb, 2025, kid(2500))
    assert r.values["tax_method"] == "Tax Table" and not r.missing


def test_asks_parent_facts_at_once(kb):
    r = run(kb, 2025, kid(10000))
    assert set(r.missing) == {"parent_filing_status_8615", "parent_taxable_income_8615",
                              "parent_qualified_dividends_8615", "parent_net_capital_gain_8615"}


def test_asks_unearned_income(kb):
    r = run(kb, 2025, {"filing_status": "single", "taxable_interest": 10000, "files_form_8615": True})
    assert r.missing == ["child_unearned_income_8615"]


@pytest.mark.parametrize("extra,needle", [
    ({"parent_special_tax_8615": True}, "Schedule J"),
    ({"ordinary_dividends": 1000, "qualified_dividends": 1000, "child_unearned_income_8615": 11000,
      "deduction_method": "itemize", "itemized_deductions": 2000}, "standard deduction"),
])
def test_abstains(kb, extra, needle):
    r = run(kb, 2025, kid(10000) | P | extra)
    assert needle in r.abstained["regular_tax"]


QD = {"ordinary_dividends": 10000, "qualified_dividends": 10000}


def test_qualified_dividends_line_5_worksheet_1(kb):
    # line 5 = line 3 = 7,300: Line 5 Worksheet #1 puts 10,000 - 2,700 = 7,300 of qualified dividends on line 5
    r = run(kb, 2025, kid(0, **QD) | {"child_unearned_income_8615": 10000} | P)
    t = trace(r)
    assert (t["f8615_qd5"], t["f8615_line9"], t["f8615_line10"], t["f8615_line15"]) == (7300, 23923, 22828, 0)
    assert r.values["regular_tax"] == 1095


def test_line_5_worksheet_3(kb):
    # not a dependent: standard deduction 15,750 on AGI 22,000 leaves 6,250, less than line 3 (9,300)
    f = {"filing_status": "single", "wages": 10000, "files_form_8615": True, "child_unearned_income_8615": 12000,
         "ordinary_dividends": 12000, "qualified_dividends": 12000, "parent_filing_status_8615": "single",
         "parent_taxable_income_8615": 60000} | P0
    r = run(kb, 2025, f)
    t = trace(r)
    assert (t["f8615_ws_alloc"], t["f8615_qd5"], t["f8615_line9"]) == (8583.75, 3416.25, 9248.44)
    assert r.values["regular_tax"] == Decimal("1128.44")


def test_parent_qualified_dividends_line_10(kb):
    # parent's own 20,000 of qualified dividends: line 10 = QDCG worksheet on 150,000 = 3,000 + 18,428
    r = run(kb, 2025, kid(0, **QD) | {"child_unearned_income_8615": 10000} | P
            | {"parent_qualified_dividends_8615": 20000})
    t = trace(r)
    assert (t["f8615_line9"], t["f8615_line10"]) == (22523, 21428)
    assert r.values["regular_tax"] == 1095


def test_line_15_uses_the_worksheet(kb):
    # child with 6,000 of wages: line 14 = 9,550 - 7,300 = 2,250 holds 2,700 of qualified dividends, so the
    # QDCG worksheet gives 0 on line 15 (the Tax Table alone would give 226)
    r = run(kb, 2025, kid(0, wages=6000, **QD) | {"child_unearned_income_8615": 10000} | P)
    t = trace(r)
    assert (t["f8615_line14"], t["f8615_line15"]) == (2250, 0)
    assert r.values["regular_tax"] == 1095


def test_other_children_amounts_asked_only_with_line_7(kb):
    f = kid(0, **QD) | {"child_unearned_income_8615": 10000} | P | {"other_children_net_unearned_8615": 5000}
    assert set(run(kb, 2025, f).missing) == {"other_children_qd_8615", "other_children_ncg_8615"}


def test_pipeline_challenges_pass(kb):
    from irontax.pipeline import resolve
    d = resolve({"tax_year": 2025, "facts": kid(10000) | P}, kb).to_dict()
    assert d["challenges"] and all(c["ok"] for c in d["challenges"])
