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
    # Form 8582 line 6 takes the HSA deduction (Schedule 1 line 13) into account: 4,000 brings MAGI to 126,000, so
    # 25,000 - 50% of 26,000 = 12,000 is allowed; AGI 130,000 - 4,000 - 12,000 = 114,000.
    wp, v = run(kb, [house(expenses={"mortgage_interest": 8000, "taxes": 3000, "insurance": 1000, "repairs": 2000,
                                     "depreciation": 19000})], wages=130000, hsa_coverage="self_only", hsa_age_55=False,
                hsa_contributions=4000)
    assert v["agi"] == 114000 and wp.schedule_e["rows"][0]["unallowed"] == 3000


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
    ({"type": 9}, "type is 1, 2, 4, 5, 6, 7 or 8"),
    ({"all_at_risk": False}, "not at risk"),
    ({"all_at_risk": True, "prior_at_risk": 100}, "can't be given"),
    ({"all_at_risk": False, "at_risk": {"adjusted_basis_begin": 1, "line_15": 2}}, "part_iii"),
    ({"all_at_risk": False, "at_risk": {"adjusted_basis_begin": 1, "part_iii": {"line16": 2}}}, "part_iii gives line15"),
    ({"all_at_risk": False, "prior_at_risk": -1}, "positive"),
    ({"active_participation": None}, "active_participation"),
    ({"fair_rental_days": None}, "fair_rental_days"),
    ({"expenses": {"pets": 1}}, "expenses are"),
    ({"owner": "me"}, "keys are"),
])
def test_rental_answers_are_checked(kw, message):
    p = {k: v for k, v in house(**kw).items() if v is not None}
    with pytest.raises(ValueError, match=message):
        rentals.prepare([p], 2025)


# ---- land rentals and self-rentals: recharacterized net income (TODO 13.16 part 2)
def land(**kw):
    p = {"description": "Farm land", "type": 5, "fair_rental_days": 365, "personal_use_days": 0, "rents": 12000,
         "expenses": {"taxes": 2000}, "active_participation": True, "all_at_risk": True, "trade_or_business": False,
         "less_than_30_percent_depreciable": True}
    p.update(kw)
    return p


def shop(**kw):
    p = {"description": "Building rented to my S corporation", "type": 7, "fair_rental_days": 365,
         "personal_use_days": 0, "rents": 30000, "expenses": {"taxes": 4000, "depreciation": 6000},
         "active_participation": True, "all_at_risk": True, "trade_or_business": False, "net_investment_income": False}
    p.update(kw)
    return p


def niit_steps(wp):
    return {t["step"]: Decimal(str(t["result"])) for t in wp.calculation["trace"] if t.get("step") in ("f8960_line8", "niit")}


def test_land_net_income_is_nonpassive_investment_income(kb):
    wp, v = run(kb, [land()], wages=250000)
    row = wp.schedule_e["rows"][0]
    assert row["nonpassive"] and row["line21"] == 10000 and "form_8582" not in wp.schedule_e
    assert v["agi"] == 260000 and niit_steps(wp)["f8960_line8"] == 10000


def test_land_with_mostly_depreciable_basis_stays_passive():
    r = rentals.prepare([land(less_than_30_percent_depreciable=False)], 2025)
    assert r["passive"][0]["income"] == 10000 and r["facts"]["rental_nonpassive_income"] == 0


def test_land_loss_is_passive():
    r = rentals.prepare([land(rents=1000)], 2025)
    assert r["passive"][0]["loss"] == 1000 and r["facts"]["f8582_line1b"] == 1000


def test_self_rental_income_is_nonpassive_and_can_be_outside_niit(kb):
    wp, v = run(kb, [shop()], wages=250000)
    assert v["agi"] == 270000 and niit_steps(wp)["f8960_line8"] == 0
    wp, _ = run(kb, [shop(net_investment_income=True)], wages=250000)
    assert niit_steps(wp) == {"f8960_line8": 20000, "niit": Decimal("760")}


