"""Schedule K-1 (Form 1065): the partner's basis worksheet, the section 704(d) limit and where each box goes."""
from decimal import Decimal

import pytest

from irontax import schedule_k1
from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def k1(**kw):
    base = {"partnership": "P", "beginning_basis": 10000, "material_participation": True, "trading_business": False,
            "all_at_risk": True}
    base.update(kw)
    return base


def values(wp):
    return {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


def test_basis_worksheet_allocates_the_remaining_basis_pro_rata():
    # Worksheet: line 7 = 10,000 + 2,000 + 3,000 (3c) + 700 (4d 500 + 4l 200) = 15,700; line 10 = 4,000;
    # line 11a = 11,700; line 12 (box 18 code C) 300 leaves line 14 = 11,400 for 20,000 + 1,000 of losses:
    # 20,000 x 11,400 / 21,000 = 10,857.14 and 1,000 x 11,400 / 21,000 = 542.86.
    a = k1(contributions=2000, liabilities_begin=5000, liabilities_end=8000, box5=500, box18a=200, box18c=300,
           box19a=4000, box1=-20000, box9a=-1000)
    w = schedule_k1.basis(a)
    assert (w["line7"], w["line10"], w["line11a"], w["line14"]) == (15700, 4000, 11700, 11400)
    assert w["line15d"]["ordinary"] == Decimal("10857.14") and w["line15d"]["long_term"] == Decimal("542.86")
    assert w["line16"] == 11400 and w["line18"] == 0
    assert w["suspended"]["ordinary"] == Decimal("9142.86") and w["suspended"]["long_term"] == Decimal("457.14")
    f = schedule_k1.prepare([a], 2025)["facts"]
    assert f["k1_nonpassive_income"] == Decimal("-10857.14") and f["schedule_d_line12"] == Decimal("-542.86")
    assert (f["taxable_interest"], f["tax_exempt_interest"]) == (500, 200)
    assert f["k1_business_losses"] == Decimal("10857.14")


def test_suspended_losses_are_allowed_when_basis_returns():
    a = k1(beginning_basis=0, box1=15000, prior_suspended={"ordinary": "9142.86", "long_term": "457.14"})
    r = schedule_k1.prepare([a], 2025)
    w, f = r["rows"][0]["worksheet"], r["facts"]
    assert w["line11a"] == 15000 and w["line16"] == 9600 and w["line18"] == 5400
    assert f["k1_nonpassive_income"] == Decimal("5857.14") and f["schedule_d_line12"] == Decimal("-457.14")


def test_a_decrease_in_liabilities_is_a_distribution():
    w = schedule_k1.basis(k1(liabilities_begin=8000, liabilities_end=5000, box1=1000))
    assert (w["line3e"], w["line9c"], w["line11a"]) == (0, 3000, 8000)


@pytest.mark.parametrize("kw, message", [
    ({"box2": -100}, "active_participation"),
    ({"box1": -100, "all_at_risk": False}, "at_risk must give"),
    ({"box1": -100, "box5": 10, "all_at_risk": False, "at_risk": {"nonrecourse_begin": 0, "nonrecourse_end": 0}},
     "Form 6198 with amounts other than box 1"),
    ({"box1": -100, "at_risk": {"nonrecourse_begin": 0, "nonrecourse_end": 0}}, "all_at_risk is true"),
    ({"material_participation": False, "box1": -100, "box10": 50}, "Part IX"),
    ({"box2": 100, "active_participation": True, "real_estate_professional": True}, "not supported"),
    ({"box19a": 20000}, "line 11b"),
    ({"box13": 50}, "box13 is not supported"),
    ({"prior_suspended": {"charitable": 5}}, "charitable is not supported"),
    ({"box6a": 10, "box6b": 20}, "box6b"),
    ({"box1": -20000, "box14a": -20000}, "self-employment loss"),
    ({"box1": -20000, "box2": -1000, "active_participation": False, "material_participation": False,
      "qbi": {"amount": -20000}},
     "QBI from a passive K-1 whose losses basis limits is figured when the losses are box 1 only"),
])
def test_refusals(kw, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1.prepare([k1(**kw)], 2025)


def test_required_answers():
    with pytest.raises(ValueError, match="beginning_basis"):
        schedule_k1.prepare([{"box1": 5}], 2025)
    with pytest.raises(ValueError, match="material_participation"):
        schedule_k1.prepare([{"beginning_basis": 0, "box1": 5}], 2025)
    with pytest.raises(ValueError, match="trading_business"):
        schedule_k1.prepare([{"beginning_basis": 0, "box1": 5, "material_participation": True}], 2025)
    with pytest.raises(ValueError, match="all_at_risk"):
        schedule_k1.prepare([{"beginning_basis": 900, "box1": -5, "material_participation": True,
                              "trading_business": False}], 2025)
    with pytest.raises(ValueError, match="box4b_net_investment_income"):
        schedule_k1.prepare([{"beginning_basis": 0, "box4b": 5}], 2025)


def test_passive_and_portfolio_items_reach_form_8960_and_the_eic_worksheet():
    f = schedule_k1.prepare([k1(material_participation=False, box1=4000, box2=3000, box7=500, box10=700,
                                active_participation=False),
                             k1(box1=9000, box10=-200)], 2025)["facts"]
    # The passive boxes 1-2 go to Form 8582 (lines 1a and 2a: box 2 needs active_participation; here it is given)
    assert f["f8582_line2a"] == 4000 + 3000 and f["k1_nonpassive_income"] == 9000 and f["k1_royalties"] == 500
    assert f["f8960_line4_k1"] == 500                       # royalties; the passive amounts come through Form 8582
    assert f["f4797_section_1231"] == 500 and f["f8960_line5b"] == 200   # the nonpassive box 10 loss comes out
    assert f["eic_ws1_royalty_rental_income"] == 500


def test_a_trading_partnership_is_net_investment_income():
    f = schedule_k1.prepare([k1(box1=9000, trading_business=True)], 2025)["facts"]
    assert f["f8960_line4_k1"] == 9000


def test_pipeline_puts_a_general_partners_k1_on_the_return(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000, "ss_wages": 50000},
            "partnership_k1s": [k1(box1=20000, box4a=10000, box14a=30000, box5=1000, box7=500,
                                   qbi={"amount": 20000})]}
    v = values(resolve(case, kb))
    assert v["schedule_e_line41"] == 30500                    # Schedule E lines 26 (500) and 32 (30,000)
    assert v["total_income"] == 81500                        # 50,000 + 1,000 + 30,500
    # Schedule SE: 30,000 x 92.35% = 27,705; 27,705 x 12.4% = 3,435.42 and x 2.9% = 803.45 (803.445 rounded)
    assert v["se_tax"] == Decimal("4238.87")
    # QBI: box 20 code Z 20,000 less the deductible part of SE tax (2,119.44) = 17,880.56; 20% = 3,576.11
    assert v["qbi_deduction_line"] == Decimal("3576.11")


def test_the_k1_guard_now_names_other_flow_through_entities(kb):
    r = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 1000, "has_k1_income": True},
                 ["total_income"])
    fired = [g for g in r.guards_fired if g["rule"] == "fed.ind.guard.k1"]
    assert fired and "estates and trusts" in fired[0]["provision"] and "S corporation" not in fired[0]["provision"]


@pytest.mark.parametrize("year, limit", [(2024, 305000), (2025, 313000), (2026, 256000)])
def test_form_461_screen_asks_form_461_over_the_threshold(kb, year, limit):
    facts = {"filing_status": "single", "wages": 900000, "k1_business_losses": limit - 3000,
             "k1_nonpassive_income": -(limit - 3000)}
    r = evaluate(kb.registry, year, facts, ["schedule_e_line41", "agi"])
    assert r.values["schedule_e_line41"] == -(limit - 3000) and not r.missing
    # Over the screen Form 461 asks its lines; the net business loss is under line 15, so no excess.
    r = evaluate(kb.registry, year, {**facts, "k1_business_losses": limit - 2999}, ["agi"])
    assert "f461_nonbusiness_income" in r.missing
    r = evaluate(kb.registry, year, {**facts, "k1_business_losses": limit - 2999, "f461_line8": 0,
                                     "f461_nonbusiness_income": 0, "f461_nonbusiness_losses": 0}, ["agi", "f461_excess"])
    assert r.values["f461_excess"] == 0 and r.values["agi"] == 900000 - (limit - 3000)


