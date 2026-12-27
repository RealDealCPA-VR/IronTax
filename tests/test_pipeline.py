from irontax.compliance import apply_policies, classify, load_policies, record_client_decisions
from irontax.pipeline import resolve


def complete_facts(kb, **overrides):
    """Every default stated explicitly by the client, so no assumption is left."""
    facts = {n: {"value": s.default, "source": "client_statement", "ref": "organizer"}
             for n, s in kb.registry.inputs.items() if s.has_default and not s.election}
    facts.update(overrides)
    return facts


def by_name(wp):
    return {c.name: c for c in wp.conclusions}


def test_issue_catalog_valid(kb):
    assert kb.issues.validate(kb.registry) == []


def test_simple_case_is_conditional_on_assumptions(kb):
    wp = resolve({"tax_year": 2024, "facts": {"filing_status": "single", "wages": 120000}}, kb)
    c = by_name(wp)
    assert c["total_income"].classification == "conditional"
    assert any("No taxable interest" in x for x in c["total_income"].conditions)


def test_complete_facts_establish_income(kb):
    wp = resolve({"tax_year": 2024, "facts": complete_facts(kb, filing_status="single", wages=120000)}, kb)
    c = by_name(wp)
    assert c["total_income"].classification == "established"
    assert c["agi"].classification == "established"
    # every authority behind the standard deduction is now quoted from a stored snapshot
    assert c["standard_deduction"].classification == "established"


def test_unverified_authority_caps_a_conclusion_at_conditional():
    level, reasons, conditions = classify(abstained=None, missing=[], failed_challenges=[], guards=[], conflicts=[],
                                          unvalidated_rules=[], assumptions=[], unverified_authorities=["irc-x"])
    assert level == "conditional" and any("irc-x" in x for x in reasons + conditions)


def test_guard_makes_dependent_conclusions_uncertain_only(kb):
    wp = resolve({"tax_year": 2024, "facts": {"filing_status": "single", "wages": 50000,
                                              "schedule_c_net_profit": 10000, "qbi_deduction": 2000,
                                              "ss_wages": 50000, "has_k1_income": True}}, kb)
    c = by_name(wp)
    assert c["se_tax"].classification == "uncertain"  # K-1 SE income may change SE tax
    assert c["standard_deduction"].classification == "conditional"  # untouched by the K-1 gap
    assert any(u["kind"] == "provision may apply" for u in wp.unsupported)


def test_missing_facts_escalated(kb):
    wp = resolve({"tax_year": 2024, "facts": {"filing_status": "mfj", "wages": 80000,
                                              "schedule_c_net_profit": 40000}}, kb)
    assert {m["name"] for m in wp.missing_facts} == {"ss_wages"}  # QBI is figured on Form 8995
    assert by_name(wp)["total_tax"].classification == "uncertain"
    assert any(e["kind"] == "missing fact" for e in wp.escalations)
    assert not wp.releasable


def test_abstention_is_unsupported(kb):
    wp = resolve({"tax_year": 2027, "facts": {"filing_status": "single", "wages": 50000}}, kb)
    assert wp.classification == "unsupported"
    assert all(c.value is None for c in wp.conclusions)


def test_challenge_runs_and_passes(kb):
    wp = resolve({"tax_year": 2024, "facts": {"filing_status": "hoh", "wages": 300000}}, kb)
    ch = {c["id"]: c for c in wp.challenges}
    assert ch["regular-tax-independent"]["ok"] and "must match exactly" in ch["regular-tax-independent"]["detail"]
    assert all(c["ok"] for c in wp.challenges)


def test_alternatives_for_elections(kb):
    wp = resolve({"tax_year": 2024, "facts": {"filing_status": "single", "wages": 90000,
                                              "itemized_deductions": 12000}}, kb)
    alt = {a["value"]: a for a in wp.alternatives if a["election"] == "deduction_method"}
    assert alt["itemize"]["total_tax_change"] > 0  # itemizing 12,000 < 14,600 costs tax
    assert "not as a recommendation" in alt["itemize"]["note"]


def test_conflicts_flagged(kb):
    wp = resolve({"tax_year": 2024, "facts": {"filing_status": "single", "wages": 50000,
                                              "ordinary_dividends": 100, "qualified_dividends": 200}}, kb)
    assert wp.conflicts[0]["id"] == "qualified-exceeds-ordinary"
    assert by_name(wp)["total_income"].classification == "uncertain"


