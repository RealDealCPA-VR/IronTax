"""Exempt organizations (TODO 13.12): Form 990-T with separate unrelated trades, and the Form 990-series choice."""
import re
from decimal import Decimal
from pathlib import Path

import pytest

from irontax.expr import bracket_tax
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

ROOT = Path(__file__).resolve().parents[1]
KB = load_knowledge()


def run(year=2025, trades=None, **facts):
    case = {"tax_year": year, "return": "990T", "facts": facts}
    if trades is not None:
        case["unrelated_trades"] = trades
    return resolve(case, KB)


def value(wp, name):
    c = {x.name: x for x in wp.conclusions}.get(name)
    v = c.value if c else wp.calculation["values"][name]
    return v if isinstance(v, (bool, str)) else Decimal(str(v))


def refused(wp, name):
    return name in wp.calculation["abstained"]


def test_trust_rate_schedule_matches_the_instructions():
    sched = KB.registry.rules["fed.eo.form_990t"].params["trust_rate_schedule"].by_year
    for year in (2025, 2026):
        text = " ".join((ROOT / f"src/irontax/knowledge/sources/irs-i990t-{year}{'-draft' if year == 2026 else ''}.txt")
                        .read_text(encoding="utf-8").split())
        table = re.search(r"Tax Rate Schedule for Trusts If the amount on Part II, line 2, is: Over— \$0 ([\d,]+) ([\d,]+) ([\d,]+)"
                          r".*?10% \$([\d,]+) \+ 24% ([\d,]+) \+ 35% ([\d,]+) \+ 37%", text)
        overs = [int(table.group(i).replace(",", "")) for i in (1, 2, 3)]
        assert [b["over"] for b in sched[year][1:]] == overs
        assert [int(bracket_tax(Decimal(o), sched[year])) for o in overs] == [int(table.group(i).replace(",", "")) for i in (4, 5, 6)]
    assert KB.registry.rules["fed.fid.tax"].params["rate_schedule"].by_year[2024] == sched[2024]


def test_separate_trades_losses_do_not_offset():
    wp = run(trades=[{"activity": "Gift shop", "income": 150000, "expenses": 40000, "deductions": 30000, "nol_carryover": 50000},
                     {"activity": "Parking", "income": 20000, "expenses": 5000, "deductions": 25000}],
             eo_org_type="corporation", eo_payments=5000)
    rows = {r["activity"]: r for r in wp.unrelated_trades}
    assert rows["Gift shop"]["ut_line17"] == 50000 and rows["Parking"]["ut_line18"] == -10000
    assert value(wp, "eo_line1") == 30000 and value(wp, "eo_tax") == 6090 and value(wp, "eo_p3_line9") == 1090
    assert value(wp, "eo_990t_required") is True
    assert "Schedules A (Form 990-T)" in wp.to_markdown()


def test_nol_limited_to_80_percent_of_the_trade():
    wp = run(trades=[{"activity": "Shop", "income": 100000, "nol_carryover": 90000}], eo_org_type="corporation")
    assert wp.unrelated_trades[0]["ut_line17"] == 80000 and value(wp, "eo_line11") == 19000


def test_pre_2018_nol_and_small_income():
    wp = run(year=2024, eo_org_type="corporation", eo_ubti_trades=5000, eo_gross_income=800, eo_nol_pre2018=7000)
    assert value(wp, "eo_line6") == 5000 and value(wp, "eo_line11") == 0 and value(wp, "eo_tax") == 0
    assert value(wp, "eo_990t_required") is False


def test_trust_contribution_limits_and_rates():
    wp = run(year=2026, trades=[{"activity": "Rental", "income": 60000, "deductions": 10000}], eo_org_type="trust",
             eo_contributions=30000, eo_contributions_other=10000)
    assert value(wp, "eo_line4") == 25000 and value(wp, "eo_tax") == 6811
    other_only = run(year=2025, eo_org_type="trust", eo_ubti_trades=50000, eo_gross_income=60000,
                     eo_contributions=5000, eo_contributions_other=20000)
    assert value(other_only, "eo_line4") == 5000 + 15000   # 30% of 50,000, within 50% less the 5,000