def test_form_6198_limits_box_1_to_the_amount_at_risk():
    # Line 6 30,000 (basis, with a 20,000 nonrecourse share); line 9 20,000 (the nonrecourse share on line 6);
    # line 10b 10,000; the basis limit allows all 25,000 of the loss, the at-risk limit 10,000; 15,000 carries over.
    a = k1(beginning_basis=30000, liabilities_begin=20000, liabilities_end=20000, box1=-25000, all_at_risk=False,
           at_risk={"nonrecourse_begin": 20000, "nonrecourse_end": 20000})
    r = schedule_k1.prepare([a], 2025)
    f6198 = r["rows"][0]["form_6198"]
    assert (f6198["line6"], f6198["line7"], f6198["line9"], f6198["line10b"]) == (30000, 0, 20000, 10000)
    assert f6198["line21"] == -10000 and r["rows"][0]["at_risk_carryforward"] == 15000
    assert r["facts"]["k1_nonpassive_income"] == -10000
    # Next year: 8,000 of profit lets the 15,000 carried over in, up to the new amount at risk.
    b = k1(beginning_basis=5000, liabilities_begin=20000, liabilities_end=20000, box1=8000, all_at_risk=False,
           prior_at_risk=15000, at_risk={"nonrecourse_begin": 20000, "nonrecourse_end": 20000}, contributions=20000)
    f6198 = schedule_k1.prepare([b], 2025)["rows"][0]["form_6198"]
    assert f6198["line1"] == -7000 and f6198["line10b"] == 5000 and f6198["line21"] == -5000


def test_allocate_8582_parts_vi_and_vii():
    acts = [{"partnership": "A", "class": "rental_real_estate", "part": "IV", "income": Decimal(0),
             "loss": Decimal(20000), "prior": Decimal(0)},
            {"partnership": "B", "class": "rental_real_estate", "part": "IV", "income": Decimal(0),
             "loss": Decimal(10000), "prior": Decimal(0)}]
    rows = schedule_k1.allocate_8582(acts, Decimal(-30000), Decimal(15000))
    # Part VI: 15,000 x 2/3 and 1/3; Part VII: the other 15,000 unallowed in proportion to 10,000 and 5,000 left.
    assert [r["special"] for r in rows] == [10000, 5000]
    assert [r["unallowed"] for r in rows] == [10000, 5000] and [r["allowed"] for r in rows] == [10000, 5000]


def rental(**kw):
    return k1(beginning_basis=50000, box2=-30000, active_participation=True, **kw)


@pytest.mark.parametrize("wages, allowed", [(80000, 25000), (120000, 15000), (160000, 0)])
def test_form_8582_special_allowance_and_phase_out(kb, wages, allowed):
    # Line 4 30,000; line 7 = 150,000 - MAGI; line 8 = half of it, at most 25,000; line 9 the smaller.
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": wages},
                  "partnership_k1s": [rental()]}, kb)
    v = values(wp)
    assert v["f8582_line9"] == allowed and v["schedule_e_line41"] == -allowed
    assert v["total_income"] == wages - allowed
    act = wp.schedule_k1["form_8582"]["activities"][0]
    assert act["allowed"] == allowed and act["unallowed"] == 30000 - allowed


def test_married_filing_separately(kb):
    base = {"tax_year": 2025, "partnership_k1s": [rental()]}
    v = values(resolve({**base, "facts": {"filing_status": "mfs", "wages": 40000, "mfs_lived_apart_all_year": False}},
                       kb))
    assert v["f8582_line9"] == 0                                # lived with the spouse: no special allowance
    v = values(resolve({**base, "facts": {"filing_status": "mfs", "wages": 40000, "mfs_lived_apart_all_year": True}},
                       kb))
    assert v["f8582_line9"] == 12500                            # 75,000 - 40,000 = 35,000; half 17,500; at most 12,500


def test_passive_income_absorbs_passive_losses_and_the_rest_carries_forward(kb):
    # Part V only: line 3 = 4,000 - 10,000 = -6,000 and line 1d is zero, so no special allowance (line 9 = 0);
    # line 11 = 4,000 of losses allowed against the income; 6,000 is unallowed.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(partnership="loss", material_participation=False, box1=-10000),
                                k1(partnership="income", material_participation=False, box1=4000)]}
    wp = resolve(case, kb)
    v = values(wp)
    assert (v["f8582_line3"], v["f8582_line9"], v["f8582_line11"]) == (-6000, 0, 4000)
    assert v["schedule_e_line41"] == 0 and v["total_income"] == 60000
    acts = {a["partnership"]: a for a in wp.schedule_k1["form_8582"]["activities"]}
    assert acts["loss"]["unallowed"] == 6000 and acts["loss"]["allowed"] == 4000
    assert wp.facts["provided"]["eic_ws1_passive_losses"]["value"] in (4000, "4000", 4000.0)


def test_prior_unallowed_losses_are_allowed_against_passive_income(kb):
    case = {"tax_year": 2024, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(material_participation=False, box1=9000, prior_passive={"ordinary": 6000})]}
    v = values(resolve(case, kb))
    assert v["f8582_line3"] == 3000 and v["schedule_e_line41"] == 3000


def test_allocate_8582_unallowed_loss_matches_pub_925_terry():
    # Pub. 925 (2025), Terry: A (9,000) and B (16,000) losses, C 4,000 income; the 21,000 disallowed is
    # 7,560 to A and 13,440 to B.
    acts = [{"partnership": n, "class": "ordinary", "part": "V", "income": Decimal(i), "loss": Decimal(l),
             "prior": Decimal(0)} for n, i, l in (("A", 0, 9000), ("B", 0, 16000), ("C", 4000, 0))]
    rows = schedule_k1.allocate_8582(acts, Decimal(-21000), Decimal(0))
    assert [r["unallowed"] for r in rows] == [7560, 13440, 0]


def test_the_report_shows_the_carryforwards(kb):
    from irontax.pipeline import render_markdown
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 120000},
                  "partnership_k1s": [rental()]}, kb)
    text = render_markdown(wp)
    assert "## Schedule K-1s (carried to next year)" in text and "Form 8582: line 3" in text
    assert wp.to_dict()["schedule_k1"]["form_8582"]["activities"][0]["unallowed"] == 15000



def test_form_6198_part_iii_for_a_partner():
    # Part II gives 10,000 (as above); Part III 18,000 (line 19b): 18,000 of the 25,000 loss is deductible.
    a = k1(beginning_basis=30000, liabilities_begin=20000, liabilities_end=20000, box1=-25000, all_at_risk=False,
           at_risk={"nonrecourse_begin": 20000, "nonrecourse_end": 20000,
                    "part_iii": {"line15": 15000, "line16": 4000, "line18": 1000}})
    f6198 = schedule_k1.prepare([a], 2025)["rows"][0]["form_6198"]
    assert (f6198["line10b"], f6198["line19b"], f6198["line20"], f6198["line21"]) == (10000, 18000, 18000, -18000)


def test_box_13_contributions_reduce_basis_and_go_to_pub_526_worksheet_2():
    # Line 7 = 10,000 + 20,000 = 30,000; line 15j = 6,000 + 1,000 = 7,000 allowed; line 18 = 23,000.
    r = schedule_k1.prepare([k1(box1=20000, box13a=6000, box13c=1000, property_basis_equals_amount=True)], 2025)
    w, f = r["rows"][0]["worksheet"], r["facts"]
    assert (w["line15j"], w["line18"]) == (7000, 23000)
    assert (f["charity_cash_50pct_org"], f["charity_noncash_50pct_org"]) == (6000, 1000)
    assert f["k1_nonpassive_income"] == 20000 and not r["passive"]


