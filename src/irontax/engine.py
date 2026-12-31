"""Calculation engine: lazy dataflow over the rule registry, with full traces.

A name resolves, in order, to: a fact the caller supplied, a rule output, or a declared default
(recorded as an assumption). Anything else is a missing fact. Nothing is guessed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from .errors import Abstain, ExprError, Missing, RuleError
from .expr import SUPPLIED
from .money import D, to_jsonable
from .rules import InputSpec, Registry, Rule, RuleException

FACT_SOURCES = ("document", "client_statement", "assumption", "computed", "user")


@dataclass
class Fact:
    """A fact and where it came from. ``source`` is one of FACT_SOURCES; ``ref`` points at it
    (e.g. "W-2 box 1, Acme Corp" or "client email 2025-02-03")."""
    value: Any
    source: str = "user"
    ref: str = ""

    @classmethod
    def of(cls, raw: Any) -> "Fact":
        if isinstance(raw, Fact):
            return raw
        if isinstance(raw, dict) and "value" in raw:
            src = raw.get("source", "user")
            if src not in FACT_SOURCES:
                raise ValueError(f"unknown fact source {src!r}; use one of {FACT_SOURCES}")
            return cls(raw["value"], src, raw.get("ref", ""))
        return cls(raw)

    def to_dict(self) -> dict:
        return {"value": to_jsonable(self.value), "source": self.source, "ref": self.ref}


def coerce(spec: InputSpec | None, raw: Any, name: str) -> Any:
    if spec is None:
        # A stated value of a rule output (facts take precedence over producers): numbers become Decimal.
        return D(raw) if isinstance(raw, (int, float)) and not isinstance(raw, bool) else raw
    t = spec.type
    try:
        if t == "bool":
            if isinstance(raw, bool):
                return raw
            if isinstance(raw, str) and raw.lower() in ("true", "yes", "false", "no"):
                return raw.lower() in ("true", "yes")
            raise ValueError("expected true/false")
        if t in ("money", "number"):
            return D(raw)
        if t == "count":
            v = D(raw)
            if v < 0 or v != v.to_integral_value():
                raise ValueError("expected a whole number >= 0")
            return v
        if t == "date":
            try:
                return date.fromisoformat(str(raw).strip()).isoformat()
            except ValueError:
                raise ValueError("expected a date as YYYY-MM-DD") from None
        if t == "enum":
            if raw not in spec.values:
                raise ValueError(f"expected one of {spec.values}")
            return raw
        return str(raw)
    except ValueError as exc:
        raise ExprError(f"fact {name}={raw!r}: {exc}") from None


@dataclass
class TraceStep:
    rule: str
    version: str
    step: str
    line: str
    expr: str
    used: dict
    result: Any
    authorities: list[str]
    note: str = ""
    exception: str | None = None

    def to_dict(self) -> dict:
        d = {"rule": self.rule, "version": self.version, "step": self.step, "line": self.line,
             "expr": self.expr, "used": to_jsonable(self.used), "result": to_jsonable(self.result),
             "authorities": self.authorities}
        if self.note:
            d["note"] = self.note
        if self.exception:
            d["exception"] = self.exception
        return d


@dataclass
class Result:
    tax_year: int
    values: dict[str, Any] = field(default_factory=dict)
    unresolved: dict[str, list[str]] = field(default_factory=dict)
    abstained: dict[str, str] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    trace: list[TraceStep] = field(default_factory=list)
    facts_used: dict[str, Fact] = field(default_factory=dict)
    assumptions: list[dict] = field(default_factory=list)
    unknown_facts: list[str] = field(default_factory=list)
    rules_applied: list[str] = field(default_factory=list)
    rules_not_applicable: list[str] = field(default_factory=list)
    guards_fired: list[dict] = field(default_factory=list)
    guards_undetermined: list[dict] = field(default_factory=list)
    forms: list[str] = field(default_factory=list)
    documentation: list[str] = field(default_factory=list)
    timing: list[str] = field(default_factory=list)
    authorities: list[str] = field(default_factory=list)
    exceptions_applied: list[dict] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.unresolved and not self.abstained

    def to_dict(self) -> dict:
        return {
            "tax_year": self.tax_year, "complete": self.complete,
            "values": to_jsonable(self.values), "unresolved": self.unresolved,
            "abstained": self.abstained, "missing_facts": self.missing,
            "facts_used": {k: v.to_dict() for k, v in self.facts_used.items()},
            "assumptions": to_jsonable(self.assumptions), "unknown_facts": self.unknown_facts,
            "rules_applied": self.rules_applied, "rules_not_applicable": self.rules_not_applicable,
            "exceptions_applied": self.exceptions_applied,
            "guards_fired": self.guards_fired, "guards_undetermined": self.guards_undetermined,
            "forms": self.forms, "documentation": self.documentation, "timing": self.timing,
            "authorities": self.authorities, "trace": [t.to_dict() for t in self.trace],
        }


class Evaluation:
    """One evaluation of the registry for a tax year over a set of facts."""

    def __init__(self, registry: Registry, tax_year: int, facts: dict[str, Any]):
        self.registry = registry
        self.tax_year = int(tax_year)
        self.facts = {k: Fact.of(v) for k, v in facts.items()}
        self._values: dict[str, Any] = {}
        self._failed: dict[str, Exception] = {}
        self._steps: dict[tuple[str, str], Any] = {}
        self._step_failed: dict[tuple[str, str], Exception] = {}
        self._applies: dict[str, bool] = {}
        self._resolving: list[str] = []
        self._outputs_seen: set[str] = set()  # rule outputs reached from inside their own rule
        self.result = Result(tax_year=self.tax_year)

    # ------------------------------------------------------------------ public
    def run(self, targets: list[str], guards: bool = True, skip_guards: tuple[str, ...] = ()) -> Result:
        """Evaluate ``targets``, running the guard rules unless ``guards`` is False; a guard whose id starts with one
        of ``skip_guards`` (the rule id prefix of another kind of return, such as "fed.corp.") does not run."""
        res = self.result
        for t in targets:
            if t not in self.registry.producers and t not in self.registry.inputs:
                raise RuleError(f"unknown target {t!r}")
            try:
                res.values[t] = self.get(t)
            except Missing as m:
                res.unresolved[t] = sorted(m.names)
            except Abstain as a:
                res.abstained[t] = a.reason
        if guards:
            self._run_guards(skip_guards)
        res.missing = sorted({n for names in res.unresolved.values() for n in names})
        res.unknown_facts = sorted(n for n in self.facts if n not in self.registry.inputs
                                   and n not in self.registry.producers)
        applied = [self.registry.rules[r] for r in res.rules_applied]
        res.forms = _unique(f for r in applied for f in r.forms)
        res.documentation = _unique(d for r in applied for d in r.documentation)
        res.timing = _unique(t for r in applied for t in r.timing)
        res.authorities = _unique(self._auth([a for r in applied for a in r.authorities])
                                  + [a for s in res.trace for a in s.authorities])
        return res

    def get(self, name: str) -> Any:
        if name in self._values:
            return self._values[name]
        if name in self._failed:
            raise self._failed[name]
        if name in self._resolving:
            raise RuleError("circular dependency: " + " -> ".join(self._resolving + [name]))
        self._resolving.append(name)
        try:
            value = self._resolve(name)
        except (Missing, Abstain) as exc:
            self._failed[name] = exc
            raise
        finally:
            self._resolving.pop()
        self._values[name] = value
        return value

    def touched(self) -> set[str]:
        """Every global name this evaluation resolved or tried to resolve."""
        return set(self._values) | set(self._failed) | self._outputs_seen

    # ------------------------------------------------------------------ resolution
    def _resolve(self, name: str) -> Any:
        spec = self.registry.inputs.get(name)
        if name in self.facts:
            fact = self.facts[name]
            value = coerce(spec, fact.value, name)
            self.result.facts_used[name] = fact
            if fact.source == "assumption":
                self.result.assumptions.append({"name": name, "value": value, "note": fact.ref or "stated as an assumption", "origin": "caller"})
            return value
        if name in self.registry.producers:
            return self._output(self.registry.producers[name], name)
        if spec is not None and spec.has_default:
            # An election left at its default is a choice the client can still make, not a
            # factual assumption; compliance treats the two differently.
            self.result.assumptions.append({"name": name, "value": spec.default,
                                            "note": spec.assumption or f"{name} not provided; default used",
                                            "origin": "election_default" if spec.election else "default"})
            return spec.default
        if spec is not None:
            raise Missing({name})
        raise RuleError(f"unknown name {name!r}")

    def _auth(self, ids: list[str]) -> list[str]:
        return self.registry.for_year(ids, self.tax_year)

    def _covers(self, rule: Rule, name: str) -> None:
        if not rule.covers(self.tax_year):
            raise Abstain(name, f"rule {rule.id} is written for tax years {rule.years[0]}-{rule.years[1]}, "
                                f"not {self.tax_year}; IronTax does not extrapolate")

    def _output(self, rule: Rule, name: str) -> Any:
        self._covers(rule, name)
        if not self._rule_applies(rule):
            value = rule.otherwise.get(name, D(0))
            self.result.trace.append(TraceStep(rule.id, rule.version, name, "", "not applicable",
                                               {}, value, self._auth(rule.authorities), note="rule does not apply"))
            return value
        return self._step(rule, name)

    def _rule_applies(self, rule: Rule) -> bool:
        if rule.id in self._applies:
            return self._applies[rule.id]
        applies = True
        if rule.applies_if is not None:
            applies = bool(rule.applies_if.evaluate(self._resolver(rule, {})))
        self._applies[rule.id] = applies
        if not applies and rule.id not in self.result.rules_not_applicable:
            self.result.rules_not_applicable.append(rule.id)
        return applies

    def _resolver(self, rule: Rule, used: dict):
        def resolve(n: str) -> Any:
            if n.startswith(SUPPLIED):
                v = any(x in self.facts for x in n[len(SUPPLIED):].split(","))
                used[f"supplied({n[len(SUPPLIED):]})"] = v
                return v
            if n in rule.steps:
                v = self._step(rule, n)
            elif n in rule.params:
                v = self._param(rule, n)
            else:
                v = self.get(n)
            used[n] = v
            return v
        return resolve

    def _param(self, rule: Rule, name: str) -> Any:
        p = rule.params[name]
        if self.tax_year not in p.by_year:
            raise Abstain(f"{rule.id}.{name}", f"no value of parameter {name} for tax year {self.tax_year}")
        return p.by_year[self.tax_year]

    def _step(self, rule: Rule, step_name: str) -> Any:
        key = (rule.id, step_name)
        if key in self._steps:
            return self._steps[key]
        if key in self._step_failed:
            raise self._step_failed[key]
        step = rule.steps[step_name]
        if step_name in rule.outputs:
            self._outputs_seen.add(step_name)
        used: dict = {}
        resolve = self._resolver(rule, used)
        try:
            applied = self._exception_for(rule, step_name, resolve)
            if applied is not None:
                value = applied.value.evaluate(resolve)
                self.result.exceptions_applied.append({"rule": rule.id, "exception": applied.id,
                                                       "description": applied.description,
                                                       "authority": self._auth(applied.authority)})
                expr, auth, exc_id = applied.value.source, self._auth(applied.authority), applied.id
            else:
                value = step.expr.evaluate(resolve)
                expr, auth, exc_id = step.expr.source, self._auth(step.authority or rule.authorities), None
        except (Missing, Abstain) as exc:
            self._step_failed[key] = exc
            raise
        self._steps[key] = value
        if rule.id not in self.result.rules_applied:
            self.result.rules_applied.append(rule.id)
        self.result.trace.append(TraceStep(rule.id, rule.version, step_name, step.line, expr,
                                           dict(used), value, list(auth), step.note, exc_id))
        return value

    def _exception_for(self, rule: Rule, step_name: str, resolve) -> RuleException | None:
        for exc in rule.exceptions:
            if exc.target == step_name and self._exception_applies(exc, resolve):
                return exc
        return None

    def _exception_applies(self, exc: RuleException, resolve) -> bool:
        if not bool(exc.when.evaluate(resolve)):
            return False
        return not any(self._exception_applies(u, resolve) for u in exc.unless)

    # ------------------------------------------------------------------ guards
    def _run_guards(self, skip: tuple[str, ...] = ()) -> None:
        for rule in self.registry.guards():
            if not rule.covers(self.tax_year) or rule.id.startswith(skip):
                continue
            entry = {"rule": rule.id, "provision": rule.provision, "message": rule.message,
                     "todo": rule.todo, "authorities": self._auth(rule.authorities), "affects": rule.affects}
            try:
                fired = bool(rule.condition.evaluate(self._resolver(rule, {})))
            except Missing as m:
                self.result.guards_undetermined.append({**entry, "missing": sorted(m.names)})
                continue
            except Abstain as a:
                self.result.guards_undetermined.append({**entry, "missing": [], "reason": a.reason})
                continue
            if fired:
                self.result.guards_fired.append(entry)


def _unique(items) -> list:
    seen, out = set(), []
    for i in items:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def evaluate(registry: Registry, tax_year: int, facts: dict[str, Any], targets: list[str]) -> Result:
    return Evaluation(registry, tax_year, facts).run(targets)


def as_decimal(v: Any) -> Decimal:
    return v if isinstance(v, Decimal) else D(v)