def test_2024_trust_limits_from_publication_598():
    # Pub. 598: a trust's limits are an individual's, measured against UBTI without the deduction (2024 Form 990-T
    # instructions have no readable text). UBTI 50,000: (A) 5,000 within 50%; others: smaller of 30% (15,000) or
    # 50% less the 5,000 (20,000) = 15,000.
    wp = run(year=2024, eo_org_type="trust", eo_ubti_trades=50000, eo_gross_income=60000,
             eo_contributions=5000, eo_contributions_other=20000)
    assert value(wp, "eo_line4") == 5000 + 15000
    capped = run(year=2024, eo_org_type="trust", eo_ubti_trades=50000, eo_gross_income=60000,
                 eo_contributions=40000, eo_contributions_other=20000)
    assert value(capped, "eo_line4") == 25000   # (A) capped at 50% of 50,000; nothing is left for the others
    cash = run(year=2024, eo_org_type="trust", eo_ubti_trades=100000, eo_gross_income=120000, eo_contributions=70000,
               eo_contributions_other=10000, eo_trust_cash_170bg=True, eo_trust_cash_170bg_amount=70000)
    assert value(cash, "eo_line4") == 60000   # section 170(b)(1)(G): cash capped at 60% of 100,000


@pytest.mark.parametrize("contributions, cash, other, expected", [
    (70000, 70000, 10000, 60000),   # cash capped at 60% of 100,000; nothing is left under the 50% for others
    (60000, 30000, 20000, 50000),   # cash 30,000, then the 50% limit less the cash: 20,000 of the rest
    (20000, 20000, 40000, 50000),   # cash 20,000; others: smaller of 30% or 50% less the 20,000 = 30,000
])
def test_trust_cash_contributions_under_section_170_b_1_g(contributions, cash, other, expected):
    # IRC 170(b)(1)(G) (2023 text, years before 2026): cash to 170(b)(1)(A) organizations up to 60% of the base,
    # which reduces the 50% limit for the other (A) contributions and counts as (A) for the 30% limit of (B)(ii).
    wp = run(year=2025, eo_org_type="trust", eo_ubti_trades=100000, eo_gross_income=120000,
             eo_contributions=contributions, eo_contributions_other=other, eo_trust_cash_170bg=True,
             eo_trust_cash_170bg_amount=cash)
    assert value(wp, "eo_line4") == expected


def test_corporation_ten_percent_limit():
    wp = run(year=2024, eo_org_type="corporation", eo_ubti_trades=40000, eo_gross_income=90000, eo_contributions=10000)
    assert value(wp, "eo_line4") == 4000 and value(wp, "eo_tax") == 7350


@pytest.mark.parametrize("year, facts, target", [
    (2026, {"eo_org_type": "corporation", "eo_contributions": 100}, "eo_line4"),
    (2025, {"eo_org_type": "corporation", "eo_nol_pre2018": 100, "eo_nol_post2017": 10}, "eo_line6"),
    (2026, {"eo_org_type": "trust", "eo_trust_schedule_d": True, "eo_sd_line22": 1000, "eo_sd_28_or_1250": 100,
            "eo_sd_line18c": 0}, "eo_tax"),
    (2026, {"eo_org_type": "trust", "eo_contributions": 100, "eo_trust_cash_170bg": True}, "eo_line4"),
    (2025, {"eo_org_type": "trust", "eo_contributions": 100, "eo_trust_cash_170bg": True,
            "eo_trust_cash_170bg_amount": 200}, "eo_line4"),
    (2025, {"eo_org_type": "corporation", "eo_trust_199a": 100}, "eo_line10"),
    (2025, {"eo_org_type": "corporation", "eo_credits": 1e9}, "eo_p3_line2"),
])
def test_refusals(year, facts, target):
    wp = run(year=year, eo_ubti_trades=20000, eo_gross_income=30000, **facts)
    assert refused(wp, target)


