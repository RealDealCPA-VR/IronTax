"""Backward reasoning: from an objective to permissible, ranked alternatives.

* ``Graph`` records entities, assets, transactions and relationships. A transaction is either
  ``completed`` (with evidence) or ``proposed``. The planner only ever adds proposed ones.
* Planning actions are data (``knowledge/planning/``): precondition, effects on facts, mutual
  exclusions, prerequisites, deadlines, business-purpose requirements, authority, effort and risk.
* The search is a bounded enumeration of action combinations; each candidate is simulated by
  the engine. A candidate that cannot be evaluated or is not permitted is reported with the
  reason and never ranked. Tax savings never override a failed requirement.
"""
from __future__ import annotations

import datetime as _dt
import itertools
import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from .engine import Evaluation, Fact, coerce
from .errors import Abstain, ExprError, Missing
from .expr import Compiled, compile_expr
from .knowledge import KnowledgeBase, load_knowledge
from .money import D, to_jsonable

RISK_ORDER = {"low": 0, "medium": 1, "high": 2}
# Deadline anchors. Only the end of a calendar tax year is computed; filing due dates are not
# hard-coded (no stored source states them yet) and must come from the case's ``calendar``.
ANCHORS = {"tax_year_end", "return_due_date", "return_due_date_with_extension"}
NOTICE = ("Every step below is PROPOSED, not completed. Nothing here is a recommendation until a "
          "preparer reviews it and the client makes an informed decision; each step must be "
          "implemented as described, by its deadline, with the stated documentation.")


# ---------------------------------------------------------------------------- graph
@dataclass
class Node:
    id: str
    kind: str  # entity | asset | transaction | event | obligation
    attrs: dict = field(default_factory=dict)
    status: str = "completed"  # transactions/events: completed | proposed
    evidence: str = ""


class Graph:
    def __init__(self):
        self.nodes: dict[str, Node] = {}
        self.edges: list[tuple[str, str, str]] = []  # (from, relation, to)

    def add(self, node: Node) -> Node:
        if node.id in self.nodes:
            raise ValueError(f"duplicate node {node.id}")
        if node.kind in ("transaction", "event") and node.status == "completed" and not node.evidence:
            raise ValueError(f"completed {node.kind} {node.id} needs evidence")
        self.nodes[node.id] = node
        return node

    def link(self, a: str, relation: str, b: str) -> None:
        for n in (a, b):
            if n not in self.nodes:
                raise ValueError(f"unknown node {n}")
        self.edges.append((a, relation, b))

    def propose(self, node_id: str, attrs: dict, depends_on: list[str] | None = None) -> Node:
        n = self.add(Node(node_id, "transaction", attrs, status="proposed"))
        for d in depends_on or []:
            self.link(node_id, "depends_on", d)
        return n

    def mark_completed(self, node_id: str, evidence: str) -> None:
        """Only a caller with evidence can turn a proposed step into a completed one."""
        if not evidence:
            raise ValueError("evidence is required to mark a transaction completed")
        n = self.nodes[node_id]
        n.status, n.evidence = "completed", evidence

    def proposed(self) -> list[Node]:
        return [n for n in self.nodes.values() if n.status == "proposed"]

    def order(self) -> list[str]:
        """Proposed steps in dependency order (prerequisites first, then due date, then insertion order)."""
        proposed = self.proposed()
        pos = {n.id: i for i, n in enumerate(proposed)}
        deps = {n.id: {b for a, r, b in self.edges if a == n.id and r == "depends_on"} for n in proposed}
        done, out = set(), []
        while deps:
            ready = sorted((k for k, v in deps.items() if v <= done | {x for x in self.nodes if x not in deps}),
                           key=lambda k: (self.nodes[k].attrs.get("due") or "9999-12-31", pos[k]))
            if not ready:
                raise ValueError("circular dependency between proposed steps")
            for k in ready:
                out.append(k)
                done.add(k)
                deps.pop(k)
        return out

    def to_dict(self) -> dict:
        return {"nodes": [{"id": n.id, "kind": n.kind, "status": n.status, "evidence": n.evidence,
                           "attrs": to_jsonable(n.attrs)} for n in self.nodes.values()],
                "edges": [{"from": a, "relation": r, "to": b} for a, r, b in self.edges]}