def test_self_rental_prior_loss_is_used_first(kb):
    # 20,000 of net income less the 5,000 unallowed last year: 15,000 nonpassive, the 5,000 allowed on line 22.
    wp, v = run(kb, [shop(prior_unallowed=5000)])
    row = wp.schedule_e["rows"][0]
    assert (row["line21"], row["line22"]) == (20000, -5000) and v["agi"] == 95000


def test_self_rental_net_loss_with_prior_losses_stays_passive():
    r = rentals.prepare([shop(prior_unallowed=25000)], 2025)
    assert r["passive"][0]["income"] == 20000 and r["passive"][0]["prior"] == 25000


@pytest.mark.parametrize("prop, message", [
    (land(less_than_30_percent_depreciable=None), "less_than_30_percent_depreciable"),
    (shop(net_investment_income=None), "net_investment_income"),
    (house(net_investment_income=True), "net_investment_income is for type 7"),
    (house(less_than_30_percent_depreciable=True), "less_than_30_percent_depreciable is for type 5"),
])
def test_land_and_self_rental_answers_are_checked(prop, message):
    with pytest.raises(ValueError, match=message):
        rentals.prepare([{k: v for k, v in prop.items() if v is not None}], 2025)


# ---- dwelling units with personal-use days (TODO 13.16 part 3)
def cabin(**kw):
    p = {"description": "Lake cabin", "type": 1, "fair_rental_days": 63, "personal_use_days": 7, "rents": 9000,
         "expenses": {"mortgage_interest": 5000, "taxes": 2000, "repairs": 1000},
         "active_participation": True, "all_at_risk": True, "trade_or_business": False}
    p.update(kw)
    return p


def test_personal_use_days_divide_the_expenses():
    # Instructions for Schedule E, line 2: 7 days of personal use and 63 rented, so 63/70 of each expense is rental.
    r = rentals.prepare([cabin()], 2025)
    row = r["rows"][0]
    assert row["expenses"] == {12: 4500, 16: 1800, 14: 900} and row["line21"] == 1800
    assert r["passive"][0]["income"] == 1800 and not row.get("used_as_home")


def test_division_is_to_the_cent():
    r = rentals.prepare([cabin(fair_rental_days=100, personal_use_days=50, expenses={"repairs": 1000})], 2025)
    assert r["rows"][0]["expenses"] == {14: Decimal("666.67")}


@pytest.mark.parametrize("rented, personal, home", [(365, 14, False), (365, 36, False), (365, 37, True),
                                                    (100, 15, True), (63, 7, False)])
def test_used_as_a_home_is_more_than_the_greater_of_14_days_and_10_percent(rented, personal, home):
    r = rentals.prepare([cabin(fair_rental_days=rented, personal_use_days=personal, rents=20000)], 2025)
    assert bool(r["rows"][0].get("used_as_home")) is home


def test_not_used_as_a_home_is_a_passive_rental(kb):
    wp, v = run(kb, [cabin()])
    assert v["agi"] == 81800 and wp.schedule_e["rows"][0]["form_8582_part"] == "IV"


def test_used_as_a_home_with_net_income_is_nonpassive_investment_income(kb):
    # 30 days rented, 20 of personal use (more than 14): a home. 30/50 of 5,000 of expenses = 3,000; 6,000 - 3,000.
    wp, v = run(kb, [cabin(fair_rental_days=30, personal_use_days=20, rents=6000,
                           expenses={"utilities": 2000, "taxes": 3000})], wages=250000)
    row = wp.schedule_e["rows"][0]
    assert row["used_as_home"] and row["line21"] == 3000 and row["line22"] == 0 and "form_8582" not in wp.schedule_e
    assert v["agi"] == 253000 and niit_steps(wp) == {"f8960_line8": 3000, "niit": Decimal("114")}


def test_used_as_a_home_and_rented_under_15_days_is_left_off(kb):
    wp, v = run(kb, [cabin(fair_rental_days=10, personal_use_days=30, rents=5000), house()])
    assert v["agi"] == 75000 and [r["description"] for r in wp.schedule_e["rows"]] == ["12 Elm St"]
    assert wp.schedule_e["not_reported"][0]["description"] == "Lake cabin"
    assert "Not on Schedule E: Lake cabin" in render_markdown(wp)


