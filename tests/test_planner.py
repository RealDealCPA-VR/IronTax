"""Planner: proposed vs completed steps, rejection with reasons, ranking.

Expected tax figures are hand-worked from the 2024 MFJ rate schedule in Rev. Proc. 2023-34
§3.01 Table 1 (snapshot irs-rp-2023-34): 10% to $23,200; 12% to $94,300; 22% to $201,050.
Both taxable incomes below are >= $100,000, so the Tax Computation Worksheet (exact rates)
applies, not the Tax Table.
"""
import json

import pytest

from irontax.planner import Graph, Node, load_actions, plan, validate_actions

MFJ_CASE = {"tax_year": 2024, "facts": {"filing_status": "mfj", "wages": 150000,
                                        "itemized_deductions": 32000, "qualifying_children_under_17": 1}}


# ------------------------------------------------------------------ graph
def test_completed_transaction_needs_evidence():
    g = Graph()
    with pytest.raises(ValueError, match="needs evidence"):
        g.add(Node("t1", "transaction"))
    g.add(Node("t2", "transaction", evidence="closing statement 2024-03-01"))
    assert g.nodes["t2"].status == "completed"


def test_proposed_step_becomes_completed_only_with_evidence():
    g = Graph()
    g.propose("p1", {"title": "contribute"})
    with pytest.raises(ValueError, match="evidence"):
        g.mark_completed("p1", "")
    assert [n.id for n in g.proposed()] == ["p1"]
    g.mark_completed("p1", "bank statement")
    assert g.proposed() == []


def test_order_puts_prerequisites_first_and_detects_cycles():
    g = Graph()
    g.propose("b", {})
    g.propose("a", {}, depends_on=["b"])
    assert g.order() == ["b", "a"]
    g.link("b", "depends_on", "a")
    with pytest.raises(ValueError, match="circular"):
        g.order()


def test_link_rejects_unknown_nodes():
    with pytest.raises(ValueError, match="unknown node"):
        Graph().link("x", "owns", "y")


# ------------------------------------------------------------------ catalog
def test_shipped_action_catalog_is_valid(kb):
    actions, pending = load_actions(kb.root / "planning")
    assert actions and validate_actions(actions, kb) == []
    assert all("todo" in p for p in pending)


# ------------------------------------------------------------------ search
def test_mfj_plan_ranks_alternatives_and_reports_rejections(kb):
    res = plan(MFJ_CASE, kb)
    # Baseline (larger of itemized 32,000 vs standard 29,200): TI = 150,000 - 32,000 = 118,000
    #   2,320 + 8,532 + 22% x (118,000 - 94,300) = 16,066; less CTC 2,000 = 14,066
    assert res.baseline["total_tax"] == 14066
    rows = {tuple(a["id"] for a in c["actions"]): c for c in res.ranked}
    assert rows[()]["result"]["total_tax"] == 14066
    # Standard deduction: TI = 120,800 -> 16,066 + 22% x 2,800 = 16,682; less 2,000 = 14,682
    std = rows[("elect-standard",)]
    assert std["result"]["total_tax"] == 14682 and std["change"] == 616
    assert res.ranked[0]["actions"] == []  # nothing beats the baseline here
    assert all(a["status"] == "proposed" for c in res.ranked for a in c["actions"])
    rejected = {tuple(r["actions"]): r["reason"] for r in res.rejected}
    assert "spouse_separate_income" in rejected[("file-separately",)]
    assert ["elect-itemize"] in res.no_effect  # already the result of the default method
    assert "PROPOSED" in res.notice and "PROPOSED" in res.to_markdown()


def test_unknown_objective_is_refused(kb):
    with pytest.raises(ValueError, match="unknown objective"):
        plan(MFJ_CASE, kb, objective="pay_no_tax")


