"""Schedule K-1 (Form 1041) on the beneficiary's Form 1040: the computed boxes; the rest refused by name."""
from decimal import Decimal

import pytest

from irontax import schedule_k1_1041
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def values(wp):
    return {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}


def test_boxes_are_added_to_their_lines():
    r = schedule_k1_1041.prepare([
        {"estate_or_trust": "Smith Trust", "box1": 2000, "box2a": 3000, "box2b": 2000, "box3": 400, "box4a": 5000,
         "box4b": 1000, "box4c": 1500, "box10": 700, "box13b": 100},
        {"estate_or_trust": "Estate of Jones", "box1": 500, "box4a": 1000}], 2025)
    f = r["facts"]
    assert (f["taxable_interest"], f["ordinary_dividends"], f["qualified_dividends"], f["schedule_d_line5"],
            f["schedule_d_line12"], f["collectibles_gain_reported"], f["unrecaptured_1250_reported"],
            f["other_itemized_deductions"], f["federal_withholding"]) == (2500, 3000, 2000, 400, 6000, 1000, 1500, 700, 100)
    assert [row["estate_or_trust"] for row in r["rows"]] == ["Smith Trust", "Estate of Jones"]


@pytest.mark.parametrize("k1, message", [
    ({"box12k": 100}, "box 12 codes other than A-J"),
    ({"box11g": 100}, "box 11 codes other than A-F"),
    ({"box13f": 100}, "box 13 codes F, G, I-K, M-R and ZZ"),
    ({"box14c": 100}, "box 14 other than codes A, B, E, F, H and I"),
    ({"box2": 100}, "unknown key 'box2'"),
    ({"box1": -1}, "box1 can't be negative"),
    ({"box2a": 100, "box2b": 200}, "qualified dividends"),
    ({"box4a": 100, "box4b": 60, "box4c": 50}, "28% rate gain"),
])
def test_refusals(k1, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1_1041.prepare([{"estate_or_trust": "T", **k1}], 2025)
    with pytest.raises(ValueError, match="estate_or_trust"):
        schedule_k1_1041.prepare([{"box1": 1}], 2025)


def test_beneficiary_return_end_to_end(kb):
    # Single, 2025: wages 60,000 + K-1 interest 2,000, dividends 3,000 (2,000 qualified), long-term gain 5,000.
    # AGI 70,000; taxable income 70,000 - 15,750 = 54,250. Qualified Dividends and Capital Gain Tax Worksheet:
    # ordinary 47,250 -> Tax Table 5,435; 1,100 at 0% (to 48,350) and 5,900 at 15% = 885; total 6,320 (less than the
    # Tax Table on 54,250, 6,855). Payments: 5,000 withheld + 100 backup withholding (box 13 code B).
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "federal_withholding": 5000},
                  "estate_trust_k1s": [{"estate_or_trust": "Smith Trust", "box1": 2000, "box2a": 3000, "box2b": 2000,
                                        "box4a": 5000, "box13b": 100}]}, kb)
    v = values(wp)
    assert (v["agi"], v["taxable_income"], v["total_tax"], v["total_payments"]) == (70000, 54250, 6320, 5100)
    assert "i1041sk1-2025" in [a["id"] for a in wp.authorities]


def test_the_guard_still_reports_other_boxes(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "has_k1_income": True}}, kb)
    assert any(g["rule"] == "fed.ind.guard.k1" for g in wp.calculation["guards_fired"])


def test_unrecaptured_1250_gain_goes_to_worksheet_line_11(kb):
    # Box 4c is line 11 of the Unrecaptured Section 1250 Gain Worksheet, not line 5 (which is held to the Form 4797
    # gain). Single, 2025: wages 100,000 + 5,000 long-term gain, all unrecaptured section 1250 gain; taxable income
    # 105,000 - 15,750 = 89,250. The Schedule D Tax Worksheet taxes the 5,000 at up to 25%, so line 45 is the Tax Table
    # on 89,250 (89,250-89,300 row: 1,192.50 + 4,386 + 22% of 40,800 = 14,554.50), 14,555. (At 15%, as an ordinary
    # long-term gain, it would be 13,455 + 750 = 14,205.)
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000},
                  "estate_trust_k1s": [{"estate_or_trust": "T", "box4a": 5000, "box4c": 5000}]}, kb)
    assert values(wp)["total_tax"] == 14555


