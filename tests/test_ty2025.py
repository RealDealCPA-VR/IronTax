"""TY2025: Rev. Proc. 2024-40 amounts, Pub. L. 119-21 changes and Schedule 1-A.

Expected amounts are read from the 2025 IRS forms and instructions stored in knowledge/sources
(Tax Table and EIC Table rows from irs-i1040gi-2025-raw); the full tables are checked in the benchmark.
"""
from decimal import Decimal

import pytest

from irontax.bench import eic_table_benchmark, parse_eic_table, parse_tax_table, tax_table_benchmark
from irontax.engine import evaluate
from irontax.expr import compile_expr
from irontax.issues import spot_issues
from irontax.engine import Fact
from irontax.rules import Registry, parse_rule


def run(kb, facts, targets, year=2025):
    return evaluate(kb.registry, year, facts, targets)


def test_2025_tables_parse_completely(kb):
    rows = parse_tax_table(kb.store.source_text("irs-i1040gi-2025-raw"), "Sample Table", "2025 Tax Computation Worksheet—Line 16")
    assert len(rows) == 2062 and rows[50000] == (50050, [5920, 5526, 5920, 5663])
    eic_rows, notes = parse_eic_table(kb.store.source_text("irs-i1040gi-2025-raw"),
                                      "2025 Earned Income Credit (EIC) Table", "is $68,675 or more")
    assert eic_rows[30000] == (30050, [0, 3261, 5746, 6640, 0, 4328, 7152, 8046])
    assert notes[(19100, 0)] == (19104, 0) and len(notes) == 8


@pytest.mark.parametrize("bench", [tax_table_benchmark, eic_table_benchmark])
def test_2025_tables_match_engine(kb, bench):
    out = bench(kb, 2025)
    assert out["matched"] == out["points"] and out["mismatches"] == []


def test_standard_deduction_pl_119_21(kb):
    want = {"single": 15750, "mfj": 31500, "mfs": 15750, "hoh": 23625, "qss": 31500}
    for status, amount in want.items():
        assert run(kb, {"filing_status": status}, ["standard_deduction"]).values["standard_deduction"] == amount
    r = run(kb, {"filing_status": "hoh", "taxpayer_65_or_older": True, "taxpayer_blind": True}, ["standard_deduction"])
    assert r.values["standard_deduction"] == 23625 + 2 * 2000
    r = run(kb, {"filing_status": "single", "wages": 500, "can_be_claimed_as_dependent": True}, ["standard_deduction"])
    assert r.values["standard_deduction"] == 1350


def test_se_wage_base_2025(kb):
    r = run(kb, {"filing_status": "single", "wages": 176100, "ss_wages": 176100, "schedule_c_net_profit": 10000},
            ["se_tax"])
    assert r.values["se_tax"] == Decimal("267.82")  # 9,235 x 2.9% only: wages reach the $176,100 base


def test_ctc_2200_and_filer_ssn(kb):
    base = {"filing_status": "mfj", "wages": 120000, "qualifying_children_under_17": 2}
    r = run(kb, base, ["ctc_odc_nonrefundable"])
    assert r.unresolved["ctc_odc_nonrefundable"] == ["taxpayer_valid_ssn"]
    r = run(kb, {**base, "taxpayer_valid_ssn": False}, ["ctc_odc_nonrefundable"])
    assert r.unresolved["ctc_odc_nonrefundable"] == ["spouse_valid_ssn"]  # one spouse's SSN is enough
    r = run(kb, {**base, "taxpayer_valid_ssn": False, "spouse_valid_ssn": True}, ["ctc_odc_nonrefundable"])
    assert r.values["ctc_odc_nonrefundable"] == 4400
    r = run(kb, {**base, "taxpayer_valid_ssn": False, "spouse_valid_ssn": False}, ["ctc_odc_nonrefundable"])
    assert "valid SSN" in r.abstained["ctc_odc_nonrefundable"]
    # 2024 has no filer SSN test, so the fact is never asked
    r = run(kb, base, ["ctc_odc_nonrefundable"], year=2024)
    assert r.values["ctc_odc_nonrefundable"] == 4000 and not r.missing


def test_actc_2025(kb):
    r = run(kb, {"filing_status": "single", "wages": 20000, "qualifying_children_under_17": 1,
                 "taxpayer_valid_ssn": True}, ["ctc_odc_nonrefundable", "additional_child_tax_credit"])
    # taxable income 4,250; tax 428 (Tax Table row 4,250-4,300); line 16a 2,200 - 428 = 1,772; ACTC is the smaller
    # of 1,700 or 15% x (20,000 - 2,500) = 2,625
    assert r.values["ctc_odc_nonrefundable"] == 428 and r.values["additional_child_tax_credit"] == 1700


