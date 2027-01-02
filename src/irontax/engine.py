"""Calculation engine: lazy dataflow over the rule registry, with full traces.

A name resolves, in order, to: a fact the caller supplied, a rule output, or a declared default
(recorded as an assumption). Anything else is a missing fact. Nothing is guessed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
import difflib
from typing import Any

from .errors import Abstain, ExprError, Missing, RuleError
from .expr import SUPPLIED
from .money import D, to_jsonable
from .rules import InputSpec, Registry, Rule, RuleException

FACT_SOURCES = ("document", "client_statement", "assumption", "computed", "user")

# Core inputs that are legally non-negative dollar amounts (never negative on a valid return).
NON_NEGATIVE_INPUTS = frozenset({
    "wages", "federal_withholding", "ss_wages", "spouse_ss_wages",
    "ss_tax_withheld", "medicare_wages", "medicare_tax_withheld",
    "estimated_payments", "ca_withholding", "ca_estimated_payments",
})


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
    try:
        if spec is None:
            # A stated value of a rule output (facts take precedence over producers): numbers become Decimal.
            if isinstance(raw, Decimal) or (isinstance(raw, (int, float)) and not isinstance(raw, bool)):
                return D(raw)
            return raw
        t = spec.type
        if t == "bool":
            if isinstance(raw, bool):
                return raw
            if isinstance(raw, str) and raw.lower() in ("true", "yes", "false", "no"):
                return raw.lower() in ("true", "yes")
            raise ValueError("expected true/false")
        if t in ("money", "number"):
            v = D(raw)
            if name in NON_NEGATIVE_INPUTS and v < 0:
                raise ValueError("expected a non-negative amount (>= 0)")
            return v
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
    overridden_outputs: list[dict] = field(default_factory=list)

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
            "overridden_outputs": self.overridden_outputs,
            "guards_fired": self.guards_fired, "guards_undetermined": self.guards_undetermined,
            "forms": self.forms, "documentation": self.documentation, "timing": self.timing,
            "authorities": self.authorities, "trace": [t.to_dict() for t in self.trace],
        }


def _rule_prefix(rule_id: str) -> str | None:
    """Return the return-scope prefix (e.g. 'fed.ind.', 'fed.corp.', 'ca.ind.') or None for unprefixed rules."""
    if rule_id.startswith(("fed.", "ca.")) and rule_id.count(".") >= 2:
        parts = rule_id.split(".")
        return f"{parts[0]}.{parts[1]}."
    return None


class Evaluation:
    """One evaluation of the registry for a tax year over a set of facts."""

    def __init__(self, registry: Registry, tax_year: int, facts: dict[str, Any], *,
                 allow_overrides: bool = False, trace: bool = True, track_deps: bool = False):
        self.registry = registry
        self.tax_year = int(tax_year)
        self.facts = {k: Fact.of(v) for k, v in facts.items()}
        self.allow_overrides = allow_overrides
        self.trace = trace
        self.track_deps = track_deps
        self._values: dict[str, Any] = {}
        self._failed: dict[str, Exception] = {}
        self._steps: dict[tuple[str, str], Any] = {}
        self._step_failed: dict[tuple[str, str], Exception] = {}
        self._applies: dict[str, bool] = {}
        self._applies_auth: dict[str, tuple[str, ...]] = {}
        self._resolving: list[str] = []
        self._resolving_set: set[str] = set()
        self._resolving_steps: list[tuple[str, str]] = []
        self._resolving_steps_set: set[tuple[str, str]] = set()
        self._rules_applied_set: set[str] = set()
        self._rules_na_set: set[str] = set()
        self._overridden_set: set[str] = set()
        self._outputs_seen: set[str] = set()  # rule outputs reached from inside their own rule
        self._rule_resolvers: dict[str, Any] = {}
        # Optional dependency DAG for zero-re-evaluation Stage 10 attribution & planner touched_for()
        self._dep_stack: list[tuple] = []
        self._dep_edges: dict[tuple, list[tuple]] = {}
        self._dep_assumptions: dict[tuple, dict] = {}
        self._dep_overrides: dict[tuple, dict] = {}
        self._dep_step_rule: dict[tuple, str] = {}
        self._dep_trace_auth: dict[tuple, tuple[str, ...]] = {}
        self._dep_output_seen: dict[tuple, str] = {}
        self.result = Result(tax_year=self.tax_year)

    # ------------------------------------------------------------------ public
    def run(self, targets: list[str], guards: bool = True, skip_guards: tuple[str, ...] | None = None) -> Result:
        """Evaluate ``targets``, running the guard rules unless ``guards`` is False; a guard whose id starts with one
        of ``skip_guards`` (the rule id prefix of another kind of return, such as "fed.corp.") does not run.
        When ``skip_guards`` is None and ``targets`` is non-empty, guards are scoped to the return prefixes
        active in ``targets`` and the rules applied."""
        res = self.result
        producers = self.registry.producers
        inputs = self.registry.inputs
        for t in targets:
            if t not in producers and t not in inputs:
                close = difflib.get_close_matches(t, list(producers) + list(inputs), n=3, cutoff=0.6)
                hint = f" (did you mean: {', '.join(close)}?)" if close else ""
                raise RuleError(f"unknown target {t!r}{hint}")
            try:
                res.values[t] = self.get(t)
            except Missing as m:
                res.unresolved[t] = sorted(m.names)
            except Abstain as a:
                res.abstained[t] = a.reason
        if guards:
            self._run_guards(skip_guards, targets)
        res.missing = sorted({n for names in res.unresolved.values() for n in names})
        res.unknown_facts = sorted(n for n in self.facts if n not in inputs and n not in producers)
        if self.trace:
            rules_map = self.registry.rules
            applied = [rules_map[r] for r in res.rules_applied]
            res.forms = _unique(f for r in applied for f in r.forms)
            res.documentation = _unique(d for r in applied for d in r.documentation)
            res.timing = _unique(t for r in applied for t in r.timing)
            auths: list[str] = []
            for r in applied:
                if r.authorities:
                    auths.extend(self._auth_tuple(r.authorities))
            for r in res.rules_applied:
                aa = self._applies_auth.get(r)
                if aa:
                    auths.extend(aa)
            for s in res.trace:
                if s.authorities:
                    auths.extend(s.authorities)
            res.authorities = _unique(auths)
        return res

    def get(self, name: str) -> Any:
        if self.track_deps:
            node = ("val", name)
            if self._dep_stack:
                self._dep_edges[self._dep_stack[-1]].append(node)
            if name in self._values:
                return self._values[name]
            if name in self._failed:
                raise self._failed[name]
            if name in self._resolving_set:
                raise RuleError("circular dependency: " + " -> ".join(self._resolving + [name]))
            self._resolving.append(name)
            self._resolving_set.add(name)
            self._dep_edges[node] = []
            self._dep_stack.append(node)
            try:
                value = self._resolve(name)
            except (Missing, Abstain) as exc:
                self._failed[name] = exc
                raise
            finally:
                self._dep_stack.pop()
                self._resolving.pop()
                self._resolving_set.discard(name)
            self._values[name] = value
            return value

        if name in self._values:
            return self._values[name]
        if name in self._failed:
            raise self._failed[name]
        if name in self._resolving_set:
            raise RuleError("circular dependency: " + " -> ".join(self._resolving + [name]))
        self._resolving.append(name)
        self._resolving_set.add(name)
        try:
            value = self._resolve(name)
        except (Missing, Abstain) as exc:
            self._failed[name] = exc
            raise
        finally:
            self._resolving.pop()
            self._resolving_set.discard(name)
        self._values[name] = value
        return value

    def touched(self) -> set[str]:
        """Every global name this evaluation resolved or tried to resolve."""
        return set(self._values) | set(self._failed) | self._outputs_seen

    def touched_for(self, targets: list[str] | tuple[str, ...]) -> set[str]:
        """Every global name touched while evaluating ``targets`` (requires ``track_deps=True``)."""
        if not self.track_deps:
            raise RuntimeError("touched_for() requires Evaluation(..., track_deps=True)")
        visited: set[tuple] = set()
        touched: set[str] = set(targets)
        edges = self._dep_edges
        out_seen = self._dep_output_seen

        def dfs(node: tuple) -> None:
            if node in visited:
                return
            visited.add(node)
            if node[0] == "val":
                touched.add(node[1])
            elif node in out_seen:
                touched.add(out_seen[node])
            for child in edges.get(node, ()):
                dfs(child)

        for t in targets:
            dfs(("val", t))
        return touched

    def attribution(self, target: str) -> dict[str, Any]:
        """Reconstruct exact per-target attribution from the Stage 6 dependency DAG (``track_deps=True``)."""
        if not self.track_deps:
            raise RuntimeError("attribution() requires Evaluation(..., track_deps=True)")
        visited: set[tuple] = set()
        touched: set[str] = {target}
        assumptions: list[dict] = []
        overrides: list[dict] = []
        override_names: set[str] = set()
        rules_applied: list[str] = []
        rules_seen: set[str] = set()
        trace_auths: list[str] = []
        edges = self._dep_edges
        dep_assumptions = self._dep_assumptions
        dep_overrides = self._dep_overrides
        dep_step_rule = self._dep_step_rule
        dep_trace_auth = self._dep_trace_auth
        dep_output_seen = self._dep_output_seen

        def dfs(node: tuple) -> None:
            if node in visited:
                return
            visited.add(node)
            kind = node[0]
            if kind == "val":
                touched.add(node[1])
                a = dep_assumptions.get(node)
                if a is not None:
                    assumptions.append(a)
                ov = dep_overrides.get(node)
                if ov is not None and ov["name"] not in override_names:
                    override_names.add(ov["name"])
                    overrides.append(ov)
            elif node in dep_output_seen:
                touched.add(dep_output_seen[node])
            for child in edges.get(node, ()):
                dfs(child)
            rid = dep_step_rule.get(node)
            if rid is not None and rid not in rules_seen:
                rules_seen.add(rid)
                rules_applied.append(rid)
            ta = dep_trace_auth.get(node)
            if ta:
                trace_auths.extend(ta)

        dfs(("val", target))

        rules_map = self.registry.rules
        auths: list[str] = []
        for rid in rules_applied:
            r = rules_map[rid]
            if r.authorities:
                auths.extend(self._auth_tuple(r.authorities))
        for rid in rules_applied:
            aa = self._applies_auth.get(rid)
            if aa:
                auths.extend(aa)
        auths.extend(trace_auths)

        exc = self._failed.get(target)
        abstained = exc.reason if isinstance(exc, Abstain) else None
        unresolved = sorted(exc.names) if isinstance(exc, Missing) else []
        return {
            "value": self._values.get(target),
            "abstained": abstained,
            "unresolved": unresolved,
            "touched": touched,
            "rules_applied": rules_applied,
            "assumptions": assumptions,
            "overridden_outputs": overrides,
            "trace_authorities": _unique(trace_auths),
            "authorities": _unique(auths),
        }

    # ------------------------------------------------------------------ resolution
    def _resolve(self, name: str) -> Any:
        spec = self.registry.inputs.get(name)
        if name in self.facts:
            fact = self.facts[name]
            prod = self.registry.producers.get(name)
            if prod is not None and not self.allow_overrides:
                self._covers(prod, name)
            value = coerce(spec, fact.value, name)
            if self.trace:
                self.result.facts_used[name] = fact
                if fact.source == "assumption":
                    item = {"name": name, "value": value, "note": fact.ref or "stated as an assumption", "origin": "caller"}
                    self.result.assumptions.append(item)
                    if self.track_deps:
                        self._dep_assumptions[("val", name)] = item
                if prod is not None and not self.allow_overrides:
                    ov = {"name": name, "rule": prod.id, "value": to_jsonable(value),
                          "source": fact.source, "ref": fact.ref}
                    if name not in self._overridden_set:
                        self._overridden_set.add(name)
                        self.result.overridden_outputs.append(ov)
                    if self.track_deps:
                        self._dep_overrides[("val", name)] = ov
                    self.result.trace.append(
                        TraceStep(prod.id, prod.version, name, "", "caller override",
                                  {name: value}, value, [],
                                  note="rule output overridden by caller fact; rule was not computed")
                    )
            return value
        if name in self.registry.producers:
            return self._output(self.registry.producers[name], name)
        if spec is not None and spec.has_default:
            if self.trace:
                # An election left at its default is a choice the client can still make, not a
                # factual assumption; compliance treats the two differently.
                item = {"name": name, "value": spec.default,
                        "note": spec.assumption or f"{name} not provided; default used",
                        "origin": "election_default" if spec.election else "default"}
                self.result.assumptions.append(item)
                if self.track_deps:
                    self._dep_assumptions[("val", name)] = item
            return spec.default
        if spec is not None:
            raise Missing({name})
        raise RuleError(f"unknown name {name!r}")

    def _auth_tuple(self, ids: list[str] | tuple[str, ...]) -> tuple[str, ...]:
        return self.registry._for_year_tuple(ids, self.tax_year)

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
            if self.trace:
                aa = self._applies_auth.get(rule.id, ())
                ra = self._auth_tuple(rule.authorities)
                auth = _unique((*ra, *aa)) if aa else _unique(ra)
                self.result.trace.append(TraceStep(rule.id, rule.version, name, "", "not applicable",
                                                   {}, value, auth, note="rule does not apply"))
                if self.track_deps:
                    self._dep_trace_auth[("val", name)] = tuple(auth)
            return value
        return self._step(rule, name)

    def _rule_applies(self, rule: Rule) -> bool:
        if self.track_deps:
            node = ("applies", rule.id)
            if self._dep_stack:
                self._dep_edges[self._dep_stack[-1]].append(node)
            if rule.id in self._applies:
                return self._applies[rule.id]
            applies = True
            param_auths: list[str] | None = [] if self.trace else None
            if rule.applies_if is not None:
                self._dep_edges[node] = []
                self._dep_stack.append(node)
                try:
                    resolver = self._resolver(rule, None, param_auths) if self.trace else self._fast_resolver(rule)
                    applies = bool(rule.applies_if.evaluate(resolver))
                finally:
                    self._dep_stack.pop()
            self._applies[rule.id] = applies
            if self.trace:
                self._applies_auth[rule.id] = tuple(_unique(param_auths)) if param_auths else ()
            if not applies and rule.id not in self._rules_na_set:
                self._rules_na_set.add(rule.id)
                self.result.rules_not_applicable.append(rule.id)
            return applies

        if rule.id in self._applies:
            return self._applies[rule.id]
        applies = True
        param_auths = [] if self.trace else None
        if rule.applies_if is not None:
            resolver = self._resolver(rule, None, param_auths) if self.trace else self._fast_resolver(rule)
            applies = bool(rule.applies_if.evaluate(resolver))
        self._applies[rule.id] = applies
        if self.trace:
            self._applies_auth[rule.id] = tuple(_unique(param_auths)) if param_auths else ()
        if not applies and rule.id not in self._rules_na_set:
            self._rules_na_set.add(rule.id)
            self.result.rules_not_applicable.append(rule.id)
        return applies

    def _fast_resolver(self, rule: Rule):
        res = self._rule_resolvers.get(rule.id)
        if res is not None:
            return res
        facts = self.facts
        outputs = rule._output_set
        steps = rule.steps
        params = rule.params
        get = self.get
        step = self._step
        param = self._param

        def resolve(n: str) -> Any:
            if n and n[0] == "s" and n.startswith(SUPPLIED):
                return any(x in facts for x in n[9:].split(","))
            if n in outputs and n in facts:
                return get(n)
            if n in steps:
                return step(rule, n)
            if n in params:
                return param(rule, n)
            return get(n)

        self._rule_resolvers[rule.id] = resolve
        return resolve

    def _resolver(self, rule: Rule, used: dict | None, param_auths: list[str] | None = None):
        facts = self.facts
        outputs = rule._output_set
        steps = rule.steps
        params = rule.params
        get = self.get
        step = self._step
        param = self._param

        def resolve(n: str) -> Any:
            if n and n[0] == "s" and n.startswith(SUPPLIED):
                v = any(x in facts for x in n[9:].split(","))
                if used is not None:
                    used[f"supplied({n[9:]})"] = v
                return v
            if n in outputs and n in facts:
                v = get(n)
            elif n in steps:
                v = step(rule, n)
            elif n in params:
                v = param(rule, n, param_auths)
            else:
                v = get(n)
            if used is not None:
                used[n] = v
            return v
        return resolve

    def _param(self, rule: Rule, name: str, param_auths: list[str] | None = None) -> Any:
        p = rule.params[name]
        if self.tax_year not in p.by_year:
            raise Abstain(f"{rule.id}.{name}", f"no value of parameter {name} for tax year {self.tax_year}")
        if param_auths is not None and p.authority:
            param_auths.extend(self._auth_tuple(p.authority))
        return p.by_year[self.tax_year]

    def _step(self, rule: Rule, step_name: str) -> Any:
        key = (rule.id, step_name)
        node = ("step", rule.id, step_name) if self.track_deps else None
        if node is not None and self._dep_stack:
            self._dep_edges[self._dep_stack[-1]].append(node)
        if key in self._steps:
            return self._steps[key]
        if key in self._step_failed:
            raise self._step_failed[key]
        if key in self._resolving_steps_set:
            chain = [f"{r}.{s}" for r, s in self._resolving_steps[self._resolving_steps.index(key):] + [key]]
            raise RuleError("circular step dependency: " + " -> ".join(chain))
        step = rule.steps[step_name]
        if step_name in rule._output_set:
            self._outputs_seen.add(step_name)
            if node is not None:
                self._dep_output_seen[node] = step_name

        trace = self.trace
        if trace:
            used: dict = {}
            param_auths: list[str] = []
            resolve = self._resolver(rule, used, param_auths)
        else:
            resolve = self._fast_resolver(rule)

        self._resolving_steps.append(key)
        self._resolving_steps_set.add(key)
        if node is not None:
            self._dep_edges[node] = []
            self._dep_stack.append(node)
        try:
            applied = self._exception_for(rule, step_name, resolve) if rule.exceptions else None
            if applied is not None:
                value = applied.value.evaluate(resolve)
                if trace:
                    exc_auth = list(self._auth_tuple(applied.authority))
                    self.result.exceptions_applied.append({"rule": rule.id, "exception": applied.id,
                                                           "description": applied.description,
                                                           "authority": exc_auth})
                    expr = applied.value.source
                    auth = _unique(exc_auth + param_auths) if param_auths else _unique(exc_auth)
                    exc_id = applied.id
            else:
                value = step.expr.evaluate(resolve)
                if trace:
                    expr = step.expr.source
                    base_auth = self._auth_tuple(step.authority or rule.authorities)
                    auth = _unique((*base_auth, *param_auths)) if param_auths else _unique(base_auth)
                    exc_id = None
        except (Missing, Abstain) as exc:
            self._step_failed[key] = exc
            raise
        finally:
            if node is not None:
                self._dep_stack.pop()
            self._resolving_steps.pop()
            self._resolving_steps_set.discard(key)

        self._steps[key] = value
        if rule.id not in self._rules_applied_set:
            self._rules_applied_set.add(rule.id)
            self.result.rules_applied.append(rule.id)
        if node is not None:
            self._dep_step_rule[node] = rule.id
        if trace:
            self.result.trace.append(TraceStep(rule.id, rule.version, step_name, step.line, expr,
                                               used, value, auth, step.note, exc_id))
            if node is not None and auth:
                self._dep_trace_auth[node] = tuple(auth)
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
    def _guard_prefixes(self, targets: list[str] | None) -> tuple[str, ...] | None:
        if not targets:
            return None
        prefixes: set[str] = set()
        producers = self.registry.producers
        for t in targets:
            prod = producers.get(t)
            if prod is not None and prod._prefix:
                prefixes.add(prod._prefix)
        rules_map = self.registry.rules
        for rid in self.result.rules_applied:
            p = rules_map[rid]._prefix
            if p:
                prefixes.add(p)
        for rid in self.result.rules_not_applicable:
            p = rules_map[rid]._prefix
            if p:
                prefixes.add(p)
        if not prefixes:
            return None
        if "fed.ind." in prefixes:
            prefixes.add("ca.ind.")
        if "ca.ind." in prefixes:
            prefixes.add("fed.ind.")
        return tuple(sorted(prefixes))

    def _run_guards(self, skip: tuple[str, ...] | None = None, targets: list[str] | None = None) -> None:
        active_prefixes = self._guard_prefixes(targets) if skip is None else None
        touched = self.touched()
        # Evaluate guards in an isolated child Evaluation (trace=False) that reuses already-computed caches
        # without polluting self.result (trace, assumptions, rules_applied, forms, authorities).
        guard_ev = Evaluation(self.registry, self.tax_year, {}, allow_overrides=self.allow_overrides, trace=False)
        guard_ev.facts = self.facts
        guard_ev._values = dict(self._values)
        guard_ev._failed = dict(self._failed)
        guard_ev._steps = dict(self._steps)
        guard_ev._step_failed = dict(self._step_failed)
        guard_ev._applies = dict(self._applies)
        tax_year = self.tax_year
        for rule in self.registry._guards:
            if not rule.covers(tax_year):
                continue
            if skip is not None:
                if rule.id.startswith(skip):
                    continue
            elif active_prefixes is not None:
                if not (rule._affects_set & touched) and rule._prefix is not None \
                        and not rule.id.startswith(active_prefixes):
                    continue
            param_auths: list[str] = []
            try:
                fired = bool(rule.condition.evaluate(guard_ev._resolver(rule, None, param_auths)))
            except Missing as m:
                ra = self._auth_tuple(rule.authorities)
                entry = {"rule": rule.id, "provision": rule.provision, "message": rule.message,
                         "todo": rule.todo, "authorities": _unique((*ra, *param_auths)) if param_auths else _unique(ra),
                         "affects": rule.affects}
                self.result.guards_undetermined.append({**entry, "missing": sorted(m.names)})
                continue
            except Abstain as a:
                ra = self._auth_tuple(rule.authorities)
                entry = {"rule": rule.id, "provision": rule.provision, "message": rule.message,
                         "todo": rule.todo, "authorities": _unique((*ra, *param_auths)) if param_auths else _unique(ra),
                         "affects": rule.affects}
                self.result.guards_undetermined.append({**entry, "missing": [], "reason": a.reason})
                continue
            if fired:
                ra = self._auth_tuple(rule.authorities)
                entry = {"rule": rule.id, "provision": rule.provision, "message": rule.message,
                         "todo": rule.todo, "authorities": _unique((*ra, *param_auths)) if param_auths else _unique(ra),
                         "affects": rule.affects}
                self.result.guards_fired.append(entry)


def _unique(items) -> list:
    return list(dict.fromkeys(items))


def evaluate(registry: Registry, tax_year: int, facts: dict[str, Any], targets: list[str],
             *, guards: bool = True, skip_guards: tuple[str, ...] | None = None, trace: bool = True) -> Result:
    return Evaluation(registry, tax_year, facts, trace=trace).run(targets, guards=guards, skip_guards=skip_guards)


def as_decimal(v: Any) -> Decimal:
    return v if isinstance(v, Decimal) else D(v)