def test_box_13_contributions_limited_by_basis_carry_forward():
    # Line 14 = 4,000 for 6,000 + 2,000: ordinary 3,000 and contributions 1,000 allowed; 3,000 and 1,000 suspended.
    r = schedule_k1.prepare([k1(beginning_basis=4000, box1=-6000, box13b=2000)], 2025)
    w, f = r["rows"][0]["worksheet"], r["facts"]
    assert (w["line15j"], w["suspended"]["contributions_b"], w["suspended"]["ordinary"]) == (1000, 1000, 3000)
    assert f["charity_other_non_50pct_org"] == 1000 and f["k1_business_losses"] == 3000
    f = schedule_k1.prepare([k1(box1=5000, prior_suspended={"contributions_b": 1000})], 2026)["facts"]
    assert f["charity_other_non_50pct_org"] == 1000


@pytest.mark.parametrize("kw, name", [
    ({"box13d": 100}, "charity_other_non_50pct_org"), ({"box13e": 100}, "charity_cg_property_50pct_org_fmv"),
    ({"box13f": 100}, "charity_cg_property_non_50pct_org"),
    ({"box13g": 100, "qualified_farmer": True}, "charity_qcc_farmer_100pct"),
    ({"box13g": 100, "qualified_farmer": False}, "charity_qcc_other"),
])
def test_each_box_13_code_has_its_worksheet_2_line(kw, name):
    assert schedule_k1.prepare([k1(property_basis_equals_amount=True, **kw)], 2025)["facts"][name] == 100


@pytest.mark.parametrize("kw, message", [
    ({"beginning_basis": 1000, "box13a": 1000, "box13b": 1000}, "more than one code"),
    ({"box13g": 100, "property_basis_equals_amount": True}, "qualified_farmer"),
    ({"box13c": 100}, "property_basis_equals_amount"),
    ({"box13e": 100, "property_basis_equals_amount": False}, "adjusted basis differs"),
    ({"box13a": -5}, "box13a can't be negative"),
])
def test_box_13_refusals(kw, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1.prepare([k1(**kw)], 2025)


def test_box_13_contributions_on_the_return(kb):
    # AGI = 100,000 + 20,000 = 120,000. Pub. 526 Worksheet 2: line 13 (cash, 60%) 6,000; line 24 (30%) = smaller of
    # 60,000 - 6,000, 36,000 and 40,000 = 36,000; deduction 42,000, carryover 4,000. Schedule A = 10,000 (SALT) +
    # 9,000 + 42,000 = 61,000.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "salt_income_or_sales_taxes": 10000,
                                        "mortgage_interest_form_1098": 9000},
            "partnership_k1s": [k1(beginning_basis=50000, box1=20000, box13a=6000, box13d=40000,
                                   property_basis_equals_amount=True)]}
    v = values(resolve(case, kb))
    assert (v["agi"], v["charitable_ws2_deduction"], v["charitable_ws2_carryover"]) == (120000, 42000, 4000)
    assert v["schedule_a_total"] == 61000 and v["uses_itemized"] is True


def test_box_13_code_h_investment_interest_goes_to_form_4952():
    # Worksheet line 15k: 2,000 allowed (basis 10,000 + 5,000); Form 4952 line 1 = 2,000; ending basis 13,000.
    r = schedule_k1.prepare([k1(box1=5000, box13h=2000)], 2025)
    w, f = r["rows"][0]["worksheet"], r["facts"]
    assert (w["line15k"], w["line18"], f["f4952_line1"]) == (2000, 13000, 2000)
    # Limited by basis: line 14 3,000 for 6,000 + 3,000: 2,000 ordinary and 1,000 interest; 1,000 suspended.
    r = schedule_k1.prepare([k1(beginning_basis=3000, box1=-6000, box13h=3000)], 2025)
    assert r["facts"]["f4952_line1"] == 1000 and r["rows"][0]["worksheet"]["suspended"]["investment_interest"] == 2000
    with pytest.raises(ValueError, match="Form 6198"):
        schedule_k1.prepare([k1(box1=-100, box13h=10, all_at_risk=False,
                                at_risk={"nonrecourse_begin": 0, "nonrecourse_end": 0})], 2025)


def test_box_13_code_h_on_the_return(kb):
    # Form 4952: line 1 = 6,000 from the K-1; line 4a 4,000 (stated); line 8 = 4,000 on Schedule A line 9, line 7
    # 2,000. Schedule A = 10,000 + 9,000 + 4,000 = 23,000.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "salt_income_or_sales_taxes": 10000,
                                        "mortgage_interest_form_1098": 9000, "f4952_line4a": 4000},
            "partnership_k1s": [k1(beginning_basis=50000, box1=20000, box13h=6000)]}
    v = values(resolve(case, kb))
    assert (v["form_4952_line8"], v["form_4952_line7"], v["schedule_a_total"]) == (4000, 2000, 23000)


def test_box_20_codes_a_and_b_go_to_form_4952_lines_4a_and_5(kb):
    # Form 4952: line 1 6,000 (box 13 code H); line 4a = 1,000 stated + 3,500 (box 20 code A) = 4,500; line 5 500
    # (box 20 code B); line 6 4,000; line 8 4,000; line 7 2,000. Basis is not changed by codes A and B.
    r = schedule_k1.prepare([k1(box1=5000, box20a=3500, box20b=500)], 2025)
    assert (r["facts"]["f4952_k1_line4a"], r["facts"]["f4952_k1_line5"]) == (3500, 500)
    assert r["rows"][0]["worksheet"]["line18"] == 15000
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "salt_income_or_sales_taxes": 10000,
                                        "mortgage_interest_form_1098": 9000, "f4952_line4a": 1000},
            "partnership_k1s": [k1(beginning_basis=50000, box1=20000, box13h=6000, box20a=3500, box20b=500)]}
    v = values(resolve(case, kb))
    assert (v["form_4952_line8"], v["form_4952_line7"]) == (4000, 2000)


def test_box_21_foreign_taxes_reduce_basis_and_the_credit_comes_from_k3():
    # Worksheet line 15d: 300 allowed (basis 10,000 + 5,000); ending basis 14,700. Nothing goes to Form 1116.
    r = schedule_k1.prepare([k1(box1=5000, box21=300, foreign_taxes_from_k3_given=True)], 2025)
    w = r["rows"][0]["worksheet"]
    assert (w["foreign_taxes_allowed"], w["line18"]) == (300, 14700)
    assert r["facts"].get("ftc_passive_taxes", 0) == 0
    with pytest.raises(ValueError, match="foreign_taxes_from_k3_given must be given"):
        schedule_k1.prepare([k1(box1=5000, box21=300)], 2025)
    with pytest.raises(ValueError, match="credited from Schedule K-3"):
        schedule_k1.prepare([k1(box1=5000, box21=300, foreign_taxes_from_k3_given=False)], 2025)
    # Basis 1,000 against a 2,000 loss and 500 of foreign taxes: the limit reduces them, refused by name.
    with pytest.raises(ValueError, match="basis limit reduces"):
        schedule_k1.prepare([k1(beginning_basis=1000, box1=-2000, box21=500, foreign_taxes_from_k3_given=True)], 2025)
    with pytest.raises(ValueError, match="basis limit reduces"):
        schedule_k1.prepare([k1(box1=5000, prior_suspended={"foreign_taxes": 100}, foreign_taxes_from_k3_given=True)],
                            2025)


def test_box_13_code_i_royalty_deductions_on_schedule_e_line_19():
    # Worksheet line 15l: 1,200 allowed (basis 10,000 + 5,000); Schedule E royalties 5,000 - 1,200 = 3,800, also in
    # net investment income; ending basis 13,800.
    r = schedule_k1.prepare([k1(box7=5000, box13i=1200)], 2025)
    w, f = r["rows"][0]["worksheet"], r["facts"]
    assert (w["line15l"], w["line18"], f["k1_royalties"], f["f8960_line4_k1"]) == (1200, 13800, 3800, 3800)
    # Basis 1,000 for a 3,000 loss and 1,000 of royalty deductions: 250 allowed, 750 suspended.
    r = schedule_k1.prepare([k1(beginning_basis=1000, box1=-3000, box13i=1000)], 2025)
    assert r["facts"]["k1_royalties"] == -250 and r["rows"][0]["worksheet"]["suspended"]["royalty_deductions"] == 750


