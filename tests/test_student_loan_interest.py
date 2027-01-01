"""Schedule 1 line 21: the Student Loan Interest Deduction Worksheet (Instructions for Form 1040, 2024-2026)."""
from decimal import Decimal

import pytest

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def run(kb, year, facts):
    return evaluate(kb.registry, year, facts, ["student_loan_deduction", "agi"])


def test_worksheet_phase_out(kb):
    # 2025 single, wages 90,000, 2,000 paid: line 4 90,000, line 6 5,000, line 7 5,000 / 15,000 = 0.333,
    # line 8 666.00, line 9 1,334.00; AGI 88,666.
    r = run(kb, 2025, {"filing_status": "single", "wages": 90000, "student_loan_interest_paid": 2000})
    assert r.missing == ["claimed_as_dependent_by_another"]
    r = run(kb, 2025, {"filing_status": "single", "wages": 90000, "student_loan_interest_paid": 2000,
                       "claimed_as_dependent_by_another": False})
    assert r.values["student_loan_deduction"] == Decimal("1334.00") and r.values["agi"] == Decimal("88666.00")
    # Joint, wages 180,000, 3,000 paid: line 1 2,500 (the cap), line 6 10,000, line 7 10,000 / 30,000 = 0.333,
    # line 8 832.50, line 9 1,667.50.
    r = run(kb, 2025, {"filing_status": "mfj", "wages": 180000, "student_loan_interest_paid": 3000,
                       "claimed_as_dependent_by_another": False})
    assert r.values["student_loan_deduction"] == Decimal("1667.50")
    # 2024 (line 5 80,000): single wages 90,000, line 7 10,000 / 15,000 = 0.667, 2,000 - 1,334 = 666.00.
    r = run(kb, 2024, {"filing_status": "single", "wages": 90000, "student_loan_interest_paid": 2000,
                       "claimed_as_dependent_by_another": False})
    assert r.values["student_loan_deduction"] == Decimal("666.00")
    # Over the range: line 7 is 1.000, nothing deductible.
    r = run(kb, 2025, {"filing_status": "single", "wages": 101000, "student_loan_interest_paid": 2000,
                       "claimed_as_dependent_by_another": False})
    assert r.values["student_loan_deduction"] == 0


def test_who_may_not_take_it_and_the_pub_970_exception(kb):
    base = {"filing_status": "single", "wages": 50000, "student_loan_interest_paid": 2000}
    assert run(kb, 2025, base | {"filing_status": "mfs"}).values["student_loan_deduction"] == 0
    assert run(kb, 2025, base | {"claimed_as_dependent_by_another": True}).values["student_loan_deduction"] == 0
    # Pub. 970 Worksheet 4-1: excluded Puerto Rico income or Form 2555 lines 45 and 50 are added to line 4.
    # 2024, wages 60,000 and 30,000 excluded: MAGI 90,000; (90,000 - 80,000) / 15,000 = 0.667; 2,000 - 1,334 = 666.
    r = run(kb, 2024, base | {"wages": 60000, "claimed_as_dependent_by_another": False, "magi_additions": 30000})
    assert r.values["student_loan_deduction"] == Decimal("666.00")
    # 2025, wages 120,000 less a 30,000 Form 2555 exclusion: MAGI 120,000, over 100,000: nothing.
    r = run(kb, 2025, base | {"wages": 120000, "claimed_as_dependent_by_another": False, "files_form_2555": True,
                              "form_2555_line45": 30000})
    assert r.values["student_loan_deduction"] == 0 and r.values["agi"] == 90000
    # 2026: no 2026 Pub. 970 yet.
    r = run(kb, 2026, base | {"claimed_as_dependent_by_another": False, "magi_additions": 1000})
    assert "Pub. 970" in r.abstained["student_loan_deduction"]
    # A deduction already figured is taken as stated, but not alongside the interest paid.
    r = run(kb, 2025, {"filing_status": "single", "wages": 50000, "student_loan_interest_deduction": 700})
    assert r.values["agi"] == Decimal("49300.00")
    r = run(kb, 2025, base | {"student_loan_interest_deduction": 700})
    assert "state one" in r.abstained["student_loan_deduction"]


def test_2026_draft_amounts(kb):
    # 2026 draft (line 5 $175,000 joint): wages 190,000, 2,500 paid, line 7 15,000 / 30,000 = 0.5, deduction 1,250.00.
    r = run(kb, 2026, {"filing_status": "mfj", "wages": 190000, "student_loan_interest_paid": 2500,
                       "claimed_as_dependent_by_another": False})
    assert r.values["student_loan_deduction"] == Decimal("1250.00")