def test_capital_loss_carryovers_on_termination():
    f = schedule_k1_1041.prepare([{"estate_or_trust": "T", "box3": 1000, "box4a": 500, "box11c": 3000,
                                   "box11d": 2000}], 2025)["facts"]
    assert (f["schedule_d_line5"], f["schedule_d_line12"], f["beneficiary_lt_loss_carryover"]) == (-2000, -1500, 2000)
    with pytest.raises(ValueError, match="box11d can't be negative"):
        schedule_k1_1041.prepare([{"estate_or_trust": "T", "box11d": -5}], 2025)
    with pytest.raises(ValueError, match="box 11 codes other than A-F"):
        schedule_k1_1041.prepare([{"estate_or_trust": "T", "box11g": 5}], 2025)


def test_long_term_carryover_reduces_the_28_percent_gain(kb):
    # Single, 2025: wages 300,000; K-1 box 4a 10,000 (4,000 of it 28% rate gain, box 4b) and box 11 code D 4,000.
    # Schedule D line 15 = 6,000. 28% Rate Gain Worksheet: 4,000 - 4,000 (line 5, the code D carryover) = 0, so the
    # 6,000 is taxed at 15%. Taxable income 306,000 - 15,750 = 290,250; ordinary 284,250: 1,192.50 + 4,386 + 12,072.50
    # + 22,548 + 17,032 + 35% of 33,725 (11,803.75) = 69,034.75; plus 15% of 6,000 = 900: 69,934.75. (Leaving code D
    # out of line 5 would tax 4,000 at 28%: 70,454.75.)
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 300000},
                  "estate_trust_k1s": [{"estate_or_trust": "T", "box4a": 10000, "box4b": 4000, "box11d": 4000}]}, kb)
    assert values(wp)["regular_tax"] == Decimal("69934.75")


def test_nol_and_atnol_carryovers_on_termination(kb):
    f = schedule_k1_1041.prepare([{"estate_or_trust": "T", "box11e": 30000, "box11f": 28000,
                                   "nol_from_years_after_2017": True}], 2025)["facts"]
    assert (f["nol_carryover"], f["amt_atnol_carryover"]) == (30000, 28000)
    with pytest.raises(ValueError, match="nol_from_years_after_2017: true or false"):
        schedule_k1_1041.prepare([{"estate_or_trust": "T", "box11e": 1}], 2025)
    with pytest.raises(ValueError, match="before 2018"):
        schedule_k1_1041.prepare([{"estate_or_trust": "T", "box11e": 1, "nol_from_years_after_2017": False}], 2025)
    # Single, 2025: wages 100,000; box 11 code E 30,000 (after 2017). The 80% limit is 80% of 84,250 = 67,400, so the
    # 30,000 is deducted on Schedule 1 line 8a: AGI 70,000, taxable income 54,250, Tax Table 6,855. Code F (the ATNOL,
    # Form 6251 line 2f) is asked whenever there is an NOL deduction; AMTI is far below the 88,100 exemption.
    v = values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000},
                        "estate_trust_k1s": [{"estate_or_trust": "T", "box11e": 30000, "box11f": 30000,
                                              "nol_from_years_after_2017": True}]}, kb))
    assert (v["agi"], v["taxable_income"], v["total_tax"]) == (70000, 54250, 6855)