def test_baseline_that_cannot_be_computed_is_reported(kb):
    res = plan({"tax_year": 2024, "facts": {"wages": 50000}}, kb)
    assert res.ranked == []
    assert "baseline cannot be computed" in res.rejected[0]["reason"]
    assert "filing_status" in res.rejected[0]["reason"]


def _write_actions(tmp_path, actions):
    (tmp_path / "test.json").write_text(json.dumps({"actions": actions}), encoding="utf-8")
    return tmp_path


def test_business_purpose_and_prerequisites_are_enforced(kb, tmp_path):
    base = {"kind": "transaction", "years": [2024, 2024], "authority": ["f1040-2024"]}
    d = _write_actions(tmp_path, [
        {**base, "id": "needs-purpose", "title": "Purpose-bound step", "requires_business_purpose": True,
         "set": {"deduction_method": "'standard'"}},
        {**base, "id": "first", "title": "First step", "set": {"deduction_method": "'standard'"}},
        {**base, "id": "second", "title": "Second step", "after": ["first"], "set": {"decline_actc": "true"}},
    ])
    res = plan(MFJ_CASE, kb, max_actions=1, actions_dir=d)
    rejected = {tuple(r["actions"]): r["reason"] for r in res.rejected}
    assert rejected[("needs-purpose",)].startswith("not permitted")
    assert "missing prerequisite steps: first" in rejected[("second",)]
    ranked_ids = [tuple(a["id"] for a in c["actions"]) for c in res.ranked]
    assert ("needs-purpose",) not in ranked_ids and ("second",) not in ranked_ids

    # with documented business purpose the same step is simulated (not rejected)
    case = {"tax_year": 2024, "facts": {**MFJ_CASE["facts"], "business_purpose_documented": True}}
    res2 = plan(case, kb, max_actions=1, actions_dir=d)
    assert not any(r["actions"] == ["needs-purpose"] for r in res2.rejected)


def test_deadlines_come_from_the_calendar_and_order_steps(kb, tmp_path):
    base = {"kind": "transaction", "years": [2024, 2024], "authority": ["f1040-2024"]}
    d = _write_actions(tmp_path, [
        {**base, "id": "late", "title": "Late step", "deadline_anchor": "return_due_date",
         "set": {"deduction_method": "'standard'"}},
        {**base, "id": "early", "title": "Early step", "deadline_anchor": "tax_year_end", "set": {"itemized_deductions": "40000"}},
    ])
    # no calendar: the filing date is reported unknown, never guessed
    res = plan(MFJ_CASE, kb, actions_dir=d)
    late = next(a for c in res.ranked for a in c["actions"] if a["id"] == "late")
    assert late["due"] is None and "calendar.return_due_date" in late["due_note"]
    early = next(a for c in res.ranked for a in c["actions"] if a["id"] == "early")
    assert early["due"] == "2024-12-31" and "calendar-year" in early["due_note"]

    case = {**MFJ_CASE, "calendar": {"return_due_date": "2025-04-15"}, "as_of": "2025-01-10"}
    res = plan(case, kb, actions_dir=d)
    rejected = {tuple(r["actions"]): r["reason"] for r in res.rejected}
    assert rejected[("early",)] == "deadline passed: due 2024-12-31, as of 2025-01-10"
    late = next(a for c in res.ranked for a in c["actions"] if a["id"] == "late")
    assert late["due"] == "2025-04-15"


def test_graph_orders_independent_steps_by_due_date():
    g = Graph()
    g.propose("b", {"due": "2025-04-15"})
    g.propose("a", {"due": "2025-10-15"})
    g.propose("c", {})
    assert g.order() == ["b", "a", "c"]


def test_unknown_deadline_anchor_is_invalid(kb, tmp_path):
    d = _write_actions(tmp_path, [{"id": "x", "title": "X", "kind": "election", "years": [2024, 2024],
                                   "authority": ["f1040-2024"], "deadline_anchor": "someday"}])
    actions, _ = load_actions(d)
    assert "unknown deadline_anchor" in validate_actions(actions, kb)[0]
