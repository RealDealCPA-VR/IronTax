"""2026 minimum QBI deduction (Form 8995 line 16; Form 8995-A line 40): $400 when the aggregate active qualified
business income is at least $1,000. The final 2026 instructions define that aggregate: the net QBI or loss from the
trades or businesses in which the taxpayer materially participates, including the prior-year qualified business net
loss carryforward attributable to an active business. Amounts worked by hand, single, wages 50,000.
"""
from decimal import Decimal

import pytest

from irontax.engine import evaluate
from irontax.knowledge import KnowledgeBase


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


def deduction(kb, **facts):
    r = evaluate(kb.registry, 2026, {"filing_status": "single", "wages": 50000, "ss_wages": 50000,
                                     "schedule_c_net_profit": 1500, **facts}, ["qbi_deduction_line"])
    assert not r.missing, r.missing
    return r.values["qbi_deduction_line"]


def test_the_carryforward_counts_against_the_aggregate(kb):
    # Schedule C 1,500: SE tax 211.94, deductible part 105.97, QBI 1,394.03. A 400 carryforward from an active
    # business: line 4 994.03, line 5 198.81; the aggregate active QBI 994.03 is under 1,000, so no minimum.
    assert deduction(kb, qbi_material_participation=True, qbi_loss_carryforward=400) == Decimal("198.81")
    # A 300 carryforward: line 5 218.81, the aggregate 1,094.03 is at least 1,000: 400.
    assert deduction(kb, qbi_material_participation=True, qbi_loss_carryforward=300) == 400


def test_stated_aggregate_when_not_active_in_every_business(kb):
    # Line 15 278.81 (20% of 1,394.03); the aggregate from the active businesses is stated.
    assert deduction(kb, qbi_material_participation=False, qbi_active_income=1200) == 400
    assert deduction(kb, qbi_material_participation=False, qbi_active_income=900) == Decimal("278.81")
    # A stated aggregate is used even when participation is not asked.
    assert deduction(kb, qbi_active_income=1000) == 400


def test_a_loss_can_leave_the_aggregate_above_the_total(kb):
    # Schedule C 1,500 (QBI 1,394.03, active) and a partnership's QBI loss of 800 (passive): total QBI 594.03, line 5
    # 118.81; the aggregate active QBI is 1,394.03, so the minimum applies. The aggregate is asked.
    r = evaluate(kb.registry, 2026, {"filing_status": "single", "wages": 50000, "ss_wages": 50000,
                                     "schedule_c_net_profit": 1500, "k1_qbi": -800}, ["qbi_deduction_line"])
    assert r.missing == ["qbi_material_participation"]
    assert deduction(kb, k1_qbi=-800, qbi_material_participation=False, qbi_active_income=Decimal("1394.03")) == 400
    assert deduction(kb, k1_qbi=-800, qbi_material_participation=False, qbi_active_income=0) == Decimal("118.81")
