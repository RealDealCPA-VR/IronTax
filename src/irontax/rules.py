"""Rule IR: tax rules as reviewable JSON, compiled once into executable steps.

A rule file holds one rule or a list of rules. Fields:

  id, version, title, status (draft|validated|deprecated), kind (calculation|guard)
  jurisdiction, years [first, last]        tax years the rule is written for (inclusive)
  authorities [ids]                        legal basis for the whole rule
  inputs {name: {type, description, default?, assumption?, election?, values?}}
  params {name: {authority: [ids], by_year: {"2024": value}, published_base?: {...}}}
  applies_if "expr"                        optional; when false, outputs take `otherwise` values
  steps [{name, expr, line?, authority?, note?}]
  exceptions [{id, target, when, value, authority, description, unless: [...]}]
  outputs [step names exported globally];  otherwise {output: value}
  forms, documentation, timing             collected into the work product when the rule applies
  guard only: condition, provision, message, todo
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from .errors import ExprError, RuleError
from .expr import Compiled, bracket_tax, compile_expr
from .money import D

INPUT_TYPES = {"money", "number", "count", "bool", "enum", "text", "date"}
STATUSES = {"draft", "validated", "deprecated"}
KINDS = {"calculation", "guard"}


@dataclass
class InputSpec:
    name: str
    type: str
    description: str = ""
    default: Any = None
    has_default: bool = False
    assumption: str = ""
    election: bool = False
    values: list[str] = field(default_factory=list)

    def signature(self) -> tuple:
        return (self.type, tuple(self.values), self.has_default, str(self.default), self.election, self.assumption)


@dataclass
class Param:
    name: str
    authority: list[str]
    by_year: dict[int, Any]
    published_base: dict | None = None


@dataclass
class Step:
    name: str
    expr: Compiled
    line: str = ""
    authority: list[str] = field(default_factory=list)
    note: str = ""


@dataclass
class RuleException:
    id: str
    target: str
    when: Compiled
    value: Compiled
    authority: list[str]
    description: str = ""
    unless: list["RuleException"] = field(default_factory=list)


@dataclass
class Rule:
    id: str
    version: str
    title: str
    status: str
    kind: str
    jurisdiction: str
    years: tuple[int, int]
    authorities: list[str]
    inputs: dict[str, InputSpec]
    params: dict[str, Param]
    steps: dict[str, Step]
    exceptions: list[RuleException]
    outputs: list[str]
    otherwise: dict[str, Any]
    applies_if: Compiled | None = None
    forms: list[str] = field(default_factory=list)
    documentation: list[str] = field(default_factory=list)
    timing: list[str] = field(default_factory=list)
    condition: Compiled | None = None
    provision: str = ""
    message: str = ""
    todo: str = ""
    affects: list[str] = field(default_factory=list)
    notes: str = ""
    path: str = ""
    _output_set: frozenset[str] = field(default=frozenset(), init=False, repr=False, compare=False)
    _affects_set: frozenset[str] = field(default=frozenset(), init=False, repr=False, compare=False)
    _prefix: str | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        self._output_set = frozenset(self.outputs)
        self._affects_set = frozenset(self.affects)
        rid = self.id
        if rid.startswith(("fed.", "ca.")) and rid.count(".") >= 2:
            parts = rid.split(".", 2)
            self._prefix = f"{parts[0]}.{parts[1]}."
        else:
            self._prefix = None

    def covers(self, tax_year: int) -> bool:
        return self.years[0] <= tax_year <= self.years[1]

    def expressions(self) -> list[Compiled]:
        out = [s.expr for s in self.steps.values()]
        out += [c for c in (self.applies_if, self.condition) if c is not None]

        def walk(excs):
            for e in excs:
                out.extend([e.when, e.value])
                walk(e.unless)
        walk(self.exceptions)
        return out

    def summary(self) -> dict:
        return {"id": self.id, "version": self.version, "title": self.title, "status": self.status,
                "kind": self.kind, "jurisdiction": self.jurisdiction, "years": list(self.years),
                "authorities": self.authorities, "outputs": self.outputs, "forms": self.forms,
                "provision": self.provision or None}


# ---------------------------------------------------------------------------- parsing
def _expr(raw: Any, where: str) -> Compiled:
    try:
        return compile_expr(raw)
    except ExprError as exc:
        raise RuleError(f"{where}: {exc}") from None


def _value(raw: Any) -> Any:
    """Convert parameter/default JSON into engine values (numbers -> Decimal, recursively)."""
    t = type(raw)
    if t is str or t is bool or raw is None:
        return raw
    if t is Decimal or t is int or t is float:
        return D(raw)
    if t is list:
        return [_value(x) for x in raw]
    if t is dict:
        return {k: _value(v) for k, v in raw.items()}
    if isinstance(raw, bool) or isinstance(raw, str):
        return raw
    if isinstance(raw, (int, float, Decimal)):
        return D(raw)
    if isinstance(raw, list):
        return [_value(x) for x in raw]
    if isinstance(raw, dict):
        return {k: _value(v) for k, v in raw.items()}
    raise RuleError(f"unsupported value {raw!r}")


def _exception(raw: dict, where: str) -> RuleException:
    eid = raw.get("id") or "?"
    return RuleException(
        id=eid, target=raw.get("target", ""),
        when=_expr(raw.get("when"), f"{where} exception {eid} when"),
        value=_expr(raw.get("value"), f"{where} exception {eid} value"),
        authority=list(raw.get("authority", [])), description=raw.get("description", ""),
        unless=[_exception(u, f"{where} exception {eid}") for u in raw.get("unless", [])],
    )


def parse_rule(raw: dict, path: str = "") -> Rule:
    rid = raw.get("id")
    if not rid:
        raise RuleError(f"{path}: rule without id")
    where = f"rule {rid}"
    try:
        inputs = {}
        for name, spec in raw.get("inputs", {}).items():
            if spec.get("type") not in INPUT_TYPES:
                raise RuleError(f"{where}: input {name} has unknown type {spec.get('type')!r}")
            inputs[name] = InputSpec(
                name=name, type=spec["type"], description=spec.get("description", ""),
                default=_value(spec.get("default")), has_default="default" in spec,
                assumption=spec.get("assumption", ""), election=bool(spec.get("election", False)),
                values=list(spec.get("values", [])))
        params = {}
        for name, p in raw.get("params", {}).items():
            params[name] = Param(name=name, authority=list(p.get("authority", [])),
                                 by_year={int(y): _value(v) for y, v in p.get("by_year", {}).items()},
                                 published_base=p.get("published_base"))
        steps: dict[str, Step] = {}
        for s in raw.get("steps", []):
            if s["name"] in steps:
                raise RuleError(f"{where}: duplicate step {s['name']}")
            steps[s["name"]] = Step(name=s["name"], expr=_expr(s.get("expr"), f"{where} step {s['name']}"),
                                    line=s.get("line", ""), authority=list(s.get("authority", [])),
                                    note=s.get("note", ""))
        years = raw.get("years")
        if not (isinstance(years, list) and len(years) == 2 and all(isinstance(y, int) for y in years)):
            raise RuleError(f"{where}: years must be [first, last]")
        rule = Rule(
            id=rid, version=str(raw.get("version", "")), title=raw.get("title", ""),
            status=raw.get("status", "draft"), kind=raw.get("kind", "calculation"),
            jurisdiction=raw.get("jurisdiction", "US"), years=(years[0], years[1]),
            authorities=list(raw.get("authorities", [])), inputs=inputs, params=params, steps=steps,
            exceptions=[_exception(e, where) for e in raw.get("exceptions", [])],
            outputs=list(raw.get("outputs", [])),
            otherwise={k: _value(v) for k, v in raw.get("otherwise", {}).items()},
            applies_if=_expr(raw["applies_if"], f"{where} applies_if") if raw.get("applies_if") else None,
            forms=list(raw.get("forms", [])), documentation=list(raw.get("documentation", [])),
            timing=list(raw.get("timing", [])),
            condition=_expr(raw["condition"], f"{where} condition") if raw.get("condition") else None,
            provision=raw.get("provision", ""), message=raw.get("message", ""), todo=raw.get("todo", ""),
            affects=list(raw.get("affects", [])),
            notes=raw.get("notes", ""), path=path)
    except (KeyError, TypeError, ValueError) as exc:
        raise RuleError(f"{where}: malformed ({exc})") from None
    return rule


# ---------------------------------------------------------------------------- registry
class Registry:
    def __init__(self, rules: list[Rule]):
        # authority id -> predicate "effective for tax year"; set by bind_authorities. Until then
        # every cited authority counts for every year (rules tested without an authority store).
        self.authority_years: dict[str, Any] = {}
        self.rules: dict[str, Rule] = {}
        self.producers: dict[str, Rule] = {}
        self.inputs: dict[str, InputSpec] = {}
        self._input_owner: dict[str, str] = {}
        problems = []
        for r in rules:
            if r.id in self.rules:
                problems.append(f"duplicate rule id {r.id}")
            self.rules[r.id] = r
            for o in r.outputs:
                if o in self.producers:
                    problems.append(f"output {o} produced by both {self.producers[o].id} and {r.id}")
                self.producers[o] = r
            for name, spec in r.inputs.items():
                if name in self.inputs and self.inputs[name].signature() != spec.signature():
                    problems.append(f"input {name} declared differently in {self._input_owner[name]} and {r.id}")
                self.inputs.setdefault(name, spec)
                self._input_owner.setdefault(name, r.id)
        if problems:
            raise RuleError("; ".join(problems))
        self._for_year_cache: dict[tuple[tuple[str, ...], int], tuple[str, ...]] = {}
        self._guards: tuple[Rule, ...] = tuple(r for r in self.rules.values() if r.kind == "guard")

    @classmethod
    def load(cls, rules_dir: Path) -> "Registry":
        rules = []
        for path in sorted(rules_dir.rglob("*.json")):
            rel = str(path.relative_to(rules_dir))
            data = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
            for raw in data if isinstance(data, list) else [data]:
                rules.append(parse_rule(raw, rel))
        return cls(rules)

    def bind_authorities(self, authorities: dict) -> None:
        """Know which tax years each authority speaks to (``Authority.applies_to_year``)."""
        self.authority_years = {aid: a.applies_to_year for aid, a in authorities.items()}
        self._for_year_cache.clear()

    def _for_year_tuple(self, ids: list[str] | tuple[str, ...], tax_year: int) -> tuple[str, ...]:
        if not ids:
            return ()
        ay = self.authority_years
        if not ay:
            return tuple(ids)
        key = (tuple(ids), tax_year)
        cached = self._for_year_cache.get(key)
        if cached is not None:
            return cached
        res = tuple(a for a in ids if a not in ay or ay[a](tax_year))
        self._for_year_cache[key] = res
        return res

    def for_year(self, ids: list[str], tax_year: int) -> list[str]:
        """The cited authorities that are effective for the tax year (a 2024 form is not cited
        for 2025). Authorities the registry does not know are kept, so validation reports them."""
        return list(self._for_year_tuple(ids, tax_year))

    def guards(self) -> list[Rule]:
        return list(self._guards)

    def validate(self, authority_ids: set[str] | None = None) -> list[str]:
        """Static checks. Returns a list of problems (empty = valid)."""
        problems: list[str] = []
        for r in self.rules.values():
            where = f"rule {r.id}"
            if r.status not in STATUSES:
                problems.append(f"{where}: unknown status {r.status!r}")
            if r.kind not in KINDS:
                problems.append(f"{where}: unknown kind {r.kind!r}")
            if r.kind == "guard" and (r.condition is None or not r.provision or not r.message or not r.affects):
                problems.append(f"{where}: a guard needs condition, provision, message and affects")
            for a in r.affects:
                if a not in self.producers:
                    problems.append(f"{where}: affects unknown output {a!r}")
            if r.years[0] > r.years[1]:
                problems.append(f"{where}: years are reversed")
            for o in r.outputs:
                if o not in r.steps:
                    problems.append(f"{where}: output {o} is not a step")
                if o in self.inputs:
                    problems.append(f"{where}: output {o} is also declared as an input fact")
            for o in r.otherwise:
                if o not in r.outputs:
                    problems.append(f"{where}: otherwise names {o}, which is not an output")
            known = set(r.steps) | set(r.params) | set(r.inputs) | set(self.producers) | set(self.inputs)
            for c in r.expressions():
                for n in sorted(c.names - known):
                    problems.append(f"{where}: unknown name {n!r} in {c.source!r}")
            for p in r.params.values():
                for y in range(r.years[0], r.years[1] + 1):
                    if y not in p.by_year:
                        problems.append(f"{where}: parameter {p.name} has no value for {y}")
                if not p.authority:
                    problems.append(f"{where}: parameter {p.name} has no authority")
                problems += _check_published_base(where, p)

            def walk(excs, top=True):
                for e in excs:
                    if top and e.target not in r.steps:
                        problems.append(f"{where}: exception {e.id} targets unknown step {e.target!r}")
                    if not e.authority:
                        problems.append(f"{where}: exception {e.id} has no authority")
                    walk(e.unless, top=False)
            walk(r.exceptions)
            if authority_ids is not None:
                cited = set(r.authorities)
                cited |= {a for s in r.steps.values() for a in s.authority}
                cited |= {a for p in r.params.values() for a in p.authority}

                def collect(excs):
                    for e in excs:
                        cited.update(e.authority)
                        collect(e.unless)
                collect(r.exceptions)
                for a in sorted(cited - authority_ids):
                    problems.append(f"{where}: unknown authority {a!r}")
                if not r.authorities:
                    problems.append(f"{where}: no authority")
                problems += self._year_coverage(r)
            problems += self._step_cycles(r)
        problems += self._cycles()
        return problems

    def _year_coverage(self, r: Rule) -> list[str]:
        """Every authority list in the rule needs at least one authority effective for each year
        the rule covers; otherwise a year's figures would rest on another year's documents."""
        if not self.authority_years:
            return []
        lists = [("the rule", r.authorities)]
        lists += [(f"parameter {p.name}", p.authority) for p in r.params.values()]
        lists += [(f"step {s.name}", s.authority) for s in r.steps.values() if s.authority]

        def collect(excs):
            for e in excs:
                lists.append((f"exception {e.id}", e.authority))
                collect(e.unless)
        collect(r.exceptions)
        problems = []
        for y in range(r.years[0], r.years[1] + 1):
            for what, ids in lists:
                if ids and not self.for_year(ids, y):
                    problems.append(f"rule {r.id}: {what} has no authority effective for {y}")
        return problems

    def dependencies(self, rule: Rule) -> set[str]:
        """Ids of other rules whose outputs this rule reads."""
        exprs = rule.expressions()
        names = set().union(*(c.names for c in exprs)) if exprs else set()
        local = set(rule.steps) | set(rule.params)
        return {self.producers[n].id for n in names - local if n in self.producers
                and self.producers[n].id != rule.id}

    def _step_cycles(self, rule: Rule) -> list[str]:
        """Detect circular dependencies between steps inside a single rule."""
        if not rule.steps:
            return []
        step_names = set(rule.steps)
        graph: dict[str, set[str]] = {name: {n for n in s.expr.names if n in step_names}
                                      for name, s in rule.steps.items()}

        def exc_names(excs) -> set[str]:
            out: set[str] = set()
            for e in excs:
                out |= (e.when.names | e.value.names) & step_names
                out |= exc_names(e.unless)
            return out

        for e in rule.exceptions:
            if e.target in graph:
                graph[e.target] |= exc_names([e])

        state: dict[str, int] = {}
        problems: list[str] = []

        def visit(n: str, stack: list[str]) -> None:
            state[n] = 1
            for m in sorted(graph.get(n, ())):
                if state.get(m) == 1:
                    problems.append(f"rule {rule.id}: step cycle: " + " -> ".join(stack[stack.index(m):] + [m]))
                elif m not in state:
                    visit(m, stack + [m])
            state[n] = 2

        for n in sorted(graph):
            if n not in state:
                visit(n, [n])
        return problems

    def _cycles(self) -> list[str]:
        graph = {rid: self.dependencies(r) for rid, r in self.rules.items()}
        state: dict[str, int] = {}
        problems: list[str] = []

        def visit(n, stack):
            state[n] = 1
            for m in graph.get(n, ()):
                if state.get(m) == 1:
                    problems.append("dependency cycle: " + " -> ".join(stack[stack.index(m):] + [m]))
                elif m not in state:
                    visit(m, stack + [m])
            state[n] = 2
        for n in graph:
            if n not in state:
                visit(n, [n])
        return problems


def _check_published_base(where: str, p: Param) -> list[str]:
    """Each bracket's published base tax must equal the tax computed up to that bracket."""
    if not p.published_base:
        return []
    problems = []
    for year, by_status in p.published_base.items():
        table = p.by_year.get(int(year))
        if table is None:
            problems.append(f"{where}: published_base for {year} without parameter values")
            continue
        for status, bases in by_status.items():
            sched = table.get(status) if isinstance(table, dict) else None
            if not isinstance(sched, list) or len(sched) != len(bases):
                problems.append(f"{where}: published_base {year}/{status} does not match the schedule")
                continue
            for row, base in zip(sched, bases):
                computed = bracket_tax(row["over"], sched)
                if computed != D(base):
                    problems.append(f"{where}: {p.name} {year}/{status}: published base {base} at "
                                    f"{row['over']} != computed {computed}")
    return problems
