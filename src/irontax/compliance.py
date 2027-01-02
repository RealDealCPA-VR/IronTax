"""Professional compliance: conclusion classes, firm policies, client decisions.

Classes (strongest problem wins):
  unsupported  - IronTax abstained (no rule for the year, unimplemented branch) or an
                 independent challenge contradicted the result
  uncertain    - missing facts, an unimplemented provision may apply, conflicting facts,
                 or a rule that is not validated
  conditional  - correct only if stated assumptions hold, or relies on an authority whose
                 text has not been verified against a stored source
  established  - validated rules, verified authority, facts with no assumptions

A client's informed decision or acknowledgment is recorded but never upgrades a class.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ExprError, Missing
from .expr import Compiled, compile_expr
from .money import to_jsonable

CLASSES = ("established", "conditional", "uncertain", "unsupported")
LABELS = {
    "established": "Established and supported",
    "conditional": "Supported subject to specified conditions",
    "uncertain": "Uncertain or dependent on additional facts",
    "unsupported": "Unsupported or impermissible",
}


@dataclass
class Conclusion:
    name: str
    value: Any
    classification: str
    reasons: list[str] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)
    authorities: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"name": self.name, "value": to_jsonable(self.value), "classification": self.classification,
                "label": LABELS[self.classification], "reasons": self.reasons, "conditions": self.conditions,
                "authorities": self.authorities, "rules": self.rules}


def worst(classes) -> str:
    classes = list(classes)
    return max(classes, key=CLASSES.index) if classes else "established"


def classify(*, abstained: str | None, missing: list[str], failed_challenges: list[str],
             guards: list[dict], conflicts: list[dict], unvalidated_rules: list[str],
             assumptions: list[dict], unverified_authorities: list[str],
             overridden_outputs: list[dict] | None = None) -> tuple[str, list[str], list[str]]:
    reasons: list[str] = []
    conditions: list[str] = []
    level = "established"
    if abstained:
        reasons.append(f"IronTax abstained: {abstained}")
        level = "unsupported"
    for c in failed_challenges:
        reasons.append(f"independent challenge failed: {c}")
        level = "unsupported"
    if missing:
        reasons.append("missing facts: " + ", ".join(missing))
        if level != "unsupported":
            level = "uncertain"
    for g in guards:
        if "missing" in g:  # an undetermined guard: the facts or values needed to rule it out are absent
            why = ("missing " + ", ".join(g["missing"])) if g["missing"] else g.get("reason", "")
            reasons.append(f"not implemented and cannot be ruled out ({why}): {g['provision']}")
        else:
            reasons.append(f"not implemented but may apply: {g['provision']}")
        if level != "unsupported":
            level = "uncertain"
    for c in conflicts:
        reasons.append(f"conflicting facts: {c['message']}")
        if level != "unsupported":
            level = "uncertain"
    for r in unvalidated_rules:
        reasons.append(f"rule {r} is not validated")
        if level != "unsupported":
            level = "uncertain"
    for o in overridden_outputs or ():
        reasons.append(f"rule output {o['name']} was overridden by a caller fact ({o['rule']} was not computed)")
        if level != "unsupported":
            level = "uncertain"
    factual = [a for a in assumptions if a["origin"] != "election_default"]
    for a in factual:
        conditions.append(a["note"])
    if unverified_authorities:
        conditions.append("relies on authority not yet verified against a stored source: "
                          + ", ".join(unverified_authorities))
    if level == "established" and conditions:
        level = "conditional"
    return level, reasons, conditions


# ------------------------------------------------------------------ firm policies
@dataclass
class Policy:
    id: str
    when: Compiled
    action: str  # "require_review" | "block"
    reason: str
    authorities: list[str] = field(default_factory=list)


def load_policies(policy_dir: Path) -> list[Policy]:
    out = []
    for path in sorted(policy_dir.glob("*.json")):
        for p in json.loads(path.read_text(encoding="utf-8")).get("policies", []):
            if p["action"] not in ("require_review", "block"):
                raise ValueError(f"policy {p['id']}: action must be require_review or block")
            out.append(Policy(p["id"], compile_expr(p["when"]), p["action"], p["reason"], list(p.get("authorities", []))))
    return out


class _UnresolvedSummaryOutput(Exception):
    def __init__(self, name: str):
        self.name = name


def apply_policies(policies: list[Policy], summary: dict[str, Any]) -> list[dict]:
    """Evaluate each policy against the work-product summary. A policy that names a value
    the summary does not have is reported as not evaluable (never silently skipped).
    When a computed summary output (such as ``refund`` or ``amount_owed``) is explicitly
    ``None`` because the return is already uncertain or unsupported, threshold policies
    reading that unresolved output are skipped cleanly rather than blaming the user for a
    missing fact."""
    out = []
    already_blocked = bool(summary.get("uncertain_count") or summary.get("unsupported_count"))
    for p in policies:
        def resolve(n):
            if n not in summary:
                raise Missing({n})
            val = summary[n]
            if val is None:
                raise _UnresolvedSummaryOutput(n)
            return val
        try:
            if p.when.evaluate(resolve):
                out.append({"policy": p.id, "action": p.action, "reason": p.reason,
                            **({"authorities": p.authorities} if p.authorities else {})})
        except _UnresolvedSummaryOutput as exc:
            if not already_blocked:
                out.append({"policy": p.id, "action": "require_review",
                            "reason": f"policy could not be evaluated (computed output {exc.name} was not resolved); review required",
                            **({"authorities": p.authorities} if p.authorities else {})})
        except (Missing, ExprError) as exc:
            out.append({"policy": p.id, "action": "require_review",
                        "reason": f"policy could not be evaluated ({exc}); review required",
                        **({"authorities": p.authorities} if p.authorities else {})})
    return out


def record_client_decisions(decisions: list[dict]) -> list[dict]:
    """Keep informed client decisions with what was disclosed. They are documentation only."""
    out = []
    for d in decisions or []:
        if not d.get("decision"):
            continue
        out.append({"decision": d["decision"], "disclosed": list(d.get("disclosed", [])),
                    "by": d.get("by", ""), "date": d.get("date", ""),
                    "effect": "recorded; does not change any conclusion's classification or substitute for compliance"})
    return out
