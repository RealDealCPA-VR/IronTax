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
    ({"loan": [5]}, "a loan or a list of loans"),
    ({"beginning_stock_basis": 0, "box1": 1000, "loan": [
        {"balance_begin": 5000, "debt_basis_begin": 0, "repayment": 1000, "formal_note": True},
        {"balance_begin": 5000, "debt_basis_begin": 0, "repayment": 1000, "formal_note": True}]}, "1.1367-2\\(c\\)\\(2\\)"),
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


def test_two_loans_restore_the_repaid_one_first_then_prorate_the_reduction():
    # Regulations section 1.1367-2(c)(2): the 6,000 net increase first restores loan A (repaid 2,000, reduced 4,000)
    # in full, so its repayment gives no gain; the other 2,000 goes to loan B (reduced 3,000).
    w = schedule_k1s.form_7203(k1(box1=6000, loan=[
        {"balance_begin": 10000, "debt_basis_begin": 6000, "repayment": 2000, "formal_note": True},
        {"balance_begin": 5000, "debt_basis_begin": 2000, "formal_note": False}]))
    a, b = w["loans"]
    assert (a["line23"], b["line23"], a["line34"], b["line34"]) == (4000, 2000, 0, 0)
    assert (w["line23"], w["line15"], a["line31"], b["line31"]) == (6000, 0, 8000, 4000)
    # Regulations section 1.1367-2(b)(3): a 3,000 loss beyond stock basis is cut from the loans by their bases
    # (8,000 and 4,000): 2,000 and 1,000.
    w = schedule_k1s.form_7203(k1(box1=-3000, loan=[
        {"balance_begin": 10000, "debt_basis_begin": 8000, "formal_note": True},
        {"balance_begin": 5000, "debt_basis_begin": 4000, "formal_note": False}]))
    a, b = w["loans"]
    assert (w["line30"], a["line31"], b["line31"], w["line31"]) == (3000, 6000, 3000, 9000)


def test_each_repaid_loan_gives_its_own_gain():
    # No net increase; loan A (formal note, basis 5,000 of 10,000) repaid 4,000: line 26 2,000, gain 2,000 on Form
    # 8949; loan B (open account, basis 1,000 of 4,000) repaid 2,000: line 26 500, gain 1,500 on Form 4797.
    r = schedule_k1s.prepare([k1(note_held_over_one_year=True, loan=[
        {"balance_begin": 10000, "debt_basis_begin": 5000, "repayment": 4000, "formal_note": True},
        {"balance_begin": 4000, "debt_basis_begin": 1000, "repayment": 2000, "formal_note": False}])], 2025)
    assert [Decimal(s["proceeds"]) for s in r["sales"]] == [2000] and r["totals"]["facts"]["f4797_ordinary"] == 1500
    loans = r["rows"][0]["ending_loans"]
    assert loans == [{"balance_begin": 6000, "debt_basis_begin": 3000, "formal_note": True},
                     {"balance_begin": 2000, "debt_basis_begin": 500, "formal_note": False}]


def test_an_open_account_over_25000_at_year_end_is_a_formal_note_next_year():
    # Instructions for Form 7203, Part II: an open account debt with a year-end balance over 25,000 is a formal note
    # at the beginning of the next tax year.
    r = schedule_k1s.prepare([k1(box1=100, loan={"balance_begin": 20000, "advances": 10000, "formal_note": False})],
                             2025)
    assert r["rows"][0]["ending_loans"] == [{"balance_begin": 30000, "debt_basis_begin": 30000, "formal_note": True}]


def test_a_gain_over_stock_basis_with_material_participation_is_flagged_when_niit_is_owed(kb):
    # 300,000 of wages puts the return over the NIIT threshold; the 40,000 distribution over stock basis is counted
    # as net investment income, and the Form 8960 line 5c adjustment it may need is escalated for review.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 300000},
            "s_corporation_k1s": [k1(box1=10000, box16d=50000, stock_held_over_one_year=True, officer_services=False)]}
    wp = resolve(case, kb)
    assert any(e.get("kind") == "Form 8960 line 5c" for e in wp.escalations)
    case["facts"]["wages"] = 50000   # no NIIT, no flag
    assert not any(e.get("kind") == "Form 8960 line 5c" for e in resolve(case, kb).escalations)



