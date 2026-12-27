"""Schedule E Part I: rental real estate and royalties held directly (TODO 13.16 part 1)."""
from decimal import Decimal

import pytest

from irontax import rentals
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import render_markdown, resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def house(**kw):
    p = {"description": "12 Elm St", "type": 1, "fair_rental_days": 365, "personal_use_days": 0, "rents": 18000,
         "expenses": {"mortgage_interest": 8000, "taxes": 3000, "insurance": 1000, "repairs": 2000,
                      "depreciation": 9000},
         "active_participation": True, "all_at_risk": True, "trade_or_business": False}
    p.update(kw)
    return p


def run(kb, props, wages=80000, year=2025, status="single", **facts):
    wp = resolve({"tax_year": year, "facts": {"filing_status": status, "wages": wages, **facts}, "rentals": props}, kb)
    return wp, {k: Decimal(str(v)) for k, v in wp.calculation["values"].items() if isinstance(v, (int, float, str, Decimal))
                and k in ("agi", "schedule_e_line26", "schedule_e_line41")}


def test_lines_3_to_21():
    r = rentals.prepare([house()], 2025)
    row = r["rows"][0]
    assert (row["line3"], row["line20"], row["line21"]) == (18000, 23000, -5000)
    assert row["expenses"] == {9: 1000, 12: 8000, 14: 2000, 16: 3000, 18: 9000}
    assert r["facts"]["f8582_line1b"] == 5000 and r["passive"][0]["part"] == "IV"


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_active_participation_loss_is_allowed_under_100000(kb, year):
    wp, v = run(kb, [house()], year=year)
    assert v["agi"] == 75000
    row = wp.schedule_e["rows"][0]
    assert (row["line22"], row["unallowed"]) == (-5000, 0) and wp.schedule_e["totals"]["line26"] == -5000


def test_special_allowance_phases_out(kb):
    # MAGI 130,000: the $25,000 allowance less 50% of (130,000 - 100,000) = 10,000 of the 15,000 loss.
    wp, v = run(kb, [house(expenses={"mortgage_interest": 8000, "taxes": 3000, "insurance": 1000, "repairs": 2000,
                                     "depreciation": 19000})], wages=130000)
    assert v["agi"] == 120000
    row = wp.schedule_e["rows"][0]
    assert (row["line22"], row["unallowed"]) == (-10000, 5000)


def test_without_active_participation_the_loss_waits_for_passive_income(kb):
    wp, v = run(kb, [house(active_participation=False)])
    assert v["agi"] == 80000 and wp.schedule_e["rows"][0]["unallowed"] == 5000


def test_passive_income_absorbs_passive_loss(kb):
    shop = house(description="Shop", type=4, rents=30000, expenses={"taxes": 4000, "depreciation": 20000},
                 active_participation=False)
    _, v = run(kb, [shop, house(active_participation=False)])
    assert v["agi"] == 80000 + 6000 - 5000


def test_prior_unallowed_loss_is_allowed_against_this_years_income(kb):
    wp, v = run(kb, [house(rents=27000, prior_unallowed=3000)])
    row = wp.schedule_e["rows"][0]
    assert (row["line21"], row["line22"]) == (4000, -3000) and wp.schedule_e["totals"]["line26"] == 1000
    assert v["agi"] == 81000


def test_royalties_are_nonpassive_and_net_investment_income(kb):
    oil = {"description": "Mineral rights", "type": 6, "rents": 10000, "expenses": {"other": 2000}}
    wp, v = run(kb, [oil], wages=250000)
    assert v["agi"] == 258000 and wp.schedule_e["totals"]["line26"] == 8000
    steps = {t["step"]: Decimal(str(t["result"])) for t in wp.calculation["trace"] if t.get("step") in ("f8960_line8", "niit")}
    # Form 8960: the 8,000 net royalties, taxed at 3.8% (MAGI is 58,000 over the 200,000 threshold)
    assert steps == {"f8960_line8": 8000, "niit": Decimal("304")}


def test_report_shows_schedule_e(kb):
    wp, _ = run(kb, [house()])
    assert "## Schedule E Part I" in render_markdown(wp)


@pytest.mark.parametrize("kw, message", [
    ({"type": 3}, "vacation or short-term"),
    ({"type": 5}, "land rental"),
    ({"type": 7}, "self-rental"),
    ({"type": 9}, "type is 1, 2, 4, 6 or 8"),
    ({"personal_use_days": 10}, "personal purposes"),
    ({"trade_or_business": True}, "qualified business income"),
    ({"all_at_risk": False}, "not at risk"),
    ({"active_participation": None}, "active_participation"),
    ({"fair_rental_days": None}, "fair_rental_days"),
    ({"expenses": {"pets": 1}}, "expenses are"),
    ({"owner": "me"}, "keys are"),
])
def test_rental_answers_are_checked(kw, message):
    p = {k: v for k, v in house(**kw).items() if v is not None}
    with pytest.raises(ValueError, match=message):
        rentals.prepare([p], 2025)
