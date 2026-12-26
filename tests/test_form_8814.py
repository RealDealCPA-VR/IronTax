"""Form 8814 (TODO 12.16): a parent's election to report a child's interest and dividends.

Expected amounts are worked by hand from the stored Form 8814 and its instructions (2024, 2025, 2026 draft), the
Tax Table rows and the QDCG worksheet; the form-8814 benchmark cases carry the same derivations.
"""
from decimal import Decimal

from irontax.engine import evaluate

K = {"files_form_8814": True, "child_taxable_interest_8814": 1000, "child_ordinary_dividends_8814": 3000,
     "child_qualified_dividends_8814": 2000, "child_capital_gain_distributions_8814": 1000}
MFJ = {"filing_status": "mfj", "wages": 100000}


def run(kb, year, facts, targets):
    return evaluate(kb.registry, year, facts, targets)


def test_lines_9_10_12_15(kb):
    r = run(kb, 2025, MFJ | K, ["form_8814_line9", "form_8814_line10", "form_8814_line12", "form_8814_tax"])
    assert [r.values[k] for k in ("form_8814_line9", "form_8814_line10", "form_8814_line12", "form_8814_tax")] == [
        920, 460, 920, 135]


def test_amounts_flow_to_the_parent_return(kb):
    r = run(kb, 2025, MFJ | K, ["agi", "ordinary_dividends_line3b", "qualified_dividends_line3a", "capital_gain_line7",
                                "regular_tax", "tax_line16"])
    v = r.values
    assert (v["agi"], v["ordinary_dividends_line3b"], v["qualified_dividends_line3a"], v["capital_gain_line7"]) == (
        102300, 920, 920, 460)
    assert (v["regular_tax"], v["tax_line16"]) == (7854, 7989)


def test_tax_on_first_base_amount(kb):
    # line 4 = 2,000: lines 5-12 skipped; 10% of 700; with 1,000 nothing is taxed
    f = {"filing_status": "single", "wages": 60000, "files_form_8814": True, "child_ordinary_dividends_8814": 0}
    r = run(kb, 2024, f | {"child_taxable_interest_8814": 2000}, ["agi", "form_8814_tax", "tax_line16"])
    assert (r.values["agi"], r.values["form_8814_tax"], r.values["tax_line16"]) == (60000, 70, 5289)
    assert run(kb, 2024, f | {"child_taxable_interest_8814": 1000}, ["form_8814_tax"]).values["form_8814_tax"] == 0


def test_decimal_rounded_to_three_places(kb):
    f = {"filing_status": "hoh", "wages": 80000, "files_form_8814": True, "child_taxable_interest_8814": 11000,
         "child_ordinary_dividends_8814": 1600, "child_qualified_dividends_8814": 1600}
    r = run(kb, 2026, f, ["form_8814_line9", "tax_line16"])
    assert r.values["form_8814_line9"] == Decimal("1257.30") and r.values["tax_line16"] == 7518


def test_qualified_dividends_asked_only_with_dividends(kb):
    r = run(kb, 2025, MFJ | {"files_form_8814": True}, ["tax_line16"])
    assert r.missing == ["child_ordinary_dividends_8814", "child_taxable_interest_8814"]
    r = run(kb, 2025, MFJ | {"files_form_8814": True, "child_taxable_interest_8814": 4000,
                             "child_ordinary_dividends_8814": 100}, ["tax_line16"])
    assert r.missing == ["child_qualified_dividends_8814"]


def test_niit_includes_line_12(kb):
    r = run(kb, 2025, {"filing_status": "mfj", "wages": 260000} | K, ["niit"])
    assert r.values["niit"] == Decimal("87.40")


def test_amt_line_10_uses_line_16(kb):
    # an ISO adjustment forces Form 6251; line 10 is Form 1040 line 16 with the Form 8814 tax
    t = {e["step"]: e["result"] for e in run(kb, 2025, MFJ | K | {"amt_iso_adjustment": 200000}, ["amt"]).to_dict()["trace"]}
    assert t["amt_line10"] == 7989


def test_abstains(kb):
    over = MFJ | {"files_form_8814": True, "child_taxable_interest_8814": 13500, "child_ordinary_dividends_8814": 0}
    assert "gross income limit" in run(kb, 2025, over, ["agi"]).abstained["agi"]
    assert "More than one" in run(kb, 2025, MFJ | K | {"form_8814_more_than_one": True}, ["agi"]).abstained["agi"]
    loss = MFJ | K | {"capital_gain_or_loss": -2000}
    assert "Schedule D" in run(kb, 2025, loss, ["agi"]).abstained["agi"]
    pfd = {"filing_status": "mfj", "wages": 260000} | K | {"child_alaska_pfd_8814": 1000}
    assert "Alaska" in run(kb, 2025, pfd, ["niit"]).abstained["niit"]


def test_schedule_d_line_13(kb):
    # with Schedule D lines, line 10 is netted on Schedule D line 13 with a short-term loss
    f = MFJ | K | {"schedule_d_short_term_transactions": -300}
    r = run(kb, 2025, f, ["capital_gain_line7", "agi"])
    assert (r.values["capital_gain_line7"], r.values["agi"]) == (160, 102000)


def test_eic_investment_income_worksheet_1(kb):
    # Pub. 596 Worksheet 1: line 3 920 + line 4 920 + line 7 460 = 2,300; EIC Table 11,300-11,350, no children: 595
    f = {"filing_status": "single", "wages": 9000, "eic_age_25_to_64": True, "eic_main_home_us": True,
         "eic_valid_ssn": True, "eic_qualifying_child_of_another": False} | K
    r = run(kb, 2025, f, ["earned_income_credit"])
    assert r.values["earned_income_credit"] == 595


def test_pipeline_credit_limit_is_line_18(kb):
    # the Form 8814 tax is part of line 18, so the child tax credit may exceed the tax on taxable income
    from irontax.pipeline import resolve
    f = {"filing_status": "mfj", "wages": 40000, "qualifying_children_under_17": 2, "files_form_8814": True,
         "child_taxable_interest_8814": 5000, "child_ordinary_dividends_8814": 0, "taxpayer_valid_ssn": True,
         "spouse_valid_ssn": True, "children_valid_ssn": True}
    d = resolve({"tax_year": 2025, "facts": f}, kb).to_dict()
    assert {c["id"] for c in d["challenges"]} >= {"credit-limited-by-tax"} and all(c["ok"] for c in d["challenges"])
