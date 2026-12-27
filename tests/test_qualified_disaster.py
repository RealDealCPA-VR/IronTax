"""Qualified disaster losses on Form 4684 (TODO 13.15 part 12): the $500 reduction, line 15 and the standard deduction."""
from decimal import Decimal

import pytest

from irontax import casualty
from irontax.knowledge import KnowledgeBase
from irontax.pipeline import resolve


@pytest.fixture(scope="module")
def kb():
    return KnowledgeBase.load()


HOME = {"description": "Home", "basis": 200000, "insurance": 0, "fmv_before": 300000, "fmv_after": 270000}
FLOOD = {"event": "Flood", "declared_disaster": True, "qualified_disaster": True, "properties": [HOME]}


def test_qualified_event_takes_the_500_reduction(kb):
    r = casualty.prepare({"casualties": [FLOOD]}, 2025, kb.registry)
    row = r["rows"][0]
    assert (row["line10"], row["line11"], row["line12"]) == (30000, 500, 29500)
    assert r["facts"]["f4684_qualified_line12"] == 29500


def test_gains_at_least_line_10_keep_the_100_reduction(kb):
    gain = {"event": "Theft of insured jewelry", "declared_disaster": False, "long_term": True,
            "properties": [{"description": "Ring", "basis": 1000, "insurance": 40000}]}
    r = casualty.prepare({"casualties": [{**FLOOD, "long_term": True}, gain]}, 2025, kb.registry)
    # line 4 of all forms: 39,000 gain is more than the flood's 30,000 loss: $100, not a qualified disaster loss
    assert r["rows"][0]["line11"] == 100 and r["facts"]["f4684_qualified_line12"] == 0


def steps(facts, year=2025):
    from irontax.engine import evaluate
    r = evaluate(KnowledgeBase.load().registry, year, facts, ["amt", "taxable_income"])
    return {t.step: t.result for t in r.trace}, r.values


def test_net_qualified_disaster_loss_is_added_to_the_standard_deduction(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000}, "casualties": [FLOOD]}, kb)
    assert Decimal(str(wp.calculation["values"]["f4684_line15"])) == 29500
    # 2025 single standard deduction $15,750 plus the 29,500 net qualified disaster loss
    assert Decimal(str(wp.calculation["values"]["taxable_income"])) == 60000 - 15750 - 29500


def test_lines_15_16_and_the_amt_add_back():
    s, v = steps({"filing_status": "single", "wages": 60000, "f4684_line13": 0, "f4684_line14": 29500,
                  "f4684_qualified_line12": 29500})
    # Line 15: the smaller of line 14 less line 13 (29,500) or the qualified line 12 (29,500); nothing on line 16.
    assert (s["f4684_line15"], s["f4684_line16"], s["f4684_line18"]) == (29500, 0, 0)
    assert s["deduction"] == s["standard_deduction"] + 29500
    # Form 6251: line 2a zero and the standard deduction before the increase on line 3, so only it is added back.
    assert s["amt_line2a"] == s["standard_deduction"]


def test_part_qualified_losses_keep_the_10_percent_rule_for_the_rest():
    s, _ = steps({"filing_status": "single", "wages": 60000, "f4684_line13": 0, "f4684_line14": 40000,
                  "f4684_qualified_line12": 29500, "medical_dental_expenses": 0})
    # Line 16: 40,000 - 29,500 = 10,500; line 17: 10% of 60,000 AGI = 6,000; line 18: 4,500 on Schedule A.
    assert (s["f4684_line15"], s["f4684_line16"], s["f4684_line17"], s["f4684_line18"]) == (29500, 10500, 6000, 4500)


@pytest.mark.parametrize("bad, message", [
    ({"declared_disaster": False}, "give declared_disaster true"),
    ({"qualified_disaster": "yes"}, "true or false"),
])
def test_qualified_flags_are_checked(kb, bad, message):
    with pytest.raises(ValueError, match=message):
        casualty.prepare({"casualties": [{**FLOOD, **bad}]}, 2025, kb.registry)
