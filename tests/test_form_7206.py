"""Form 7206, the self-employed health insurance deduction (Schedule 1 line 17), TODO 13.16 part 63.

Hand-worked from Form 7206 (2025). A 50,000 Schedule C profit gives Schedule SE line 4a 46,175, self-employment tax
5,725.70 + 1,339.08 = 7,064.78 and a deductible half (Schedule 1 line 15) of 3,532.39.
"""
from decimal import Decimal

import pytest

from irontax.pipeline import resolve

BASE = {"filing_status": "single", "wages": 30000, "ss_wages": 30000, "schedule_c_net_profit": 50000}


def _run(**facts):
    wp = resolve({"tax_year": 2025, "facts": {**BASE, **facts}})
    found = {t["step"]: t["result"] for t in wp.calculation["trace"]}   # Form 7206 lines are traced, not reported
    found.update(wp.calculation["values"])
    values = {k: Decimal(str(v)) for k, v in found.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return wp, values, wp.calculation.get("abstained", {})


def test_premiums_under_the_net_earnings_limit():
    # Line 3 9,000 + 1,800 of long-term care = 10,800; line 6 50,000 / 50,000 = 1; line 7 3,532.39; line 10 46,467.61.
    # Line 14 10,800. AGI 80,000 - 3,532.39 - 10,800 = 65,667.61; QBI 50,000 - 3,532.39 - 10,800 = 35,667.61.
    _, v, _ = _run(f7206_premiums=9000, f7206_ltc_premiums=1800, f7206_line4=50000, f7206_line5=50000)
    assert (v["f7206_line3"], v["f7206_line7"], v["f7206_line13"], v["f7206_line14"]) == \
        (10800, Decimal("3532.39"), Decimal("46467.61"), 10800)
    assert v["agi"] == Decimal("65667.61")
    # Form 8995: 20% of QBI 35,667.61 = 7,133.52, under 20% of taxable income before it (65,667.61 - 15,750 = 49,917.61).
    assert v["qbi_deduction_line"] == Decimal("7133.52")


def test_limited_by_the_business_share_of_net_earnings():
    # Two businesses: the plan's business earns 20,000 of the 50,000 (line 6 .4); line 7 3,532.39 x .4 = 1,412.96;
    # line 9 0; line 10 18,587.04, under the 25,000 of premiums.
    _, v, _ = _run(f7206_premiums=25000, f7206_line4=20000, f7206_line5=50000)
    assert (v["f7206_line7"], v["f7206_line14"]) == (Decimal("1412.96"), Decimal("18587.04"))


def test_s_corporation_more_than_2_percent_shareholder():
    # Line 11 Medicare wages 40,000; line 14 the 12,000 of premiums. AGI 40,000 - 12,000.
    _, v, _ = _run(wages=40000, ss_wages=40000, schedule_c_net_profit=0, f7206_s_corporation=True, f7206_premiums=12000,
                   f7206_medicare_wages=40000)
    assert v["f7206_line14"] == 12000 and v["agi"] == 28000


def test_no_premiums_asks_nothing():
    wp, v, _ = _run()
    assert v["f7206_line14"] == 0
    assert not {"f7206_line4", "f7206_line5", "f7206_medicare_wages"} & set(wp.calculation["missing_facts"])


@pytest.mark.parametrize("extra, words", [
    ({"received_form_1095a": True}, "Pub. 974"),
    ({"f7206_line4": 60000}, "includes line 4"),
    ({"f7206_line9": 1000}, "Schedule 1 line 16"),
])
def test_refusals(extra, words):
    facts = {"f7206_premiums": 9000, "f7206_line4": 50000, "f7206_line5": 50000, **extra}
    _, _, abstained = _run(**facts)
    assert words in str(abstained.get("f7206_line14", abstained))


def test_premiums_over_the_limit_go_to_schedule_a():
    # Part 64. Line 14 18,587.04 of the 25,000 (as above); the 6,412.96 left is a Schedule A line 1 medical expense.
    # AGI 30,000 + 50,000 - 3,532.39 - 18,587.04 = 57,880.57; floor 7.5% = 4,341.04; medical deduction 2,071.92;
    # Schedule A 20,000 of mortgage interest + 2,071.92.
    _, v, _ = _run(f7206_premiums=25000, f7206_line4=20000, f7206_line5=50000, mortgage_interest_form_1098=20000)
    assert v["f7206_to_schedule_a"] == Decimal("6412.96") and v["agi"] == Decimal("57880.57")
    assert v["schedule_a_total"] == Decimal("22071.92")


def test_form_2555_exclusion_attributable_to_the_business():
    # Line 12: 30,000 of the Form 2555 line 45 exclusion comes from this business. Line 10 46,467.61 less 30,000:
    # line 13 16,467.61 limits the 20,000 of premiums. AGI 80,000 - 30,000 (Schedule 1 line 8d) - 3,532.39
    # - 16,467.61 = 30,000.
    f = dict(f7206_premiums=20000, f7206_line4=50000, f7206_line5=50000, files_form_2555=True, form_2555_line45=30000)
    _, v, _ = _run(**f, f7206_line12=30000)
    assert (v["f7206_line13"], v["f7206_line14"], v["agi"]) == (Decimal("16467.61"), Decimal("16467.61"), 30000)
    _, _, a = _run(**f, f7206_line12=40000)   # more than Form 2555 line 45
    assert "Form 2555 line 45" in a["agi"]
