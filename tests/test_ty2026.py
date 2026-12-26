"""TY2026: Rev. Proc. 2025-32 amounts, the line 12f charitable deduction and the Schedule 3-A guard.

Expected amounts are read from the stored 2026 sources: the Tax Table from the IRS early-release draft
of the 2026 Form 1040 instructions (irs-i1040gi-2026-draft-raw), the EIC Table from the final Pub. 596
(irs-p596-2026-raw). The full tables are checked in the benchmark.
"""
from decimal import Decimal

import pytest

from irontax.bench import EIC_TABLES, eic_table_benchmark, parse_eic_table, parse_tax_table, tax_table_benchmark
from irontax.engine import evaluate


def run(kb, facts, targets, year=2026):
    return evaluate(kb.registry, year, facts, targets)


def test_2026_tables_parse_completely(kb):
    rows = parse_tax_table(kb.store.source_text("irs-i1040gi-2026-draft-raw"), "Sample Table",
                           "2026 Tax Computation Worksheet—Line 16")
    assert len(rows) == 2062 and rows[50000] == (50050, [5755, 5507, 5755, 5649])
    final = parse_eic_table(kb.store.source_text("irs-p596-2026-raw"), *EIC_TABLES[2026][1:])
    draft = parse_eic_table(kb.store.source_text("irs-i1040gi-2026-draft-raw"),
                            "2026 Earned Income Credit (EIC) Table", "is $70,244 or more")
    assert final == draft  # Pub. 596 (final) and the draft instructions print the same table
    rows, notes = final
    assert rows[30000] == (30050, [0, 3447, 6024, 6939, 0, 4427, 7316, 8231]) and len(notes) == 8


@pytest.mark.parametrize("bench", [tax_table_benchmark, eic_table_benchmark])
def test_2026_tables_match_engine(kb, bench):
    out = bench(kb, 2026)
    assert out["matched"] == out["points"] and out["mismatches"] == []


def test_standard_deduction_2026(kb):
    want = {"single": 16100, "mfj": 32200, "mfs": 16100, "hoh": 24150, "qss": 32200}
    for status, amount in want.items():
        assert run(kb, {"filing_status": status}, ["standard_deduction"]).values["standard_deduction"] == amount
    r = run(kb, {"filing_status": "hoh", "taxpayer_65_or_older": True, "taxpayer_blind": True}, ["standard_deduction"])
    assert r.values["standard_deduction"] == 24150 + 2 * 2050
    r = run(kb, {"filing_status": "mfj", "spouse_blind": True}, ["standard_deduction"])
    assert r.values["standard_deduction"] == 32200 + 1650


def test_tcw_joint_12_percent_row(kb):
    # Rev. Proc. 2025-32 Table 1: 2,480 + 12% x (100,400 - 24,800) = 11,552
    r = run(kb, {"filing_status": "mfj", "wages": 132600}, ["regular_tax", "regular_tax_check"])
    assert r.values["regular_tax"] == r.values["regular_tax_check"] == Decimal("11552")


def test_se_wage_base_2026(kb):
    r = run(kb, {"filing_status": "single", "wages": 184500, "ss_wages": 184500, "schedule_c_net_profit": 10000},
            ["se_tax"])
    assert r.values["se_tax"] == Decimal("267.82")  # 9,235 x 2.9% only: wages reach the $184,500 base


def test_eic_and_ctc_amounts_2026(kb):
    eic = {"eic_valid_ssn": True, "eic_qualifying_child_of_another": False}
    r = run(kb, {"filing_status": "single", "wages": 20000, "eic_qualifying_children": 3, **eic}, ["earned_income_credit"])
    assert r.values["earned_income_credit"] == 8231  # maximum credit, three children
    r = run(kb, {"filing_status": "single", "wages": 20000, "taxable_interest": 12201, "eic_qualifying_children": 3, **eic},
            ["earned_income_credit"])
    assert r.values["earned_income_credit"] == 0  # investment income over $12,200
    r = run(kb, {"filing_status": "mfj", "wages": 120000, "qualifying_children_under_17": 1, "other_dependents": 1,
                 "taxpayer_valid_ssn": True}, ["ctc_odc_nonrefundable"])
    assert r.values["ctc_odc_nonrefundable"] == 2200 + 500


def test_line_12f_charitable_deduction(kb):
    def go(**facts):
        return run(kb, {"filing_status": "single", "wages": 60000, **facts},
                   ["charitable_deduction_12f", "deduction", "taxable_income"]).values
    v = go(nonitemizer_cash_contributions=1500)
    assert v["charitable_deduction_12f"] == 1000 and v["taxable_income"] == 60000 - 16100 - 1000
    v = go(nonitemizer_cash_contributions=1500, filing_status="mfj")
    assert v["charitable_deduction_12f"] == 1500  # $2,000 joint limit
    v = go(nonitemizer_cash_contributions=500, itemized_deductions=17000)
    assert v["deduction"] == 17000 and v["charitable_deduction_12f"] == 0  # itemizers get no line 12f deduction
    v = go(nonitemizer_cash_contributions=1000, itemized_deductions=16500)
    assert v["deduction"] == 16100 and v["charitable_deduction_12f"] == 1000  # 17,100 beats 16,500
    v = run(kb, {"filing_status": "single", "wages": 60000, "nonitemizer_cash_contributions": 1500},
            ["charitable_deduction_12f", "taxable_income"], 2025).values
    assert v["charitable_deduction_12f"] == 0 and v["taxable_income"] == 60000 - 15750  # no line 12f before 2026