def test_estimated_tax_credit_is_a_january_15_payment(kb):
    f = schedule_k1_1041.prepare([{"estate_or_trust": "T", "box13a": 1000}], 2025)["facts"]
    assert (f["estimated_payments"], f["est_payment_q4"]) == (1000, 1000)
    # Form 1040 line 26: 9,000 withheld + 1,000 from box 13 code A.
    v = values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "federal_withholding": 9000},
                        "estate_trust_k1s": [{"estate_or_trust": "T", "box13a": 1000}]}, kb))
    assert v["total_payments"] == 10000


def test_estimated_tax_credit_counts_as_the_fourth_installment(kb):
    # Single, 2025: wages 60,000, 1,000 withheld, box 13 code A 2,000, no other estimated tax (so installments 1-3 are
    # zero). Total tax 5,075 (Tax Table on 44,250); required annual payment 90% = 4,567.50, 1,141.875 a quarter.
    # Withholding is 250 a quarter; the 2,000 is paid January 15, 2026. Underpayments at 7%, payments to the earliest:
    # 891.875 x 61 days, 641.875 x 92, 391.875 x 122 (Q1); 1,141.875 x 214 (Q2); 1,141.875 x 122 and 425.625 x 90
    # (Q3); 1,141.875 x 90 (Q4): 686,015.50 dollar-days x 7% / 365 = 131.56 (rounded by rate period on Form 2210:
    # within a few cents).
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "federal_withholding": 1000,
                                              "prior_year_tax_2210": 6000, "prior_year_return_12_months": True,
                                              "prior_year_agi_over_150k": False},
                  "estate_trust_k1s": [{"estate_or_trust": "T", "box13a": 2000}]}, kb)
    assert not wp.missing_facts
    v = values(wp)
    assert (v["total_tax"], v["total_payments"]) == (5075, 3000)
    assert float(v["estimated_tax_penalty"]) == pytest.approx(131.56, abs=0.10)


def test_niit_adjustment_goes_to_form_8960_line_7_and_magi(kb):
    # Single, 2025 (threshold 200,000). Wages 195,000, K-1 interest 3,000, box 14 code H 4,000: MAGI 198,000 + 4,000 =
    # 202,000, 2,000 over; NII 3,000 + 4,000 = 7,000; NIIT 3.8% of 2,000 = 76 (0 without the MAGI increase).
    def niit(wages, box1, box14h):
        return values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": wages},
                               "estate_trust_k1s": [{"estate_or_trust": "T", "box1": box1, "box14h": box14h}]}, kb))["niit"]
    assert niit(195000, 3000, 4000) == 76
    # Wages 250,000, interest 1,000, code H 2,000: NII 3,000 (1,000 without line 7), all over the threshold: 114.
    assert niit(250000, 1000, 2000) == 114
    with pytest.raises(ValueError, match="negative net investment income tax adjustment"):
        schedule_k1_1041.prepare([{"estate_or_trust": "T", "box14h": -10}], 2025)


def test_amt_adjustment_goes_to_form_6251_line_2j(kb):
    assert schedule_k1_1041.prepare([{"estate_or_trust": "T", "box12a": -500}], 2025)["facts"]["amt_other_adjustments"] == -500
    # Single, 2025: wages 200,000, box 12 code A 100,000. Taxable income 184,250: regular tax 1,192.50 + 4,386 +
    # 12,072.50 + 24% of 80,900 (19,416) = 37,067. AMTI 184,250 + 15,750 (line 2a) + 100,000 (line 2j) = 300,000; less
    # the 88,100 exemption = 211,900 x 26% = 55,094 tentative minimum tax; AMT 18,027.
    v = values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000},
                        "estate_trust_k1s": [{"estate_or_trust": "T", "box12a": 100000}]}, kb))
    assert (v["regular_tax"], v["amt"], v["total_tax"]) == (37067, 18027, 55094)


