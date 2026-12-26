"""Pub. 596 Worksheet 1 (TODO 12.17): investment income for the earned income credit, with Worksheet 2 for a child's
Alaska Permanent Fund dividend on Form 8814. Expected amounts come from the stored Pub. 596 worksheets and EIC Tables;
the eic benchmark cases carry the same derivations."""
from irontax.engine import evaluate

E = {"filing_status": "single", "wages": 9000, "eic_age_25_to_64": True, "eic_main_home_us": True,
     "eic_valid_ssn": True, "eic_qualifying_child_of_another": False}
Z = {"eic_ws1_form_4797_gain": 0, "eic_ws1_royalty_rental_income": 0, "eic_ws1_royalty_rental_expenses": 0,
     "eic_ws1_passive_income": 0, "eic_ws1_passive_losses": 0}


def run(kb, year, facts):
    r = evaluate(kb.registry, year, facts, ["earned_income_credit"])
    return r, {e["step"]: e["result"] for e in r.to_dict()["trace"]}


def test_asks_worksheet_lines_together(kb):
    r, _ = run(kb, 2025, E | {"eic_worksheet1_items": True})
    assert r.missing == sorted(Z)


def test_royalties_under_the_limit(kb):
    r, t = run(kb, 2025, E | {"other_income": 3000, "eic_worksheet1_items": True} | Z |
               {"eic_ws1_royalty_rental_income": 3000, "eic_ws1_royalty_rental_expenses": 1000})
    assert (t["eic_ws1_line10"], t["eic_investment_income"], r.values["earned_income_credit"]) == (2000, 2000, 542)


def test_over_the_limit(kb):
    # 6,000 tax-exempt interest + 6,000 royalties = 12,000 > 11,600 (2024)
    f = E | {"tax_exempt_interest": 6000, "other_income": 6000, "eic_worksheet1_items": True} | Z | {
        "eic_ws1_royalty_rental_income": 6000}
    r, t = run(kb, 2024, f)
    assert (t["eic_investment_income"], r.values["earned_income_credit"]) == (12000, 0)


def test_form_4797_gain_and_passive_lines(kb):
    # line 7 = max(0, 5,000 - 2,000); line 13 = max(0, 1,500 - 2,500) = 0
    f = E | {"capital_gain_or_loss": 5000, "net_long_term_capital_gain": 5000, "eic_worksheet1_items": True} | Z | {
        "eic_ws1_form_4797_gain": 2000, "eic_ws1_passive_income": 1500, "eic_ws1_passive_losses": 2500}
    _, t = run(kb, 2025, f)
    assert (t["eic_ws1_line7"], t["eic_ws1_line13"], t["eic_investment_income"]) == (3000, 0, 3000)


def test_alaska_pfd_worksheet_2(kb):
    f = E | {"files_form_8814": True, "child_taxable_interest_8814": 4000, "child_ordinary_dividends_8814": 6000,
             "child_qualified_dividends_8814": 2000, "child_alaska_pfd_8814": 1000}
    r, t = run(kb, 2026, f)
    assert (t["eic_ws1_line4"], t["eic_investment_income"], r.values["earned_income_credit"]) == (5110, 6570, 246)


def test_form_8814_tax_exempt_interest_counts(kb):
    f = E | {"files_form_8814": True, "child_taxable_interest_8814": 1000, "child_ordinary_dividends_8814": 0,
             "child_tax_exempt_interest_8814": 700}
    _, t = run(kb, 2025, f)
    assert t["eic_investment_income"] == 700        # line 2: Form 8814 line 1b; line 4 is 0 under the base amount


def test_plain_return_unchanged(kb):
    r, t = run(kb, 2025, E | {"taxable_interest": 500})
    assert (t["eic_investment_income"], r.values["earned_income_credit"]) == (500, 649)