def test_only_a_short_home_rental_reports_nothing(kb):
    wp, v = run(kb, [cabin(fair_rental_days=10, personal_use_days=30, rents=5000)])
    assert v["agi"] == 80000 and wp.schedule_e["totals"]["line26"] == 0


@pytest.mark.parametrize("kw, message", [
    ({"fair_rental_days": 30, "personal_use_days": 20, "rents": 1000}, "give itemizes_deductions"),
    ({"fair_rental_days": 30, "personal_use_days": 20, "prior_unallowed": 500}, "prior unallowed loss on a dwelling"),
    ({"type": 4}, "dwelling unit"),
    ({"type": 7, "net_investment_income": True}, "dwelling unit"),
])
def test_dwelling_unit_limits_are_refused_by_name(kw, message):
    with pytest.raises(ValueError, match=message):
        rentals.prepare([cabin(**kw)], 2025)


@pytest.mark.parametrize("props", [
    [{"description": "Song", "type": 6, "rents": 5000, "expenses": {}}],
    [house(rents=30000)],
    [cabin(fair_rental_days=30, personal_use_days=20, rents=6000, expenses={"utilities": 2000})],
])
def test_rental_and_royalty_income_raise_the_niit_issue(kb, props):
    wp, _ = run(kb, props, wages=250000)
    assert "fed.ind.niit" in [i["id"] for i in wp.issues]


# ---- real estate professionals (TODO 13.16 part 4)
def pro(**kw):
    return house(**{"real_estate_professional": True, "net_investment_income": True, **kw})


def test_real_estate_professional_loss_is_not_limited(kb):
    # Line 21 = 18,000 - 73,000 = (55,000). Passive, MAGI 200,000 would allow none of it; a real estate
    # professional who materially participated deducts all of it (line 22) and reports it on line 43.
    big = {"mortgage_interest": 8000, "taxes": 3000, "insurance": 1000, "repairs": 2000, "depreciation": 59000}
    wp, v = run(kb, [house(expenses=big)], wages=200000)
    assert v["agi"] == 200000 and wp.schedule_e["rows"][0]["unallowed"] == 55000
    wp, v = run(kb, [pro(expenses=big)], wages=200000)
    row, t = wp.schedule_e["rows"][0], wp.schedule_e["totals"]
    assert v["agi"] == 145000 and row["line22"] == -55000 and "form_8582" not in wp.schedule_e
    assert (t["line25"], t["line26"], t["line43"]) == (-55000, -55000, -55000)
    assert "; line 43 " in render_markdown(wp)


def test_real_estate_professional_income_and_niit(kb):
    wp, v = run(kb, [pro(rents=40000)], wages=250000)
    assert v["agi"] == 267000 and niit_steps(wp) == {"f8960_line8": 17000, "niit": Decimal("646")}
    wp, _ = run(kb, [pro(rents=40000, net_investment_income=False)], wages=250000)
    assert niit_steps(wp)["f8960_line8"] == 0


def test_real_estate_professional_loss_counts_in_the_form_461_screen():
    r = rentals.prepare([pro()], 2025)
    assert r["facts"]["rental_business_losses"] == 5000 and r["facts"]["rental_nonpassive_income"] == -5000


def test_real_estate_professional_alongside_a_passive_rental(kb):
    # The professional's 5,000 loss is nonpassive; the other house's 5,000 loss is passive and allowed (MAGI 75,000).
    wp, v = run(kb, [pro(), house(description="9 Oak St")])
    assert v["agi"] == 70000 and [r.get("form_8582_part") for r in wp.schedule_e["rows"]] == [None, "IV"]


@pytest.mark.parametrize("prop, message", [
    (pro(type=5), "real_estate_professional is for rental real estate"),
    (house(real_estate_professional="yes"), "real_estate_professional true or false"),
    (house(real_estate_professional=True), "net_investment_income true or false"),
    (cabin(fair_rental_days=30, personal_use_days=20, real_estate_professional=True, net_investment_income=True),
     "real_estate_professional true is for a rental not used as a home"),
])
def test_real_estate_professional_answers_are_checked(prop, message):
    with pytest.raises(ValueError, match=message):
        rentals.prepare([prop], 2025)