def test_box_11_code_c_section_1256_contracts_go_to_form_6781(kb):
    # A gain increases basis (worksheet line 4k): 10,000 + 5,000 = 15,000; Form 6781 line 1 5,000.
    r = schedule_k1.prepare([k1(box11c=5000)], 2025)
    assert (r["rows"][0]["worksheet"]["line18"], r["facts"]["f6781_k1_line1"]) == (15000, 5000)
    # A loss is limited by basis (line 15h): 1,000 for 3,000 + 1,000 of losses: 250 allowed, 750 suspended.
    r = schedule_k1.prepare([k1(beginning_basis=1000, box1=-3000, box11c=-1000)], 2025)
    assert r["facts"]["f6781_k1_line1"] == -250 and r["rows"][0]["worksheet"]["suspended"]["other_loss"] == 750
    with pytest.raises(ValueError, match="Form 6198"):
        schedule_k1.prepare([k1(box1=-100, box11c=-10, all_at_risk=False,
                                at_risk={"nonrecourse_begin": 0, "nonrecourse_end": 0})], 2025)
    # On the return: Form 6781 line 8 = 40% of 10,000, line 9 = 60%.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000},
            "partnership_k1s": [k1(box11c=10000)]}
    v = values(resolve(case, kb))
    assert (v["form_6781_line8"], v["form_6781_line9"], v["capital_gain_line7"]) == (4000, 6000, 10000)


def test_box_11_code_e_cancellation_of_debt_on_schedule_1_line_8c(kb):
    # Schedule 1 line 8c (other income) 4,000; basis 10,000 + 4,000 = 14,000 (worksheet line 4k).
    cod = dict(cod_excluded_under_section_108=False, cod_debt_allocable_to_passive=False)
    r = schedule_k1.prepare([k1(box11e=4000, **cod)], 2025)
    assert (r["facts"]["other_income"], r["rows"][0]["worksheet"]["line18"]) == (4000, 14000)
    with pytest.raises(ValueError, match="cod_excluded_under_section_108 must be given"):
        schedule_k1.prepare([k1(box11e=4000)], 2025)
    with pytest.raises(ValueError, match="Form 982"):
        schedule_k1.prepare([k1(box11e=4000, **{**cod, "cod_excluded_under_section_108": True})], 2025)
    with pytest.raises(ValueError, match="passive activity income"):
        schedule_k1.prepare([k1(box11e=4000, **{**cod, "cod_debt_allocable_to_passive": True})], 2025)
    # On the return: AGI = 100,000 wages + 4,000.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000},
            "partnership_k1s": [k1(box11e=4000, **cod)]}
    assert values(resolve(case, kb))["agi"] == 104000


def test_box_11_code_j_recoveries_of_tax_benefit_items(kb):
    # Partner's Instructions, code J: Schedule 1 line 8z "to the extent it reduced your tax in the prior tax year".
    # A 3,000 recovery of which 1,800 reduced last year's tax: other income 1,800; basis 10,000 + 3,000 = 13,000.
    j = dict(box11j=3000, box11j_taxable=1800, tax_benefit_recovery_passive=False)
    r = schedule_k1.prepare([k1(**j)], 2025)
    assert (r["facts"]["other_income"], r["rows"][0]["worksheet"]["line18"]) == (1800, 13000)
    with pytest.raises(ValueError, match="give box11j_taxable"):
        schedule_k1.prepare([k1(box11j=3000, tax_benefit_recovery_passive=False)], 2025)
    with pytest.raises(ValueError, match="from 0 up to the code J amount"):
        schedule_k1.prepare([k1(**{**j, "box11j_taxable": 3500})], 2025)
    with pytest.raises(ValueError, match="tax_benefit_recovery_passive must be given"):
        schedule_k1.prepare([k1(box11j=3000, box11j_taxable=1800)], 2025)
    with pytest.raises(ValueError, match="Form 8582"):
        schedule_k1.prepare([k1(**{**j, "tax_benefit_recovery_passive": True})], 2025)
    # On the return: AGI = 100,000 wages + 1,800.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000}, "partnership_k1s": [k1(**j)]}
    assert values(resolve(case, kb))["agi"] == 101800


def test_box_13_code_r_ira_payments_join_the_ira_deduction(kb):
    # Partner's Instructions, code R: payments to your IRA follow the Schedule 1 line 20 instructions. 7,000 paid to
    # your traditional IRA, wages 60,000, not covered by a plan at work: the 2025 IRA Deduction Worksheet allows the
    # 7,000 limit in full. AGI = 60,000 + 10,000 (box 1) - 7,000 = 63,000.
    r = schedule_k1.prepare([k1(box1=10000, material_participation=True, trading_business=False,
                                box13r_ira=7000)], 2025)
    assert r["facts"]["ira_contributions_you"] == 7000 and r["rows"][0]["worksheet"]["line18"] == 20000
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "ira_covered_you": False,
                                        "ira_age_50_you": False},
            "partnership_k1s": [k1(box1=10000, material_participation=True, trading_business=False, box13r_ira=7000)]}
    assert values(resolve(case, kb))["agi"] == 63000
    with pytest.raises(ValueError, match="Schedule 1 line 16"):
        schedule_k1.prepare([k1(box13r_plan=5000)], 2025)


def test_box_11_code_k_gambling_gains_and_losses(kb):
    # Gains 5,000 raise basis (line 4k): 10,000 + 5,000 = 15,000; losses 7,000 allowed; line 18 8,000.
    g = dict(gambling_trade_or_business=False)
    r = schedule_k1.prepare([k1(box11k_gains=5000, box11k_losses=7000, **g)], 2025)
    f = r["facts"]
    assert (f["gambling_winnings"], f["gambling_losses"], r["rows"][0]["worksheet"]["line18"]) == (5000, 7000, 8000)
    with pytest.raises(ValueError, match="gambling_trade_or_business must be given"):
        schedule_k1.prepare([k1(box11k_gains=5000)], 2025)
    with pytest.raises(ValueError, match="Form 8582"):
        schedule_k1.prepare([k1(box11k_gains=5000, gambling_trade_or_business=True, material_participation=False)],
                            2025)
    # On the return: AGI 100,000 + 5,000; Schedule A 12,000 taxes + 5,000 losses (held to the winnings) = 17,000.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "salt_real_estate_taxes": 12000},
            "partnership_k1s": [k1(box11k_gains=5000, box11k_losses=7000, **g)]}
    v = values(resolve(case, kb))
    assert (v["agi"], v["deduction"]) == (105000, 17000)



@pytest.mark.parametrize("year, losses, agi", [
    # A partnership in the trade or business of gambling: Schedule E line 28 column (k) 5,000, column (i) the losses to
    # the extent of the winnings: 3,000 -> AGI 100,000 + 2,000; 7,000 -> 5,000, AGI 100,000.
    (2025, 3000, 102000), (2025, 7000, 100000),
    # 2026, "allowable gambling losses": 90% of 3,000 = 2,700 -> AGI 102,300; 90% of 7,000 = 6,300, held to 5,000.
    (2026, 3000, 102300), (2026, 7000, 100000),
])
def test_box_11_code_k_from_a_gambling_business_goes_on_schedule_e(kb, year, losses, agi):
    case = {"tax_year": year, "facts": {"filing_status": "single", "wages": 100000},
            "partnership_k1s": [k1(box11k_gains=5000, box11k_losses=losses, gambling_trade_or_business=True)]}
    v = values(resolve(case, kb))
    assert v["agi"] == agi


def test_form_6198_refuses_other_income_boxes():
    # Box 11 code E income with amounts not at risk: Form 6198 would leave it out of the amount at risk.
    a = k1(beginning_basis=30000, liabilities_begin=20000, liabilities_end=20000, box1=-25000, box11e=500,
           all_at_risk=False, at_risk={"nonrecourse_begin": 20000, "nonrecourse_end": 20000})
    with pytest.raises(ValueError, match=r"Form 6198 with amounts other than box 1 \(box11e\)"):
        schedule_k1.prepare([a], 2025)