def test_portfolio_income_goes_on_schedule_e_line_33(kb):
    # Single, 2025: wages 60,000 and box 5 10,000 (Schedule E line 33 column (f) -> Schedule 1 line 5): AGI 70,000,
    # taxable income 54,250 (less the 15,750 standard deduction), tax from the Tax Table 6,855.
    v = values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
                        "estate_trust_k1s": [{"estate_or_trust": "T", "box5": 10000}]}, kb))
    assert (v["agi"], v["taxable_income"], v["total_tax"]) == (70000, 54250, 6855)
    # Wages 200,000 and box 5 10,000: MAGI 210,000, 10,000 over the 200,000 threshold; NII 10,000 (Form 8960 line
    # 4a); NIIT 3.8% of 10,000 = 380.
    v = values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000},
                        "estate_trust_k1s": [{"estate_or_trust": "T", "box5": 10000}]}, kb))
    assert v["niit"] == 380
    with pytest.raises(ValueError, match="box5 can't be negative"):
        schedule_k1_1041.prepare([{"estate_or_trust": "T", "box5": -1}], 2025)


def test_portfolio_income_asks_eic_worksheet_1():
    from irontax.pipeline import _prepare_estate_trust_k1s
    facts = {}
    _prepare_estate_trust_k1s({"estate_trust_k1s": [{"estate_or_trust": "T", "box5": 500}]}, 2025, facts)
    assert facts["eic_worksheet1_items"].value is True and facts["estate_trust_income"].value == 500


def _k1(**boxes):
    return {"estate_or_trust": "T", **boxes}


def test_business_and_rental_income_passive_and_nonpassive(kb):
    def run(wages, k1, **facts):
        return values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": wages, **facts},
                               "estate_trust_k1s": [k1]}, kb))
    # Passive: box 6 5,000 (no material participation), box 7 3,000 (active participation), box 8 2,000: Form 8582
    # lines 1a 3,000 and 2a 7,000, line 10 10,000, nothing disallowed. AGI 70,000, taxable income 54,250, tax 6,855.
    v = run(60000, _k1(box6=5000, box7=3000, box8=2000, material_participation=False, active_participation=True,
                       real_estate_professional=False))
    assert (v["agi"], v["taxable_income"], v["total_tax"]) == (70000, 54250, 6855)
    # The passive income frees a 4,000 passive loss stated on Form 8582 line 2b: line 3 is 6,000, so the whole loss
    # is allowed (line 11) and 6,000 is reported. Without the trust income the loss is suspended (line 3 -4,000).
    assert run(60000, _k1(box8=10000), f8582_line2b=4000)["agi"] == 66000
    assert run(60000, _k1(box1=0), f8582_line2b=4000)["agi"] == 60000
    # Wages 200,000 and box 6 10,000: regular tax 39,467 (taxable income 194,250). Passive income is net investment
    # income (NIIT 3.8% of 10,000 = 380, total 39,847); a materially participating, non-trading beneficiary's is not.
    assert run(200000, _k1(box6=10000, material_participation=False))["total_tax"] == 39847
    v = run(200000, _k1(box6=10000, material_participation=True, trading_business=False))
    assert (v["agi"], v["total_tax"]) == (210000, 39467)


@pytest.mark.parametrize("k1, message", [
    (_k1(box6=100), r"material_participation: true or false"),
    (_k1(box6=100, material_participation=True), r"trading_business: true or false"),
    (_k1(box6=100, material_participation=True, trading_business=True), "trading financial instruments"),
    (_k1(box7=100), r"real_estate_professional: true or false"),
    (_k1(box7=100, real_estate_professional=True), "real estate professional's nonpassive rental"),
    (_k1(box7=100, real_estate_professional=False), r"active_participation: true or false"),
    (_k1(box8=-100), "box8 can't be negative: an estate or trust passes a loss"),
])
def test_business_and_rental_questions_and_refusals(k1, message):
    with pytest.raises(ValueError, match=message):
        schedule_k1_1041.prepare([k1], 2025)


def test_passive_income_asks_eic_worksheet_1():
    from irontax.pipeline import _prepare_estate_trust_k1s
    facts = {}
    _prepare_estate_trust_k1s({"estate_trust_k1s": [_k1(box8=700)]}, 2025, facts)
    assert facts["eic_worksheet1_items"].value is True and facts["f8582_line2a"].value == 700


