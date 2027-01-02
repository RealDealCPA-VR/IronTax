"""Issue catalog and deterministic issue spotting.

An issue is triggered by the facts the caller actually supplied (defaults are not consulted:
an issue is spotted from evidence, not from an assumption). ``trigger`` is one expression or a list
of them (any one true spots the issue); ``years`` limits an issue to the tax years its rules cover. Conflict checks flag fact
combinations that cannot both be true or that need confirmation.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .engine import Fact, coerce
from .errors import ExprError, Missing
from .expr import Compiled, compile_expr
from .rules import Registry


@dataclass
class Issue:
    id: str
    title: str
    triggers: list[Compiled]
    targets: list[str]
    alternatives: list[dict] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    years: tuple[int, int] | None = None
    return_type: str = "1040"

    def covers(self, tax_year: int | None) -> bool:
        return self.years is None or tax_year is None or self.years[0] <= int(tax_year) <= self.years[1]


@dataclass
class Conflict:
    id: str
    when: Compiled
    message: str
    return_type: str = "1040"


@dataclass
class IssueCatalog:
    issues: list[Issue]
    conflicts: list[Conflict]

    @classmethod
    def load(cls, issues_dir: Path) -> "IssueCatalog":
        issues, conflicts = [], []
        for path in sorted(issues_dir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            return_type = data.get("return", "1040")   # the return the file's issues and conflicts belong to
            for i in data.get("issues", []):
                alts = [{**a, "when": compile_expr(a["when"]) if a.get("when") else None}
                        for a in i.get("alternatives", [])]
                raw = i["trigger"] if isinstance(i["trigger"], list) else [i["trigger"]]
                years = tuple(i["years"]) if i.get("years") else None
                issues.append(Issue(i["id"], i["title"], [compile_expr(t) for t in raw], list(i["targets"]),
                                    alts, list(i.get("keywords", [])), years, return_type))
            for c in data.get("conflicts", []):
                conflicts.append(Conflict(c["id"], compile_expr(c["when"]), c["message"], return_type))
        return cls(issues, conflicts)

    def validate(self, registry: Registry) -> list[str]:
        problems = []
        input_names = set(registry.inputs)
        for i in self.issues:
            for t in i.targets:
                if t not in registry.producers:
                    problems.append(f"issue {i.id}: target {t!r} is not a rule output")
            for n in sorted(set().union(*(t.names for t in i.triggers)) - input_names):
                problems.append(f"issue {i.id}: trigger uses {n!r}, which is not an input fact")
            if i.years:
                for t in i.targets:
                    r = registry.producers.get(t)
                    if r and not (r.years[0] <= i.years[0] and i.years[1] <= r.years[1]):
                        problems.append(f"issue {i.id}: target {t!r} is not computed for every year {i.years}")
            for a in i.alternatives:
                spec = registry.inputs.get(a["input"])
                if spec is None or not spec.election:
                    problems.append(f"issue {i.id}: alternative input {a['input']!r} is not an election")
                elif spec.type == "enum":
                    for v in a.get("values", []):
                        if v not in spec.values:
                            problems.append(f"issue {i.id}: alternative value {v!r} is not in {spec.values}")
                if a.get("when") is not None:
                    for n in sorted(a["when"].names - input_names):
                        problems.append(f"issue {i.id}: alternative when uses {n!r}, which is not an input fact")
        for c in self.conflicts:
            for n in sorted(c.when.names - input_names):
                problems.append(f"conflict {c.id}: unknown input {n!r}")
        return problems


def _fact_resolver(registry: Registry, facts: dict[str, Fact], use_defaults: bool):
    def resolve(name: str) -> Any:
        if name in facts:
            return coerce(registry.inputs.get(name), facts[name].value, name)
        spec = registry.inputs.get(name)
        if use_defaults and spec is not None and spec.has_default:
            return spec.default
        raise Missing({name})
    return resolve


def _true(expr: Compiled, resolve) -> bool:
    try:
        return bool(expr.evaluate(resolve))
    except Missing:
        return False


def spot_issues(catalog: IssueCatalog, registry: Registry, facts: dict[str, Fact],
                tax_year: int | None = None, return_type: str = "1040") -> list[Issue]:
    resolve = _fact_resolver(registry, facts, use_defaults=False)
    return [i for i in catalog.issues if i.return_type == return_type and i.covers(tax_year)
            and any(_true(t, resolve) for t in i.triggers)]


def find_conflicts(catalog: IssueCatalog, registry: Registry, facts: dict[str, Fact],
                   return_type: str = "1040") -> list[dict]:
    # Defaults are allowed here so a check like "spouse_itemizes and deduction_method == 'standard'"
    # can run when only one of the two was stated; it fires only if the stated facts make it true.
    resolve = _fact_resolver(registry, facts, use_defaults=True)
    out = []
    for c in catalog.conflicts:
        if c.return_type == return_type and c.when.names & set(facts) and _true(c.when, resolve):
            out.append({"id": c.id, "message": c.message, "facts": sorted(c.when.names & set(facts))})
    return out


def alternatives_for(issue: Issue, registry: Registry, facts: dict[str, Fact]) -> list[dict]:
    resolve = _fact_resolver(registry, facts, use_defaults=True)
    return [a for a in issue.alternatives if a["when"] is None or _true(a["when"], resolve)]