def test_box_11_code_b_involuntary_conversions_on_form_4684_line_34(kb):
    flags = dict(involuntary_conversion_passive=False, involuntary_conversion_gain_from_income_producing_property=False)
    r = schedule_k1.prepare([k1(box1=50000, box11b_business_loss=8000, box11b_gain=3000, **flags)], 2025)
    f = r["facts"]
    # Basis 10,000 + 50,000 + 3,000 (line 4k) = 63,000 less the 8,000 loss (line 15h) = 55,000.
    assert (f["f4684_k1_business_loss"], f["f4684_k1_gain"], r["rows"][0]["worksheet"]["line18"]) == (8000, 3000, 55000)
    assert f["f8960_line5b"] == 5000   # nonpassive, non-trading: the net line 34 loss comes back out of Form 8960
    # Basis 2,000 + 1,000 gain allows 3,000 of the 6,000 loss; 3,000 suspended as casualty_business_loss.
    r = schedule_k1.prepare([k1(beginning_basis=2000, box11b_business_loss=6000, box11b_gain=1000, **flags)], 2025)
    assert (r["facts"]["f4684_k1_business_loss"], r["rows"][0]["suspended"]["casualty_business_loss"]) == (3000, 3000)
    for key, match in (("involuntary_conversion_passive", "Form 8582"),
                       ("involuntary_conversion_gain_from_income_producing_property", "split")):
        with pytest.raises(ValueError, match=match):
            schedule_k1.prepare([k1(box11b_gain=1000, **{**flags, key: True})], 2025)
    with pytest.raises(ValueError, match="involuntary_conversion_passive must be given"):
        schedule_k1.prepare([k1(box11b_business_loss=1000)], 2025)
    # On the return: line 38a -5,000 to Form 4797 line 14; AGI 60,000 + 50,000 - 5,000.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(beginning_basis=100000, box1=50000, box11b_business_loss=8000, box11b_gain=3000,
                                   **flags)]}
    v = values(resolve(case, kb))
    assert (v["agi"], v["form_4797_ordinary_gain"]) == (105000, -5000)


def test_box_11_code_s_non_portfolio_capital_gain(kb):
    r = schedule_k1.prepare([k1(box9a=1000, box11s_long_term=4000, box11s_short_term=500)], 2025)
    f = r["facts"]
    assert (f["schedule_d_line5"], f["schedule_d_line12"], f["f8960_line5b"]) == (500, 5000, -4500)
    # A trading business keeps the gain in net investment income, and may report a loss.
    r = schedule_k1.prepare([k1(box11s_short_term=-2000, trading_business=True)], 2025)
    assert (r["facts"]["schedule_d_line5"], r["facts"]["f8960_line5b"]) == (-2000, 0)
    for kw, match in ((dict(box9a=1000, box11s_long_term=-500, trading_business=True), "opposite sign"),
                      (dict(box11s_long_term=500, material_participation=False), "passive activity"),
                      (dict(box11s_long_term=-500), "capital loss limit")):
        with pytest.raises(ValueError, match=match):
            schedule_k1.prepare([k1(**kw)], 2025)
    # NIIT: 250,000 wages; the 10,000 code S gain is not net investment income, the same gain in box 9a is.
    def niit(**boxes):
        case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 250000},
                "partnership_k1s": [k1(beginning_basis=20000, **boxes)]}
        return values(resolve(case, kb))["niit"]
    assert (niit(box11s_long_term=10000), niit(box9a=10000)) == (0, 380)


def test_box_11_code_s_on_the_return(kb):
    # Wages 80,000 + 10,000 long-term (Schedule D line 12): taxable 74,250, 64,250 ordinary (Tax Table 9,055)
    # plus 15% of 10,000.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 80000},
            "partnership_k1s": [k1(beginning_basis=20000, box11s_long_term=10000)]}
    v = values(resolve(case, kb))
    assert (v["agi"], v["total_tax"]) == (90000, 10555)


def test_box_17_amt_items_on_form_6251(kb):
    r = schedule_k1.prepare([k1(box1=20000, box17a=5000, box17b=-300, box17c=1000,
                                box17b_capital_or_section_1231=False)], 2025)
    assert r["facts"]["amt_other_adjustments"] == 5700
    for kw, match in ((dict(box1=1000, box17a=500, material_participation=False), "line 2m or 2n"),
                      (dict(beginning_basis=1000, box1=-5000, box17a=500), "line 2m or 2n"),
                      (dict(box2=1000, box17a=500, active_participation=True), "line 2m or 2n"),
                      (dict(box17b=500, box17b_capital_or_section_1231=True), "Part III")):
        with pytest.raises(ValueError, match=match):
            schedule_k1.prepare([k1(**kw)], 2025)
    # On the return: AMTI = taxable income 192,250 + standard deduction 15,750 + 100,000 (line 2l) = 308,000;
    # tentative minimum tax 26% x (308,000 - 88,100) = 57,174 less the regular tax 38,987.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000},
            "partnership_k1s": [k1(box1=10000, box17a=100000,
                                   qbi={"amount": 10000, "w2_wages": 0, "ubia": 0, "sstb": False})]}
    assert values(resolve(case, kb))["amt"] == 18187


def test_box_19_code_c_property_distribution_reduces_basis_at_line_8c():
    # Basis 10,000 + 5,000 (box 1) = 15,000; cash 3,000 (line 8a) and property 4,000 (line 8c): line 18 8,000.
    r = schedule_k1.prepare([k1(box1=5000, box19a=3000, box19c=4000, liquidating_distribution=False)], 2025)
    w = r["rows"][0]["worksheet"]
    assert (w["line8c"], w["line8d"], w["line18"], r["sales"]) == (4000, 7000, 8000, [])
    with pytest.raises(ValueError, match="liquidation"):
        schedule_k1.prepare([k1(box19c=1000, liquidating_distribution=True)], 2025)
    with pytest.raises(ValueError, match="section 732"):   # 15,000 - 3,000 cash leaves 12,000 for 13,000 of property
        schedule_k1.prepare([k1(box1=5000, box19a=3000, box19c=13000, liquidating_distribution=False)], 2025)


def test_box_19_code_d_matches_worksheet_line_9c():
    # Share of liabilities 20,000 -> 15,000: a 5,000 deemed distribution (line 9a, 9c).
    kw = dict(box1=5000, liabilities_begin=20000, liabilities_end=15000)
    r = schedule_k1.prepare([k1(box19d=5000, **kw)], 2025)
    assert (r["rows"][0]["worksheet"]["line9c"], r["rows"][0]["worksheet"]["line18"]) == (5000, 10000)
    with pytest.raises(ValueError, match="worksheet line 9c"):
        schedule_k1.prepare([k1(box19d=4000, **kw)], 2025)
    with pytest.raises(ValueError, match="from 2025"):
        schedule_k1.prepare([k1(box19d=5000, **kw)], 2024)


def test_box_20_code_n_is_information_unless_basis_limits_the_losses():
    with_n = schedule_k1.prepare([k1(box1=-4000, box20n=1500)], 2025)
    without = schedule_k1.prepare([k1(box1=-4000)], 2025)
    assert with_n["facts"] == without["facts"]   # already deducted in box 1
    with pytest.raises(ValueError, match="separate loss class"):   # basis 10,000 limits a 12,000 loss
        schedule_k1.prepare([k1(box1=-12000, box20n=1500)], 2025)
    with pytest.raises(ValueError, match="box20n can't be negative"):
        schedule_k1.prepare([k1(box20n=-1)], 2025)


def test_section_179_deduction_from_box_12(kb):
    # 2025 single, wages 60,000; box 1 20,000 and box 12 5,000 (nonpassive). Form 4562: line 6 5,000; line 11 is the
    # smaller of line 5 (2,500,000) or business income 20,000 + wages 60,000; line 12 = 5,000. Schedule E line 28:
    # 20,000 - 5,000 (column (j)) = 15,000; AGI 75,000.
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "f4562_business_income": 20000},
                  "partnership_k1s": [k1(box1=20000, box12=5000)]}, kb)
    v = values(wp)
    assert (v["agi"], v["form_4562_line12"]) == (75000, 5000), wp.calculation["missing_facts"]
    # A general partner's box 14 code A is reduced by the deduction on Schedule SE.
    f = schedule_k1.prepare([k1(box1=20000, box12=5000, box14a=20000, general_partner=True)], 2025)["facts"]
    assert (f["k1_nonpassive_income"], f["k1_se_earnings"]) == (15000, 15000)
    f = schedule_k1.prepare([k1(box1=20000, box12=5000, box14a=20000, general_partner=False)], 2025)["facts"]
    assert f["k1_se_earnings"] == 20000


