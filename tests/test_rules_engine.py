"""Validator and engine behaviour on small synthetic rule sets (not tax law)."""
from decimal import Decimal

import pytest

from irontax.engine import Evaluation, evaluate
from irontax.errors import RuleError
from irontax.rules import Registry, parse_rule


def rule(**kw):
    base = {"id": "r", "version": "1", "status": "validated", "years": [2024, 2024],
            "authorities": ["a"], "inputs": {}, "steps": [], "outputs": []}
    base.update(kw)
    return parse_rule(base)


def test_packaged_registry_is_valid(kb):
    assert kb.validate() == []


def test_unknown_name_is_reported():
    reg = Registry([rule(steps=[{"name": "x", "expr": "y + 1"}], outputs=["x"])])
    assert any("unknown name 'y'" in p for p in reg.validate())


def test_parameter_must_cover_every_year():
    r = rule(years=[2024, 2025], params={"p": {"authority": ["a"], "by_year": {"2024": 1}}},
             steps=[{"name": "x", "expr": "p"}], outputs=["x"])
    assert any("no value for 2025" in p for p in Registry([r]).validate())


def test_published_base_mismatch_detected():
    sched = [{"over": 0, "rate": 0.10}, {"over": 100, "rate": 0.20}]
    r = rule(params={"s": {"authority": ["a"], "by_year": {"2024": {"x": sched}},
                           "published_base": {"2024": {"x": ["0", "11"]}}}},
             steps=[{"name": "t", "expr": "bracket_tax(1, s['x'])"}], outputs=["t"])
    assert any("published base 11" in p for p in Registry([r]).validate())


def test_cycle_detected():
    a = rule(id="a", steps=[{"name": "x", "expr": "y"}], outputs=["x"])
    b = rule(id="b", steps=[{"name": "y", "expr": "x"}], outputs=["y"])
    assert any("dependency cycle" in p for p in Registry([a, b]).validate())


def test_unknown_authority_detected():
    r = rule(steps=[{"name": "x", "expr": "1"}], outputs=["x"])
    assert any("unknown authority 'a'" in p for p in Registry([r]).validate(authority_ids=set()))


def test_conflicting_input_declarations_rejected():
    a = rule(id="a", inputs={"f": {"type": "money"}})
    b = rule(id="b", inputs={"f": {"type": "bool"}})
    with pytest.raises(RuleError):
        Registry([a, b])


def test_duplicate_output_rejected():
    a = rule(id="a", steps=[{"name": "x", "expr": "1"}], outputs=["x"])
    b = rule(id="b", steps=[{"name": "x", "expr": "2"}], outputs=["x"])
    with pytest.raises(RuleError):
        Registry([a, b])


# ------------------------------------------------------------------------- engine
def reg_basic():
    return Registry([rule(
        inputs={"a": {"type": "money"}, "b": {"type": "money"}, "flag": {"type": "bool", "default": False,
                                                                        "assumption": "flag is off"}},
        steps=[{"name": "x", "expr": "a + b if flag else a", "line": "L1"}], outputs=["x"])])


def test_only_needed_facts_are_demanded():
    res = evaluate(reg_basic(), 2024, {"a": 5}, ["x"])
    assert res.values["x"] == 5 and not res.missing
    assert res.assumptions[0]["name"] == "flag"
    res = evaluate(reg_basic(), 2024, {"flag": True}, ["x"])
    assert res.unresolved["x"] == ["a", "b"]


def test_trace_records_inputs_and_line():
    res = evaluate(reg_basic(), 2024, {"a": 5, "b": 2, "flag": True}, ["x"])
    step = res.trace[-1]
    assert step.line == "L1" and step.result == 7 and step.used == {"flag": True, "a": 5, "b": 2}


def test_other_year_abstains():
    res = evaluate(reg_basic(), 2025, {"a": 5}, ["x"])
    assert "not 2025" in res.abstained["x"]


def test_fact_provenance_and_caller_assumption():
    res = evaluate(reg_basic(), 2024, {"a": {"value": 5, "source": "document", "ref": "W-2"},
                                       "flag": {"value": False, "source": "assumption", "ref": "client unsure"}}, ["x"])
    assert res.facts_used["a"].source == "document"
    assert any(a["origin"] == "caller" for a in res.assumptions)


def test_bad_fact_type_rejected():
    from irontax.errors import ExprError
    with pytest.raises(ExprError):
        evaluate(reg_basic(), 2024, {"a": "lots"}, ["x"])


def test_exceptions_and_exceptions_to_exceptions():
    r = Registry([rule(
        inputs={"amt": {"type": "money"}, "e1": {"type": "bool"}, "e2": {"type": "bool"}},
        steps=[{"name": "x", "expr": "amt"}], outputs=["x"],
        exceptions=[{"id": "zero-out", "target": "x", "when": "e1", "value": "0", "authority": ["a"],
                     "unless": [{"id": "restore", "target": "x", "when": "e2", "value": "0", "authority": ["a"]}]}])])
    assert evaluate(r, 2024, {"amt": 9, "e1": False}, ["x"]).values["x"] == 9
    res = evaluate(r, 2024, {"amt": 9, "e1": True, "e2": False}, ["x"])
    assert res.values["x"] == 0 and res.exceptions_applied[0]["exception"] == "zero-out"
    assert evaluate(r, 2024, {"amt": 9, "e1": True, "e2": True}, ["x"]).values["x"] == 9


def test_applies_if_uses_otherwise_values():
    r = Registry([rule(inputs={"n": {"type": "count"}}, applies_if="n > 0",
                       steps=[{"name": "x", "expr": "n * 10"}], outputs=["x"], otherwise={"x": 0})])
    res = evaluate(r, 2024, {"n": 0}, ["x"])
    assert res.values["x"] == 0 and res.rules_not_applicable == ["r"]


def test_unsupported_branch_abstains():
    r = Registry([rule(inputs={"n": {"type": "count"}},
                       steps=[{"name": "x", "expr": "n if n < 3 else unsupported('3+ not built')"}], outputs=["x"])])
    assert evaluate(r, 2024, {"n": 1}, ["x"]).values["x"] == 1
    assert evaluate(r, 2024, {"n": 3}, ["x"]).abstained["x"] == "3+ not built"


def test_guards_fire_or_are_undetermined():
    g = rule(id="g", kind="guard", inputs={"k1": {"type": "bool"}}, condition="k1",
             provision="K-1", message="not built")
    r = Registry([g])
    assert Evaluation(r, 2024, {"k1": True}).run([]).guards_fired[0]["provision"] == "K-1"
    assert Evaluation(r, 2024, {}).run([]).guards_undetermined[0]["missing"] == ["k1"]


def test_unknown_fact_names_are_reported():
    res = evaluate(reg_basic(), 2024, {"a": 1, "wagez": 5}, ["x"])
    assert res.unknown_facts == ["wagez"]


def test_decimal_throughout():
    res = evaluate(reg_basic(), 2024, {"a": 0.1, "b": 0.2, "flag": True}, ["x"])
    assert res.values["x"] == Decimal("0.3")