def test_form_6198_for_a_shareholder(kb):
    # Stock basis 30,000 allows the whole 20,000 box 1 loss, but 18,000 of it was paid with a nonrecourse loan from
    # the corporation's other owner (line 9): line 10b is 12,000, so 12,000 is deductible and 8,000 carries forward.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 80000},
            "s_corporation_k1s": [k1(beginning_stock_basis=30000, box1=-20000, all_at_risk=False,
                                     at_risk={"adjusted_basis_begin": 30000, "decreases": 18000})]}
    wp = resolve(case, kb)
    assert Decimal(str(values(wp)["agi"])) == 68000
    from irontax.carryforward import roll_forward
    nxt = roll_forward(case, kb)["next_year"]
    assert nxt["s_corporation_k1s"][0]["prior_at_risk"] == 8000


def test_form_6198_shareholder_answers_are_checked(kb):
    for kw, message in (({"at_risk": {"line_15": 1}}, "part_iii"),
                        ({"box4": 10, "at_risk": {"adjusted_basis_begin": 1}}, "other than box 1"),
                        ({"all_at_risk": True, "prior_at_risk": 5}, "can't be given")):
        case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 1000},
                "s_corporation_k1s": [k1(beginning_stock_basis=100, box1=-50, **{"all_at_risk": False, **kw})]}
        with pytest.raises(ValueError, match=message):
            resolve(case, kb)



def test_form_6198_part_iii_for_a_shareholder(kb):
    # Part II 12,000; Part III 15,000: 15,000 of the 20,000 loss is deductible.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 80000},
            "s_corporation_k1s": [k1(beginning_stock_basis=30000, box1=-20000, all_at_risk=False,
                                     at_risk={"adjusted_basis_begin": 30000, "decreases": 18000,
                                              "part_iii": {"line15": 15000}})]}
    assert Decimal(str(values(resolve(case, kb))["agi"])) == 65000


def test_box_12_contributions_on_form_7203_line_42_and_worksheet_2():
    # Line 5 = 5,000 + 12,000 = 17,000; line 10 17,000 covers the 3,000 + 2,000 of line 42; line 15 = 12,000.
    r = schedule_k1s.prepare([k1(beginning_stock_basis=5000, box1=12000, box12a=3000, box12c=2000,
                                 property_basis_equals_amount=True)], 2025)
    w, f = r["rows"][0]["form_7203"], r["totals"]["facts"]
    assert (w["line42"]["a"], w["line42"]["c"], w["line11"], w["line15"]) == (5000, 5000, 5000, 12000)
    assert (f["charity_cash_50pct_org"], f["charity_noncash_50pct_org"]) == (3000, 2000)


def test_box_12_contributions_limited_by_stock_basis_carry_forward():
    # Line 10 4,000 for 6,000 + 2,000: column (c) 3,000 ordinary and 1,000 contributions; column (e) 3,000 and 1,000.
    r = schedule_k1s.prepare([k1(beginning_stock_basis=4000, box1=-6000, box12b=2000)], 2025)
    row, f = r["rows"][0], r["totals"]["facts"]
    assert row["form_7203"]["line42"]["c"] == 1000 and row["suspended"] == {"ordinary": 3000, "contributions_b": 1000}
    assert f["charity_other_non_50pct_org"] == 1000
    f = schedule_k1s.prepare([k1(box1=5000, prior_suspended={"contributions_b": 1000})], 2026)["totals"]["facts"]
    assert f["charity_other_non_50pct_org"] == 1000


@pytest.mark.parametrize("kw, message", [
    ({"box12d": 100}, "property_basis_equals_amount"),
    ({"box12f": 100, "property_basis_equals_amount": False}, "adjusted basis"),
    ({"box12g": 100, "property_basis_equals_amount": True}, "qualified_farmer"),
    ({"beginning_stock_basis": 1000, "box12a": 1000, "box12b": 1000}, "more than one code"),
    ({"box12a": -1}, "box12a can't be negative"),
])
def test_box_12_refusals(kw, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1s.prepare([k1(**kw)], 2025)


def test_box_12_contributions_on_the_return(kb):
    # AGI = 100,000 + 20,000 = 120,000; Worksheet 2 line 13 (cash, 60%) 10,000; Schedule A 10,000 + 9,000 + 10,000.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "salt_income_or_sales_taxes": 10000,
                                        "mortgage_interest_form_1098": 9000},
            "s_corporation_k1s": [k1(beginning_stock_basis=30000, box1=20000, box12a=10000)]}
    v = values(resolve(case, kb))
    assert (v["agi"], v["charitable_ws2_deduction"], v["schedule_a_total"]) == (120000, 10000, 29000)