@pytest.mark.parametrize("case, message", [
    ({"unrelated_trades": [{"activity": "Shop", "income": 1, "rent": 2}]}, "unknown keys"),
    ({"unrelated_trades": [{"income": 1}]}, "activity"),
    ({"unrelated_trades": [{"activity": "Shop", "income": 1}], "facts": {"eo_ubti_trades": 1}}, "figured from"),
])
def test_trade_list_refusals(case, message):
    with pytest.raises(ValueError, match=message):
        resolve({"tax_year": 2025, "return": "990T", **case}, KB)
    with pytest.raises(ValueError, match="990T"):
        resolve({"tax_year": 2025, "unrelated_trades": [{"activity": "Shop", "income": 1}], "facts": {}}, KB)


@pytest.mark.parametrize("facts, form", [
    ({"eo_gross_receipts": 30000, "eo_total_assets": 20000, "eo_age": "3_or_more",
      "eo_receipts_prior_1": 55000, "eo_receipts_prior_2": 60000}, "990-N"),
    ({"eo_gross_receipts": 70000, "eo_total_assets": 10000, "eo_age": "under_1", "eo_first_year_received": 75000}, "990-N"),
    ({"eo_gross_receipts": 70000, "eo_total_assets": 10000, "eo_age": "1_to_3", "eo_first_two_years_receipts": 130000}, "990-EZ"),
    ({"eo_gross_receipts": 30000, "eo_total_assets": 500000, "eo_age": "3_or_more",
      "eo_receipts_prior_1": 0, "eo_receipts_prior_2": 0}, "990"),
])
def test_990_series(facts, form):
    wp = run(year=2024, **facts)
    assert value(wp, "eo_990_series_return") == form
    assert "eo_tax" not in wp.calculation["values"]


def test_guard():
    wp = run(eo_org_type="corporation", eo_ubti_trades=1, eo_gross_income=1, eo_other_situation=True)
    assert [g["rule"] for g in wp.calculation["guards_fired"]] == ["fed.eo.guard.other"]


def test_pre_2018_nols_go_where_they_leave_post_2017_nols_usable():
    # Reg. 1.512(a)-6(h)(2): pre-2018 NOLs come off total UBTI first, allocated for the greatest use of post-2017 NOLs.
    # Shop: line 16 100,000 and a 60,000 carryover, which is fully usable while line 16 less the pre-2018 NOL
    # stays at 75,000 or more (60,000 / 0.80), so 25,000 can go there at no cost; the other 5,000 goes to the
    # parking lot, which has no carryover. Shop line 17 = 60,000 (80% of 75,000), line 18 = 40,000; lot 50,000.
    # Line 1 = 90,000; line 6 = 30,000; the 10% limit applies to 90,000 - 30,000: line 4 = 6,000;
    # line 7 = 90,000 - 6,000 - 30,000 = 54,000; less the 1,000 specific deduction, 53,000 x 21% = 11,130.
    trades = [{"activity": "Shop", "income": 100000, "nol_carryover": 60000}, {"activity": "Lot", "income": 50000}]
    wp = run(trades=trades, eo_org_type="corporation", eo_nol_pre2018=30000, eo_contributions=10000)
    rows = {r["activity"]: r for r in wp.unrelated_trades}
    assert rows["Shop"]["pre2018_allocated"] == 25000 and rows["Lot"]["pre2018_allocated"] == 5000
    assert rows["Shop"]["ut_line17"] == 60000 and rows["Lot"]["ut_line17"] == 0
    assert [value(wp, k) for k in ("eo_line1", "eo_line6", "eo_line4", "eo_line7", "eo_tax")] == [90000, 30000, 6000, 54000, 11130]
    assert "Pre-2018 NOL allocated" in wp.to_markdown()


def test_pre_2018_nol_beyond_the_free_room_cuts_the_80_percent_limit():
    # IRC 172(a)(2)(B)(ii): 80% of taxable income less the pre-2018 deduction: 80% x (100,000 - 10,000) = 72,000.
    wp = run(trades=[{"activity": "Shop", "income": 100000, "nol_carryover": 80000}], eo_org_type="corporation",
             eo_nol_pre2018=10000)
    assert wp.unrelated_trades[0]["ut_line17"] == 72000
    assert [value(wp, k) for k in ("eo_line1", "eo_line6", "eo_line7")] == [28000, 10000, 18000]