def test_client_decisions_do_not_change_classification(kb):
    facts = {"filing_status": "single", "wages": 50000}
    a = resolve({"tax_year": 2024, "facts": facts}, kb)
    b = resolve({"tax_year": 2024, "facts": facts, "client_decisions": [
        {"decision": "Client accepts the risk of an unreviewed return", "disclosed": ["EIC not evaluated"]}]}, kb)
    assert [c.classification for c in a.conclusions] == [c.classification for c in b.conclusions]
    assert "does not change" in b.client_decisions[0]["effect"]


def test_markdown_and_dict_render(kb):
    wp = resolve({"tax_year": 2024, "question": "q?", "facts": {"filing_status": "single", "wages": 50000}}, kb)
    md = wp.to_markdown()
    assert "## Conclusions" in md and "## Calculation trace" in md and "Rev. Proc. 2023-34" in md
    d = wp.to_dict()
    assert d["classification"] in ("established", "conditional", "uncertain", "unsupported")
    import json
    json.dumps(d)  # serializable


def test_classify_order():
    lvl, reasons, _ = classify(abstained="x", missing=["a"], failed_challenges=[], guards=[], conflicts=[],
                               unvalidated_rules=[], assumptions=[], unverified_authorities=[])
    assert lvl == "unsupported"
    lvl, _, conds = classify(abstained=None, missing=[], failed_challenges=[], guards=[], conflicts=[],
                             unvalidated_rules=[], assumptions=[{"origin": "election_default", "note": "e"}],
                             unverified_authorities=[])
    assert lvl == "established" and conds == []


def test_policies(kb):
    acts = apply_policies(kb.policies, {"unsupported_count": 0, "uncertain_count": 0, "conditional_count": 0,
                                        "established_count": 3, "model_facts": 0, "refund": 20000, "amount_owed": 0,
                                        "positions_without_reasonable_basis": 0, "positions_unreasonable": 0,
                                        "positions_to_disclose": 0, "positions_penalty_advice_missing": 0})
    assert [a["policy"] for a in acts] == ["review-large-refund"]
    # a policy that cannot be evaluated becomes a review requirement, never a silent pass
    acts = apply_policies(kb.policies, {"unsupported_count": 0, "uncertain_count": 0, "conditional_count": 0,
                                        "model_facts": 0})
    assert any("could not be evaluated" in a["reason"] for a in acts)


def test_record_client_decisions_skips_empty():
    assert record_client_decisions([{"decision": ""}, {"decision": "x"}])[0]["decision"] == "x"


def test_undetermined_guard_is_reported_not_dropped(kb):
    """A guard that cannot be decided (its fact is missing) makes the affected conclusions uncertain."""
    import dataclasses

    from irontax.rules import Registry, parse_rule
    guard = parse_rule({"id": "test.guard.undecided", "kind": "guard", "version": "1", "status": "validated",
                        "years": [2024, 2024], "authorities": ["f1040-2024"], "provision": "Test provision",
                        "message": "not built", "todo": "0.0", "affects": ["agi"],
                        "inputs": {"test_guard_fact": {"type": "bool", "description": "Does the test provision apply?"}},
                        "condition": "test_guard_fact"})
    registry = Registry(list(kb.registry.rules.values()) + [guard])
    registry.bind_authorities(kb.store.authorities)
    kb2 = dataclasses.replace(kb, registry=registry)
    facts = complete_facts(kb2, filing_status="single", wages=120000, federal_withholding=25000)
    facts.pop("test_guard_fact", None)

    wp = resolve({"tax_year": 2024, "facts": facts}, kb2)
    c = by_name(wp)
    assert c["agi"].classification == "uncertain"
    assert any("cannot be ruled out (missing test_guard_fact): Test provision" in r for r in c["agi"].reasons)
    assert c["total_income"].classification == "established"  # not in the guard's "affects"
    assert {"name": "test_guard_fact", "description": "Does the test provision apply?",
            "needed_for": ["ruling out Test provision"]} in wp.missing_facts
    assert any(u["kind"] == "provision cannot be ruled out" and u["rule"] == "test.guard.undecided" for u in wp.unsupported)
    assert any(i["id"] == "test.guard.undecided" and "cannot be ruled out" in i["status"] for i in wp.issues)
    assert any(e["kind"] == "unsupported provision" and "cannot rule out Test provision" in e["action"]
               for e in wp.escalations)

    facts["test_guard_fact"] = {"value": False, "source": "client_statement", "ref": "organizer"}
    wp = resolve({"tax_year": 2024, "facts": facts}, kb2)
    assert by_name(wp)["agi"].classification == "established" and not wp.unsupported
