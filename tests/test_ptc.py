"""Premium tax credit (TODO 12.9): Form 8962 Parts I-III (fed.ind.form_8962) and Form 1040 line 18.

The applicable figure and the poverty lines are checked row by row against the tables in the stored instructions
(irs-i8962-*), parsed here independently of the rule's parameters. Hand-worked amounts follow the stored Forms 8962;
the ptc-* benchmark cases carry the same derivations.
"""
import re
from decimal import Decimal
from pathlib import Path

import pytest

from irontax.engine import evaluate

SOURCES = Path(__file__).resolve().parents[1] / "src" / "irontax" / "knowledge" / "sources"
SRC = {2024: "irs-i8962-2024.txt", 2025: "irs-i8962-2025.txt", 2026: "irs-i8962-2026-draft.txt"}
M = {"received_form_1095a": True}
T = ["net_ptc", "excess_aptc_repayment", "tax_line18", "total_tax", "total_payments"]


def run(kb, year, facts, targets=T):
    return evaluate(kb.registry, year, facts, list(targets))


def trace(r):
    return {s["step"]: s["result"] for s in r.to_dict()["trace"]}


def table2(year):
    t = (SOURCES / SRC[year]).read_text(encoding="utf-8")
    i = t.index("Table 2. Applicable Figure", t.index("Line 7"))
    rows = re.findall(r"(?<!than )\b(\d{3}) (0\.\d{4})\b", t[i:t.index("Line 8a", i)])
    return {int(a): Decimal(b) for a, b in rows}


def poverty_tables(year):
    t = (SOURCES / SRC[year]).read_text(encoding="utf-8")
    out = {}
    for name, key in (("Table 1-1.", "48_states_dc"), ("Table 1-2.", "alaska"), ("Table 1-3.", "hawaii")):
        i = t.index(name, t.index("Line 4"))
        rows = re.findall(r"^([1-8]) \$([\d,]+)$", t[i:i + 600], re.M)
        out[key] = {int(n): int(v.replace(",", "")) for n, v in rows}
    return out


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_applicable_figure_matches_every_row_of_table_2(kb, year):
    rows = table2(year)
    assert len(rows) >= (250 if year < 2026 else 160)
    fpl = 100 * {2024: 14580, 2025: 15060, 2026: 15650}[year]
    for pct, figure in rows.items():
        r = run(kb, year, {"filing_status": "single", "wages": Decimal(fpl * pct) / 10000, **M, "ptc_tax_family_size": 1,
                           "ptc_annual_premiums": 0, "ptc_annual_slcsp": 0, "ptc_annual_aptc": 0}, ["net_ptc"])
        tr = trace(r)
        assert tr["ptc_line5"] == pct
        assert Decimal(str(tr["ptc_line7"])) == figure, (year, pct)


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_poverty_line_matches_tables_1_1_to_1_3(kb, year):
    for table, rows in poverty_tables(year).items():
        assert len(rows) >= 5
        for size, amount in rows.items():
            r = run(kb, year, {"filing_status": "single", "wages": 1000000, **M, "ptc_tax_family_size": size,
                               "ptc_fpl_table": table, "ptc_annual_premiums": 0, "ptc_annual_slcsp": 0,
                               "ptc_annual_aptc": 0}, ["net_ptc"])
            assert trace(r)["ptc_line4"] == amount, (year, table, size)


def test_hand_worked_annual(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 30000, **M, "ptc_tax_family_size": 1,
                       "ptc_annual_premiums": 6000, "ptc_annual_slcsp": 7200, "ptc_annual_aptc": 5000})
    assert r.values["net_ptc"] == 1000 and r.values["total_payments"] == 1000 and r.values["total_tax"] == 1475
    r = run(kb, 2024, {"filing_status": "mfj", "wages": 60000, **M, "ptc_tax_family_size": 4,
                       "ptc_annual_premiums": 14400, "ptc_annual_slcsp": 15600, "ptc_annual_aptc": 13000})
    assert r.values["net_ptc"] == 1400