def test_contribution_limits_after_a_pre_2018_nol():
    # The 10% limit uses UBTI after the NOL deduction: 10% x (20,000 - 5,000) = 1,500.
    wp = run(eo_org_type="corporation", eo_ubti_trades=20000, eo_gross_income=30000, eo_nol_pre2018=5000, eo_contributions=5000)
    assert [value(wp, k) for k in ("eo_line4", "eo_line6", "eo_line7")] == [1500, 5000, 13500]
    # A trust's 50% limit: 50% x (20,000 - 4,000) = 8,000.
    wp = run(eo_org_type="trust", eo_ubti_trades=20000, eo_gross_income=30000, eo_nol_pre2018=4000, eo_contributions=10000)
    assert value(wp, "eo_line4") == 8000
    # Post-2017 NOLs are already off line 1 (Schedule A line 17), so they do not change the limit again.
    wp = run(eo_org_type="corporation", eo_ubti_trades=20000, eo_gross_income=30000, eo_nol_post2017=10, eo_contributions=5000)
    assert value(wp, "eo_line4") == 2000


def test_coordination_flag_is_not_a_fact():
    with pytest.raises(ValueError, match="eo_nol_coordinated"):
        run(eo_org_type="corporation", eo_ubti_trades=20000, eo_nol_pre2018=100, eo_nol_post2017=10, eo_nol_coordinated=True)
    with pytest.raises(ValueError, match="eo_nol_coordinated"):
        run(trades=[{"activity": "Shop", "income": 1}], eo_org_type="corporation", eo_nol_coordinated=True)


def test_trust_schedule_d_tax_worksheet():
    # The 2025 Schedule D Tax Worksheet (Instructions for Schedule D (Form 1041)), worked by hand: line 1 49,400 with
    # 30,000 of net capital gain, 6,000 of it line 18b and 4,000 line 18c: 4,000 + 1,500 + 1,120 + 5,164.50 = 11,784.50.
    facts = dict(eo_org_type="trust", eo_ubti_trades=50400, eo_gross_income=60000, eo_trust_schedule_d=True,
                 eo_sd_line22=30000, eo_sd_28_or_1250=10000)
    assert run(**facts).calculation["missing_facts"] == ["eo_sd_line18c"]
    wp = run(**facts, eo_sd_line18c=4000)
    assert value(wp, "eo_line11") == 49400 and value(wp, "eo_tax") == Decimal("11784.50")
    # Form 4952 lines 4e and 4g: 2,400 at 20% plus the tax on 22,400 (6,274.50).
    wp = run(eo_org_type="trust", eo_ubti_trades=35400, eo_gross_income=60000, eo_sd_line22=10000, eo_sd_line23=5000,
             eo_sd_line25=3000, eo_sd_form4952_line4e=2000)
    assert value(wp, "eo_tax") == Decimal("8674.50")


def test_trust_tax_on_schedule_d_form_1041():
    # Schedule D (Form 1041) 2025 Part V: line 21 = Form 990-T Part I line 11 = 20,000 - 1,000 = 19,000; line 26 =
    # 8,000; line 27 = 11,000; lines 28-30: 0 at 0%; line 36 = min(8,000, 15,900 - 11,000) = 4,900 at 15% = 735;
    # line 40 = 8,000 - 4,900 = 3,100 at 20% = 620; line 42 = tax on 11,000 = 315 + 24% x 7,850 = 2,199;
    # line 43 = 3,554; line 44 = tax on 19,000 = 3,777 + 37% x 3,350 = 5,016.50; line 45 = 3,554.
    wp = run(eo_org_type="trust", eo_ubti_trades=20000, eo_gross_income=30000, eo_sd_line22=8000, eo_trust_schedule_d=True)
    assert value(wp, "eo_line11") == 19000 and value(wp, "eo_sd_line45") == 3554 and value(wp, "eo_tax") == 3554
    # Part of the gain in the 0% band: line 21 = 3,000, line 26 = 2,000, line 27 = 1,000; line 30 = 3,000 - 1,000 =
    # 2,000 at 0%; nothing at 15% or 20%; line 42 = 10% x 1,000 = 100; line 44 = 300; line 45 = 100.
    wp = run(eo_org_type="trust", eo_ubti_trades=4000, eo_gross_income=5000, eo_sd_line23=2000)
    assert value(wp, "eo_tax") == 100
    # A corporation pays 21% whatever its capital gains.
    wp = run(eo_org_type="corporation", eo_ubti_trades=20000, eo_gross_income=30000, eo_sd_line22=8000)
    assert value(wp, "eo_tax") == 3990