def test_box_12_code_h_investment_interest_on_form_7203_line_43():
    # Line 10 = 1,000 + 4,000 = 5,000 covers line 43's 3,000; Form 4952 line 1 = 3,000; ending stock basis 2,000.
    r = schedule_k1s.prepare([k1(beginning_stock_basis=1000, box1=4000, box12h=3000)], 2025)
    w, f = r["rows"][0]["form_7203"], r["totals"]["facts"]
    assert (w["line43"]["a"], w["line43"]["c"], w["line15"], f["f4952_line1"]) == (3000, 3000, 2000, 3000)


def test_box_17_codes_a_and_b_go_to_form_4952():
    f = schedule_k1s.prepare([k1(beginning_stock_basis=1000, box1=4000, box17a=2500, box17b=300)], 2025)["totals"]["facts"]
    assert (f["f4952_k1_line4a"], f["f4952_k1_line5"]) == (2500, 300)


def test_box_16_code_f_foreign_taxes_on_form_7203_line_46():
    # Line 10 = 1,000 + 4,000 = 5,000 covers line 46's 200; ending stock basis 4,800.
    r = schedule_k1s.prepare([k1(beginning_stock_basis=1000, box1=4000, box16f=200, foreign_taxes_from_k3_given=True)],
                             2025)
    w = r["rows"][0]["form_7203"]
    assert (w["line46"]["a"], w["line46"]["c"], w["line15"]) == (200, 200, 4800)
    with pytest.raises(ValueError, match="credited from Schedule K-3"):
        schedule_k1s.prepare([k1(beginning_stock_basis=1000, box1=4000, box16f=200,
                                 foreign_taxes_from_k3_given=False)], 2025)


def test_box_12_code_i_royalty_deductions_on_form_7203_line_45():
    # Line 10 = 1,000 + 3,000 = 4,000 covers line 45's 500; Schedule E royalties 3,000 - 500 = 2,500.
    r = schedule_k1s.prepare([k1(beginning_stock_basis=1000, box6=3000, box12i=500)], 2025)
    w, f = r["rows"][0]["form_7203"], r["totals"]["facts"]
    assert (w["line45"]["a"], w["line45"]["c"], w["line15"], f["k1_royalties"]) == (500, 500, 3500, 2500)


def test_form_6198_with_box_16_code_f_or_box_12_code_i_is_refused():
    for extra in ({"box16f": 10, "foreign_taxes_from_k3_given": True}, {"box12i": 10}):
        with pytest.raises(ValueError, match="Form 6198 with amounts other than box 1"):
            schedule_k1s.prepare([k1(beginning_stock_basis=1000, box1=-100, all_at_risk=False,
                                     at_risk={"adjusted_basis_begin": 1000}, **extra)], 2025)


def test_box_10_code_c_section_1256_contracts_on_form_7203():
    # A loss on line 40: line 10 = 1,000 + 2,000 = 3,000 covers it; ending stock basis 2,600; Form 6781 line 1 -400.
    r = schedule_k1s.prepare([k1(beginning_stock_basis=1000, box1=2000, box10c=-400)], 2025)
    w = r["rows"][0]["form_7203"]
    assert (w["line40"]["c"], w["line15"], r["totals"]["facts"]["f6781_k1_line1"]) == (400, 2600, -400)
    # A gain on line 3i.
    r = schedule_k1s.prepare([k1(beginning_stock_basis=1000, box10c=500)], 2025)
    assert (r["rows"][0]["form_7203"]["line3"]["3i"], r["totals"]["facts"]["f6781_k1_line1"]) == (500, 500)


def test_box_10_codes_e_and_f_section_951a_and_subpart_f_inclusions(kb):
    # Form 7203 line 3i: 3,000 + 2,000; ending stock basis 1,000 + 5,000 = 6,000.
    r = schedule_k1s.prepare([k1(beginning_stock_basis=1000, box10e=3000, box10f=2000)], 2025)
    f = r["totals"]["facts"]
    assert (r["rows"][0]["form_7203"]["line3"]["3i"], r["rows"][0]["form_7203"]["line15"],
            f["section_951a_inclusion"], f["section_951_inclusion"]) == (5000, 6000, 3000, 2000)
    with pytest.raises(ValueError, match="box10e can't be negative"):
        schedule_k1s.prepare([k1(beginning_stock_basis=1000, box10e=-1)], 2025)
    # On the return: Schedule 1 lines 8o and 8n; AGI 100,000 + 5,000. With a CFC of the shareholder's own, added
    # to its subpart F amount: 100,000 + 5,000 + 1,000.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000},
            "s_corporation_k1s": [k1(beginning_stock_basis=1000, box10e=3000, box10f=2000)]}
    assert values(resolve(case, kb))["agi"] == 105000
    case["cfcs"] = [{"name": "Alpha Ltd", "subpart_f": 1000}]
    assert values(resolve(case, kb))["agi"] == 106000
    # CFC stock held through the corporation: Form 8960 line 6 (Regulations section 1.1411-10) is not assumed away.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 300000, "ordinary_dividends": 10000},
            "s_corporation_k1s": [k1(beginning_stock_basis=1000, box10f=2000)]}
    assert "1.1411-10" in str(resolve(case, kb).calculation["abstained"])
    case["facts"]["owns_cfc_or_pfic"] = False
    with pytest.raises(ValueError, match="owns_cfc_or_pfic is false"):
        resolve(case, kb)