def test_repayment_limit_and_its_2026_repeal(kb):
    base = {"filing_status": "single", "wages": 50000, **M, "ptc_tax_family_size": 1, "ptc_annual_premiums": 7000,
            "ptc_annual_slcsp": 7000, "ptc_annual_aptc": 6000}
    r = run(kb, 2025, base)
    assert r.values["excess_aptc_repayment"] == 1625 and r.values["tax_line18"] == 3875 + 1625
    r = run(kb, 2024, base)
    assert r.values["excess_aptc_repayment"] == 1575
    r = run(kb, 2026, base)  # 50,000 / 15,650 = 319%: .0996 x 50,000 = 4,980; PTC 2,020; excess 3,980 in full
    assert r.values["excess_aptc_repayment"] == 3980


def test_400_percent_cliff_returns_in_2026(kb):
    base = {"filing_status": "single", "wages": 70000, **M, "ptc_tax_family_size": 1, "ptc_annual_premiums": 7000,
            "ptc_annual_slcsp": 7000, "ptc_annual_aptc": 3000}
    assert run(kb, 2026, base).values["excess_aptc_repayment"] == 3000
    r = run(kb, 2025, base)  # 401: .085 x 70,000 = 5,950; PTC 1,050; excess 1,950, no limit at 400 or more
    assert r.values["excess_aptc_repayment"] == 1950


def test_part_year_uniform_months(kb):
    r = run(kb, 2026, {"filing_status": "single", "wages": 40000, **M, "ptc_tax_family_size": 1,
                       "ptc_annual_premiums": 6000, "ptc_annual_slcsp": 6600, "ptc_annual_aptc": 4000,
                       "ptc_coverage_months": 6})
    assert r.values["net_ptc"] == 884  # 6 x min(1,000, 1,100 - 286)


def test_not_an_applicable_taxpayer(kb):
    base = {"wages": 40000, **M, "ptc_tax_family_size": 1, "ptc_annual_premiums": 6000, "ptc_annual_slcsp": 6000,
            "ptc_annual_aptc": 2500}
    r = run(kb, 2024, {**base, "filing_status": "mfs"})
    assert "ptc_mfs_exception" in r.missing
    r = run(kb, 2024, {**base, "filing_status": "mfs", "ptc_mfs_exception": False})
    assert r.values["net_ptc"] == 0 and r.values["excess_aptc_repayment"] == 1900
    r = run(kb, 2025, {**base, "filing_status": "single", "wages": 10000})
    assert "ptc_below_100_exception" in r.missing
    r = run(kb, 2025, {**base, "filing_status": "single", "wages": 10000, "ptc_below_100_exception": True})
    assert r.values["net_ptc"] == 3500  # applicable figure 0: PTC = premiums 6,000; APTC 2,500


def test_monthly_calculation_lines_12_to_23(kb):
    # TODO 12.9: Instructions for Form 8962 (2025), Lines 12 Through 23 (compare Example 3: the SLCSP changes in
    # August). Single, wages 30,000: 199% of 15,060, applicable figure (199 - 150) / 50 x .02 = .0196; line 8a 588, line
    # 8b 49. Premium 600 every month; SLCSP 850 January-July, 400 August-December. Column (e): January-July the lesser
    # of 600 or 850 - 49 = 801, 600 x 7 = 4,200; August-December the lesser of 600 or 351, 351 x 5 = 1,755. Line 24
    # 5,955; APTC 5,000: net PTC 955. Covered only January-October (November and December blank): 4,200 + 351 x 3 =
    # 5,253, net PTC 253.
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    f = {"filing_status": "single", "wages": 30000, **M, "ptc_tax_family_size": 1, "ptc_annual_aptc": 5000,
         "ptc_same_every_month": False}
    for i, m in enumerate(months):
        f[f"ptc_{m}_premium"] = 600
        f[f"ptc_{m}_slcsp"] = 850 if i < 7 else 400
    r = run(kb, 2025, f)
    assert r.values["net_ptc"] == 955 and trace(r)["ptc_line8b"] == 49
    for m in ("nov", "dec"):
        f[f"ptc_{m}_premium"] = f[f"ptc_{m}_slcsp"] = 0
    assert run(kb, 2025, f).values["net_ptc"] == 253


