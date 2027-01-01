"""A farm (Schedule F) raises the same issues a Schedule C does: self-employment tax, the QBI deduction, and for a loss
the net operating loss; and with a Schedule C it is a second trade or business for the QBI deduction."""
from irontax.knowledge import load_knowledge
from irontax.pipeline import resolve

import pytest


@pytest.fixture(scope="module")
def kb():
    return load_knowledge()


def run(kb, **facts):
    return resolve({"tax_year": 2025, "facts": {"filing_status": "single", "schedule_f_material_participation": True,
                                                **facts}}, kb)


def test_farm_issues(kb):
    ids = {i["id"] if isinstance(i, dict) else i for i in run(kb, schedule_f_net_profit=40000).to_dict()["issues"]}
    assert {"fed.ind.self_employment", "fed.ind.qbi", "fed.ind.schedule_f"} <= ids
    ids = {i["id"] if isinstance(i, dict) else i
           for i in run(kb, schedule_f_net_profit=-40000, schedule_f_all_at_risk=True).to_dict()["issues"]}
    assert "fed.ind.net_operating_loss" in ids


def test_schedule_c_and_f_are_two_businesses(kb):
    # Form 8995-A Part II, one column for each: the case asks for each business's QBI and SSTB status.
    wp = run(kb, schedule_f_net_profit=250000, schedule_c_net_profit=250000, qbi_is_sstb=False)
    assert {"qbi_b1_income", "qbi_b2_income"} <= set(wp.calculation["missing_facts"])
    # Stated as aggregated, the one-business computation goes on.
    wp = run(kb, schedule_f_net_profit=250000, schedule_c_net_profit=250000, qbi_is_sstb=False,
             qbi_multiple_businesses=False)
    assert "qbi_b1_income" not in wp.calculation["missing_facts"]