# TODO 13.16 part 61: box 10 code G, the section 951(a)(1)(B) inclusion (the section 956 amount), joins code F on
# Schedule 1 line 8n and Form 7203 line 3i.
def test_box_10_code_g_section_951a1b_inclusion(kb):
    r = schedule_k1s.prepare([k1(beginning_stock_basis=1000, box10f=2000, box10g=1500)], 2025)
    f = r["totals"]["facts"]
    assert (r["rows"][0]["form_7203"]["line3"]["3i"], r["rows"][0]["form_7203"]["line15"],
            f["section_951_inclusion"]) == (3500, 4500, 3500)
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000},
            "s_corporation_k1s": [k1(beginning_stock_basis=1000, box10g=1500)]}
    assert values(resolve(case, kb))["agi"] == 101500
    with pytest.raises(ValueError, match="box10g can't be negative"):
        schedule_k1s.prepare([k1(beginning_stock_basis=1000, box10g=-1)], 2025)

def test_box_10_code_k_gambling_losses_limited_by_stock_basis():
    # Line 3i 2,000; stock basis 500 + 2,000 = 2,500 allows 2,500 of the 3,000 losses (line 40); 500 suspended.
    r = schedule_k1s.prepare([k1(beginning_stock_basis=500, box10k_gains=2000, box10k_losses=3000,
                                 gambling_trade_or_business=False)], 2025)
    w, f = r["rows"][0]["form_7203"], r["totals"]["facts"]
    assert (w["line3"]["3i"], w["line40"]["c"], f["gambling_winnings"], f["gambling_losses"]) == (2000, 2500, 2000, 2500)


def test_box_10_code_j_recoveries_of_tax_benefit_items():
    # Shareholder's Instructions, code J: Schedule 1 line 8z to the extent the item reduced last year's tax (600 of
    # 1,000); all 1,000 is income on Form 7203 line 3i.
    r = schedule_k1s.prepare([k1(box10j=1000, box10j_taxable=600, tax_benefit_recovery_passive=False)], 2025)
    w, f = r["rows"][0]["form_7203"], r["totals"]["facts"]
    assert (w["line3"]["3i"], f["other_income"]) == (1000, 600)
    with pytest.raises(ValueError, match="give box10j_taxable"):
        schedule_k1s.prepare([k1(box10j=1000, tax_benefit_recovery_passive=False)], 2025)


def test_form_6198_refuses_box_10_codes_e_and_f():
    s = k1(beginning_stock_basis=30000, box1=-20000, box10e=1000, all_at_risk=False,
           at_risk={"adjusted_basis_begin": 30000, "decreases": 18000})
    with pytest.raises(ValueError, match=r"Form 6198 with amounts other than box 1 \(box10e\)"):
        schedule_k1s.prepare([s], 2025)


def test_box_10_code_b_involuntary_conversions():
    # Line 3i 1,000 gain; line 40 the 4,000 income-producing loss, all allowed by stock basis 10,000 + 1,000.
    r = schedule_k1s.prepare([k1(beginning_stock_basis=10000, box10b_gain=1000, box10b_income_producing_loss=4000,
                                 involuntary_conversion_passive=False,
                                 involuntary_conversion_gain_from_income_producing_property=False)], 2025)
    w, f = r["rows"][0]["form_7203"], r["totals"]["facts"]
    assert (w["line3"]["3i"], w["line40"]["c"], f["f4684_k1_income_loss"], f["f4684_k1_gain"]) == (1000, 4000, 4000, 1000)


