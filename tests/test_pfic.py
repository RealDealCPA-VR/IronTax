"""PFICs (TODO 13.13 part 2): Form 8621 Parts III and IV feeding Schedule 1 line 8z and Schedule D Part II."""
from decimal import Decimal

import pytest

from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

KB = load_knowledge()
QEF = {"name": "Fund A", "kind": "qef", "ordinary_earnings": 3000, "net_capital_gain": 1200}


def run(pfics=None, year=2025, **facts):
    case = {"tax_year": year, "facts": {"filing_status": "single", "wages": 90000, **facts}}
    if pfics is not None:
        case["pfics"] = pfics
    return resolve(case, KB)


def value(wp, name):
    return Decimal(str(wp.calculation["values"][name]))


def rows(wp):
    return {r["name"]: r for r in wp.form_8621}


def test_qef_ordinary_earnings_and_capital_gain():
    wp = run([QEF])
    r = rows(wp)["Fund A"]
    assert (r["pf_line6c"], r["pf_line7c"], r["pf_ordinary"]) == (3000, 1200, 3000)
    assert value(wp, "agi") == 94200
    ordinary = run([{"name": "Fund B", "kind": "mtm", "fmv": 4200, "basis": 0}])
    assert value(ordinary, "agi") == 94200
    # the 1,200 of QEF net capital gain is taxed at 15% instead of 22% (Tax Table rows make it 84 +/- 6)
    assert 78 <= value(ordinary, "total_tax") - value(wp, "total_tax") <= 90


def test_qef_section_951_part_excluded():
    wp = run([{**QEF, "excluded_ordinary": 1000, "excluded_capital_gain": 200}])
    assert value(wp, "agi") == 90000 + 2000 + 1000


def test_mark_to_market_gain_is_ordinary():
    wp = run([{"name": "Fund B", "kind": "mtm", "fmv": 52000, "basis": 47000}])
    assert rows(wp)["Fund B"]["pf_ordinary"] == 5000
    assert value(wp, "agi") == 95000


def test_mark_to_market_loss_limited_to_unreversed_inclusions():
    wp = run([{"name": "Fund C", "kind": "mtm", "fmv": 18000, "basis": 21000, "unreversed_inclusions": 2000}])
    r = rows(wp)["Fund C"]
    assert (r["pf_mtm_gain"], r["pf_mtm_loss_allowed"], r["pf_ordinary"]) == (-3000, 2000, -2000)
    assert value(wp, "agi") == 88000


def test_year_end_loss_beyond_inclusions_is_not_deducted():
    wp = run([{"name": "Fund C", "kind": "mtm", "fmv": 18000, "basis": 21000}])
    assert rows(wp)["Fund C"]["pf_ordinary"] == 0
    assert value(wp, "agi") == 90000


def test_disposition_loss_beyond_inclusions_is_refused():
    with pytest.raises(ValueError, match="line 14c"):
        run([{"name": "Fund C", "kind": "mtm", "disposed": True, "fmv": 18000, "basis": 21000, "unreversed_inclusions": 1000}])


def test_disposition_gain_is_ordinary():
    wp = run([{"name": "Fund D", "kind": "mtm", "disposed": True, "fmv": 30000, "basis": 26000}])
    assert value(wp, "agi") == 94000


def test_funds_add_up_and_show_in_the_work_papers():
    wp = run([QEF, {"name": "Fund B", "kind": "mtm", "fmv": 52000, "basis": 47000},
              {"name": "Fund C", "kind": "mtm", "fmv": 18000, "basis": 21000, "unreversed_inclusions": 2000}])
    assert value(wp, "agi") == 97200
    assert value(wp, "total_tax") == Decimal("12755")
    assert "## Forms 8621" in wp.to_markdown()
    assert "fed.ind.pfic" in [i["id"] for i in wp.issues]
    assert "form_8621" in wp.to_dict()


def test_niit_refuses_with_pfic_stock():
    wp = run([{"name": "Fund B", "kind": "mtm", "fmv": 52000, "basis": 47000}], wages=300000)
    assert any("1.1411-10" in str(m) for m in wp.calculation["abstained"].values())


@pytest.mark.parametrize("bad, msg", [
    ({"name": "X", "kind": "1291"}, "line 16e"),
    ({"name": "X", "kind": "qef", "ordinary_earnings": 1}, "net_capital_gain"),
    ({"name": "X", "kind": "mtm", "fmv": 1, "basis": 1, "ordinary_earnings": 1}, "unknown keys"),
    ({"kind": "qef", "ordinary_earnings": 1, "net_capital_gain": 1}, "needs a name"),
    ({"name": "X", "kind": "mtm", "fmv": "a lot", "basis": 1}, "must be a number"),
])
def test_bad_funds_are_refused(bad, msg):
    with pytest.raises(ValueError, match=msg):
        run([bad])


def test_qef_gain_with_a_stated_line_7_is_refused():
    with pytest.raises(ValueError, match="Schedule D lines"):
        run([QEF], capital_gain_or_loss=500)


def test_pfics_only_on_an_individual_return():
    with pytest.raises(ValueError, match="individual return"):
        resolve({"tax_year": 2025, "return": "1120", "facts": {}, "pfics": [QEF]}, KB)


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_every_year(year):
    wp = run([QEF], year=year)
    assert wp.facts["provided"]["pfic_ordinary_income"]["value"] in (3000, "3000")
    assert value(wp, "agi") == 94200