@pytest.mark.parametrize("extra, message", [
    ({"material_participation": False}, "passive activity"),
    ({"all_at_risk": False, "at_risk": {}}, "not at risk"),
    ({"beginning_basis": 1000, "box1": -2000}, "basis limits"),
    ({"prior_suspended": {"section_179": 100}}, "basis limits or that was suspended"),
])
def test_section_179_deduction_refused_by_name(extra, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1.prepare([k1(**{"box1": 20000, "box12": 5000, **extra})], 2025)


def test_section_179_with_your_own_section_179_property_is_refused(kb):
    with pytest.raises(ValueError, match="divided among them"):
        resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "f4562_line8": 1000,
                                             "f4562_line2": 1000, "f4562_business_income": 20000},
                 "partnership_k1s": [k1(box1=20000, box12=5000)]}, kb)


def test_box_14_codes_b_and_c_are_information(kb):
    # Gross farming income (code B) goes on Schedule E line 42 as information: the return then states the Form 2210-F
    # test; gross nonfarm income (code C) serves only the optional method. Neither changes AGI (60,000 + 20,000).
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(box1=20000, box14b=50000, box14c=30000, se_optional_method=False)]}
    with pytest.raises(ValueError, match="farmer_or_fisherman_2210f"):
        resolve(case, kb)
    case["facts"]["farmer_or_fisherman_2210f"] = False
    assert values(resolve(case, kb))["agi"] == 80000
    # With se_optional_method, codes B and C are the partner's gross income for Schedule SE Part II, and box 14 code A
    # of a farm partnership is a net farm profit (Instructions for Schedule SE, Part II).
    found = schedule_k1.prepare([k1(box1=20000, box14a=20000, box14c=30000, se_optional_method=True,
                                    farm_partnership=False)], 2025)["facts"]
    assert (found["se_gross_nonfarm_income"], found["se_gross_farm_income"], found["k1_se_farm_earnings"]) == (30000, 0, 0)
    with pytest.raises(ValueError, match="farm_partnership must be given"):
        schedule_k1.prepare([k1(box1=20000, box14a=20000, box14c=30000, se_optional_method=True)], 2025)


# TODO 13.16 part 43: box 15 credits on the Form 3800 Part III lines the Partner's Instructions name.
def test_box_15_credits_go_to_form_3800_part_iii():
    f = schedule_k1.prepare([k1(box1=20000, box15a=100, box15c=1000, box15i=200, box15j=300, box15k=400, box15m=500,
                                box15n=600, box15o=70, credits_from_passive_activity=False,
                                research_credit_eligible_small_business=False)], 2025)["facts"]
    assert (f["gbc_current_nonpassive"], f["gbc_specified_current"], f["federal_withholding"]) == (1000, 2100, 70)
    f = schedule_k1.prepare([k1(box1=20000, box15m=500, credits_from_passive_activity=False,
                                research_credit_eligible_small_business=True)], 2026)["facts"]
    assert (f["gbc_current_nonpassive"], f["gbc_specified_current"]) == (0, 500)

    # Codes P-U: unused investment credits from cooperatives, through Form 3468 to Form 3800 Part III lines 1a, 1d,
    # 1o, 1v (other credits) and 4a, 4k (specified credits).
    f = schedule_k1.prepare([k1(box1=20000, box15p=1, box15q=2, box15r=4, box15s=8, box15t=16, box15u=32,
                                credits_from_passive_activity=False)], 2024)["facts"]
    assert (f["gbc_current_nonpassive"], f["gbc_specified_current"]) == (15, 48)
    f = schedule_k1.prepare([k1(box1=20000, box15t=16, credits_from_passive_activity=True)], 2024)["facts"]
    assert (f["f8582cr_line4a_specified"], f["gbc_specified_current"]) == (16, 0)   # Form 8582-CR line 4a
    # Code AC: Form 8864 line 10, then line 11 to Form 3800 Part III line 1l (or 1ff for SAF), 2025 onward.
    f = schedule_k1.prepare([k1(box1=20000, box15ac=250, credits_from_passive_activity=False,
                                small_agri_biodiesel_statement=False)], 2025)["facts"]
    assert f["gbc_current_nonpassive"] == 250
    with pytest.raises(ValueError, match="15-million-gallon"):
        schedule_k1.prepare([k1(box1=20000, box15ac=250, credits_from_passive_activity=False,
                                small_agri_biodiesel_statement=True)], 2026)
    with pytest.raises(ValueError, match="Form 8864 instructions for that year"):
        schedule_k1.prepare([k1(box1=20000, box15ac=250, credits_from_passive_activity=False,
                                small_agri_biodiesel_statement=False)], 2024)

def test_box_15_credits_reach_the_return(kb):
    # 2025 single, wages 60,000 and box 1 20,000; a 1,000 work opportunity credit (code J, a specified credit) and 50
    # of backup withholding (code O).
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "federal_withholding": 5000},
            "partnership_k1s": [k1(box1=20000, box15j=1000, box15o=50, credits_from_passive_activity=False)]}
    base = values(resolve({**case, "partnership_k1s": [k1(box1=20000)]}, kb))
    v = values(resolve(case, kb))
    assert v["total_payments"] - base["total_payments"] == 50
    assert (base.get("general_business_credit", 0), v["general_business_credit"]) == (0, 1000)


def test_box_15_code_h_on_schedule_3_line_13a(kb):
    # Code H: "Report these taxes on Schedule 3 (Form 1040), Part II, line 13a" -- a payment (Form 1040 line 31), added
    # to the stated other refundable credits; not a passive activity credit, so no Form 8582-CR question.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "other_refundable_credits": 40},
            "partnership_k1s": [k1(box1=20000, box15h=300)]}
    base = values(resolve({**case, "partnership_k1s": [k1(box1=20000)]}, kb))
    v = values(resolve(case, kb))
    assert v["total_payments"] - base["total_payments"] == 300