def test_section_199a_information_gives_the_qbi_deduction(kb):
    # Single, 2025: wages 60,000; box 6 20,000 nonpassive with box 14 code I QBI 20,000; box 2a 1,000 of which
    # 1,000 is section 199A dividends. AGI 81,000; taxable income before the QBI deduction 65,250 (less 15,750).
    # Form 8995: 20% of 20,000 = 4,000, plus 20% of 1,000 = 200; limit 20% of 65,250 less 0 net capital gain =
    # 13,050. Deduction 4,200; taxable income 61,050.
    k1 = _k1(box6=20000, material_participation=True, trading_business=False, box2a=1000,
             box14i={"amount": 20000, "section_199a_dividends": 1000})
    v = values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
                        "estate_trust_k1s": [k1]}, kb))
    assert (v["agi"], v["taxable_income"]) == (81000, 61050)


def test_section_199a_information_counts_the_businesses():
    from irontax.pipeline import _prepare_estate_trust_k1s
    one = {"estate_trust_k1s": [_k1(box14i={"amount": 500, "w2_wages": 300, "ubia": 0, "sstb": False})]}
    facts = {}
    _prepare_estate_trust_k1s(one, 2025, facts)
    assert facts["k1_qbi"].value == 500 and facts["qbi_w2_wages"].value == 300 and facts["qbi_is_sstb"].value is False
    assert "qbi_multiple_businesses" not in facts
    facts = {}
    _prepare_estate_trust_k1s(one, 2025, facts, {"qbi": [{"amount": 100}]})
    assert facts["qbi_multiple_businesses"].value is True and "qbi_w2_wages" not in facts
    with pytest.raises(ValueError, match="box14i patron is not supported"):
        schedule_k1_1041.prepare([_k1(box14i={"patron": 1})], 2025)
    with pytest.raises(ValueError, match="box14i w2_wages can't be negative"):
        schedule_k1_1041.prepare([_k1(box14i={"w2_wages": -1})], 2025)


def test_excess_deductions_on_termination_are_an_adjustment(kb):
    # Single, 2025: wages 60,000, box 11 code A 5,000 (Schedule 1 line 24k): AGI 55,000, taxable income 39,250.
    v = values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000, "other_adjustments": 1000},
                        "estate_trust_k1s": [_k1(box11a=5000)]}, kb))
    assert (v["agi"], v["taxable_income"]) == (54000, 38250)   # with 1,000 of other stated adjustments
    with pytest.raises(ValueError, match="box11a can't be negative"):
        schedule_k1_1041.prepare([_k1(box11a=-5)], 2025)


def test_directly_apportioned_deductions_are_netted_with_their_activity(kb):
    # Single, 2025: wages 60,000; box 5 3,000 less 500 of box 9 amortization (Schedule E line 33 column (f) 2,500);
    # box 7 5,000 less 1,200 of box 9 depreciation (passive, Form 8582 line 2a 3,800). AGI 66,300.
    k1 = _k1(box5=3000, box7=5000, box9={"box5": 500, "box7": 1200}, active_participation=False,
             real_estate_professional=False)
    v = values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
                        "estate_trust_k1s": [k1]}, kb))
    assert v["agi"] == 66300
    for bad, message in (({"box6": 100}, "box 9 deductions for box6 are more than its income"),
                         ({"box1": 1}, "box9 'box1': directly apportioned deductions belong to an activity"),
                         ({"box5": -1}, "box9 box5 can't be negative")):
        with pytest.raises(ValueError, match=message):
            schedule_k1_1041.prepare([_k1(box5=10, box9=bad)], 2025)
    with pytest.raises(ValueError, match="box 9 by code"):
        schedule_k1_1041.prepare([_k1(box9a=10)], 2025)


