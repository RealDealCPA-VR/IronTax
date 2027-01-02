"""Knowledge assets: a resolved fact pattern a named person has verified, kept as a regression test.

The engine cannot certify its own output, so an asset is saved only with ``verified_by``. Each
asset stores the fact pattern, the issue, the executable rules and authorities it relied on, the
conclusion, counterexamples (fact variations that must lead elsewhere) and the tax years the
rules cover. ``regress()`` re-runs every asset and reports drift.
"""
from __future__ import annotations

import copy
import datetime as _dt
import hashlib
import json
from pathlib import Path
from typing import Any

from . import __version__
from .errors import IronTaxError
from .knowledge import KnowledgeBase, load_knowledge
from .money import to_jsonable


def _dir(directory: str | Path | None, kb: KnowledgeBase) -> Path:
    return Path(directory) if directory else kb.root / "assets"


def save_asset(case: dict, verified_by: str | None, issue: str | None, counterexamples: list[dict] | None = None,
               directory: str | Path | None = None, kb: KnowledgeBase | None = None) -> Path:
    from .pipeline import resolve
    kb = kb or load_knowledge()
    if not (verified_by or "").strip():
        raise IronTaxError("a knowledge asset needs a named human verifier (--verified-by); "
                           "the engine cannot certify its own output")
    issue_ids = {i.id for i in kb.issues.issues}
    if issue not in issue_ids:
        raise IronTaxError(f"unknown issue {issue!r}; choose from {sorted(issue_ids)}")
    if not isinstance(case, dict) or "tax_year" not in case or isinstance(case["tax_year"], bool) \
            or not isinstance(case["tax_year"], int):
        raise IronTaxError("case must be an object with an integer tax_year")
    wp = resolve(case, kb)
    calc = wp.calculation
    if not calc["complete"]:
        raise IronTaxError("the case does not resolve completely (missing facts or abstentions); "
                           "an incomplete result cannot become a knowledge asset")
    rules = calc["rules_applied"]
    years = [kb.registry.rules[r].years for r in rules]
    window = [max(y[0] for y in years), min(y[1] for y in years)] if years else [case["tax_year"]] * 2
    if any(kb.registry.rules[r].params for r in rules):
        # The expected values rest on that year's parameters (rates, amounts), so a rule that also
        # covers other years does not carry the asset's conclusion to them.
        window = [int(case["tax_year"])] * 2
    facts = to_jsonable(case.get("facts") or {})
    extra_case = to_jsonable({k: v for k, v in case.items() if k not in ("facts", "tax_year", "question")})
    digest_input = [issue, case["tax_year"], facts] + ([extra_case] if extra_case else [])
    digest = hashlib.sha256(json.dumps(digest_input, sort_keys=True, default=str)
                            .encode()).hexdigest()[:10]
    asset = {
        "id": f"{issue}-{case['tax_year']}-{digest}", "issue": issue, "tax_year": int(case["tax_year"]),
        "question": case.get("question", ""), "facts": facts,
        **({"case": extra_case} if extra_case else {}),
        "rules": rules, "authorities": calc["authorities"],
        "conclusion": {c.name: {"value": to_jsonable(c.value), "classification": c.classification}
                       for c in wp.conclusions},
        "expected": calc["values"], "counterexamples": counterexamples or [], "applies_to": window,
        "verified_by": verified_by.strip(), "verified_on": _dt.date.today().isoformat(),
        "engine_version": __version__,
    }
    out = _dir(directory, kb)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{asset['id']}.json"
    path.write_text(json.dumps(asset, indent=2), encoding="utf-8")
    return path


def list_assets(directory: str | Path | None = None, kb: KnowledgeBase | None = None) -> list[dict]:
    kb = kb or load_knowledge()
    d = _dir(directory, kb)
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))] if d.exists() else []


def _check(asset: dict, kb: KnowledgeBase) -> tuple[bool, str]:
    from .pipeline import resolve
    year = asset["tax_year"]
    expected: dict[str, Any] = asset["expected"]
    base_case = {**copy.deepcopy(asset.get("case") or {}), "tax_year": year,
                 "facts": copy.deepcopy(asset.get("facts") or {})}
    try:
        wp = resolve(base_case, kb)
    except Exception as exc:
        return False, f"no longer resolves: {exc}"
    calc = wp.calculation
    if not calc["complete"]:
        missing = calc.get("missing_facts") or []
        abstained = calc.get("abstained") or {}
        return False, "no longer resolves: " + "; ".join(
            [f"missing {', '.join(missing)}"] * bool(missing) + [f"{k}: {v}" for k, v in abstained.items()])
    got = to_jsonable(calc["values"])
    diffs = [f"{k}: expected {v}, got {got.get(k)}" for k, v in expected.items() if got.get(k) != v]
    if diffs:
        return False, "; ".join(diffs)
    expected_got = {k: got.get(k) for k in expected}
    for i, cx in enumerate(asset.get("counterexamples", [])):
        if not isinstance(cx, dict):
            return False, f"counterexample {i + 1}: must be an object"
        cx_case = copy.deepcopy(base_case)
        for k, v in cx.items():
            if k == "note":
                continue
            if k == "facts":
                if not isinstance(v, dict):
                    return False, f"counterexample {i + 1} ({cx.get('note', '')}): facts must be an object"
                cx_case["facts"].update(v)
            else:
                cx_case[k] = copy.deepcopy(v)
        try:
            wp2 = resolve(cx_case, kb)
        except Exception:
            continue
        calc2 = wp2.calculation
        if calc2["complete"]:
            got2 = to_jsonable(calc2["values"])
            if {k: got2.get(k) for k in expected} == expected_got:
                return False, f"counterexample {i + 1} ({cx.get('note', '')}) no longer leads to a different result"
    return True, ""


def regress(directory: str | Path | None = None, kb: KnowledgeBase | None = None) -> list[dict]:
    kb = kb or load_knowledge()
    report = []
    for a in list_assets(directory, kb):
        ok, detail = _check(a, kb)
        report.append({"id": a["id"], "ok": ok, "detail": detail, "verified_by": a["verified_by"]})
    return report