# ---------------------------------------------------------------------------- actions
@dataclass
class Action:
    id: str
    title: str
    kind: str
    years: tuple[int, int]
    precondition: Compiled
    effects: dict[str, Compiled]
    authority: list[str]
    excludes: list[str] = field(default_factory=list)
    after: list[str] = field(default_factory=list)
    requires_facts: list[str] = field(default_factory=list)
    requires_business_purpose: bool = False
    deadline: str = ""
    complexity: int = 0
    risk: str = "low"
    cost: int = 0
    documentation: list[str] = field(default_factory=list)
    notes: str = ""
    deadline_anchor: str = ""
    offset_days: int = 0

    def summary(self) -> dict:
        return {"id": self.id, "title": self.title, "kind": self.kind, "deadline": self.deadline,
                "authority": self.authority, "documentation": self.documentation, "status": "proposed"}

    def due(self, tax_year: int, calendar: dict) -> tuple[str | None, str]:
        """(ISO date or None, note). Never guesses a filing date that the calendar does not give."""
        a = self.deadline_anchor
        if not a:
            return None, ""
        if a.startswith("date:"):
            base = _dt.date.fromisoformat(a[5:])
        elif a == "tax_year_end":
            base = _dt.date(tax_year, 12, 31)
        elif a in calendar:
            base = _dt.date.fromisoformat(str(calendar[a]))
        else:
            return None, f"date unknown: give calendar.{a} for tax year {tax_year}"
        d = base + _dt.timedelta(days=self.offset_days)
        note = "assumes a calendar-year taxpayer" if a == "tax_year_end" else ""
        return d.isoformat(), note