@pytest.mark.parametrize("extra, message", [
    ({"box15c": 100, "credits_from_passive_activity": True}, "low_income_housing_before_1990"),
    ({"box15j": -1, "credits_from_passive_activity": False}, "can't be negative"),
    ({"box15e": 100}, "credits_from_passive_activity"),
])
def test_box_15_refusals(extra, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1.prepare([k1(**{"box1": 20000, **extra})], 2025)


# TODO 13.16 part 44: the other credit codes whose Form 3800 Part III line the Partner's Instructions name.
def test_box_15_production_and_employer_credits():
    f = schedule_k1.prepare([k1(box1=20000, box15v=100, box15aa=200, box15bb=300, box15aj=400, box15w=50,
                                credits_from_passive_activity=False)], 2024)["facts"]
    assert (f["gbc_current_nonpassive"], f["gbc_specified_current"]) == (350, 700)
    # Code L, the empowerment zone employment credit: Form 8844 line 3.
    f = schedule_k1.prepare([k1(box1=20000, box15l=900, credits_from_passive_activity=False)], 2025)["facts"]
    assert f["ez_passthrough"] == 900


def test_box_15_code_l_reaches_form_3800(kb):
    # 2025 single, wages 60,000 and box 1 20,000: total tax 9,055 less the 900 empowerment zone credit.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(box1=20000, box15l=900, credits_from_passive_activity=False)]}
    v = values(resolve(case, kb))
    assert (v["general_business_credit"], v["total_tax"]) == (900, 8155)


# TODO 13.16 part 46: box 20 codes V, AE, AF, AG and AY as information.
def test_box_20_information_codes(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["partnership_k1s"] = [k1(box1=20000, box20v=5000, box20ae=3000, box20af=100, box20ag=6000000,
                                  box20ay=10, form_8990_required=False)]
    v = values(resolve(case, kb))
    assert (v["agi"], v["total_tax"]) == (base["agi"], base["total_tax"])
    with pytest.raises(ValueError, match="Form 8990"):
        schedule_k1.prepare([k1(box1=20000, box20ag=6000000, form_8990_required=True)], 2025)
    with pytest.raises(ValueError, match="form_8990_required"):
        schedule_k1.prepare([k1(box1=20000, box20ae=1)], 2025)
    # Codes AN (farm income averaging information) and AO (PTP information).
    case["partnership_k1s"] = [k1(box1=20000, box20an=30000, box20ao=5, farm_income_averaging=False)]
    v = values(resolve(case, kb))
    assert (v["agi"], v["total_tax"]) == (base["agi"], base["total_tax"])
    # With farm income averaging the return elects Schedule J, and the elected farm income (line 2a) is asked.
    assert schedule_k1.prepare([k1(box1=20000, box20an=30000, farm_income_averaging=True)], 2025)["farm_income_averaging"]
    case["partnership_k1s"] = [k1(box1=20000, box20an=30000, farm_income_averaging=True)]
    wp = resolve(case, kb)
    assert "sj_elected_farm_income" in wp.calculation["missing_facts"]
    with pytest.raises(ValueError, match="schedule_j_elected is false"):
        resolve({**case, "facts": {**case["facts"], "schedule_j_elected": False}}, kb)
    # Codes X (payment obligations), AA (section 704(c) information), AX (CAMT) and AJ (the excess business loss
    # statement, which the Form 461 screen covers): information.
    case["partnership_k1s"] = [k1(box1=20000, box20x=50000, box20aa=4000, box20ax=20000, box20aj=90000)]
    v = values(resolve(case, kb))
    assert (v["agi"], v["total_tax"]) == (base["agi"], base["total_tax"])


# TODO 13.16 part 49: box 20 code AQ, conservation reserve program payments (Schedule SE line 1b).
def test_box_20_code_aq_comes_off_self_employment_earnings():
    f = schedule_k1.prepare([k1(box1=30000, box14a=30000, box20aq=8000, social_security_benefits_received=True)],
                            2025)["facts"]
    assert f["k1_se_earnings"] == 22000
    f = schedule_k1.prepare([k1(box1=30000, box14a=30000, box20aq=8000, social_security_benefits_received=False)],
                            2025)["facts"]
    assert f["k1_se_earnings"] == 30000


# TODO 13.16 part 51: box 20 code AI, section 409A interest and additional tax (Schedule 2 line 17h).
def test_box_20_code_ai_is_an_other_tax(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["partnership_k1s"] = [k1(box1=20000, box20ai=1234)]
    v = values(resolve(case, kb))
    assert v["agi"] == base["agi"]
    assert v["total_tax"] == base["total_tax"] + 1234
    case["facts"]["other_taxes"] = 100   # a stated Schedule 2 tax is kept and the K-1's is added
    assert values(resolve(case, kb))["total_tax"] == base["total_tax"] + 1334


# TODO 13.16 part 53: box 20 code S, capital construction fund nonqualified withdrawals (Schedule 2 line 17z).
def test_box_20_code_s_ccf_withdrawals(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["partnership_k1s"] = [k1(box1=20000, box20s=10000, ccf_tax_and_interest=3950)]
    v = values(resolve(case, kb))
    assert v["agi"] == base["agi"]
    assert v["total_tax"] == base["total_tax"] + 3950
    with pytest.raises(ValueError, match="ccf_tax_and_interest"):
        schedule_k1.prepare([k1(box1=20000, box20s=10000)], 2025)


# TODO 13.16 part 54: box 13 code AB, the penalty on early withdrawal of savings (worksheet line 15p, Schedule 1
# line 18), limited by basis.
def test_box_13_code_ab_early_withdrawal_penalty(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["partnership_k1s"] = [k1(box1=20000, box13ab=300)]
    assert values(resolve(case, kb))["agi"] == base["agi"] - 300
    # Basis of 100 (no income): the 300 is limited to 100 and 200 is suspended.
    r = schedule_k1.prepare([k1(beginning_basis=100, box13ab=300)], 2025)
    assert r["facts"]["other_adjustments"] == 100
    assert r["rows"][0]["worksheet"]["suspended"]["early_withdrawal_penalty"] == 200


# TODO 13.16 part 55: box 13 code AE, portfolio deductions: they reduce basis (worksheet line 15o) but an individual
# can't deduct them.
def test_box_13_code_ae_reduces_basis_only(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["partnership_k1s"] = [k1(box1=20000, box13ae=700)]
    v = values(resolve(case, kb))
    assert (v["agi"], v["total_tax"]) == (base["agi"], base["total_tax"])
    w = schedule_k1.prepare([k1(beginning_basis=1000, box1=0, box13ae=700)], 2025)["rows"][0]["worksheet"]
    assert (w["line15o"], w["line18"]) == (700, 300)


# TODO 13.16 part 56: box 13 code AC, interest expense allocated to debt-financed distributions, by the use of the
# proceeds.
def test_box_13_code_ac_by_use_of_proceeds():
    inv = schedule_k1.prepare([k1(box1=20000, box13h=100, box13ac=400,
                                  debt_financed_distribution_use="investment")], 2025)
    assert inv["rows"][0]["worksheet"]["line15k"] == 500
    personal = schedule_k1.prepare([k1(box1=20000, box13ac=400, debt_financed_distribution_use="personal")], 2025)
    w = personal["rows"][0]["worksheet"]
    assert (w["line15d"]["personal_interest"], w["line18"]) == (400, 10000 + 20000 - 400)
    assert personal["facts"]["f4952_line1"] == 0 and personal["facts"]["other_adjustments"] == 0
    with pytest.raises(ValueError, match="debt_financed_distribution_use"):
        schedule_k1.prepare([k1(box1=20000, box13ac=400)], 2025)
    with pytest.raises(ValueError, match="Schedule E line 28"):
        schedule_k1.prepare([k1(box1=20000, box13ac=400, debt_financed_distribution_use="business")], 2025)
    with pytest.raises(ValueError, match="box13ac_personal"):
        schedule_k1.prepare([k1(box1=20000, box13ac_personal=1)], 2025)


# TODO 13.16 part 57: box 13 code AD, interest on a working interest in oil or gas.
def test_box_13_code_ad_oil_gas_interest():
    r = schedule_k1.prepare([k1(box1=20000, box13ad=250, material_participation=False)], 2025)
    assert r["rows"][0]["worksheet"]["line15k"] == 250
    with pytest.raises(ValueError, match="Schedule E line 28"):
        schedule_k1.prepare([k1(box1=20000, box13ad=250)], 2025)


# TODO 13.16 part 58: box 11 code R, specially allocated ordinary gain, on Form 4797 Part II line 10.
def test_box_11_code_r_specially_allocated_ordinary_gain(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["partnership_k1s"] = [k1(box1=20000, box11r=5000)]
    assert values(resolve(case, kb))["agi"] == base["agi"] + 5000
    r = schedule_k1.prepare([k1(box1=20000, box11r=5000)], 2025)
    assert (r["facts"]["f4797_ordinary"], r["facts"]["f8960_line5b"]) == (5000, -5000)
    assert r["rows"][0]["worksheet"]["line18"] == 10000 + 20000 + 5000
    with pytest.raises(ValueError, match="Form 8582"):
        schedule_k1.prepare([k1(box1=20000, box11r=5000, material_participation=False)], 2025)
    with pytest.raises(ValueError, match="limited by basis"):
        schedule_k1.prepare([k1(box1=20000, box11r=-5000)], 2025)



# TODO 13.16 part 60: box 11 code L, income or gain from a section 751(b) distribution, on Form 4797 line 10 as code R.
def test_box_11_code_l_section_751b_distribution_gain(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["partnership_k1s"] = [k1(box1=20000, box11l=3000)]
    assert values(resolve(case, kb))["agi"] == base["agi"] + 3000
    r = schedule_k1.prepare([k1(box1=20000, box11l=3000, box11r=1000)], 2025)
    assert (r["facts"]["f4797_ordinary"], r["facts"]["f8960_line5b"]) == (4000, -4000)
    assert r["rows"][0]["worksheet"]["line18"] == 10000 + 20000 + 4000
    with pytest.raises(ValueError, match="code L.*Form 8582"):
        schedule_k1.prepare([k1(box1=20000, box11l=3000, material_participation=False)], 2025)
    with pytest.raises(ValueError, match="section 751.b. distribution loss"):
        schedule_k1.prepare([k1(box1=20000, box11l=-3000)], 2025)

# TODO 13.16 part 59: box 11 code Q, Fannie Mae or Freddie Mac qualified preferred stock, on Schedule D line 5 or 12.
def test_box_11_code_q_fannie_freddie_preferred_stock():
    r = schedule_k1.prepare([k1(box1=20000, box9a=1000, box11q_short_term=-300, box11q_long_term=2000,
                                financial_institution=False)], 2025)
    assert (r["facts"]["schedule_d_line5"], r["facts"]["schedule_d_line12"]) == (-300, 3000)
    with pytest.raises(ValueError, match="Rev. Proc. 2008-64"):
        schedule_k1.prepare([k1(box1=20000, box11q_long_term=2000, financial_institution=True)], 2025)
    with pytest.raises(ValueError, match="financial_institution"):
        schedule_k1.prepare([k1(box1=20000, box11q_long_term=2000)], 2025)


# TODO 13.16 part 62: box 13 code L, deductions allocable to portfolio income (other), on Schedule A line 16 after the
# basis limit (worksheet line 15o); not for Form 1040 filers from 2026.
def test_box_13_code_l_portfolio_deductions_other(kb):
    r = schedule_k1.prepare([k1(box1=20000, box13l=1500)], 2025)
    assert r["facts"]["other_itemized_deductions"] == 1500
    assert r["rows"][0]["worksheet"]["line15o"] == 1500
    assert r["rows"][0]["worksheet"]["line18"] == 10000 + 20000 - 1500
    # Limited by basis: 1,000 of basis against a 3,000 ordinary loss and the 1,500 (pro rata 2/3 and 1/3).
    r = schedule_k1.prepare([k1(beginning_basis=1000, box1=-3000, box13l=1500)], 2025)
    assert (r["facts"]["other_itemized_deductions"], r["rows"][0]["worksheet"]["suspended"]["portfolio_other"]) == \
        (Decimal("333.33"), Decimal("1166.67"))
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000, "mortgage_interest_form_1098": 20000},
            "partnership_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["partnership_k1s"] = [k1(box1=20000, box13l=1500)]
    assert values(resolve(case, kb))["schedule_a_total"] == base["schedule_a_total"] + 1500
    with pytest.raises(ValueError, match="doesn't apply to Form 1040"):
        schedule_k1.prepare([k1(box1=20000, box13l=1500)], 2026)


# TODO 13.16 part 64: box 13 code M, medical insurance the partnership paid, on Form 7206 line 1.
def test_box_13_code_m_medical_insurance_on_form_7206(kb):
    r = schedule_k1.prepare([k1(box1=40000, box14a=40000, box13m=6000)], 2025)
    assert r["facts"]["f7206_premiums"] == 6000 and r["rows"][0]["worksheet"]["line18"] == 10000 + 40000
    # Schedule SE: 40,000 x .9235 = 36,940; tax 4,580.56 + 1,071.26 = 5,651.82, half 2,825.91. Form 7206 line 14 is
    # the 6,000 (under 40,000 - 2,825.91). AGI 40,000 - 2,825.91 - 6,000 = 31,174.09.
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "f7206_line4": 40000, "f7206_line5": 40000},
            "partnership_k1s": [k1(box1=40000, box14a=40000, box13m=6000)]}
    assert values(resolve(case, kb))["agi"] == Decimal("31174.09")
    with pytest.raises(ValueError, match="box13m .* can't be negative"):
        schedule_k1.prepare([k1(box1=40000, box13m=-1)], 2025)


# TODO 13.16 part 65: box 13 code N, educational assistance benefits, on Schedule E line 28 up to $5,250.
def test_box_13_code_n_educational_assistance_on_schedule_e(kb):
    r = schedule_k1.prepare([k1(box1=40000, box13n=6000, beginning_basis=50000)], 2025)
    assert r["facts"]["k1_educational_assistance"] == 6000 and r["rows"][0]["worksheet"]["line15p"] == 6000
    # Schedule E line 28: 40,000 - 5,250 (the limit; the other 750 may be Form 8863 expenses). No box 14: AGI 34,750.
    case = {"tax_year": 2025, "facts": {"filing_status": "single"},
            "partnership_k1s": [k1(box1=40000, box13n=6000, beginning_basis=50000)]}
    assert values(resolve(case, kb))["agi"] == Decimal("34750")
    with pytest.raises(ValueError, match="box 13 code N.*passive"):
        schedule_k1.prepare([k1(box1=40000, box13n=6000, material_participation=False)], 2025)
    with pytest.raises(ValueError, match="box13n .* can't be negative"):
        schedule_k1.prepare([k1(box1=40000, box13n=-1)], 2025)


# TODO 13.16 part 76: box 15 codes F and G (other rental real estate and other rental credits), on the Form 3800
# Part III line the partnership's statement identifies.
def test_box_15_codes_f_and_g_on_the_stated_form_3800_line():
    f = schedule_k1.prepare([k1(box1=20000, box15f=300, box15g=200, credits_from_passive_activity=False,
                                rental_credit_f_form_3800_line="1B", rental_credit_g_form_3800_line="4z")],
                            2025)["facts"]
    assert (f["gbc_current_nonpassive"], f["gbc_specified_current"]) == (300, 200)
    f = schedule_k1.prepare([k1(box2=1000, box15f=300, box15g=200, credits_from_passive_activity=True,
                                material_participation=False, active_participation=True,
                                passive_credits_from_rental_real_estate=False,
                                rental_credit_f_form_3800_line="1b", rental_credit_g_form_3800_line="4d")],
                            2025)["facts"]
    # Code F is rental real estate: line 1a with active participation; code G stays on line 4a.
    assert (f["f8582cr_line1a_other"], f["f8582cr_line4a_specified"], f["gbc_current_nonpassive"]) == (300, 200, 0)
    with pytest.raises(ValueError, match="rental_credit_f_form_3800_line"):
        schedule_k1.prepare([k1(box1=20000, box15f=300, credits_from_passive_activity=False)], 2025)
    with pytest.raises(ValueError, match="rental_credit_g_form_3800_line"):
        schedule_k1.prepare([k1(box1=20000, box15g=300, credits_from_passive_activity=False,
                                rental_credit_g_form_3800_line="3")], 2025)


# TODO 13.16 part 86: box 15 code AX, carbon oxide sequestration credit recapture: Form 8933, Form 4255 line 2a
# column (h); the part recapturing credit applied against tax (column (j)) is Schedule 2 line 1y (NEPE8933), in line
# 1z and Form 1040 line 17, before the nonrefundable credits.
def test_box_15_code_ax_is_a_schedule_2_line_1y_addition(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
            "partnership_k1s": [k1(box1=20000)]}
    base = values(resolve(case, kb))
    case["partnership_k1s"] = [k1(box1=20000, box15ax=900, box15ax_carryover=0)]
    v = values(resolve(case, kb))
    assert v["agi"] == base["agi"]
    assert v["total_tax"] == base["total_tax"] + 900
    case["partnership_k1s"] = [k1(box1=20000)]   # the same amount stated as Form 4255 column (j)
    case["facts"]["f4255_8933_recapture"] = 900
    assert values(resolve(case, kb))["total_tax"] == v["total_tax"]
    with pytest.raises(ValueError, match="box15ax_carryover"):
        schedule_k1.prepare([k1(box1=20000, box15ax=900)], 2025)
    with pytest.raises(ValueError, match="not tracked"):
        schedule_k1.prepare([k1(box1=20000, box15ax=900, box15ax_carryover=300)], 2025)