@pytest.mark.parametrize("extra,msg", [({"ptc_allocation_or_marriage": True}, "Part V"),
                                       ({"ptc_allocation": True, "ptc_allocation_more": True}, "more than one"),
                                       ({"ptc_qsehra": True}, "QSEHRA"),
                                       ({"can_be_claimed_as_dependent": True, "ptc_claimed_by_another": False},
                                        "dependent")])
def test_abstains_where_not_implemented(kb, extra, msg):
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000, **M, "ptc_tax_family_size": 1,
                       "ptc_annual_premiums": 6000, "ptc_annual_slcsp": 6000, "ptc_annual_aptc": 2500, **extra})
    assert r.abstained and msg in " ".join(str(v) for v in r.abstained.values())


def test_no_marketplace_coverage_asks_nothing(kb):
    r = run(kb, 2025, {"filing_status": "single", "wages": 40000})
    assert r.values["net_ptc"] == 0 and r.values["excess_aptc_repayment"] == 0 and not r.missing


def test_social_security_in_modified_agi(kb):
    # Worksheet 1-1 line 4 adds benefits not taxed: 10,000 - 5,350 = 4,650; MAGI 40,000 -> 265%, 0.0460
    r = run(kb, 2025, {"filing_status": "single", "wages": 30000, "social_security_benefits": 10000, **M,
                       "ptc_tax_family_size": 1, "ptc_annual_premiums": 6000, "ptc_annual_slcsp": 6000,
                       "ptc_annual_aptc": 2500})
    assert r.values["net_ptc"] == 1660


def test_someone_who_can_be_claimed_as_a_dependent(kb):
    # "No one can claim you as a dependent" is a condition of the PTC; a dependent who is claimed does not file
    # Form 8962 (the person who claims them reconciles the APTC): no credit and no repayment on this return.
    facts = {"filing_status": "single", "wages": 20000, "can_be_claimed_as_dependent": True, "received_form_1095a": True,
             "ptc_tax_family_size": 1, "ptc_annual_premiums": 6000, "ptc_annual_slcsp": 6500, "ptc_annual_aptc": 4000}
    r = run(kb, 2025, facts | {"ptc_claimed_by_another": True})
    assert r.values["net_ptc"] == 0 and r.values["excess_aptc_repayment"] == 0
    assert "ptc_claimed_by_another" in run(kb, 2025, facts).missing
    # Without advance payments there is nothing to reconcile; not claimed with APTC, the instructions are silent.
    assert run(kb, 2025, facts | {"ptc_annual_aptc": 0}).values["net_ptc"] == 0
    r = run(kb, 2025, facts | {"ptc_claimed_by_another": False})
    assert "who reconciles" in r.abstained["net_ptc"]
    # The same facts without the dependent: the credit is figured (6,000 allowed, 2,000 net).
    assert run(kb, 2025, facts | {"can_be_claimed_as_dependent": False}).values["net_ptc"] == 2000