# ---- rentals that are a trade or business for the QBI deduction (TODO 13.16 part 5)
def qbi_steps(wp):
    names = ("qualified_business_income", "qbi_before_minimum", "qbi_loss_carryforward_next_year")
    return {t["step"]: Decimal(str(t["result"])) for t in wp.calculation["trace"] if t.get("step") in names}


def test_rental_trade_or_business_income_is_qbi(kb):
    # Line 21 = 30,000 - 23,000 = 7,000 of QBI; 20% = 1,400, under 20% of taxable income (87,000 - 15,750).
    wp, v = run(kb, [house(rents=30000, trade_or_business=True)])
    assert v["agi"] == 87000
    assert qbi_steps(wp) == {"qualified_business_income": 7000, "qbi_before_minimum": 1400,
                             "qbi_loss_carryforward_next_year": 0}
    assert Decimal(str(wp.calculation["values"]["qbi_deduction_line"])) == 1400


def test_only_the_allowed_loss_is_qbi(kb):
    # MAGI 130,000: Form 8582 allows 10,000 of the 15,000 loss; only that 10,000 is a qualified loss this year.
    big = {"mortgage_interest": 8000, "taxes": 3000, "insurance": 1000, "repairs": 2000, "depreciation": 19000}
    wp, _ = run(kb, [house(expenses=big, trade_or_business=True)], wages=130000)
    q = qbi_steps(wp)
    assert q["qualified_business_income"] == -10000 and q["qbi_loss_carryforward_next_year"] == 10000


def test_a_rental_not_in_business_adds_no_qbi(kb):
    wp, _ = run(kb, [house(rents=30000)])
    assert qbi_steps(wp).get("qualified_business_income", 0) == 0


def test_professional_and_self_rental_qbi(kb):
    wp, _ = run(kb, [pro(rents=30000, trade_or_business=True), shop(trade_or_business=True)])
    assert qbi_steps(wp)["qualified_business_income"] == 27000


@pytest.mark.parametrize("prop, message", [
    (house(trade_or_business=True, prior_unallowed=1000), "QBI Loss Tracking Worksheet"),
    (cabin(fair_rental_days=30, personal_use_days=20, trade_or_business=True), "trade_or_business true is for a rental not"),
])
def test_qbi_rental_limits_are_refused_by_name(prop, message):
    with pytest.raises(ValueError, match=message):
        rentals.prepare([prop], 2025)


# ---- vacation and short-term rentals, type 3 (TODO 13.16 part 6)
def airbnb(**kw):
    p = {"description": "Beach bungalow", "type": 3, "fair_rental_days": 200, "personal_use_days": 0, "rents": 30000,
         "expenses": {"cleaning_maintenance": 6000, "utilities": 3000, "depreciation": 26000},
         "all_at_risk": True, "trade_or_business": True, "average_stay_7_days_or_less": True,
         "material_participation": False}
    p.update(kw)
    return p


def test_short_term_rental_without_material_participation_gets_no_special_allowance(kb):
    # Line 21 = 30,000 - 35,000 = (5,000). Not a rental activity (average stay of 7 days or less): a passive trade or
    # business activity in Form 8582 Part V, so without passive income none of the loss is allowed.
    wp, v = run(kb, [airbnb()])
    row = wp.schedule_e["rows"][0]
    assert v["agi"] == 80000 and row["form_8582_part"] == "V" and row["unallowed"] == 5000
    longer = airbnb(average_stay_7_days_or_less=False, significant_personal_services=False, active_participation=True)
    del longer["material_participation"]
    wp, v = run(kb, [longer])
    assert v["agi"] == 75000 and wp.schedule_e["rows"][0]["form_8582_part"] == "IV"


def test_short_term_rental_with_material_participation_is_nonpassive(kb):
    wp, v = run(kb, [airbnb(material_participation=True, net_investment_income=False)], wages=200000)
    row = wp.schedule_e["rows"][0]
    assert v["agi"] == 195000 and row["line22"] == -5000 and "form_8582" not in wp.schedule_e
    r = rentals.prepare([airbnb(material_participation=True, net_investment_income=False)], 2025)
    assert r["facts"]["rental_business_losses"] == 5000