def test_box_10_code_b_is_a_net_loss():
    with pytest.raises(ValueError, match="net loss from involuntary conversions"):
        schedule_k1s.prepare([k1(beginning_stock_basis=10000, box10b_gain=5000, box10b_business_loss=3000,
                                 involuntary_conversion_passive=False,
                                 involuntary_conversion_gain_from_income_producing_property=False)], 2025)


def test_box_10_code_s_non_portfolio_capital_gain():
    # Added to box 8a: Form 7203 line 3g and Schedule D line 12; out of net investment income (line 5b).
    r = schedule_k1s.prepare([k1(beginning_stock_basis=1000, box10s_long_term=3000)], 2025)
    f = r["totals"]["facts"]
    assert (f["schedule_d_line12"], f["f8960_line5b"]) == (3000, -3000)


def test_box_15_amt_items():
    r = schedule_k1s.prepare([k1(beginning_stock_basis=10000, box1=5000, box15a=2000, box15c=-500)], 2025)
    assert r["totals"]["facts"]["amt_other_adjustments"] == 1500


def test_box_16_code_e_matches_the_loan_repayments():
    loan = {"balance_begin": 20000, "debt_basis_begin": 5000, "repayment": 10000, "formal_note": True}
    w = schedule_k1s.form_7203(k1(box1=30000, box16d=20000, box16e=10000, loan=loan))
    assert (w["line26"], w["line34"]) == (7500, 2500)   # the same figures as without box16e
    with pytest.raises(ValueError, match="box 16 code E"):
        schedule_k1s.form_7203(k1(box1=30000, box16d=20000, box16e=8000, loan=loan))
    with pytest.raises(ValueError, match="give each loan with its repayment"):
        schedule_k1s.form_7203(k1(box1=30000, box16e=8000))


def test_section_179_deduction_from_box_11(kb):
    # Stock basis 10,000 + box 1 20,000 = 30,000 covers box 11 5,000 (Form 7203 line 41); Form 4562 line 12 5,000
    # (line 11: business income 20,000 + wages 60,000); Schedule E line 28: 20,000 - 5,000 = 15,000; AGI 75,000.
    p = schedule_k1s.prepare([k1(beginning_stock_basis=10000, box1=20000, box11=5000)], 2025)
    w = p["rows"][0]["form_7203"]
    assert w["line41"] == {"a": 5000, "c": 5000, "d": 0} and w["line15"] == 25000
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "f4562_business_income": 20000},
                  "s_corporation_k1s": [k1(beginning_stock_basis=10000, box1=20000, box11=5000)]}, kb)
    v = values(wp)
    assert (v["agi"], v["form_4562_line12"]) == (75000, 5000), wp.calculation["missing_facts"]


def test_section_179_deduction_that_basis_limits_is_refused():
    # Stock basis 0 + box 1 2,000 against box 11 5,000: line 41 column (c) is 2,000, the rest suspended.
    with pytest.raises(ValueError, match="basis limits"):
        schedule_k1s.prepare([k1(box1=2000, box11=5000)], 2025)


# TODO 13.16 part 44: box 13 credits, with the same codes and Form 3800 lines as partnership box 15.
def test_box_13_credits_go_to_form_3800_part_iii():
    f = schedule_k1s.prepare([k1(box1=20000, box13c=1000, box13k=400, box13m=500, box13o=25, box13y=60,
                                 credits_from_passive_activity=False,
                                 research_credit_eligible_small_business=True)], 2025)["totals"]["facts"]
    assert (f["gbc_current_nonpassive"], f["gbc_specified_current"], f["federal_withholding"]) == (460, 1500, 25)
    f = schedule_k1s.prepare([k1(box1=20000, box13j=1, credits_from_passive_activity=True)],
                             2025)["totals"]["facts"]
    assert f["f8582cr_line4a_specified"] == 1   # Form 8582-CR line 4a
    f = schedule_k1s.prepare([k1(box1=20000, box13c=1, credits_from_passive_activity=True,
                                 low_income_housing_before_1990=False)], 2025)["totals"]["facts"]
    assert f["f8582cr_line3a_specified"] == 1   # Form 8582-CR line 3a (Part IV)
    f = schedule_k1s.prepare([k1(box1=20000, box13c=1, credits_from_passive_activity=True,
                                 low_income_housing_before_1990=True)], 2025)["totals"]["facts"]
    assert f["f8582cr_line2a_specified"] == 1   # Form 8582-CR line 2a (Part III)
    # Code H: taxes paid on undistributed capital gains by a RIC or REIT, Schedule 3 line 13a.
    f = schedule_k1s.prepare([k1(box1=20000, box13h=75)], 2025)["totals"]["facts"]
    assert f["other_refundable_credits"] == 75
    with pytest.raises(ValueError, match="rehabilitation_credit_period"):   # code E: Form 3468 Part VII
        schedule_k1s.prepare([k1(box1=20000, box13e=1, credits_from_passive_activity=False)], 2025)
    f = schedule_k1s.prepare([k1(box1=20000, box13p=10, box13u=5, credits_from_passive_activity=False)],
                             2026)["totals"]["facts"]
    assert (f["gbc_current_nonpassive"], f["gbc_specified_current"]) == (10, 5)
    f = schedule_k1s.prepare([k1(box1=20000, box13ac=40, credits_from_passive_activity=False,
                                 small_agri_biodiesel_statement=False)], 2026)["totals"]["facts"]
    assert f["gbc_current_nonpassive"] == 40


