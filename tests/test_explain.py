from irontax.explain import constraints, decision_tree, decision_tree_text


def test_every_rule_renders_with_every_step(kb):
    for r in kb.registry.rules.values():
        t = decision_tree(r)
        text = decision_tree_text(r)
        assert r.id in text
        if r.kind == "guard":
            assert t["guard"]["if"] == r.condition.source
        else:
            assert [s["step"] for s in t["steps"]] == list(r.steps)


def test_exception_is_shown_under_its_step(kb):
    t = decision_tree(kb.registry.rules["fed.ind.standard_deduction"])
    step = next(s for s in t["steps"] if s["step"] == "standard_deduction")
    assert step["exceptions"][0]["exception"] == "mfs-spouse-itemizes"
    assert "EXCEPTION mfs-spouse-itemizes" in decision_tree_text(kb.registry.rules["fed.ind.standard_deduction"])


def test_ternary_becomes_branches(kb):
    t = decision_tree(kb.registry.rules["fed.ind.standard_deduction"])
    limited = next(s for s in t["steps"] if s["step"] == "limited")["tree"]
    assert limited == {"if": "can_be_claimed_as_dependent", "then": {"value": "min(basic, dependent_limit)"},
                       "else": {"value": "basic"}}


def test_constraints_report_abstention_paths_and_guards(kb):
    se = constraints(kb.registry.rules["fed.ind.se_tax"])
    abst = [c for c in se if c["kind"] == "abstains_when"]
    assert abst and abst[0]["where"] == "step line3"
    assert "both_spouses_self_employed" in abst[0]["reads"]
    g = constraints(kb.registry.rules["fed.ind.guard.amt"])
    assert g == [{"rule": "fed.ind.guard.amt", "kind": "guard_condition", "where": "condition",
                  "predicate": "amt_items_present", "reads": ["amt_items_present"],
                  "provision": kb.registry.rules["fed.ind.guard.amt"].provision}]
    sd = constraints(kb.registry.rules["fed.ind.standard_deduction"])
    assert any(c["kind"] == "exception" and c["target"] == "standard_deduction" for c in sd)