def test_short_term_rental_income_with_material_participation_and_qbi(kb):
    wp, v = run(kb, [airbnb(material_participation=True, net_investment_income=False, rents=45000)], wages=250000)
    assert v["agi"] == 260000 and niit_steps(wp)["f8960_line8"] == 0
    assert qbi_steps(wp)["qualified_business_income"] == 10000


@pytest.mark.parametrize("kw, message", [
    ({"trade_or_business": False}, "not a trade or business activity"),
    ({"average_stay_7_days_or_less": False, "significant_personal_services": False}, "not a rental activity"),
    ({"material_participation": None}, "material_participation true or false"),
    ({"average_stay_7_days_or_less": None}, "average_stay_7_days_or_less true or false"),
    ({"type": 1, "average_stay_7_days_or_less": None}, "material_participation is for type 3"),
    ({"personal_use_days": 30, "fair_rental_days": 100}, "also used as a home"),
    ({"personal_use_days": 30, "fair_rental_days": 100, "trade_or_business": False, "rents": 1000}, "itemizes_deductions true or false"),
    ({"material_participation": True, "net_investment_income": True, "prior_unallowed": 100}, "QBI Loss Tracking Worksheet"),
])
def test_short_term_rental_answers_are_checked(kw, message):
    with pytest.raises(ValueError, match=message):
        rentals.prepare([{k: v for k, v in airbnb(**kw).items() if v is not None}], 2025)


def test_short_term_rental_used_as_a_home_is_not_passive(kb):
    # Instructions for Form 8582 (not passive activities, item 4): 30 personal days are more than the greater of 14 and
    # 10% of 100. 100/130 of 2,600 = 2,000; 10,000 - 2,000 = 8,000 of nonpassive net investment income.
    wp, v = run(kb, [airbnb(fair_rental_days=100, personal_use_days=30, rents=10000, trade_or_business=False,
                            expenses={"utilities": 2600})], wages=250000)
    row = wp.schedule_e["rows"][0]
    assert row["used_as_home"] and row["line21"] == 8000 and row["line22"] == 0 and "form_8582" not in wp.schedule_e
    assert v["agi"] == 258000 and niit_steps(wp) == {"f8960_line8": 8000, "niit": Decimal("304")}


def test_former_passive_activity_prior_loss_up_to_the_years_income(kb):
    # Instructions for Form 8582, Former Passive Activities: line 21 10,000 with a 4,000 prior loss: 4,000 of income
    # and the 4,000 prior loss go on Form 8582 (all allowed); the other 6,000 is nonpassive. Line 22 (4,000).
    wp, v = run(kb, [pro(rents=33000, prior_unallowed=4000)])
    row = wp.schedule_e["rows"][0]
    assert v["agi"] == 86000 and (row["line21"], row["line22"], row["unallowed"]) == (10000, -4000, 0)
    assert row["former_passive"] and row["form_8582_part"] == "IV"


def test_former_passive_activity_prior_loss_beyond_the_years_income(kb):
    # A 15,000 prior loss against 10,000 of income: 10,000 of income on Form 8582, a 5,000 net passive loss that the
    # special allowance (MAGI 90,000) allows. AGI 80,000 + 10,000 - 15,000.
    wp, v = run(kb, [pro(rents=33000, prior_unallowed=15000)])
    row = wp.schedule_e["rows"][0]
    assert v["agi"] == 75000 and (row["line22"], row["unallowed"]) == (-15000, 0)


def test_former_passive_activity_in_a_loss_year_keeps_the_prior_loss_passive(kb):
    # A 5,000 loss year: the loss is nonpassive (allowed); the 2,000 prior loss goes on Form 8582 alone, in Part V
    # without active participation, and stays unallowed.
    wp, v = run(kb, [pro(prior_unallowed=2000, active_participation=False)])
    row = wp.schedule_e["rows"][0]
    assert v["agi"] == 75000 and (row["line22"], row["unallowed"], row["form_8582_part"]) == (-5000, 2000, "V")


