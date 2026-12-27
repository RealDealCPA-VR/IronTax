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
from pathlib import Path
from typing import Any

from .engine import Evaluation, Fact, coerce
from .errors import ExprError, Missing
from .expr import Compiled, compile_expr
from .knowledge import KnowledgeBase, load_knowledge
from .money import to_jsonable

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
        """Proposed steps in dependency order (prerequisites first)."""
        deps = {n.id: {b for a, r, b in self.edges if a == n.id and r == "depends_on"} for n in self.proposed()}
        done, out = set(), []
        while deps:
            ready = sorted((k for k, v in deps.items() if v <= done | {x for x in self.nodes if x not in deps}),
                           key=lambda k: (self.nodes[k].attrs.get("due") or "9999-12-31", k))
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
            try:
                assert anchor.startswith("date:")
                _dt.date.fromisoformat(anchor[5:])
            except (AssertionError, ValueError):
                problems.append(f"action {a.id}: unknown deadline_anchor {anchor!r}")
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


def _resolver(kb, facts, year: int | None = None):
    """Facts, then input defaults, then (with ``year``) a rule output computed from the facts, so an action can
    propose an amount a worksheet figures, such as the IRA deduction limit."""
    def resolve(name):
        if name in facts:
            return coerce(kb.registry.inputs.get(name), facts[name].value, name)
        spec = kb.registry.inputs.get(name)
        if spec is not None and spec.has_default:
            return spec.default
        if year is not None and name in kb.registry.producers:
            r = Evaluation(kb.registry, year, facts).run([name], guards=False)
            if name in r.values:
                return r.values[name]
            raise Missing(set(r.missing) or {name})
        raise Missing({name})
    return resolve


def plan(case: dict, kb: KnowledgeBase | None = None, objective: str = "minimize_total_tax",
         max_actions: int = 2, actions_dir: Path | None = None) -> PlanResult:
    kb = kb or load_knowledge()
    if objective not in OBJECTIVES:
        raise ValueError(f"unknown objective {objective!r}; choose from {sorted(OBJECTIVES)}")
    year = int(case["tax_year"])
    facts = {k: Fact.of(v) for k, v in (case.get("facts") or {}).items()}
    actions, pending = load_actions(actions_dir or kb.root / "planning")
    score = OBJECTIVES[objective]
    calendar = dict(case.get("calendar") or {})
    as_of = case.get("as_of")
    as_of = _dt.date.fromisoformat(str(as_of)).isoformat() if as_of else None
    dues: dict[str, tuple[str | None, str]] = {}

    base = Evaluation(kb.registry, year, facts).run(TARGETS)
    if not base.complete:
        return PlanResult(objective, year, _summ(base), [], [{"actions": ["baseline"], "reason":
                          "baseline cannot be computed: " + _why(base)}], pending)

    resolve = _resolver(kb, facts, year)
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
        if a.requires_business_purpose and not facts.get("business_purpose_documented"):
            rejected.append({"actions": [a.id], "reason": "not permitted: requires a documented business purpose "
                                                          "and economic substance"})
            continue
        if all(f in facts and str(facts[f].value) == str(e.evaluate(resolve)) for f, e in a.effects.items()):
            continue  # already the taxpayer's position
        dues[a.id] = a.due(year, calendar)
        due = dues[a.id][0]
        if due and as_of and as_of > due:
            rejected.append({"actions": [a.id], "reason": f"deadline passed: due {due}, as of {as_of}"})
            continue
        applicable.append(a)

    baseline_row = {"actions": [], "result": _summ(base), "change": 0, "complexity": 0, "risk": "low", "cost": 0,
                    "guards": [g["provision"] for g in base.guards_fired]}
    candidates = [baseline_row]
    no_effect: list[list[str]] = []
    seen: dict[frozenset, dict] = {frozenset(): _summ(base)}
    for n in range(1, max(0, max_actions) + 1):
        for combo in itertools.combinations(applicable, n):
            ids = {a.id for a in combo}
            if any(x in ids for a in combo for x in a.excludes):
                continue
            missing_prereq = [x for a in combo for x in a.after if x not in ids]
            if missing_prereq:
                rejected.append({"actions": sorted(ids), "reason": "missing prerequisite steps: " + ", ".join(missing_prereq)})
                continue
            g = Graph()
            new_facts = dict(facts)
            sets: dict[str, dict] = {}
            for a in combo:
                for f, e in a.effects.items():
                    new_facts[f] = Fact(e.evaluate(_resolver(kb, new_facts, year)), "assumption", f"proposed: {a.title}")
                    sets.setdefault(a.id, {})[f] = new_facts[f].value
            for a in combo:
                g.propose(a.id, {"title": a.title, "due": dues[a.id][0]}, [x for x in a.after if x in ids])
            r = Evaluation(kb.registry, year, new_facts).run(TARGETS)
            if not r.complete:
                rejected.append({"actions": sorted(ids), "reason": "not evaluable: " + _why(r)})
                continue
            seen[frozenset(ids)] = _summ(r)
            # a step that changes nothing relative to the same plan without it adds only work
            if any(seen.get(frozenset(ids - {a.id})) == _summ(r) for a in combo):
                no_effect.append(sorted(ids))
                continue
            order = g.order()
            by_id = {a.id: a for a in combo}
            candidates.append({
                "actions": [{**by_id[i].summary(), "sets": to_jsonable(sets.get(i, {})), "due": dues[i][0],
                             "due_note": dues[i][1]} for i in order],
                "result": _summ(r),
                "change": r.values["total_tax"] - base.values["total_tax"],
                "complexity": sum(a.complexity for a in combo),
                "risk": max((a.risk for a in combo), key=RISK_ORDER.get),
                "cost": sum(a.cost for a in combo),
                "guards": [x["provision"] for x in r.guards_fired],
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