def test_schedule_1a_2026(kb):
    r = run(kb, {"filing_status": "single", "wages": 85000, "taxpayer_65_or_older": True, "taxpayer_valid_ssn": True,
                 "qualified_tips": 30000}, ["senior_deduction", "tips_deduction", "taxable_income"])
    assert r.values["senior_deduction"] == 5400 and r.values["tips_deduction"] == 25000
    assert r.values["taxable_income"] == 85000 - (16100 + 2050) - 5400 - 25000  # Schedule 1-A is line 13a in 2026
    assert {"f1040s1a-2026"} <= set(r.authorities) and not {"f1040s1a-2025", "i1040gi-2025-s1a"} & set(r.authorities)


def test_schedule_3a_federal_public_benefit(kb):
    base = {"filing_status": "hoh", "wages": 25000, "qualifying_children_under_17": 2, "taxpayer_valid_ssn": True,
            "eic_qualifying_children": 2, "eic_valid_ssn": True, "eic_qualifying_child_of_another": False}
    T = ["line_32b", "refund", "additional_child_tax_credit"]

    def v(facts, year=2026):
        return evaluate(kb.registry, year, facts, T).values
    assert v(base)["line_32b"] == 0 and v(base)["refund"] == 10452     # assumed eligible: no Schedule 3-A amount
    assert (v({**base, "federal_public_benefit_eligible": False})["line_32b"], v({**base, "federal_public_benefit_eligible": False})["refund"]) == (10452, 0)
    declined = v({**base, "decline_actc": True})                       # 2026: line 7 of Schedule 3-A
    assert (declined["additional_child_tax_credit"], declined["line_32b"], declined["refund"]) == (3375, 10452, 0)
    assert v({**base, "decline_actc": True}, 2025)["additional_child_tax_credit"] == 0  # 2025: Form 1040 line 28 box
    assert v({**base, "federal_public_benefit_eligible": False}, 2025)["line_32b"] == 0  # Schedule 3-A starts in 2026


def test_schedule_3a_keeps_credits_against_tax(kb):
    # Line 5 is total tax less Schedule 2 line 20; self-employment tax stays in line 5, so the credits still pay it
    facts = {"filing_status": "hoh", "schedule_c_net_profit": 30000, "qualifying_children_under_17": 2,
             "taxpayer_valid_ssn": True, "eic_qualifying_children": 2, "eic_valid_ssn": True,
             "eic_qualifying_child_of_another": False, "federal_public_benefit_eligible": False}
    r = evaluate(kb.registry, 2026, facts, ["line_32b", "total_tax", "total_payments", "refund", "amount_owed",
                                             "earned_income_credit", "additional_child_tax_credit"]).values
    assert r["line_32b"] == r["earned_income_credit"] + r["additional_child_tax_credit"] - r["total_tax"]
    assert r["total_payments"] == r["total_tax"] and r["refund"] == 0 and r["amount_owed"] == 0


def test_schedule_3a_asks_its_splits_together(kb):
    facts = {"filing_status": "hoh", "wages": 25000, "qualifying_children_under_17": 2, "taxpayer_valid_ssn": True,
             "eic_qualifying_children": 2, "eic_valid_ssn": True, "eic_qualifying_child_of_another": False,
             "federal_public_benefit_eligible": False, "other_refundable_credits": 500, "other_taxes": 300}
    assert evaluate(kb.registry, 2026, facts, ["refund"]).missing == ["other_taxes_schedule2_line20",
                                                                      "refundable_adoption_credit"]
    r = evaluate(kb.registry, 2026, {**facts, "other_taxes_schedule2_line20": 300, "refundable_adoption_credit": 200},
                 ["line_32b"])
    assert r.values["line_32b"] == 7077 + 3375 + 200 - (300 - 300)     # line 2 less line 5 (300 - 300)


def test_2026_cites_2026_sources_and_marks_drafts(kb):
    r = run(kb, {"filing_status": "single", "wages": 50000}, ["total_tax"])
    cited = set(r.authorities)
    assert {"f1040-2026", "rp-2025-32-4.01-t3", "rp-2025-32-4.14", "i1040gi-2026-table"} <= cited
    assert not {"f1040-2025", "rp-2024-40-3.01-t3", "i1040gi-2025-table", "i1040gi-2025-std"} & cited
    drafts = {a for a in cited if kb.store.get(a).type == "form_draft"}
    assert drafts and all("DRAFT" in kb.store.get(a).notes for a in drafts)
    assert all(kb.store.sources[kb.store.get(a).source_id].url.startswith("https://www.irs.gov/pub/irs-dft/")
               for a in drafts)