def test_amt_codes_g_to_i_and_exclusion_items(kb):
    # Codes G-I go on Form 6251 with code A: 40,000 + 30,000 + 20,000 + 10,000 = 100,000, so the AMT is the 18,027 of
    # test_amt_adjustment_goes_to_form_6251_line_2j.
    k1 = _k1(box12a=40000, box12g=30000, box12h=20000, box12i=10000, box12j=5000)
    v = values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000},
                        "estate_trust_k1s": [k1]}, kb))
    assert (v["regular_tax"], v["amt"]) == (37067, 18027)
    p = schedule_k1_1041.prepare([_k1(box12g=-300, box12j=5000)], 2025)
    assert p["facts"]["amt_other_adjustments"] == -300 and p["rows"][0]["box12j"] == 5000
    with pytest.raises(ValueError, match="box12j can't be negative"):
        schedule_k1_1041.prepare([_k1(box12j=-1)], 2025)


def test_amt_capital_gain_parts_refigure_part_iii(kb):
    def run(wages, **boxes):
        return resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": wages},
                        "estate_trust_k1s": [_k1(**boxes)]}, kb)
    # No AMT: the refigured capital gains do not matter, and the return is figured (taxable income 54,250, tax 6,855).
    v = values(run(60000, box1=10000, box12a=500, box12d=500))
    assert (v["taxable_income"], v["total_tax"]) == (54250, 6855)
    # In AMT territory, Form 6251 Part III takes lines 13-15 from the AMT worksheet (statement 3), which is asked.
    wp = run(200000, box4a=10000, box12a=100000, box12d=1000)
    v = values(wp)
    assert v.get("amt") is None and v.get("total_tax") is None
    assert "amt_refigured_line13" in wp.calculation["missing_facts"]
    from irontax.pipeline import _prepare_estate_trust_k1s
    facts = {}
    _prepare_estate_trust_k1s({"estate_trust_k1s": [_k1(box12a=-200, box12c=-200)]}, 2025, facts)
    assert facts["amt_gains_refigured"].value is True


def test_tax_exempt_interest_and_net_investment_income(kb):
    p = schedule_k1_1041.prepare([_k1(box14a=700, box14e=1200)], 2025)
    assert p["facts"]["tax_exempt_interest"] == 700 and p["facts"]["f4952_k1_line4a"] == 1200
    # Tax-exempt interest is not in AGI (Form 1040 line 2a).
    v = values(resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
                        "estate_trust_k1s": [_k1(box14a=700)]}, kb))
    assert (v["agi"], v["taxable_income"]) == (60000, 44250)


def test_foreign_taxes_and_farming_income_are_shown(kb):
    p = schedule_k1_1041.prepare([_k1(box14b=80, foreign_taxes_given_on_return=True, box6=900,
                                      material_participation=True, trading_business=False, box14f=900)], 2025)
    assert p["rows"][0]["box14b"] == 80 and p["rows"][0]["box14f"] == 900
    assert p["facts"]["k1_nonpassive_income"] == 900   # code F is part of box 6, not added again
    with pytest.raises(ValueError, match="foreign_taxes_given_on_return: true"):
        schedule_k1_1041.prepare([_k1(box14b=80)], 2025)
    with pytest.raises(ValueError, match="box14f can't be negative"):
        schedule_k1_1041.prepare([_k1(box14f=-1)], 2025)


def test_itemized_deductions_on_termination_go_to_their_schedule_a_lines(kb):
    # Single, 2025: wages 100,000; stated state income tax 10,000; box 11 code B: real estate taxes 5,000 (line 5b)
    # and 20,000 on line 16. Taxes 15,000 (under the 2025 SALT cap) + 20,000 = 35,000 itemized; taxable income 65,000.
    k1 = _k1(box11b={"salt_real_estate_taxes": 5000, "other_itemized_deductions": 20000})
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 100000,
                                              "salt_income_or_sales_taxes": 10000},
                  "estate_trust_k1s": [k1]}, kb)
    assert values(wp)["taxable_income"] == 65000, wp.missing_facts
    with pytest.raises(ValueError, match="box11b 'medical_dental_expenses'"):
        schedule_k1_1041.prepare([_k1(box11b={"medical_dental_expenses": 1})], 2025)
    with pytest.raises(ValueError, match="box11b must be an object"):
        schedule_k1_1041.prepare([_k1(box11b=5)], 2025)