def test_part_iv_allocation_of_policy_amounts(kb):
    # Single, wages 30,000: line 8b 49 (as above). A policy covering the filer and a former spouse's family January-July:
    # premium 1,000 and SLCSP 1,100 a month, APTC 6,300. Allocation Situation 1, 67% to you (columns (e)-(g) 0.67):
    # each month premium 670, SLCSP 737 less 49 = 688, column (e) 670; line 24 4,690; APTC 4,221; net PTC 469.
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    f = {"filing_status": "single", "wages": 30000, **M, "ptc_tax_family_size": 1, "ptc_annual_aptc": 6300,
         "ptc_same_every_month": False, "ptc_allocation": True, "ptc_alloc_start": 1, "ptc_alloc_stop": 7,
         "ptc_alloc_policy_aptc": 6300}
    for i, m in enumerate(months):
        f[f"ptc_{m}_premium"] = 1000 if i < 7 else 0
        f[f"ptc_{m}_slcsp"] = 1100 if i < 7 else 0
    pct = lambda x: {"ptc_alloc_premium_pct": x, "ptc_alloc_slcsp_pct": x, "ptc_alloc_aptc_pct": x}
    assert run(kb, 2025, f | pct(0.67)).values["net_ptc"] == 469
    # No agreement, 50% each: column (e) 500 x 7 = 3,500; APTC 3,150; net PTC 350.
    assert run(kb, 2025, f | pct(0.5)).values["net_ptc"] == 350
    # Allocation Situation 2, married filing separately without an exception: not an applicable taxpayer; column (g)
    # 0.50 of the APTC, 3,150, repaid up to the line 28 limit (under 200%, not single: 750). Columns (e)-(f) not asked.
    r = run(kb, 2025, f | {"filing_status": "mfs", "ptc_mfs_exception": False, "ptc_alloc_aptc_pct": 0.5})
    assert not r.missing and r.values["net_ptc"] == 0 and r.values["excess_aptc_repayment"] == 750
    # Part IV needs lines 12-23 (line 10 No), and the percentages are fractions.
    r = run(kb, 2025, f | pct(0.5) | {"ptc_same_every_month": True, "ptc_annual_premiums": 7000, "ptc_annual_slcsp": 7700})
    assert "month by month" in r.abstained["net_ptc"]
    assert "from 0 to 1" in run(kb, 2025, f | pct(0.5) | {"ptc_alloc_aptc_pct": 50}).abstained["net_ptc"]


def test_qsehra_pub_974_worksheets_n_and_q(kb):
    # Single, wages 20,000: 132% of 15,060 (2025), applicable figure 0, so line 8b is 0 and column (e) is the smaller
    # of the 500 premium or the 450 SLCSP: 450 x 12 = 5,400 without a QSEHRA.
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    f = {"filing_status": "single", "wages": 20000, **M, "ptc_tax_family_size": 1, "ptc_annual_aptc": 0,
         "ptc_same_every_month": False}
    for m in months:
        f[f"ptc_{m}_premium"], f[f"ptc_{m}_slcsp"] = 500, 450
    assert run(kb, 2025, f).values["net_ptc"] == 5400
    # QSEHRA all year, 2,400 self-only (box 12 code FF 2,400). Worksheet N: line 4 = 20,000 x .0902 / 12 = 150.33;
    # line 8 = 450 - 2,400 / 12 = 250; 150.33 < 250, not affordable. Worksheet Q: 450 - 200 = 250 a month, 3,000.
    q = {"ptc_qsehra": True, "ptc_qsehra_start": 1, "ptc_qsehra_stop": 12, "ptc_qsehra_box12ff": 2400,
         "ptc_qsehra_self_only_benefit": 2400, "ptc_qsehra_slcsp_self": 450}
    assert run(kb, 2025, f | q).values["net_ptc"] == 3000
    # 2024 (rate .0839, 14,580 poverty line, figure 0): line 4 = 139.83 < 250, the same 3,000.
    assert run(kb, 2024, f | q).values["net_ptc"] == 3000
    # 4,200 permitted benefit: line 8 = 450 - 350 = 100 <= 150.33, affordable: no PTC for the QSEHRA months.
    assert run(kb, 2025, f | q | {"ptc_qsehra_box12ff": 4200, "ptc_qsehra_self_only_benefit": 4200}).values["net_ptc"] == 0
    # July-December only, 1,200 for those months: 200 a month, line 8 250, not affordable; 450 x 6 + 250 x 6 = 4,200.
    r = run(kb, 2025, f | q | {"ptc_qsehra_start": 7, "ptc_qsehra_box12ff": 1200, "ptc_qsehra_self_only_benefit": 1200})
    assert r.values["net_ptc"] == 4200
    # Refused by name: 2026 (no 2026 Pub. 974), and a change in SLCSP or employer during the QSEHRA months.
    assert "2026" in " ".join(run(kb, 2026, f | q).abstained.values())
    assert "separate Worksheet N" in " ".join(run(kb, 2025, f | q | {"ptc_qsehra_changes": True}).abstained.values())