def test_federal_public_benefit_reads_eligibility_first(kb):
    # An eligible filer who keeps the benefit is never asked for the Schedule 3-A splits.
    facts = {"filing_status": "hoh", "wages": 25000, "qualifying_children_under_17": 2, "taxpayer_valid_ssn": True,
             "eic_qualifying_children": 2, "eic_valid_ssn": True, "eic_qualifying_child_of_another": False,
             "other_refundable_credits": 500, "other_taxes": 300, "federal_public_benefit_eligible": True}
    assert not evaluate(kb.registry, 2026, facts, ["refund"]).missing


def _guards(kb, year, facts):
    r = evaluate(kb.registry, year, facts, ["refund"])
    return {g["rule"].rsplit(".", 1)[1] for g in r.guards_fired}


def test_itemized_limits_guard_2026(kb):
    itemizer = {"filing_status": "single", "wages": 90000, "itemized_deductions": 20000}
    assert "itemized_limits_2026" not in _guards(kb, 2026, itemizer)
    assert "itemized_limits_2026" in _guards(kb, 2026, {**itemizer, "itemized_includes_charitable_contributions": True})
    # the 2/37 screen: AGI above the start of the 37% bracket for the filing status (Rev. Proc. 2025-32 4.01)
    assert "itemized_limits_2026" in _guards(kb, 2026, {**itemizer, "wages": 640601})
    assert "itemized_limits_2026" not in _guards(kb, 2026, {**itemizer, "wages": 640600})
    assert "itemized_limits_2026" not in _guards(kb, 2026, {**itemizer, "filing_status": "mfj", "wages": 700000,
                                                           "itemized_deductions": 40000})
    assert "itemized_limits_2026" in _guards(kb, 2026, {**itemizer, "filing_status": "mfs", "wages": 400000})
    # a standard-deduction filer is never screened, and the limits start in 2026
    assert "itemized_limits_2026" not in _guards(kb, 2026, {"filing_status": "single", "wages": 700000,
                                                           "itemized_includes_charitable_contributions": True})
    assert "itemized_limits_2026" not in _guards(kb, 2025, {**itemizer, "itemized_includes_charitable_contributions": True})


def test_form_1062_and_disaster_loss_guards(kb):
    base = {"filing_status": "single", "wages": 50000}
    assert not {"form_1062", "net_qualified_disaster_loss"} & _guards(kb, 2026, base)
    assert "form_1062" in _guards(kb, 2026, {**base, "files_form_1062": True})
    for year in (2024, 2025, 2026):
        assert "net_qualified_disaster_loss" in _guards(kb, year, {**base, "has_net_qualified_disaster_loss": True})
    r = evaluate(kb.registry, 2024, {**base, "has_net_qualified_disaster_loss": True}, ["refund"])
    g = {x["rule"]: x for x in r.guards_fired}["fed.ind.guard.net_qualified_disaster_loss"]
    assert g["authorities"] == ["i1040gi-2024-ndl"]  # only the authority effective for the tax year is cited


def test_niit_asks_for_investment_part_of_other_income(kb):
    # rents and royalties reported as other income are net investment income (IRC 1411(c)(1)(A)(i))
    for year in (2024, 2025, 2026):
        def missing(facts):
            return evaluate(kb.registry, year, {"filing_status": "single", **facts}, ["niit"]).missing
        assert missing({"other_income": 400000}) == ["niit_other_investment_income"]
        assert missing({"wages": 400000}) == []
        assert missing({"other_income": 100000}) == []  # MAGI below the threshold


def test_estimated_tax_penalty_guard(kb):
    for year in (2024, 2025, 2026):
        assert "estimated_tax_penalty" in _guards(kb, year, {"filing_status": "single", "wages": 60000})
        covered = {"filing_status": "single", "wages": 60000, "federal_withholding": 9000}
        assert "estimated_tax_penalty" not in _guards(kb, year, covered)
        # late or short installments can cost a penalty even with a refund
        payer = {"filing_status": "single", "wages": 60000, "federal_withholding": 5000, "estimated_payments": 4000}
        assert "estimated_tax_penalty" not in _guards(kb, year, payer)
        assert evaluate(kb.registry, year, payer, ["refund"]).values["refund"] > 0
        assert "estimated_tax_penalty" in _guards(kb, year, {**payer, "estimated_tax_installments_sufficient": False})
    # a W-2 filer with no estimated payments is never asked about installments
    r = evaluate(kb.registry, 2026, {"filing_status": "single", "wages": 60000, "federal_withholding": 9000}, ["refund"])
    assert not any(a["name"] == "estimated_tax_installments_sufficient" for a in r.assumptions)