def test_proxy_tax():
    # 990-T instructions, Part II line 3: 21% of the aggregate amount not included in the notices; no deductions.
    wp = run(eo_org_type="corporation", eo_ubti_trades=0, eo_gross_income=0, eo_proxy_not_noticed=12345)
    assert value(wp, "eo_p2_line3") == Decimal("2592.45") and value(wp, "eo_p2_line7") == Decimal("2592.45")
    wp = run(eo_org_type="corporation", eo_ubti_trades=0, eo_gross_income=0, eo_proxy_tax=500)
    assert value(wp, "eo_p2_line3") == 500
    wp = run(eo_org_type="corporation", eo_ubti_trades=0, eo_gross_income=0, eo_proxy_tax=500, eo_proxy_not_noticed=100)
    assert refused(wp, "eo_p2_line3")


@pytest.mark.parametrize("year", [2025, 2026])
def test_trust_section_199a_deduction_on_line_9(year):
    # Line 7 = 50,000, line 8 = 1,000: taxable income before the QBI deduction 49,000. Form 8995: 20% x 50,000 =
    # 10,000, limited to 20% x 49,000 = 9,800 (line 15) = line 9; line 11 = 50,000 - 10,800 = 39,200.
    wp = run(year=year, eo_org_type="trust", eo_ubti_trades=50000, eo_gross_income=60000, eo_trust_qbi=50000)
    assert value(wp, "eo_trust_199a_figured") == Decimal("9800") and value(wp, "eo_line11") == Decimal("39200")
    # With 9,000 of net capital gain in line 7: 20% x 40,000 = 8,000.
    wp = run(year=year, eo_org_type="trust", eo_ubti_trades=50000, eo_gross_income=60000, eo_trust_qbi=50000,
             eo_trust_net_capital_gain=9000)
    assert value(wp, "eo_trust_199a_figured") == Decimal("8000")


def test_trust_qbi_loss_carryforward_and_refusals():
    # 5,000 of QBI against an 8,000 carryforward: no deduction, 3,000 carried.
    wp = run(year=2025, eo_org_type="trust", eo_ubti_trades=50000, eo_gross_income=60000, eo_trust_qbi=5000,
             eo_trust_qbi_loss_carryforward=8000)
    assert value(wp, "eo_trust_199a_figured") == 0 and value(wp, "eo_trust_qbi_loss_carryforward_next_year") == 3000
    for year, facts in [(2024, {"eo_trust_qbi": 5000}),
                        (2025, {"eo_ubti_trades": 300000, "eo_gross_income": 300000, "eo_trust_qbi_loss_carryforward": 1}),
                        (2025, {"eo_ubti_trades": 300000, "eo_gross_income": 300000, "eo_trust_qbi_several_businesses": True}),
                        (2026, {"eo_trust_qbi": 1500, "eo_ubti_trades": 1500, "eo_gross_income": 1500})]:
        wp = run(year=year, **{"eo_org_type": "trust", "eo_ubti_trades": 50000, "eo_gross_income": 60000,
                               "eo_trust_qbi": 50000, **facts})
        assert refused(wp, "eo_trust_199a_figured"), (year, facts)


# TODO 13.24 part 8: Schedule A (Form 990-T) from its lines. Part V Example 2 of the Instructions for Form 990-T (2025):
# 20,000 of rent, 1,000 + 5,000 of deductions, 6,000 of debt on 10,000 of basis: 60%, 12,000 and 3,600.
def _trade(year, schedule_a, **facts):
    return resolve({"tax_year": year, "return": "990T", "facts": {"eo_org_type": "corporation", **facts},
                    "unrelated_trades": [{"activity": "Building", "schedule_a": schedule_a}]}, KB)