def load_actions(planning_dir: Path) -> tuple[list[Action], list[dict]]:
    actions, pending = [], []
    for path in sorted(planning_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for a in data.get("actions", []):
            actions.append(Action(
                id=a["id"], title=a["title"], kind=a["kind"], years=tuple(a["years"]),
                precondition=compile_expr(a.get("precondition", "true")),
                effects={k: compile_expr(v) for k, v in a.get("set", {}).items()},
                authority=list(a.get("authority", [])), excludes=list(a.get("excludes", [])),
                after=list(a.get("after", [])), requires_facts=list(a.get("requires_facts", [])),
                requires_business_purpose=bool(a.get("requires_business_purpose", False)),
                deadline=a.get("deadline", ""), complexity=int(a.get("complexity", 0)),
                risk=a.get("risk", "low"), cost=int(a.get("cost", 0)),
                documentation=list(a.get("documentation", [])), notes=a.get("notes", ""),
                deadline_anchor=a.get("deadline_anchor", ""), offset_days=int(a.get("offset_days", 0))))
        pending += data.get("not_yet_modeled", [])
    return actions, pending


def validate_actions(actions: list[Action], kb: KnowledgeBase) -> list[str]:
    problems, ids = [], {a.id for a in actions}
    for a in actions:
        for x in a.excludes + a.after:
            if x not in ids:
                problems.append(f"action {a.id}: unknown action {x!r}")
        for f in a.effects:
            if f not in kb.registry.inputs:
                problems.append(f"action {a.id}: sets unknown fact {f!r}")
        for au in a.authority:
            if au not in kb.store.authorities:
                problems.append(f"action {a.id}: unknown authority {au!r}")
        if a.risk not in RISK_ORDER:
            problems.append(f"action {a.id}: risk must be low/medium/high")
        anchor = a.deadline_anchor
        if anchor and anchor not in ANCHORS:
            if not anchor.startswith("date:"):
                problems.append(f"action {a.id}: unknown deadline_anchor {anchor!r}")
            else:
                try:
                    _dt.date.fromisoformat(anchor[5:])
                except ValueError:
                    problems.append(f"action {a.id}: unknown deadline_anchor {anchor!r}")
    # Check prerequisite cycles
    by_id = {a.id: a for a in actions}
    state: dict[str, int] = {}

    def visit(aid: str, stack: list[str]) -> None:
        state[aid] = 1
        for dep in by_id[aid].after:
            if dep not in by_id:
                continue
            if state.get(dep) == 1:
                problems.append("action prerequisite cycle: " + " -> ".join(stack[stack.index(dep):] + [dep]))
            elif dep not in state:
                visit(dep, stack + [dep])
        state[aid] = 2

    for aid in sorted(by_id):
        if aid not in state:
            visit(aid, [aid])
    return problems


# ---------------------------------------------------------------------------- search
@dataclass
class PlanResult:
    objective: str
    tax_year: int
    baseline: dict
    ranked: list[dict]
    rejected: list[dict]
    not_yet_modeled: list[dict]
    no_effect: list[list[str]] = field(default_factory=list)
    notice: str = NOTICE

    def to_dict(self) -> dict:
        return to_jsonable({"objective": self.objective, "tax_year": self.tax_year, "notice": self.notice,
                            "baseline": self.baseline, "ranked": self.ranked, "rejected": self.rejected,
                            "not_yet_modeled": self.not_yet_modeled, "no_effect": self.no_effect})

    def to_markdown(self) -> str:
        lines = [f"# Planning alternatives — tax year {self.tax_year}", "", f"Objective: {self.objective}", "",
                 f"> {self.notice}", "", "| # | Proposed steps | Total tax | Change | Risk | Complexity |",
                 "|---|---|---|---|---|---|"]
        for i, c in enumerate(self.ranked, 1):
            steps = " → ".join(a["title"] + (f" (by {a['due']})" if a.get("due") else
                                             f" ({a['due_note']})" if a.get("due_note") else "")
                               for a in c["actions"]) or "Baseline (no change)"
            lines.append(f"| {i} | {steps} | {to_jsonable(c['result'].get('total_tax'))} | "
                         f"{to_jsonable(c['change'])} | {c['risk']} | {c['complexity']} |")
        guarded_rows = [c for c in self.ranked if c.get("guards") or c.get("guards_undetermined")]
        if guarded_rows:
            lines += ["", "## Open guards (unsupported provisions on ranked plans)", ""]
            for c in guarded_rows:
                label = " + ".join(a["id"] for a in c["actions"]) or "baseline"
                for g in c.get("guards", []):
                    lines.append(f"- {label}: {g} (may apply)")
                for g in c.get("guards_undetermined", []):
                    lines.append(f"- {label}: {g['provision']} (cannot be ruled out)")
        if self.rejected:
            lines += ["", "## Not permitted or not evaluable", ""]
            lines += [f"- {' + '.join(r['actions'])}: {r['reason']}" for r in self.rejected]
        if self.no_effect:
            lines += ["", "## Evaluated with no effect on the result", ""]
            lines += [f"- {' + '.join(x)}" for x in self.no_effect]
        if self.not_yet_modeled:
            lines += ["", "## Strategies IronTax does not model yet", ""]
            lines += [f"- {p['title']} (TODO {p['todo']})" for p in self.not_yet_modeled]
        return "\n".join(lines) + "\n"


OBJECTIVES = {
    # key: (score function on result values; lower is better)
    "minimize_total_tax": lambda v: v["total_tax"],
    "maximize_refund": lambda v: v["amount_owed"] - v["refund"],
}
TARGETS = ["total_tax", "refund", "amount_owed"]


def _resolver(kb, facts, year: int | None = None, *, base_ev: Evaluation | None = None):
    """Facts, then input defaults, then (with ``year``) a rule output computed from the facts, so an action can
    propose an amount a worksheet figures, such as the IRA deduction limit."""
    def resolve(name):
        if name in facts:
            return coerce(kb.registry.inputs.get(name), facts[name].value, name)
        spec = kb.registry.inputs.get(name)
        if spec is not None and spec.has_default:
            return spec.default
        if year is not None and name in kb.registry.producers:
            if base_ev is not None:
                try:
                    return base_ev.get(name)
                except Missing as m:
                    raise Missing(set(m.names) or {name}) from None
                except Abstain:
                    raise Missing({name}) from None
            r = Evaluation(kb.registry, year, facts, trace=False).run([name], guards=False)
            if name in r.values:
                return r.values[name]
            raise Missing(set(r.missing) or {name})
        raise Missing({name})
    return resolve


def _truthy_flag(fact: Fact | None) -> bool:
    if fact is None:
        return False
    v = fact.value
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.lower() in ("true", "yes", "false", "no"):
        return v.lower() in ("true", "yes")
    return False


def _same_value(cur: Fact, proposed: Any, spec) -> bool:
    try:
        a = coerce(spec, cur.value, spec.name if spec else "")
    except (ExprError, ValueError):
        a = cur.value
    if isinstance(a, Decimal) and isinstance(proposed, (int, float, Decimal)) and not isinstance(proposed, bool):
        try:
            return a == D(proposed)
        except ValueError:
            return False
    return a == proposed


def _guard_undetermined_row(g: dict) -> dict:
    row = {"rule": g["rule"], "provision": g["provision"], "missing": g.get("missing", [])}
    if g.get("reason"):
        row["reason"] = g["reason"]
    return row


def plan(case: dict, kb: KnowledgeBase | None = None, objective: str = "minimize_total_tax",
         max_actions: int = 2, actions_dir: Path | None = None) -> PlanResult:
    from .pipeline import _skip_guards

    if not isinstance(case, dict):
        raise ValueError(f"case must be a mapping, got {type(case).__name__}")
    if "tax_year" not in case or isinstance(case["tax_year"], bool) or not isinstance(case["tax_year"], (int, str)):
        raise ValueError(f"tax_year must be an integer, got {case.get('tax_year')!r}")
    try:
        year = int(case["tax_year"])
    except (TypeError, ValueError):
        raise ValueError(f"tax_year must be an integer, got {case.get('tax_year')!r}") from None
    raw_facts = case.get("facts")
    if raw_facts is None:
        raw_facts = {}
    elif not isinstance(raw_facts, dict):
        raise ValueError(f"facts must be a mapping, got {type(raw_facts).__name__}")
    if isinstance(max_actions, bool) or not isinstance(max_actions, int):
        raise ValueError(f"max_actions must be an integer, got {max_actions!r}")

    kb = kb or load_knowledge()
    if objective not in OBJECTIVES:
        raise ValueError(f"unknown objective {objective!r}; choose from {sorted(OBJECTIVES)}")
    facts = {k: Fact.of(v) for k, v in raw_facts.items()}
    actions, pending = kb.actions() if actions_dir is None else load_actions(actions_dir)
    score = OBJECTIVES[objective]
    calendar = dict(case.get("calendar") or {})
    as_of = case.get("as_of")
    as_of = _dt.date.fromisoformat(str(as_of)).isoformat() if as_of else None
    dues: dict[str, tuple[str | None, str]] = {}
    skip = _skip_guards("1040")
    obj_targets = ["total_tax"] if objective == "minimize_total_tax" else list(TARGETS)

    base_ev = Evaluation(kb.registry, year, facts, trace=False)
    base = base_ev.run(TARGETS, skip_guards=skip)
    if not base.complete:
        return PlanResult(objective, year, _summ(base), [], [{"actions": ["baseline"], "reason":
                          "baseline cannot be computed: " + _why(base)}], pending)
    base_guard_rules = {g["rule"] for g in base.guards_fired}

    resolve = _resolver(kb, facts, year, base_ev=base_ev)
    applicable, rejected = [], []
    for a in actions:
        if not (a.years[0] <= year <= a.years[1]):
            continue
        try:
            ok = bool(a.precondition.evaluate(resolve))
        except (Missing, ExprError) as exc:
            rejected.append({"actions": [a.id], "reason": f"precondition cannot be evaluated: {exc}"})
            continue
        if not ok:
            continue
        missing_req = [f for f in a.requires_facts if f not in facts]
        if missing_req:
            rejected.append({"actions": [a.id], "reason": "not evaluable without facts: " + ", ".join(missing_req)
                             + (f" ({a.notes})" if a.notes else "")})
            continue
        if a.requires_business_purpose and not _truthy_flag(facts.get("business_purpose_documented")):
            rejected.append({"actions": [a.id], "reason": "not permitted: requires a documented business purpose "
                                                          "and economic substance"})
            continue
        try:
            already = all(
                f in facts and _same_value(facts[f], e.evaluate(resolve), kb.registry.inputs.get(f))
                for f, e in a.effects.items()
            )
        except (Missing, ExprError) as exc:
            rejected.append({"actions": [a.id], "reason": f"effects cannot be evaluated: {exc}"})
            continue
        if already:
            continue  # already the taxpayer's position
        dues[a.id] = a.due(year, calendar)
        due = dues[a.id][0]
        if due and as_of and as_of > due:
            rejected.append({"actions": [a.id], "reason": f"deadline passed: due {due}, as of {as_of}"})
            continue
        applicable.append(a)

    baseline_row = {
        "actions": [], "result": _summ(base), "change": 0, "complexity": 0, "risk": "low", "cost": 0,
        "guards": [g["provision"] for g in base.guards_fired],
        "guards_undetermined": [_guard_undetermined_row(g) for g in base.guards_undetermined],
        "guarded": bool(base.guards_fired or base.guards_undetermined),
    }
    candidates = [baseline_row]
    no_effect: list[list[str]] = []
    seen: dict[frozenset, dict] = {frozenset(): _summ(base)}
    limit = min(max(0, max_actions), len(applicable))
    for n in range(1, limit + 1):
        for combo in itertools.combinations(applicable, n):
            ids = {a.id for a in combo}
            if any(x in ids for a in combo for x in a.excludes):
                continue
            missing_prereq = [x for a in combo for x in a.after if x not in ids]
            if missing_prereq:
                rejected.append({"actions": sorted(ids), "reason": "missing prerequisite steps: " + ", ".join(missing_prereq)})
                continue
            g = Graph()
            by_id = {a.id: a for a in combo}
            # Add all nodes before linking so forward `after` references never fail.
            for a in combo:
                g.add(Node(a.id, "transaction", {"title": a.title, "due": dues[a.id][0]}, status="proposed"))
            for a in combo:
                for x in a.after:
                    if x in ids:
                        g.link(a.id, "depends_on", x)
            try:
                order = g.order()
            except ValueError as exc:
                rejected.append({"actions": sorted(ids), "reason": str(exc)})
                continue
            new_facts = dict(facts)
            sets: dict[str, dict] = {}
            eval_err = None
            for aid in order:
                a = by_id[aid]
                for f, e in a.effects.items():
                    try:
                        val = e.evaluate(_resolver(kb, new_facts, year))
                    except (Missing, ExprError) as exc:
                        eval_err = f"effect {f} cannot be evaluated: {exc}"
                        break
                    new_facts[f] = Fact(val, "assumption", f"proposed: {a.title}")
                    sets.setdefault(a.id, {})[f] = new_facts[f].value
                if eval_err:
                    break
            if eval_err:
                rejected.append({"actions": sorted(ids), "reason": eval_err})
                continue
            ev = Evaluation(kb.registry, year, new_facts, trace=False, track_deps=(obj_targets != TARGETS))
            r = ev.run(TARGETS, skip_guards=skip)
            if not r.complete:
                rejected.append({"actions": sorted(ids), "reason": "not evaluable: " + _why(r)})
                continue
            # Reject plans where an unsupported provision is undetermined, newly triggered, or affects the objective.
            blocking_guards: list[str] = []
            if r.guards_fired:
                obj_touched = (ev.touched() | set(obj_targets)) if obj_targets == TARGETS else ev.touched_for(obj_targets)
                blocking_guards = [
                    x["provision"] for x in r.guards_fired
                    if (set(x["affects"]) & obj_touched) or x["rule"] not in base_guard_rules
                ]
            if r.guards_undetermined:
                blocking_guards += [f"{x['provision']} (cannot be ruled out)" for x in r.guards_undetermined]
            if blocking_guards:
                rejected.append({"actions": sorted(ids),
                                 "reason": "guarded: unsupported provision may apply or cannot be ruled out: "
                                           + ", ".join(blocking_guards)})
                continue
            seen[frozenset(ids)] = _summ(r)
            # a step that changes nothing relative to the same plan without it adds only work
            if any(seen.get(frozenset(ids - {a.id})) == _summ(r) for a in combo):
                no_effect.append(sorted(ids))
                continue
            candidates.append({
                "actions": [{**by_id[i].summary(), "sets": to_jsonable(sets.get(i, {})), "due": dues[i][0],
                             "due_note": dues[i][1]} for i in order],
                "result": _summ(r),
                "change": r.values["total_tax"] - base.values["total_tax"],
                "complexity": sum(a.complexity for a in combo),
                "risk": max((a.risk for a in combo), key=RISK_ORDER.get),
                "cost": sum(a.cost for a in combo),
                "guards": [x["provision"] for x in r.guards_fired],
                "guards_undetermined": [_guard_undetermined_row(x) for x in r.guards_undetermined],
                "guarded": bool(r.guards_fired or r.guards_undetermined),
                "graph": g.to_dict(),
            })
    candidates.sort(key=lambda c: (score(c["result"]), RISK_ORDER[c["risk"]], c["complexity"], c["cost"]))
    return PlanResult(objective, year, _summ(base), candidates, rejected, pending, no_effect)


def _summ(r) -> dict:
    return {k: r.values.get(k) for k in TARGETS}


def _why(r) -> str:
    parts = []
    if r.missing:
        parts.append("missing facts " + ", ".join(r.missing))
    parts += [f"{k}: {v}" for k, v in r.abstained.items()]
    return "; ".join(parts) or "unknown"