def test_a_prior_year_commercial_revitalization_deduction_is_reported_not_figured(kb):
    wp, _ = run(kb, [house()], has_prior_unallowed_crd=True)
    assert any(i["id"] == "fed.ind.guard.crd" for i in wp.issues)


def test_stays_of_30_days_or_less_with_significant_services_are_not_a_rental_activity(kb):
    # Instructions for Form 8582, Exceptions 1b: like a stay of 7 days or less, a passive trade or business activity in
    # Part V without the special allowance (none of the 5,000 loss allowed).
    wp, v = run(kb, [airbnb(average_stay_7_days_or_less=False, significant_personal_services=True)])
    row = wp.schedule_e["rows"][0]
    assert v["agi"] == 80000 and row["form_8582_part"] == "V" and row["unallowed"] == 5000



def at_risk_rental(**kw):
    p = {"description": "Duplex", "type": 2, "fair_rental_days": 365, "personal_use_days": 0, "rents": 10000,
         "expenses": {"other": 25000},
         "active_participation": True, "trade_or_business": False, "all_at_risk": False,
         "at_risk": {"adjusted_basis_begin": 8000, "increases": 2000, "decreases": 1000}}
    p.update(kw)
    return p


def test_form_6198_limits_a_rental_loss():
    # Line 5 (15,000) is more than line 20 (8,000 + 2,000 - 1,000 = 9,000): line 21 is (9,000), 6,000 carries forward.
    row = rentals.prepare([at_risk_rental()], 2025)["rows"][0]
    assert (row["line21"], row["form_6198"]["line20"], row["at_risk_carryforward"]) == (-9000, 9000, 6000)
    # Next year: the 6,000 is part of line 1; a 4,000 profit leaves a 2,000 loss, 500 at risk.
    row = rentals.prepare([at_risk_rental(rents=29000, prior_at_risk=6000,
                                          at_risk={"adjusted_basis_begin": 0, "increases": 500})], 2026)["rows"][0]
    assert (row["form_6198"]["line5"], row["line21"], row["at_risk_carryforward"]) == (-2000, -500, 1500)
    # A profit after the prior loss: the whole prior loss is absorbed.
    row = rentals.prepare([at_risk_rental(rents=35000, prior_at_risk=6000)], 2026)["rows"][0]
    assert (row["line21"], row["at_risk_carryforward"]) == (4000, 0)


@pytest.mark.parametrize("loss, at_risk, line21", [(400, 1000, -400), (1600, 1200, -1200), (800, 0, 0)])
def test_form_6198_instruction_examples(loss, at_risk, line21):
    # Instructions for Form 6198, line 21, Examples (a), (b) and (c).
    row = rentals.prepare([at_risk_rental(rents=0, expenses={"other": loss},
                                          at_risk={"adjusted_basis_begin": at_risk})], 2025)["rows"][0]
    assert row["line21"] == line21


def test_form_6198_on_the_return_and_carried_forward(kb):
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000}, "rentals": [at_risk_rental()]}
    wp = resolve(case, kb)
    assert Decimal(str(wp.calculation["values"]["agi"])) == 51000
    from irontax.carryforward import roll_forward
    nxt = roll_forward(case, kb)["next_year"]
    assert nxt["rentals"][0]["prior_at_risk"] == 6000



def test_form_6198_part_iii():
    # Part II gives 9,000; Part III 5,000 + 7,000 - 1,000 = 11,000 (line 19b): line 20 is the larger, 11,000.
    row = rentals.prepare([at_risk_rental(at_risk={"adjusted_basis_begin": 8000, "increases": 2000, "decreases": 1000,
                                                   "part_iii": {"line15": 5000, "line16": 7000, "line18": 1000}})],
                          2025)["rows"][0]
    f = row["form_6198"]
    assert (f["line17"], f["line19b"], f["line20"], row["line21"], row["at_risk_carryforward"]) == \
        (12000, 11000, 11000, -11000, 4000)
    # Part III lower than Part II: line 20 stays 9,000.
    row = rentals.prepare([at_risk_rental(at_risk={"adjusted_basis_begin": 8000, "increases": 2000, "decreases": 1000,
                                                   "part_iii": {"line15": 1000}})], 2025)["rows"][0]
    assert row["line21"] == -9000
