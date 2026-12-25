"""Read-only views of a rule for people and for the planner.

* ``decision_tree(rule)``: the rule as nested if/then/else branches, step by step, with the
  exceptions (and their ``unless`` exceptions) under the step they change. Built from the same
  compiled expressions the engine runs, so the tree cannot drift from the code.
* ``constraints(rule)``: every predicate the rule branches on, where it sits, the facts and
  outputs it reads, and the path conditions under which the rule abstains (``unsupported(...)``).
"""
from __future__ import annotations

import ast

from .rules import Rule, RuleException


def _split(node: ast.AST) -> dict:
    if isinstance(node, ast.IfExp):
        return {"if": ast.unparse(node.test), "then": _split(node.body), "else": _split(node.orelse)}
    return {"value": ast.unparse(node)}


def _tree(source: str) -> dict:
    return _split(ast.parse(source, mode="eval").body)


def _exc(e: RuleException) -> dict:
    return {"exception": e.id, "when": e.when.source, "then": _tree(e.value.source), "description": e.description,
            "authority": e.authority, "unless": [_exc(u) for u in e.unless]}


def decision_tree(rule: Rule) -> dict:
    out = {"rule": rule.id, "version": rule.version, "title": rule.title, "kind": rule.kind,
           "years": list(rule.years), "authorities": rule.authorities}
    if rule.kind == "guard":
        out["guard"] = {"if": rule.condition.source if rule.condition else "",
                        "then": f"flag: {rule.provision} (not implemented, TODO {rule.todo})", "affects": rule.affects}
        return out
    if rule.applies_if is not None:
        out["applies_if"] = rule.applies_if.source
        out["otherwise"] = {k: str(v) for k, v in rule.otherwise.items()}
    out["steps"] = [{"step": s.name, "line": s.line, "tree": _tree(s.expr.source), "authority": s.authority,
                     "exceptions": [_exc(e) for e in rule.exceptions if e.target == s.name]}
                    for s in rule.steps.values()]
    out["outputs"] = rule.outputs
    return out


def _render(node: dict, indent: str) -> list[str]:
    if "if" in node:
        return ([f"{indent}IF {node['if']}:"] + _render(node["then"], indent + "    ")
                + [f"{indent}ELSE:"] + _render(node["else"], indent + "    "))
    return [f"{indent}= {node['value']}"]


def _render_exc(e: dict, indent: str) -> list[str]:
    lines = [f"{indent}EXCEPTION {e['exception']} ({', '.join(e['authority'])}): WHEN {e['when']}"]
    lines += _render(e["then"], indent + "    ")
    for u in e["unless"]:
        lines += [f"{indent}  UNLESS:"] + _render_exc(u, indent + "    ")
    return lines


def decision_tree_text(rule: Rule) -> str:
    t = decision_tree(rule)
    lines = [f"{t['rule']} v{t['version']}: {t['title']}  [{t['years'][0]}-{t['years'][1]}]",
             f"authority: {', '.join(t['authorities'])}", ""]
    if "guard" in t:
        lines += [f"IF {t['guard']['if']}:", f"    {t['guard']['then']}", f"    affects: {', '.join(t['guard']['affects'])}"]
        return "\n".join(lines) + "\n"
    if "applies_if" in t:
        lines += [f"APPLIES ONLY IF {t['applies_if']}; otherwise "
                  + ", ".join(f"{k} = {v}" for k, v in t["otherwise"].items()), ""]
    for s in t["steps"]:
        lines.append(f"{s['step']}" + (f"  ({s['line']})" if s["line"] else ""))
        lines += _render(s["tree"], "    ")
        for e in s["exceptions"]:
            lines += _render_exc(e, "    ")
    lines += ["", "outputs: " + ", ".join(t["outputs"])]
    return "\n".join(lines) + "\n"


def _names(source: str) -> list[str]:
    return sorted({n.id for n in ast.walk(ast.parse(source, mode="eval")) if isinstance(n, ast.Name)})


def constraints(rule: Rule) -> list[dict]:
    out: list[dict] = []

    def add(kind, where, predicate, **extra):
        out.append({"rule": rule.id, "kind": kind, "where": where, "predicate": predicate,
                    "reads": _names(predicate) if predicate else [], **extra})

    if rule.condition is not None:
        add("guard_condition", "condition", rule.condition.source, provision=rule.provision)
    if rule.applies_if is not None:
        add("applies_if", "applies_if", rule.applies_if.source)
    for s in rule.steps.values():
        def walk(node, path):
            if isinstance(node, ast.IfExp):
                test = ast.unparse(node.test)
                add("branch", f"step {s.name}", test)
                walk(node.body, path + [test])
                walk(node.orelse, path + [f"not ({test})"])
                return
            if any(isinstance(c, ast.Call) and getattr(c.func, "id", "") == "unsupported" for c in ast.walk(node)):
                pred = " and ".join(f"({p})" for p in path) or "true"
                add("abstains_when", f"step {s.name}", pred, value=ast.unparse(node))
        walk(ast.parse(s.expr.source, mode="eval").body, [])

    def walk_exc(excs, where):
        for e in excs:
            add("exception", f"{where} exception {e.id}", e.when.source, target=e.target)
            walk_exc(e.unless, f"{where} exception {e.id} unless")
    walk_exc(rule.exceptions, "rule")
    return out
