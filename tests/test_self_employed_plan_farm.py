"""Self-employed plan Deduction Worksheet (Pub. 560) with Schedule F farm earnings: step 1 is Schedule F line 34,
reduced by any Schedule SE line 1b amount (stored Pub. 560, 2024-2026). Worked by hand."""
import pytest

from irontax.engine import evaluate

SE = ["self_employed_plan_deduction"]
F = {"filing_status": "single", "qbi_is_sstb": False, "schedule_f_material_participation": True, "se_plan_type": "sep",
     "se_plan_rate": 0.085, "se_plan_employer_contributions": 20000}


def run(kb, facts):
    return evaluate(kb.registry, 2025, facts, SE)


def test_farm_profit_is_step_1(kb):
    # Step 1 = 200,000, as in the Pub. 560 (2025) filled-in worksheet for a Schedule C: 14,540.
    assert run(kb, F | {"schedule_f_net_profit": 200000}).values["self_employed_plan_deduction"] == 14540


def test_crp_payments_reduce_step_1(kb):
    # Schedule SE line 3 = 190,000; x 92.35% = 175,465 (under 176,100); SE tax 26,846.15; step 2 = 13,423 (rounded).
    # Step 1 = 200,000 - 10,000 = 190,000; step 3 = 176,577; x 0.078 = 13,773.01 -> 13,773.
    r = run(kb, F | {"schedule_f_net_profit": 200000, "se_crp_payments": 10000})
    assert r.values["self_employed_plan_deduction"] == 13773


def test_schedule_c_and_f_refused(kb):
    r = run(kb, F | {"schedule_f_net_profit": 50000, "schedule_c_net_profit": 50000})
    assert "self_employed_plan_deduction" in r.abstained
    assert "both Schedule C and Schedule F" in r.abstained["self_employed_plan_deduction"]
