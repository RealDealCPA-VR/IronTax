"""Read-only views of a rule for people and for the planner.

* ``decision_tree(rule)``: the rule as nested if/then/else branches, step by step, with the
  exceptions (and their ``unless`` exceptions) under the step they change. Built from the same
  compiled expressions the engine runs, so the tree cannot drift from the code.
* ``constraints(rule)``: every predicate the rule branches on, where it sits, the facts and
  outputs it reads, and the path conditions under which the rule abstains (``unsupported(...)``).
"""
from __future__ import annotations

import ast

from .expr import FUNCTIONS
from .rules import Rule, RuleException

_BUILTINS = frozenset(FUNCTIONS) | {"supplied", "true", "false", "True", "False", "None"}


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
    tree = ast.parse(source, mode="eval")
    call_funcs = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    return sorted({
        n.id for n in ast.walk(tree)
        if isinstance(n, ast.Name) and id(n) not in call_funcs and n.id not in _BUILTINS
    })


def _has_unsupported(node: ast.AST) -> bool:
    return any(
        isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "unsupported"
        for c in ast.walk(node)
    )


def constraints(rule: Rule) -> list[dict]:
    out: list[dict] = []

    def add(kind, where, predicate, **extra):
        out.append({"rule": rule.id, "kind": kind, "where": where, "predicate": predicate,
                    "reads": _names(predicate) if predicate else [], **extra})

    def walk(node: ast.AST, path: list[str], where: str) -> None:
        if isinstance(node, ast.IfExp):
            test = ast.unparse(node.test)
            walk(node.test, path, where)
            add("branch", where, test)
            walk(node.body, path + [test], where)
            walk(node.orelse, path + [f"not ({test})"], where)
            return
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "unsupported":
            pred = " and ".join(f"({p})" for p in path) or "true"
            add("abstains_when", where, pred, value=ast.unparse(node))
            return
        if isinstance(node, ast.BoolOp):
            cur_path = list(path)
            is_or = isinstance(node.op, ast.Or)
            for v in node.values:
                walk(v, cur_path, where)
                if not _has_unsupported(v):
                    v_src = ast.unparse(v)
                    cur_path = cur_path + ([f"not ({v_src})"] if is_or else [v_src])
            return
        for child in ast.iter_child_nodes(node):
            walk(child, path, where)

    if rule.condition is not None:
        add("guard_condition", "condition", rule.condition.source, provision=rule.provision)
    if rule.applies_if is not None:
        add("applies_if", "applies_if", rule.applies_if.source)
    for s in rule.steps.values():
        walk(ast.parse(s.expr.source, mode="eval").body, [], f"step {s.name}")

    def walk_exc(excs, where, path):
        for e in excs:
            exc_where = f"{where} exception {e.id}"
            add("exception", exc_where, e.when.source, target=e.target)
            walk(ast.parse(e.value.source, mode="eval").body, path + [e.when.source], exc_where)
            walk_exc(e.unless, f"{exc_where} unless", path + [e.when.source])
    walk_exc(rule.exceptions, "rule", [])
    return out