# TODO 13.16 part 47: box 17 codes AA-AC (Form 8990 information) and AN (farming and fishing income, Schedule E line 42).
def test_box_17_information_codes(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "s_corporation_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["s_corporation_k1s"] = [k1(box1=20000, box17aa=3000, box17ab=100, box17ac=6000000, box17aj=50000,
                                    form_8990_required=False)]
    v = values(resolve(case, kb))
    assert (v["agi"], v["total_tax"]) == (base["agi"], base["total_tax"])
    with pytest.raises(ValueError, match="Form 8990"):
        schedule_k1s.prepare([k1(box1=20000, box17ac=1, form_8990_required=True)], 2025)
    # Code AN: information only, but the return must then state the Form 2210-F test.
    case["s_corporation_k1s"] = [k1(box1=20000, box17an=50000)]
    with pytest.raises(ValueError, match="farmer_or_fisherman_2210f"):
        resolve(case, kb)
    case["facts"]["farmer_or_fisherman_2210f"] = False
    assert values(resolve(case, kb))["agi"] == base["agi"]


# TODO 13.16 part 53: box 17 code Q, capital construction fund nonqualified withdrawals (Schedule 2 line 17z).
def test_box_17_code_q_ccf_withdrawals(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "s_corporation_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["s_corporation_k1s"] = [k1(box1=20000, box17q=10000, ccf_tax_and_interest=3950)]
    assert values(resolve(case, kb))["total_tax"] == base["total_tax"] + 3950
    with pytest.raises(ValueError, match="ccf_tax_and_interest"):
        schedule_k1s.prepare([k1(box1=20000, box17q=10000)], 2025)


# TODO 13.16 part 54: box 12 code AB, the penalty on early withdrawal of savings (Form 7203 line 45, Schedule 1
# line 18).
def test_box_12_code_ab_early_withdrawal_penalty(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "s_corporation_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["s_corporation_k1s"] = [k1(box1=20000, box12ab=300)]
    assert values(resolve(case, kb))["agi"] == base["agi"] - 300


# TODO 13.16 part 56: box 12 code AC, interest expense allocated to debt-financed distributions.
def test_box_12_code_ac_by_use_of_proceeds(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "s_corporation_k1s": [k1(box1=20000, box12ac=400, debt_financed_distribution_use="personal")]}
    base = values(resolve({**case, "s_corporation_k1s": [k1(box1=20000)]}, kb))
    assert values(resolve(case, kb))["agi"] == base["agi"]
    w = schedule_k1s.prepare([k1(box1=20000, box12ac=400, debt_financed_distribution_use="personal")], 2025)
    assert w["rows"][0]["form_7203"]["line45"]["a"] == 400


# TODO 13.16 part 62: S corporation box 12 code L on Form 7203 line 45, then Schedule A line 16 (2026: line 17).
def test_box_12_code_l_portfolio_deductions_other():
    for year in (2025, 2026):
        r = schedule_k1s.prepare([k1(beginning_stock_basis=5000, box12l=800)], year)
        assert r["rows"][0]["form_7203"]["line45"]["c"] == 800
        assert r["totals"]["facts"]["other_itemized_deductions"] == 800


def test_box_13_codes_f_and_g_on_the_stated_form_3800_line():
    f = schedule_k1s.prepare([k1(box1=20000, box13f=300, box13g=200, credits_from_passive_activity=False,
                                 rental_credit_f_form_3800_line="1b", rental_credit_g_form_3800_line="4z")],
                             2025)["totals"]["facts"]
    assert (f["gbc_current_nonpassive"], f["gbc_specified_current"]) == (300, 200)