def test_schedule_a_part_v_example_2():
    wp = _trade(2025, {"debt_financed": [{"property": "Four-story building", "gross_income": 20000,
                                          "depreciation": 1000, "other_deductions": 5000,
                                          "average_acquisition_debt": 6000, "average_adjusted_basis": 10000}]})
    a = wp.unrelated_trades[0]["schedule_a"]
    p = a["debt_financed"][0]
    assert (p["dfp_line6"], p["dfp_line7"], p["dfp_line9"]) == (Decimal("0.6"), 12000, 3600)
    assert wp.unrelated_trades[0]["ut_line13c"] == 8400


def test_schedule_a_lines_with_cost_of_goods_sold_rents_and_officers():
    # 1c 100,000 - 2,000 = 98,000; COGS 10,000 + 40,000 + 5,000 - 15,000 = 40,000; gross profit 58,000; rents
    # 6,000 + 3,000 less 2,000; line 13 (A) 67,000, (B) 2,000. Part II: officers 12,000 + salaries 8,000 +
    # depreciation 5,000 less 1,000 claimed in Part III + other 1,000 = 25,000. Line 16: 65,000 - 25,000 = 40,000.
    # A debt-financed property with debt above basis is capped at 100%.
    wp = _trade(2024, {"gross_receipts": 100000, "returns": 2000,
                       "cost_of_goods_sold": {"beginning_inventory": 10000, "purchases": 40000, "labor": 5000,
                                              "ending_inventory": 15000},
                       "rents": [{"property": "Hall", "personal_property_rent": 6000, "real_and_personal_rent": 3000,
                                  "deductions": 2000}],
                       "officers": [{"name": "A", "title": "Director", "time_percent": 20, "compensation": 12000}],
                       "salaries": 8000, "depreciation": 5000, "depreciation_elsewhere": 1000, "other_deductions": 1000})
    r = wp.unrelated_trades[0]
    a = r["schedule_a"]
    assert (a["eosa_line2"], a["eosa_line3"], a["eosa_line13a"], a["eosa_line13b"], a["eosa_p2_line15"]) == (
        40000, 58000, 67000, 2000, 25000)
    assert r["ut_line16"] == 40000
    capped = _trade(2026, {"debt_financed": [{"property": "Lot", "gross_income": 1000,
                                               "average_acquisition_debt": 15000, "average_adjusted_basis": 10000}]})
    assert capped.unrelated_trades[0]["schedule_a"]["debt_financed"][0]["dfp_line7"] == 1000


@pytest.mark.parametrize("schedule_a, extra, message", [
    ({"controlled_organizations": [{"name": "Sub", "exempt": False, "specified_payments": 10, "included": 11}]}, {},
     "part of specified_payments"),
    ({"controlled_organizations": [{"name": "Sub", "included": 1}]}, {}, "exempt is true"),
    ({"investment_income": {"subsection": "501(c)(9)", "items": [{"income": 1, "set_asides": 1}]}}, {}, "419A"),
    ({"investment_income": {"subsection": "501(c)(3)", "items": []}}, {}, "Part VII is for"),
    ({"gross_receipts": 1}, {"income": 1}, "not both"),
    ({"debt_financed": [{"property": "X", "gross_income": 1, "average_acquisition_debt": 1,
                         "average_adjusted_basis": 0}]}, {}, "more than zero"),
    ({"royalties": 1}, {}, "unknown schedule_a keys"),
])
def test_schedule_a_lines_refusals(schedule_a, extra, message):
    with pytest.raises(ValueError, match=message):
        resolve({"tax_year": 2025, "return": "990T", "facts": {"eo_org_type": "corporation"},
                 "unrelated_trades": [{"activity": "T", "schedule_a": schedule_a, **extra}]}, KB)