@pytest.mark.parametrize("box, allowed, carried, tax", [
    # 2025 single, wages 200,000 (tests/test_form_3800.py): credits other than specified credits are limited to
    # 7,973; specified credits (Form 3800 Part III line 4) to 34,050.25, so all 9,000 are allowed: 37,067 - 9,000.
    ("box13d", 7973, 1027, 29094),
    ("box13c", 9000, 0, 28067),
])
def test_credits_go_to_their_form_3800_lines(kb, box, allowed, carried, tax):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 200000},
                  "estate_trust_k1s": [_k1(**{box: 9000}, credits_from_passive_activity=False)]}, kb)
    v = wp.calculation["values"]
    assert (v["general_business_credit"], v["gbc_carryforward_next_year"], v["total_tax"]) == (allowed, carried, tax)
    assert schedule_k1_1041.prepare([_k1(**{box: 9000}, credits_from_passive_activity=False)], 2025)["rows"][0][box] == 9000


def test_passive_credits_go_to_form_8582_cr():
    f = schedule_k1_1041.prepare([_k1(box13e=10, box13c=20, credits_from_passive_activity=True,
                                      low_income_housing_before_1990=False)], 2025)["facts"]
    assert (f["f8582cr_line4a_other"], f["f8582cr_line3a_specified"], f["gbc_current_nonpassive"]) == (10, 20, 0)
    f = schedule_k1_1041.prepare([_k1(box13e=10, credits_from_passive_activity=True, active_participation=True,
                                      passive_credits_from_rental_real_estate=True)], 2025)["facts"]
    assert f["f8582cr_line1a_other"] == 10
    f = schedule_k1_1041.prepare([_k1(box13c=10, credits_from_passive_activity=True,
                                      low_income_housing_before_1990=True)], 2025)["facts"]
    assert (f["f8582cr_line2a_specified"], f["f8582cr_line3a_specified"]) == (10, 0)   # line 2a (Part III)


def test_a_passive_trust_credit_is_limited_by_form_8582_cr(kb):
    # 2025 single, wages 60,000, and a passive 3,000 credit (code E) with no passive income: Form 8582-CR line 6 is
    # zero, so nothing is allowed and the 3,000 carries to next year's line 4b.
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
                  "estate_trust_k1s": [_k1(box13e=3000, credits_from_passive_activity=True)]}, kb)
    v = {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}
    assert (v["f8582cr_line37"], v["general_business_credit"], v["f8582cr_unallowed_other_line4"]) == (0, 0, 3000)
    # With 20,000 of passive business income (box 6) the figures of tests/test_form_8582cr.py repeat: taxable income
    # 64,250 (tax 9,055), 44,250 without it (5,075): line 6 3,980 of a 5,000 credit, 1,020 carried.
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
                  "estate_trust_k1s": [_k1(box6=20000, material_participation=False, trading_business=False,
                                           box13e=5000, credits_from_passive_activity=True)]}, kb)
    v = {**wp.calculation["values"], **{c.name: c.value for c in wp.conclusions}}
    assert v["taxable_income"] == 64250
    assert (v["f8582cr_line37"], v["general_business_credit"], v["f8582cr_unallowed_other_line4"]) == (3980, 3980, 1020)


def test_unmapped_credits_are_refused():
    with pytest.raises(ValueError, match="credits_from_passive_activity"):
        schedule_k1_1041.prepare([_k1(box13e=10)], 2025)
    with pytest.raises(ValueError, match="box 13 codes F, G, I-K, M-R and ZZ"):
        schedule_k1_1041.prepare([_k1(box13f=10)], 2025)