def test_schedule_1a(kb):
    t = ["schedule_1a_deductions", "tips_deduction", "overtime_deduction", "vehicle_loan_interest_deduction",
         "senior_deduction", "taxable_income"]
    r = run(kb, {"filing_status": "single", "wages": 40000}, t)
    assert r.values["schedule_1a_deductions"] == 0 and not r.missing
    r = run(kb, {"filing_status": "single", "wages": 40000, "taxpayer_65_or_older": True}, t)
    assert r.unresolved["senior_deduction"] == ["taxpayer_valid_ssn"]
    r = run(kb, {"filing_status": "mfj", "wages": 100000, "taxpayer_65_or_older": True, "spouse_65_or_older": True,
                 "taxpayer_valid_ssn": True, "spouse_valid_ssn": False}, t)
    assert r.values["senior_deduction"] == 6000  # only the spouse with a valid SSN counts
    r = run(kb, {"filing_status": "mfj", "wages": 151000, "taxpayer_65_or_older": True, "spouse_65_or_older": True,
                 "taxpayer_valid_ssn": True, "spouse_valid_ssn": True}, t)
    assert r.values["senior_deduction"] == 2 * (6000 - 60)
    r = run(kb, {"filing_status": "single", "wages": 100500, "qualified_vehicle_loan_interest": 3000}, t)
    assert r.values["vehicle_loan_interest_deduction"] == 3000 - 200  # 500 / 1,000 rounds up to 1
    r = run(kb, {"filing_status": "single", "wages": 150999, "qualified_tips": 5000, "qualified_overtime": 5000}, t)
    assert r.values["tips_deduction"] == 5000 and r.values["overtime_deduction"] == 5000  # 999 / 1,000 rounds down
    assert r.values["taxable_income"] == 150999 - 15750 - 10000
    # 2024 has no Schedule 1-A: the deduction is zero and the 2025 rule is never consulted
    r = run(kb, {"filing_status": "single", "wages": 40000, "taxpayer_65_or_older": True}, ["taxable_income"], 2024)
    assert r.values["taxable_income"] == 40000 - 14600 - 1950
    assert "fed.ind.schedule_1a" not in r.rules_applied


def test_floor_to():
    assert compile_expr("floor_to(5999.99, 1000)").evaluate(lambda n: None) == 5000
    assert compile_expr("floor_to(0, 1000)").evaluate(lambda n: None) == 0


def test_authorities_follow_the_tax_year(kb):
    facts = {"filing_status": "single", "wages": 50000}
    a25 = set(run(kb, facts, ["total_tax"]).authorities)
    a24 = set(run(kb, facts, ["total_tax"], 2024).authorities)
    assert {"f1040-2025", "rp-2024-40-3.01-t3", "pl-119-21-70102"} <= a25
    assert not {"f1040-2024", "rp-2023-34-3.01-t3", "irc-24"} & a25
    assert {"f1040-2024", "rp-2023-34-3.01-t3"} <= a24 and not {"f1040-2025", "pl-119-21-70102"} & a24


def test_validator_requires_an_authority_for_each_year(kb):
    raw = {"id": "x", "years": [2024, 2025], "authorities": ["f1040-2024"], "outputs": ["y"],
           "params": {"p": {"authority": ["f1040-2024"], "by_year": {"2024": 1, "2025": 2}}},
           "steps": [{"name": "y", "expr": "p"}]}
    reg = Registry([parse_rule(raw)])
    reg.bind_authorities(kb.store.authorities)
    problems = reg.validate(set(kb.store.authorities))
    assert "rule x: the rule has no authority effective for 2025" in problems
    assert "rule x: parameter p has no authority effective for 2025" in problems


def test_schedule_1a_issue_is_limited_to_2025(kb):
    facts = {"filing_status": "single", "taxpayer_65_or_older": Fact(True)}
    facts = {k: Fact.of(v) for k, v in facts.items()}
    ids25 = {i.id for i in spot_issues(kb.issues, kb.registry, facts, 2025)}
    ids24 = {i.id for i in spot_issues(kb.issues, kb.registry, facts, 2024)}
    assert "fed.ind.schedule_1a" in ids25 and "fed.ind.schedule_1a" not in ids24