# TODO 13.24 part 9: Schedule A Parts VII-IX, hand-worked from the form's lines.
def test_schedule_a_exploited_activity_and_advertising():
    # Part VIII: 50,000 - 30,000 = 20,000; exempt expenses 40,000 - 10,000 = 30,000, capped at 20,000.
    # Part IX: periodical A gains 40,000, readership 80,000 - 30,000 = 50,000, allowed 40,000; B loses 5,000.
    # Line 13: (A) 50,000 + 110,000, (B) 30,000 + 75,000; Part II 20,000 + 40,000; line 16 = 55,000 - 60,000.
    wp = _trade(2025, {"exploited_activity": {"description": "Concerts", "gross_income": 50000, "expenses": 30000,
                                              "exempt_income": 10000, "exempt_expenses": 40000},
                       "advertising": [{"name": "A", "advertising_income": 100000, "direct_costs": 60000,
                                        "readership_costs": 80000, "circulation_income": 30000},
                                       {"name": "B", "advertising_income": 10000, "direct_costs": 15000,
                                        "readership_costs": 9000, "circulation_income": 1000}]})
    a = wp.unrelated_trades[0]["schedule_a"]
    assert (a["eosa_p8_line7"], a["eosa_p2_line13"]) == (20000, 40000)
    assert [p["per_line8"] for p in a["periodicals"]] == [40000, 0]
    assert (a["eosa_line13a"], a["eosa_line13b"], a["eosa_p2_line15"]) == (160000, 105000, 60000)
    assert wp.unrelated_trades[0]["ut_line16"] == -5000


def test_schedule_a_part_vii_social_club():
    wp = _trade(2026, {"investment_income": {"subsection": "501(c)(7)", "items": [
        {"description": "Interest", "income": 20000, "deductions": 2000, "set_asides": 5000}]}})
    a = wp.unrelated_trades[0]["schedule_a"]
    assert (a["eosa_line13a"], a["eosa_line13b"]) == (20000, 7000)
    veba = _trade(2025, {"investment_income": {"subsection": "501(c)(9)", "exempt_employers": True, "items": [
        {"description": "Dividends", "income": 9000, "set_asides": 9000}]}})
    assert veba.unrelated_trades[0]["ut_line13c"] == 0


# TODO 13.24 part 10: Schedule A Part VI. Columns 5 + 10 go to Part I line 8 (A), 6 + 11 to (B).
def test_schedule_a_part_vi_controlled_organizations():
    wp = _trade(2024, {"controlled_organizations": [
        {"name": "Sub Inc", "ein": "12-3456789", "exempt": False, "taxable_income": 500000,
         "net_unrelated_income": 300000, "specified_payments": 80000, "included": 60000, "deductions": 10000},
        {"name": "Foundation", "exempt": True, "net_unrelated_income": 5000, "specified_payments": 4000,
         "included": 4000, "deductions": 500}]})
    a = wp.unrelated_trades[0]["schedule_a"]
    assert (a["eosa_line13a"], a["eosa_line13b"]) == (64000, 10500)
    assert wp.unrelated_trades[0]["ut_line16"] == 53500


# TODO 13.24 part 12: Form 8995-A for a trust over the threshold (2025: 197,300, phase-in range 50,000). Line 7
# 231,000 less 1,000 = 230,000; phase-in 32,700 / 50,000 = 65.4%. QBI 200,000: line 3 40,000; W-2 wages 40,000: line
# 10 20,000; line 12 = 40,000 - 20,000 x 65.4% = 26,920; line 15 26,920 (under 20% x 230,000 = 46,000).
def test_trust_form_8995a_over_the_threshold():
    base = {"eo_org_type": "trust", "eo_ubti_trades": 231000, "eo_gross_income": 231000, "eo_trust_qbi": 200000,
            "eo_trust_w2_wages": 40000}
    wp = run(year=2025, eo_trust_qbi_sstb=False, **base)
    assert value(wp, "eo_trust_199a_figured") == Decimal("26920")
    # A specified service business keeps 34.6%: QBI 69,200, line 3 13,840; wages 13,840, line 10 6,920; line 12 =
    # 13,840 - 6,920 x 65.4% = 9,314.32.
    wp = run(year=2025, eo_trust_qbi_sstb=True, **base)
    assert value(wp, "eo_trust_199a_figured") == Decimal("9314.32")
    # Past the phase-in (197,300 + 50,000): no deduction for a specified service business.
    wp = run(year=2025, eo_trust_qbi_sstb=True, **{**base, "eo_ubti_trades": 300000, "eo_gross_income": 300000})
    assert value(wp, "eo_trust_199a_figured") == 0
