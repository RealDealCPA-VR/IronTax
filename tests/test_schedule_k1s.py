"""Schedule K-1 (Form 1120-S): Form 7203 stock and debt basis, box placement, and the reasonable compensation flag."""
from decimal import Decimal

import pytest

from irontax import schedule_k1s
from irontax.knowledge import load_knowledge
from irontax.pipeline import render_markdown, resolve


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def k1(**kw):
    base = {"corporation": "S", "beginning_stock_basis": 0, "material_participation": True, "trading_business": False,
            "all_at_risk": True}
    return {**base, **kw}


def values(wp):
    return {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


def test_form_7203_stock_basis_then_debt_basis_pro_rata():
    # Line 10 6,000 of stock basis and line 29 4,000 of debt basis against 8,000 ordinary and 4,000 capital losses
    # (12,000): column (c) 4,000 and 2,000; column (d) the rest of 6,000 pro rata, 2,666.67 and 1,333.33; column (e)
    # 1,333.33 and 666.67.
    w = schedule_k1s.form_7203(k1(beginning_stock_basis=6000, box1=-8000, box8a=-4000,
                                  loan={"balance_begin": 4000, "debt_basis_begin": 4000}))
    assert w["line10"] == 6000 and w["line29"] == 4000
    assert (w["column_c"]["ordinary"], w["column_c"]["long_term"]) == (4000, 2000)
    assert (w["column_d"]["ordinary"], w["column_d"]["long_term"]) == (Decimal("2666.67"), Decimal("1333.33"))
    assert (w["column_e"]["ordinary"], w["column_e"]["long_term"]) == (Decimal("1333.33"), Decimal("666.67"))
    assert w["line15"] == 0 and w["line31"] == 0


def test_distributions_come_before_losses_and_nondeductibles_before_losses():
    # Line 5 10,000; line 6 4,000; line 7 6,000; line 9 (box 16 code C) 1,000; line 10 5,000: only 5,000 of the
    # 9,000 loss is allowed (no loan).
    w = schedule_k1s.form_7203(k1(beginning_stock_basis=10000, box1=-9000, box16c=1000, box16d=4000))
    assert (w["line5"], w["line7"], w["line10"], w["line11"]) == (10000, 6000, 5000, 5000)
    assert w["column_e"]["ordinary"] == 4000 and w["excess_distribution"] == 0


def test_carryover_losses_join_the_current_year_pro_rata():
    w = schedule_k1s.form_7203(k1(beginning_stock_basis=3000, box1=-3000, prior_suspended={"ordinary": 3000}))
    assert w["wanted"]["ordinary"] == 6000 and w["allowed"]["ordinary"] == 3000 and w["column_e"]["ordinary"] == 3000


def test_debt_basis_is_restored_before_stock_basis_and_a_repayment_is_partly_gain():
    w = schedule_k1s.form_7203(k1(box1=30000, box16d=20000,
                                  loan={"balance_begin": 20000, "debt_basis_begin": 5000, "repayment": 10000,
                                        "formal_note": True}))
    assert (w["line23"], w["line24"], w["line26"], w["line34"], w["line15"], w["line31"]) == \
        (10000, 15000, 7500, 2500, 0, 7500)


@pytest.mark.parametrize("kw, message", [
    ({"box10": 5}, "box10 is not supported"),
    ({"beginning_stock_basis": 100, "box1": -5, "all_at_risk": False}, "Form 6198"),
    ({"loan": [{"balance_begin": 1}]}, "more than one is not supported"),
    ({"box16c": 5000}, "section_1367_1g_election"),
    ({"box16c": 5000, "section_1367_1g_election": True}, "1.1367-1\\(g\\) election"),
    ({"box1": 100, "box16d": 500}, "stock_held_over_one_year"),
    ({"loan": {"balance_begin": 100, "debt_basis_begin": 200}}, "at most balance_begin"),
    ({"box2": 100}, "active_participation"),
    ({"box5b": 10, "box5a": 5}, "box5b"),
    ({"beginning_stock_basis": 10, "box16d": 1}, "officer_services"),
])
def test_refusals_and_required_answers(kw, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1s.prepare([k1(**kw)], 2025)


def test_boxes_go_to_the_return_without_self_employment_tax(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
            "s_corporation_k1s": [k1(beginning_stock_basis=1000, box1=20000, box4=300, box5a=200, box5b=100,
                                     box6=400, box8a=1000, box16a=50, officer_services=True,
                                     wages_from_corporation=50000, box16d=5000)]}
    wp = resolve(case, kb)
    v = values(wp)
    assert v["schedule_e_line41"] == 20400                 # box 1 on line 28 and box 6 royalties on line 4
    assert v["total_income"] == 50000 + 300 + 200 + 20400 + 1000
    assert "se_tax" not in v or v["se_tax"] == 0            # S corporation income is not self-employment income
    assert not [e for e in wp.escalations if e["kind"] == "reasonable compensation"]


def test_reasonable_compensation_is_flagged_for_review(kb):
    case = {"tax_year": 2024, "facts": {"filing_status": "single", "wages": 10000},
            "s_corporation_k1s": [k1(beginning_stock_basis=50000, box1=90000, box16d=60000, officer_services=True,
                                     wages_from_corporation=10000)]}
    wp = resolve(case, kb)
    flags = [e for e in wp.escalations if e["kind"] == "reasonable compensation"]
    assert len(flags) == 1 and flags[0]["level"] == "review" and "reasonable compensation" in flags[0]["action"]


def test_passive_s_corporation_and_partnership_losses_share_one_form_8582(kb):
    # A passive S corporation box 1 loss (5,000) and passive partnership box 1 income (3,000): line 3 -2,000;
    # no special allowance; 3,000 of the loss is allowed against the income.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "s_corporation_k1s": [k1(beginning_stock_basis=10000, box1=-5000, material_participation=False)],
            "partnership_k1s": [{"partnership": "P", "beginning_basis": 0, "box1": 3000,
                                 "material_participation": False}]}
    wp = resolve(case, kb)
    v = values(wp)
    assert (v["f8582_line3"], v["f8582_line11"], v["schedule_e_line41"]) == (-2000, 3000, 0)
    acts = {a["partnership"]: a for a in wp.schedule_k1["form_8582"]["activities"]}
    assert acts["S"]["unallowed"] == 2000


def test_the_report_shows_stock_and_debt_basis(kb):
    case = {"tax_year": 2026, "facts": {"filing_status": "single", "wages": 60000},
            "s_corporation_k1s": [k1(beginning_stock_basis=2000, box1=-5000,
                                     loan={"balance_begin": 1000, "debt_basis_begin": 1000})]}
    wp = resolve(case, kb)
    assert wp.schedule_k1["s_corporations"][0]["suspended_by_basis"] == {"ordinary": 2000}
    text = render_markdown(wp)
    assert "| S corporation | Ending stock basis | Ending debt basis |" in text and "| S | " in text


def test_an_open_account_repayment_gain_is_ordinary_on_form_4797(kb):
    # Instructions for Form 7203, line 34: the 2,500 gain on repaying an open account (not a formal note) is ordinary
    # gain on Form 4797, not a capital gain on Form 8949.
    loan = {"balance_begin": 20000, "debt_basis_begin": 5000, "repayment": 10000, "formal_note": False}
    r = schedule_k1s.prepare([k1(box1=30000, box16d=20000, officer_services=False, loan=loan)], 2025)
    assert r["totals"]["facts"]["f4797_ordinary"] == 2500 and r["sales"] == []
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000},
                  "s_corporation_k1s": [k1(box1=30000, box16d=20000, officer_services=False, loan=loan)]}, kb)
    v = values(wp)
    assert v["agi"] == 82500


def test_nondeductible_expenses_beyond_stock_and_debt_basis_are_not_carried():
    # Line 7 1,000 against box 16 code C 4,000: 3,000 over stock basis. Debt basis (line 27) is 2,000, so line 28 is
    # 2,000 and the other 1,000 does not carry forward (Instructions for Form 7203, line 28). Line 29 is 0, so the
    # 500 ordinary loss is suspended.
    w = schedule_k1s.form_7203(k1(beginning_stock_basis=1000, box1=-500, box16c=4000, section_1367_1g_election=False,
                                  loan={"balance_begin": 2000, "formal_note": True}))
    assert (w["line10"], w["line27"], w["line28"], w["line29"], w["nondeductible_not_carried"]) == \
        (0, 2000, 2000, 0, 1000)
    assert w["column_e"]["ordinary"] == 500 and w["line31"] == 0
