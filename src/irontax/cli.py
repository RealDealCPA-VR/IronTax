"""IronTax command line. Every data command supports --json.

Exit codes: 0 ok · 1 error · 2 validation problems or a failed benchmark · 3 work product not releasable
"""
from __future__ import annotations

import argparse
import datetime as _dt
import importlib.metadata
import importlib.util
import json
import os
import platform
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import __version__
from .money import to_jsonable

_SECRET_ENV_VARS = (
    "IRONTAX_API_KEY",
    "IRONTAX_KEY",
    "IRONTAX_LLM_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
)

_CONFIG_ENV_VARS = (
    "IRONTAX_REQUIRE_AUTH",
    "IRONTAX_REQUIRE_ENCRYPTION",
    "IRONTAX_ALLOW_REMOTE",
    "IRONTAX_ZERO_DATA_RETENTION",
    "IRONTAX_HOME",
    "IRONTAX_EXTRACT_ROOT",
    "IRONTAX_CLIENTS",
    "IRONTAX_ALLOWED_HOSTS",
    "IRONTAX_VLLM_URL",
    "IRONTAX_OLLAMA_URL",
    "IRONTAX_LOCAL_URL",
    "IRONTAX_OPENAI_URL",
    "IRONTAX_LLM_BASE_URL",
    "IRONTAX_LLM_TIMEOUT",
    "IRONTAX_LLM_MAX_TOKENS",
)

_OPTIONAL_EXTRAS = ("pypdf", "anthropic", "cryptography", "gunicorn")


class _ExplicitYearAction(argparse.Action):
    """Stores --year and marks that the user supplied it explicitly (so list mode only filters when requested)."""

    def __call__(self, parser, namespace, values, option_string=None):
        setattr(namespace, self.dest, values)
        setattr(namespace, "_year_explicit", True)


def _out(data: Any, as_json: bool, text: str | None = None) -> None:
    if as_json or text is None:
        print(json.dumps(to_jsonable(data), indent=2, default=str))
    else:
        print(text)


def _load_json_arg(value: str) -> Any:
    """A JSON literal, or a path to a JSON file (accepts UTF-8 with or without BOM)."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("empty JSON argument")
    p = Path(value)
    if p.is_dir():
        raise ValueError(f"{value!r} is a directory, not a JSON file")
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8-sig"))
    stripped = value.lstrip("\ufeff \t\r\n")
    if not stripped.startswith(("{", "[")):
        raise ValueError(f"file not found: {value!r} (pass an existing JSON file or a JSON literal)")
    return json.loads(stripped)


def _require_json_object(value: Any, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object, got {type(value).__name__}")
    return value


def _assistant(args):
    if not getattr(args, "model", None):
        return None
    from .llm import Assistant, make_model
    return Assistant(make_model(args.model))


def cmd_calc(args) -> int:
    from .engine import evaluate
    from .knowledge import load_knowledge
    facts = _require_json_object(_load_json_arg(args.facts), "--facts")
    kb = load_knowledge()
    res = evaluate(kb.registry, args.year, facts, args.target)
    d = res.to_dict()
    if not args.trace:
        d.pop("trace")
    lines = [f"{k}: {v}" for k, v in to_jsonable(res.values).items()]
    lines += [f"{k}: abstained ({v})" for k, v in res.abstained.items()]
    if res.missing:
        lines.append("missing facts: " + ", ".join(res.missing))
    for g in res.guards_fired:
        lines.append(f"not implemented but may apply: {g['provision']}")
    for g in res.guards_undetermined:
        why = ("missing " + ", ".join(g["missing"])) if g["missing"] else g.get("reason", "")
        lines.append(f"not implemented and cannot be ruled out ({why}): {g['provision']}")
    if args.trace:
        lines += ["", "trace:"] + [f"  {s.rule} {s.line or s.step}: {s.expr} = {to_jsonable(s.result)}" for s in res.trace]
    _out(d, args.json, "\n".join(lines))
    return 0


def cmd_multiyear(args) -> int:
    from . import multiyear
    case = _require_json_object(_load_json_arg(args.case), "case")
    result = multiyear.simulate_years(case)
    text, data = multiyear.render_markdown(result), multiyear.to_dict(result)
    if args.out:
        Path(args.out).write_text(json.dumps(data, indent=2, default=str) if args.json else text, encoding="utf-8")
        print(f"wrote {args.out} ({len(result['years'])} years)")
    else:
        _out(data, args.json, text)
    return 0 if all(y["work_product"].releasable and not y["not_figured"] for y in result["years"]) else 3


def cmd_rollforward(args) -> int:
    from . import carryforward
    case = _require_json_object(_load_json_arg(args.case), "case")
    result = carryforward.roll_forward(case)
    data = carryforward.to_dict(result)
    if args.out:
        Path(args.out).write_text(json.dumps(data["next_year"], indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out}: {len(data['carried'])} carryovers into {data['next_year']['tax_year']}")
    _out(data, args.json, carryforward.render_markdown(result))
    return 0 if not result["not_figured"] else 3


def cmd_simulate(args) -> int:
    from . import flowthrough
    case = _require_json_object(_load_json_arg(args.case), "case")
    if args.year:
        case["tax_year"] = args.year
    result = flowthrough.simulate(case)
    text, data = flowthrough.render_markdown(result), flowthrough.to_dict(result)
    if args.out:
        Path(args.out).write_text(json.dumps(data, indent=2, default=str) if args.json else text, encoding="utf-8")
        print(f"wrote {args.out} (entity and {len(result['owners'])} owners)")
    else:
        _out(data, args.json, text)
    wps = [result["entity"]] + [o["work_product"] for o in result["owners"] if o["work_product"]]
    return 0 if all(wp.releasable for wp in wps) and not result["missing"] else 3


def cmd_payroll(args) -> int:
    from . import payroll
    case = _require_json_object(_load_json_arg(args.case), "case")
    if args.year:
        case["tax_year"] = args.year
    result = payroll.figure(case)
    text, data = payroll.render_markdown(result), payroll.to_dict(result)
    if args.out:
        Path(args.out).write_text(json.dumps(data, indent=2, default=str) if args.json else text, encoding="utf-8")
        print(f"wrote {args.out} ({len(payroll.work_products(result))} returns)")
    else:
        _out(data, args.json, text)
    return 0 if all(wp.releasable for wp in payroll.work_products(result)) and payroll.reconciled(result) else 3


def cmd_extract(args) -> int:
    """Facts from Forms W-2, W-2G, 1098, 1098-E, 1099-INT, 1099-DIV, 1099-G, 1099-MISC, 1099-NEC and 1099-R, and
    Form 1099-B sales as transactions (fillable IRS PDFs; others through --model)."""
    from . import documents
    from .knowledge import load_knowledge
    docs = [{"path": p} for p in args.documents] + [{"path": p, "owner": "spouse"} for p in args.spouse or []]
    ira = {Path(p).resolve() for p in args.ira or []}
    not_ira = {Path(p).resolve() for p in args.not_ira or []}
    docs += [{"path": p} for p in (args.ira or []) + (args.not_ira or [])
             if Path(p).resolve() not in {Path(d["path"]).resolve() for d in docs}]
    if not docs:
        print("usage: irontax extract <pdf...> [--spouse <pdf...>] [--ira <pdf...>] [--not-ira <pdf...>]",
              file=sys.stderr)
        return 1
    for d in docs:
        if Path(d["path"]).resolve() in ira | not_ira:
            d["ira"] = Path(d["path"]).resolve() in ira
    fielded, by_model, refused = [], {}, []
    for d in docs:
        try:
            documents.read_fields(d["path"])
            fielded.append(d)
        except documents.DocumentError as e:
            if args.model and "not a fillable IRS form" in str(e):
                by_model.update(documents.facts_by_model(d["path"], _assistant(args), load_knowledge()))
            else:
                refused.append(str(e))
    if refused:
        print("\n".join(f"error: {r}" for r in refused), file=sys.stderr)
        return 2
    out = documents.facts_from(fielded) if fielded else {"facts": {}, "documents": [], "not_placed": [],
                                                          "transactions": []}
    clash = sorted(set(out["facts"]) & set(by_model))
    if clash:
        print(f"error: {', '.join(clash)} come from both a fillable form and a model reading: give one", file=sys.stderr)
        return 2
    facts = {**out["facts"], **by_model}
    data = {"facts": {k: v.to_dict() for k, v in facts.items()}, "documents": out["documents"],
            "transactions": out["transactions"], "not_placed": out["not_placed"]}
    if args.case:
        case = _require_json_object(_load_json_arg(args.case), "--case")
        stated = sorted(set(case.get("facts") or {}) & set(facts))
        if stated:
            print(f"error: the case already states {', '.join(stated)}: the documents would replace it",
                  file=sys.stderr)
            return 2
        case.setdefault("facts", {}).update(data["facts"])
        case.setdefault("transactions", []).extend(out["transactions"])
        Path(args.save_case or args.case).write_text(json.dumps(to_jsonable(case), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.save_case or args.case} ({len(facts)} facts and {len(out['transactions'])} sales "
              f"from {len(docs)} documents)", file=sys.stderr)
    lines = [f"{k}: {v.value}  ({v.ref})" for k, v in sorted(facts.items())]
    lines += [f"sale: {t['description']}, {t['date_acquired']} to {t['date_sold']}, proceeds {t['proceeds']}, "
              f"cost {t['cost']}  ({t['source']})" for t in out["transactions"]]
    lines += [f"not placed: {n['form']} box {n['box']} {n['amount']} ({n['document']}): {n['why']}"
              for n in out["not_placed"]]
    _out(data, args.json, "\n".join(lines) or "no facts")
    return 0


def _answer(spec: dict, raw: str) -> Any:
    """A typed fact value from what the user typed (the fact schema's type)."""
    kind = spec.get("type")
    if kind == "bool":
        if raw.lower() in ("y", "yes", "true", "t", "1"):
            return True
        if raw.lower() in ("n", "no", "false", "f", "0"):
            return False
        raise ValueError("answer yes or no")
    if kind == "date":
        s = raw.strip()
        try:
            if len(s) != 10:
                raise ValueError()
            _dt.date.fromisoformat(s)
        except ValueError:
            raise ValueError("a date as YYYY-MM-DD") from None
        return s
    if spec.get("values"):
        if raw not in spec["values"]:
            raise ValueError("one of: " + ", ".join(map(str, spec["values"])))
        return raw
    if kind in ("money", "number", "rate", "count"):
        from decimal import Decimal, InvalidOperation
        try:
            d = Decimal(raw.replace(",", "").replace("$", ""))
        except InvalidOperation:
            raise ValueError("a number") from None
        return int(d) if kind == "count" or d == d.to_integral_value() else float(d)
    return raw


def ask_missing(case: dict, wp, kb, ask=input, say=print) -> int:
    """Ask for each missing fact the work product lists (the fact's description and type from the fact schema).
    Answers go into case["facts"] as client statements; a blank answer skips the fact. Returns how many were given."""
    from .capabilities import fact_schema
    schema = fact_schema(kb)
    given = 0
    for m in wp.to_dict()["missing_facts"]:
        name, spec = m["name"], schema.get(m["name"], {})
        hint = " (yes/no)" if spec.get("type") == "bool" else (
            " (YYYY-MM-DD)" if spec.get("type") == "date" else (
                " (" + "/".join(map(str, spec["values"])) + ")" if spec.get("values") else ""))
        say(f"\n{name}: {m.get('description') or spec.get('description', '')}")
        say("  needed for: " + ", ".join(m.get("needed_for", [])))
        while True:
            raw = ask(f"  {name}{hint}? ").strip()
            if not raw:
                break
            try:
                value = _answer(spec, raw)
            except ValueError as exc:
                say(f"  {exc}")
                continue
            case.setdefault("facts", {})[name] = {"value": value, "source": "client_statement",
                                                  "ref": "irontax resolve --ask"}
            given += 1
            break
    return given


def cmd_resolve(args) -> int:
    from . import mcp_server
    from .knowledge import load_knowledge
    from .pipeline import resolve
    case = _require_json_object(_load_json_arg(args.case), "case")
    if args.year:
        case["tax_year"] = args.year
    kb = load_knowledge()
    wp = resolve(case, kb, assistant=_assistant(args))
    if getattr(args, "ask", False):
        # Interview: ask for what IronTax is missing, resolve again, until nothing is missing or nothing is answered.
        # Questions go to stderr, so --json output on stdout stays clean; end of input answers blank.
        def ask(prompt):
            sys.stderr.write(prompt)
            sys.stderr.flush()
            return sys.stdin.readline().rstrip("\n")
        while wp.to_dict()["missing_facts"] and ask_missing(case, wp, kb, ask, lambda m: print(m, file=sys.stderr)):
            wp = resolve(case, kb, assistant=_assistant(args))
        if args.save_case:
            Path(args.save_case).write_text(json.dumps(case, indent=2, default=str), encoding="utf-8")
            print(f"wrote the case with the answers to {args.save_case}", file=sys.stderr)
    compact = bool(getattr(args, "compact", False))
    text = mcp_server._wp_to_markdown(wp, compact=compact)
    data = mcp_server._wp_to_dict(wp, kb, compact=compact)
    if args.client:
        from .workspace import Workspace, case_name
        ws = Workspace(args.client)
        name = case_name(case, Path(args.case).stem if Path(args.case).exists() else "case")
        ws.save_case(name, case)
        paths = ws.save_work_product(name, wp)
        print(f"saved to workspace {args.client}: " + ", ".join(p.name for p in paths), file=sys.stderr)
    if args.out:
        Path(args.out).write_text(json.dumps(data, indent=2, default=str) if args.json else text,
                                  encoding="utf-8")
        print(f"wrote {args.out} ({wp.classification}; releasable={wp.releasable})")
    else:
        _out(data, args.json, text)
    return 0 if wp.releasable else 3


def cmd_ask(args) -> int:
    from .pipeline import resolve
    facts = _require_json_object(_load_json_arg(args.facts), "--facts") if args.facts else {}
    case = {"tax_year": args.year, "question": args.question, "text": args.question, "facts": facts}
    assistant = _assistant(args)
    if assistant is None and not case["facts"]:
        print("No facts were given and no model is configured (--model) to extract them from the question.\n"
              "Give facts with --facts '{\"filing_status\": \"single\", \"wages\": 50000}' "
              "or a model, e.g. --model ollama:llama3.1", file=sys.stderr)
        return 1
    wp = resolve(case, assistant=assistant)
    _out(wp.to_dict(), args.json, wp.to_markdown())
    return 0 if wp.releasable else 3


def cmd_plan(args) -> int:
    from .planner import plan
    case = _require_json_object(_load_json_arg(args.case), "case")
    res = plan(case, objective=args.objective, max_actions=args.max_actions)
    _out(res.to_dict(), args.json, res.to_markdown())
    return 0


def cmd_rules(args) -> int:
    from . import mcp_server
    from .knowledge import load_knowledge
    kb = load_knowledge()
    if args.action == "validate":
        problems = kb.validate()
        _out({"problems": problems}, args.json, "\n".join(problems) or
             f"OK: {len(kb.registry.rules)} rules, {len(kb.store.authorities)} authorities, "
             f"{len(kb.issues.issues)} issues")
        return 2 if problems else 0
    if args.action in ("tree", "constraints"):
        from .explain import constraints, decision_tree, decision_tree_text
        if args.action == "tree" and not args.id:
            print("usage: irontax rules tree <rule_id>", file=sys.stderr)
            return 1
        ids = [args.id] if args.id else sorted(kb.registry.rules)
        missing = [i for i in ids if i not in kb.registry.rules]
        if missing:
            print(mcp_server._format_unknown_error("rule", missing[0], kb.registry.rules), file=sys.stderr)
            return 1
        if args.action == "tree":
            r = kb.registry.rules[ids[0]]
            _out(decision_tree(r), args.json, decision_tree_text(r))
        else:
            rows = [c for i in ids for c in constraints(kb.registry.rules[i])]
            _out(rows, args.json, "\n".join(f"{c['rule']:<34} {c['kind']:<15} {c['where']:<28} {c['predicate']}"
                                            for c in rows))
        return 0
    if args.action == "show":
        if not args.id:
            print("usage: irontax rules show <rule_id>", file=sys.stderr)
            return 1
        r = kb.registry.rules.get(args.id)
        if r is None:
            print(mcp_server._format_unknown_error("rule", args.id, kb.registry.rules), file=sys.stderr)
            return 1
        data = {**r.summary(), "notes": r.notes, "inputs": {k: v.description for k, v in r.inputs.items()},
                "steps": [{"name": s.name, "line": s.line, "expr": s.expr.source} for s in r.steps.values()],
                "params": {k: {str(y): to_jsonable(v) for y, v in p.by_year.items()} for k, p in r.params.items()},
                "exceptions": [{"id": e.id, "when": e.when.source, "value": e.value.source} for e in r.exceptions]}
        _out(data, args.json, json.dumps(to_jsonable(data), indent=2))
        return 0
    res = mcp_server._query_rules(
        kb,
        return_type=getattr(args, "return_type", None),
        kind=getattr(args, "kind", None),
        search=getattr(args, "search", None),
    )
    rows = res["rules"]
    _out(rows, args.json, "\n".join(f"{r['id']:<40} {r['kind']:<11} {r['years'][0]}-{r['years'][1]}  {r['title']}"
                                    for r in rows))
    return 0


def cmd_authorities(args) -> int:
    from . import mcp_server
    from .knowledge import load_knowledge
    kb = load_knowledge()
    store = kb.store
    if args.action == "verify":
        problems = store.verify()
        n = sum(1 for a in store.authorities.values() if a.verified)
        _out({"problems": problems}, args.json, "\n".join(problems) or
             f"OK: {n} verified excerpts match their source snapshots; "
             f"{len(store.authorities) - n} records are marked unverified")
        return 2 if problems else 0
    if args.action == "show":
        if not args.ids:
            print("usage: irontax authorities show <authority_id>", file=sys.stderr)
            return 1
        aid = args.ids[0]
        if aid not in store.authorities:
            print(mcp_server._format_unknown_error("authority", aid, store.authorities), file=sys.stderr)
            return 1
        a = store.get(aid).to_dict()
        _out(a, args.json, json.dumps(a, indent=2, ensure_ascii=False))
        return 0
    if args.action == "conflict":
        if len(args.ids) < 2:
            print("usage: irontax authorities conflict <id1> <id2> [...] [--year YEAR] [--jurisdiction US]",
                  file=sys.stderr)
            return 1
        for aid in args.ids:
            if aid not in store.authorities:
                print(mcp_server._format_unknown_error("authority", aid, store.authorities), file=sys.stderr)
                return 1
        jur = args.jurisdiction or "US"
        r = store.resolve_conflict(args.ids, args.year, jur, args.circuit, args.state)
        text = r["reasoning"] + [f"excluded {e['id']}: {e['reason']}" for e in r["excluded"]] + \
            [f"history: {n}" for n in r["notes"]]
        _out(r, args.json, "\n".join(text) or "no applicable authority")
        return 0
    res = mcp_server._query_authorities(
        kb,
        search=getattr(args, "search", None),
        auth_type=getattr(args, "auth_type", None),
        jurisdiction=args.jurisdiction,
        tax_year=args.year if getattr(args, "_year_explicit", False) else None,
    )
    rows = [{"id": a["id"], "citation": a["citation"], "type": a["type"], "verification": a["verification"]}
            for a in res["authorities"]]
    _out(rows, args.json, "\n".join(f"{r['id']:<24} {r['verification']:<10} {r['citation']}" for r in rows))
    return 0


def cmd_bench(args) -> int:
    from .bench import run
    cases = Path(args.cases)
    out = run(cases, include_tax_table=not args.no_table)
    m = out["metrics"]
    lines = [f"{k}: {v}" for k, v in m.items() if k != "evidence"]
    lines.append(f"evidence: {m['evidence']['source_proven_cases']} source-proven, "
                 f"{m['evidence']['hand_worked_cases']} hand-worked, {len(m['evidence']['invalid_cases'])} invalid")
    lines += [f"FAIL {r['id']}" for r in out["cases"] if not r["ok"]]
    # every published Tax Table and EIC Table value must match: a table accuracy below 1.0 fails the run
    tables = {k: v for k, v in m.items() if "table" in k and k.endswith("_accuracy") and isinstance(v, (int, float))}
    lines += [f"FAIL {k}: {v}" for k, v in tables.items() if v != 1]
    _out(out if args.json else m, args.json, "\n".join(lines))
    ok = m["cases_passed"] == m["cases_run"] and not m["evidence"]["invalid_cases"] and all(v == 1 for v in tables.values())
    return 0 if ok else 2


def cmd_capabilities(args) -> int:
    from .capabilities import capabilities, capabilities_markdown
    from .knowledge import load_knowledge
    kb = load_knowledge()
    md = capabilities_markdown(kb)
    if args.write:
        path = Path(args.write if isinstance(args.write, str) else "docs/CAPABILITIES.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(md, encoding="utf-8")
        print(f"wrote {path}")
        return 0
    _out(capabilities(kb), args.json, md)
    return 0


def cmd_knowledge(args) -> int:
    from . import assets
    if args.action == "save":
        if not args.case:
            print("usage: irontax knowledge save <case.json> --verified-by <name> --issue <issue>", file=sys.stderr)
            return 1
        case = _require_json_object(_load_json_arg(args.case), "case")
        path = assets.save_asset(case, verified_by=args.verified_by, issue=args.issue,
                                 counterexamples=_load_json_arg(args.counterexamples) if args.counterexamples else [])
        print(f"saved {path}")
        return 0
    if args.action == "mine":
        from .knowledge import KnowledgeBase
        from . import mining
        props = mining.mine(KnowledgeBase.load(), min_count=args.min_count)
        paths = mining.write(props) if args.write else []
        _out(props, args.json, "\n".join(f"{p['id']}: asked {p['asked']} times; authorities "
                                         f"{', '.join(p['authorities']) or '-'}" for p in props)
             or "no recurring research questions to propose")
        for path in paths:
            print(f"wrote {path}", file=sys.stderr)
        return 2 if props else 0
    if args.action == "regress":
        report = assets.regress()
        drift = [r for r in report if not r["ok"]]
        _out(report, args.json, "\n".join(f"{'OK  ' if r['ok'] else 'DRIFT'} {r['id']} {r.get('detail', '')}"
                                          for r in report) or "no knowledge assets")
        return 2 if drift else 0
    rows = assets.list_assets()
    _out(rows, args.json, "\n".join(f"{r['id']}  {r['issue']}  (verified by {r['verified_by']})" for r in rows)
         or "no knowledge assets")
    return 0


def cmd_export(args) -> int:
    from .integrations import to_irontrace, to_workpaper_csv
    from .pipeline import resolve
    case = _require_json_object(_load_json_arg(args.case), "case")
    wp = resolve(case)
    if args.format == "html":
        from .review import to_html
        text = to_html(wp.to_dict())
    else:
        text = to_irontrace(wp) if args.format == "irontrace" else to_workpaper_csv(wp)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(text)
    return 0


def cmd_sources(args) -> int:
    from .knowledge import KnowledgeBase
    from . import sources
    kb = KnowledgeBase.load()
    if args.action == "add":
        if not (args.location and args.id):
            print("usage: irontax sources add <file|url> --id <id> --title <title> --url <official url>", file=sys.stderr)
            return 1
        rep = sources.add_source(args.location, args.id, args.title or "", kb, url=args.url or "",
                                 publisher=args.publisher or "", replace=args.replace, mode=args.mode)
        _out(rep, args.json, json.dumps(rep, indent=2))
        print("Next: quote it in an authority record, then run `irontax authorities verify`.", file=sys.stderr)
        return 0
    if args.action == "impact":
        if not (args.location or "").strip():
            print("usage: irontax sources impact <source_id>", file=sys.stderr)
            return 1
        rep = sources.impact(args.location.strip(), kb)
        _out(rep, args.json, json.dumps(rep, indent=2))
        return 0
    if args.action == "check":
        changed = sources.check(kb)
        _out(changed, args.json, json.dumps(changed, indent=2) if changed else
             f"OK: {len(kb.store.sources)} snapshots match their recorded hashes")
        return 2 if changed else 0
    rows = [{"id": s.id, "title": s.title, "retrieved": s.retrieved, "url": s.url} for s in kb.store.sources.values()]
    _out(rows, args.json, "\n".join(f"{r['id']:<26} {r['retrieved']}  {r['title']}" for r in rows))
    return 0


def _default_watch_dir(kb) -> Path:
    home = os.environ.get("IRONTAX_HOME", "").strip()
    if home:
        return Path(home) / "watch"
    return kb.root / "watch"


def cmd_watch(args) -> int:
    from .knowledge import KnowledgeBase
    from . import watch
    kb = KnowledgeBase.load()
    rep = watch.watch(kb, fetch=watch.fetch_url, only=args.only or None, probe=not args.no_probe,
                      workers=args.workers)
    _out(rep, args.json, watch.render(rep))
    if args.report is not None:
        from .bench import load_cases
        cases_path = Path(args.cases)
        cases = load_cases(cases_path) if cases_path.exists() else []
        paths = watch.write_report(rep, kb, args.report or _default_watch_dir(kb), cases)
        print("wrote " + ", ".join(str(p) for p in paths), file=sys.stderr)
    attention = (rep["changed"], rep["placeholder"], rep["unreachable"], rep["finals_released"], rep["newer_years"])
    return 2 if any(attention) else 0


def cmd_newlaw(args) -> int:
    from .knowledge import KnowledgeBase
    from . import newlaw, watch
    kb = KnowledgeBase.load()
    todo = Path(args.todo).read_text(encoding="utf-8") if Path(args.todo).is_file() else ""
    rep = newlaw.scan(
        kb, watch.fetch_url, todo,
        count=args.bulletins,
        year=args.year,
        feeds=getattr(args, "feeds", None) or None,
        include_extra_feeds=bool(getattr(args, "include_extra_feeds", False)),
    )
    _out(rep, args.json, newlaw.render(rep))
    if args.report is not None:
        paths = newlaw.write_report(rep, args.report or _default_watch_dir(kb))
        print("wrote " + ", ".join(str(p) for p in paths), file=sys.stderr)
    return 2 if rep["entries"] or rep["errors"] else 0


def cmd_research(args) -> int:
    from .knowledge import KnowledgeBase
    from . import research
    assistant = _assistant(args)
    rep = research.research(
        KnowledgeBase.load(), args.question, assistant,
        top=args.top,
        tax_year=getattr(args, "year", None),
        jurisdiction=getattr(args, "jurisdiction", None),
    )
    _out(rep, args.json, research.render(rep))
    if assistant is not None:
        from .mining import log
        log(rep, assistant.home)          # a synthesized answer is logged for pattern mining (TODO 11.4)
    return 0


def _load_wp(args) -> tuple[dict, Any]:
    """A work product dict from a JSON file, or from a client workspace; plus a save function."""
    if args.client:
        from .workspace import Workspace
        ws = Workspace(args.client)
        return ws.load_work_product(args.target), (lambda d: ws.update_work_product(args.target, d))
    path = Path(args.target)
    wp = json.loads(path.read_text(encoding="utf-8-sig"))
    return wp, (lambda d: [path.write_text(json.dumps(d, indent=2, default=str), encoding="utf-8") and path])


def cmd_signoff(args) -> int:
    from .review import sign_off, signoff_status
    wp, save = _load_wp(args)
    if args.status:
        rows = signoff_status(wp)
        _out(rows, args.json, "\n".join(f"{'valid' if r['valid'] else 'STALE'}  {r['at']}  {r['reviewer']}  "
                                        f"{r['decision']}  {', '.join(r['scope'])}" for r in rows) or "no sign-offs")
        return 0 if all(r["valid"] for r in rows) else 2
    rec = sign_off(wp, args.reviewer, args.decision, role=args.role or "", notes=args.notes or "",
                   scope=[x.strip() for x in args.scope.split(",")] if args.scope else None)
    save(wp)
    _out(rec, args.json, f"recorded: {rec['reviewer']} {rec['decision']} at {rec['at']}")
    return 0


def cmd_memo(args) -> int:
    from .review import to_html
    wp, _ = _load_wp(args)
    text = to_html(wp)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(text)
    return 0


def cmd_client(args) -> int:
    from .workspace import Workspace, generate_key, list_clients
    if args.action == "keygen":
        print(generate_key())
        print("Keep this key outside the workspace; set IRONTAX_KEY to use it.", file=sys.stderr)
        return 0
    if args.action == "list":
        rows = list_clients()
        _out(rows, args.json, "\n".join(rows) or "no client workspaces")
        return 0
    if not args.id:
        print("give a client id", file=sys.stderr)
        return 1
    ws = Workspace(args.id)
    if args.action == "init":
        print(f"workspace {ws.init()} ({'encrypted' if ws.encrypted else 'not encrypted'})")
        return 0
    if args.action == "rotate":
        rotated = ws.rotate_keys()
        data = {"client": ws.client_id, "rotated": [p.name for p in rotated], "count": len(rotated)}
        _out(data, args.json, f"rotated {len(rotated)} encrypted file(s) in workspace {ws.client_id}")
        return 0
    _out(ws.files(), args.json, json.dumps(ws.files(), indent=2))
    return 0


def _sanitize_env_value(name: str, val: str) -> str:
    if name.endswith("_URL"):
        parsed = urllib.parse.urlsplit(val)
        if parsed.username or parsed.password:
            host = parsed.hostname or ""
            port = f":{parsed.port}" if parsed.port else ""
            netloc = f"<redacted>@{host}{port}"
            return urllib.parse.urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))
    return val


def _probe_http_json(url: str, headers: dict[str, str] | None = None, timeout: float = 3.0) -> dict:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return {"url": url, "reachable": False, "error": "invalid http(s) URL"}
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(65536).decode("utf-8", "replace")
            info: dict[str, Any] = {"url": url, "reachable": True, "status": resp.status}
            try:
                body = json.loads(raw)
                if isinstance(body, dict):
                    if "data" in body and isinstance(body["data"], list):
                        info["models"] = [m.get("id") for m in body["data"][:10] if isinstance(m, dict) and m.get("id")]
                    elif "ok" in body or "ready" in body:
                        info["body"] = body
            except ValueError:
                pass
            return info
    except urllib.error.HTTPError as exc:
        return {"url": url, "reachable": True, "status": exc.code, "error": f"HTTP {exc.code}"}
    except Exception as exc:
        return {"url": url, "reachable": False, "error": f"{type(exc).__name__}: {exc}"}


def cmd_doctor(args) -> int:
    from . import mcp_server
    from .knowledge import load_knowledge

    kb = load_knowledge()
    status = mcp_server._kb_status(kb)
    val_problems = kb.validate()
    ver_problems = kb.store.verify()
    kb_ok = not val_problems and not ver_problems

    extras: dict[str, dict[str, Any]] = {}
    for pkg in _OPTIONAL_EXTRAS:
        spec = importlib.util.find_spec(pkg)
        ver: str | None = None
        if spec is not None:
            try:
                ver = importlib.metadata.version(pkg)
            except importlib.metadata.PackageNotFoundError:
                ver = "installed"
        extras[pkg] = {"installed": spec is not None, "version": ver}

    pdftotext_path = shutil.which("pdftotext")
    tools_info = {"pdftotext": {"available": pdftotext_path is not None, "path": pdftotext_path}}

    env_info: dict[str, str] = {}
    for name in _SECRET_ENV_VARS:
        env_info[name] = "set" if os.environ.get(name, "").strip() else "unset"
    for name in _CONFIG_ENV_VARS:
        raw = os.environ.get(name, "").strip()
        env_info[name] = _sanitize_env_value(name, raw) if raw else "unset"

    probes: dict[str, Any] = {}
    probe_failed = False

    if getattr(args, "check_llm", False):
        llm_targets: list[tuple[str, str]] = []
        for provider, var, default_url in (
            ("vllm", "IRONTAX_VLLM_URL", "http://127.0.0.1:8000/v1"),
            ("ollama", "IRONTAX_OLLAMA_URL", "http://127.0.0.1:11434/v1"),
            ("local", "IRONTAX_LOCAL_URL", ""),
        ):
            configured = os.environ.get(var, "").strip()
            if configured:
                llm_targets.append((provider, configured))
            elif default_url and not any(os.environ.get(v, "").strip() for v in ("IRONTAX_VLLM_URL", "IRONTAX_OLLAMA_URL", "IRONTAX_LOCAL_URL")):
                llm_targets.append((provider, default_url))
        llm_headers: dict[str, str] = {}
        llm_key = os.environ.get("IRONTAX_LLM_API_KEY", "").strip()
        if llm_key:
            llm_headers["Authorization"] = f"Bearer {llm_key}"
        llm_results = []
        for provider, base in llm_targets:
            res = _probe_http_json(base.rstrip("/") + "/models", headers=llm_headers)
            llm_results.append({"provider": provider, **res})
        probes["llm"] = llm_results
        if llm_results and not any(r["reachable"] for r in llm_results):
            probe_failed = True

    if getattr(args, "url", None):
        base = args.url.rstrip("/")
        srv_headers: dict[str, str] = {}
        api_key = os.environ.get("IRONTAX_API_KEY", "").strip()
        if api_key:
            srv_headers["Authorization"] = f"Bearer {api_key}"
        health = _probe_http_json(base + "/api/health")
        ready = _probe_http_json(base + "/api/ready", headers=srv_headers)
        probes["server"] = {"url": base, "health": health, "ready": ready}
        if not (health.get("reachable") and health.get("status") == 200):
            probe_failed = True

    report: dict[str, Any] = {
        "ok": kb_ok and not probe_failed,
        "version": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "knowledge": {
            "ok": kb_ok,
            "knowledge_sha256": status["knowledge_sha256"],
            "tax_years": status["tax_years"],
            "jurisdictions": status["jurisdictions"],
            "counts": status["counts"],
            "validation_problems": val_problems,
            "verification_problems": ver_problems,
        },
        "optional_dependencies": extras,
        "tools": tools_info,
        "environment": env_info,
    }
    if probes:
        report["probes"] = probes

    c = status["counts"]
    lines = [
        f"IronTax {__version__} · Python {report['python']} ({report['platform']})",
        f"Knowledge base: {'OK' if kb_ok else 'PROBLEMS'} · sha256 {status['knowledge_sha256'][:16]}…",
        f"  years: {', '.join(map(str, status['tax_years']))} · jurisdictions: {', '.join(status['jurisdictions'])}",
        f"  rules: {c['rules']} ({c['calculation_rules']} calc, {c['guards']} guards) · inputs: {c['inputs']}",
        f"  authorities: {c['verified']}/{c['authorities']} verified ({c['draft_authorities']} drafts) · sources: {c['sources']}",
        "Optional extras: " + ", ".join(
            f"{k}={'yes (' + v['version'] + ')' if v['installed'] else 'no'}" for k, v in extras.items()
        ),
        f"Tools: pdftotext={'available (' + pdftotext_path + ')' if pdftotext_path else 'not found'}",
        "Environment (secrets masked):",
    ]
    for k, v in env_info.items():
        if v != "unset" or k in ("IRONTAX_API_KEY", "IRONTAX_KEY", "IRONTAX_REQUIRE_AUTH", "IRONTAX_REQUIRE_ENCRYPTION", "IRONTAX_ALLOW_REMOTE"):
            lines.append(f"  {k}: {v}")
    if "llm" in probes:
        lines.append("LLM probes:")
        for r in probes["llm"]:
            st = f"OK (HTTP {r.get('status')})" if r["reachable"] else f"UNREACHABLE ({r.get('error')})"
            lines.append(f"  {r['provider']} ({r['url']}): {st}")
    if "server" in probes:
        sv = probes["server"]
        lines.append(f"Server probe ({sv['url']}): health={sv['health'].get('status') or sv['health'].get('error')}, "
                     f"ready={sv['ready'].get('status') or sv['ready'].get('error')}")

    _out(report, args.json, "\n".join(lines))
    return 0 if report["ok"] else 2


def cmd_serve(args) -> int:
    from .rest import serve
    serve(args.host, args.port, api_key=args.api_key, allowed_hosts=args.allowed_hosts,
          cors_origins=args.cors_origins)
    return 0


def cmd_mcp(args) -> int:
    from .mcp_server import main
    main()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="irontax", description="Local-first tax intelligence engine")
    p.add_argument("--version", action="version", version=f"irontax {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("--json", action="store_true", help="machine-readable output")
        sp.set_defaults(fn=fn)
        return sp

    sp = add("calc", cmd_calc, "deterministic calculation with trace")
    sp.add_argument("--year", type=int, required=True)
    sp.add_argument("--facts", required=True, help="JSON object or path to a JSON file")
    sp.add_argument("--target", action="append", required=True, help="output to compute (repeatable)")
    sp.add_argument("--trace", action="store_true")

    sp = add("resolve", cmd_resolve, "full ten-stage resolution of a case file -> work product")
    sp.add_argument("case", help="case JSON file or literal: {tax_year, facts, question?, text?}")
    sp.add_argument("--year", type=int)
    sp.add_argument("--out")
    sp.add_argument("--compact", action="store_true",
                    help="compact output (~95%% smaller JSON / concise Markdown without full trace)")
    sp.add_argument("--client", help="also save the case and work product in this client workspace")
    sp.add_argument("--ask", action="store_true",
                    help="ask for each missing fact in the terminal and resolve again (blank skips)")
    sp.add_argument("--save-case", help="with --ask: write the case, with the answers, to this file")
    sp.add_argument("--model", help="optional LLM: vllm:<model>, ollama:<model>, local:<model>, "
                                    "openai:<model>, anthropic[:model] (default claude-opus-5-5; needs IRONTAX_ALLOW_REMOTE=1)")

    sp = add("multiyear", cmd_multiyear, "consecutive years, each carrying the state the year before leaves")
    sp.add_argument("case", help='case JSON file: {"years": [case, case, ...]}')
    sp.add_argument("--out")

    sp = add("rollforward", cmd_rollforward, "carry a return's carryovers and K-1 basis into next year's facts")
    sp.add_argument("case", help="case JSON file for this year")
    sp.add_argument("--out", help="write next year's case skeleton (facts and K-1 carry keys) to this file")

    sp = add("simulate", cmd_simulate, "partnership, S corporation, estate or trust return with its owners' or beneficiaries' K-1s and Forms 1040")
    sp.add_argument("case", help='case JSON file: {tax_year, "return": "1065" or "1120S", facts, owners: [...]}')
    sp.add_argument("--year", type=int)
    sp.add_argument("--out")

    sp = add("payroll", cmd_payroll, "Forms 941 or 944, 940, W-2 and W-3 from employees' pay (or Schedule H)")
    sp.add_argument("case", help='case JSON file: {tax_year, employees: [{name, quarters: [...]}], ...}; '
                                 '"household": true for Schedule H')
    sp.add_argument("--year", type=int)
    sp.add_argument("--out")

    sp = add("extract", cmd_extract, "facts from Forms W-2, W-2G, 1098, 1098-E, 1099-INT, 1099-DIV, 1099-G, "
                                       "1099-MISC, 1099-NEC and 1099-R, and 1099-B sales (fillable IRS PDFs)")
    sp.add_argument("documents", nargs="*", help="the taxpayer's PDFs")
    sp.add_argument("--spouse", nargs="+", help="the spouse's PDFs")
    sp.add_argument("--ira", nargs="+", help="Forms 1099-R from an IRA (box 7 IRA/SEP/SIMPLE checked)")
    sp.add_argument("--not-ira", nargs="+", dest="not_ira", help="Forms 1099-R from a pension or annuity plan")
    sp.add_argument("--case", help="add the facts to this case JSON file (refused if it states one already)")
    sp.add_argument("--save-case", dest="save_case", help="write the case here instead of over --case")
    sp.add_argument("--model", help="read a PDF without form fields with this LLM (as resolve --model); its facts "
                                    "are proposals to confirm")

    sp = add("ask", cmd_ask, "ask a question (facts via --facts, or extracted by --model)")
    sp.add_argument("question")
    sp.add_argument("--year", type=int, default=2026)
    sp.add_argument("--facts")
    sp.add_argument("--model")

    sp = add("plan", cmd_plan, "search planning alternatives for an objective")
    sp.add_argument("case")
    sp.add_argument("--objective", default="minimize_total_tax")
    sp.add_argument("--max-actions", type=int, default=2)

    sp = add("rules", cmd_rules, "list, show, validate rules; tree = decision tree; constraints = predicates")
    sp.add_argument("action", choices=["list", "show", "validate", "tree", "constraints"], nargs="?", default="list")
    sp.add_argument("id", nargs="?")
    sp.add_argument("--search", help="filter rules list by substring/keyword match")
    sp.add_argument("--return", dest="return_type", help="filter rules list by return type (e.g. 1040, 1120, CA)")
    sp.add_argument("--kind", choices=["calculation", "guard"], help="filter rules list by rule kind")

    sp = add("authorities", cmd_authorities, "list, show, verify authorities or resolve a conflict")
    sp.add_argument("action", choices=["list", "show", "verify", "conflict"], nargs="?", default="list")
    sp.add_argument("ids", nargs="*")
    sp.add_argument("--year", type=int, default=2026, action=_ExplicitYearAction)
    sp.add_argument("--jurisdiction", default=None, help="jurisdiction (e.g. US, US-CA; conflict defaults to US)")
    sp.add_argument("--search", help="filter authorities list by substring/keyword match")
    sp.add_argument("--type", dest="auth_type", help="filter authorities list by type (e.g. statute, form_draft)")
    sp.add_argument("--circuit", help="the taxpayer's circuit (1-11, DC)")
    sp.add_argument("--state", help="the taxpayer's legal residence or principal place of business: finds the circuit")

    sp = add("bench", cmd_bench, "run the benchmark corpus and metrics")
    sp.add_argument("--cases", default="benchmarks/cases")
    sp.add_argument("--no-table", action="store_true", help="skip the full IRS Tax Table check")

    sp = add("capabilities", cmd_capabilities, "capability matrix generated from the registry")
    sp.add_argument("--write", nargs="?", const=True, help="write docs/CAPABILITIES.md (or the given path)")

    sp = add("knowledge", cmd_knowledge, "knowledge assets: list, save (human-verified), regress, mine")
    sp.add_argument("action", choices=["list", "save", "regress", "mine"], nargs="?", default="list")
    sp.add_argument("--min-count", type=int, default=3, help="mine: how often a question must recur (default 3)")
    sp.add_argument("--write", action="store_true", help="mine: write the proposals under IRONTAX_HOME/proposals/")
    sp.add_argument("case", nargs="?")
    sp.add_argument("--verified-by")
    sp.add_argument("--issue")
    sp.add_argument("--counterexamples")

    sp = add("export", cmd_export, "export a resolved case (irontrace JSONL, IronXL workpaper CSV, or HTML memo)")
    sp.add_argument("case")
    sp.add_argument("--format", choices=["irontrace", "workpaper", "html"], default="irontrace")
    sp.add_argument("--out")

    sp = add("signoff", cmd_signoff, "record a reviewer's sign-off on a work product (or --status)")
    sp.add_argument("target", help="work product JSON file, or its name with --client")
    sp.add_argument("--client")
    sp.add_argument("--reviewer")
    sp.add_argument("--decision", choices=["approved", "changes_requested", "rejected"])
    sp.add_argument("--role")
    sp.add_argument("--notes")
    sp.add_argument("--scope", help="comma-separated conclusion names (default: all)")
    sp.add_argument("--status", action="store_true", help="list sign-offs and whether they are still valid")

    sp = add("memo", cmd_memo, "printable HTML memo of a stored work product (with its sign-offs)")
    sp.add_argument("target", help="work product JSON file, or its name with --client")
    sp.add_argument("--client")
    sp.add_argument("--out")

    sp = add("sources", cmd_sources, "source snapshots: list, add <file|url>, check (changed?), impact <id>")
    sp.add_argument("action", choices=["list", "add", "check", "impact"], nargs="?", default="list")
    sp.add_argument("location", nargs="?", help="file or URL to add, or the source id for impact")
    sp.add_argument("--id")
    sp.add_argument("--title")
    sp.add_argument("--url", help="official URL of the document (required for a local file)")
    sp.add_argument("--publisher")
    sp.add_argument("--replace", action="store_true", help="record a new version of an existing source")
    sp.add_argument("--mode", choices=["layout", "flow", "raw"], default="layout",
                    help="PDF text extraction: layout (forms, tables), flow (multi-column text), raw (row per line)")

    sp = add("watch", cmd_watch, "re-fetch every stored source and look for newer IRS releases (changes nothing)")
    sp.add_argument("--only", nargs="+", metavar="ID", help="watch only these source ids")
    sp.add_argument("--no-probe", action="store_true", help="skip the final-release and next-year probes")
    sp.add_argument("--workers", type=int, default=4, help="parallel fetches (default 4)")
    sp.add_argument("--report", nargs="?", const="", metavar="DIR",
                    help="also write <date>.json and <date>.md (default directory: knowledge/watch/)")
    sp.add_argument("--cases", default="benchmarks/cases", help="benchmark cases, for --report")

    sp = add("newlaw", cmd_newlaw, "new Internal Revenue Bulletin items and title 26 public laws, mapped to rules")
    sp.add_argument("--bulletins", type=int, default=4, help="how many of the latest bulletins (default 4)")
    sp.add_argument("--year", type=int, help="the session of Congress meeting in this year (default: this year)")
    sp.add_argument("--feeds", nargs="+",
                    choices=["irb", "public_laws", "federal_register", "irs_newsroom", "tax_court"],
                    help="select specific new-law feeds to scan")
    sp.add_argument("--include-extra-feeds", action="store_true",
                    help="include federal_register, irs_newsroom, and tax_court feeds")
    sp.add_argument("--todo", default="TODO.md", help="the TODO file whose open items are matched")
    sp.add_argument("--report", nargs="?", const="", metavar="DIR",
                    help="also write new-law-<date>.json and .md (default directory: knowledge/watch/)")

    sp = add("research", cmd_research, "passages of the stored official sources for a question no rule covers")
    sp.add_argument("question")
    sp.add_argument("--top", type=int, default=8, help="passages to return (default 8)")
    sp.add_argument("--year", type=int, default=None, help="filter passages to this tax year")
    sp.add_argument("--jurisdiction", default=None, help="filter passages to this jurisdiction (e.g. US, US-CA)")
    sp.add_argument("--model", help="optional LLM to synthesize an answer; every quote it gives is verified")

    sp = add("client", cmd_client, "client workspaces under clients/ (git-ignored; IRONTAX_KEY encrypts)")
    sp.add_argument("action", choices=["list", "init", "show", "keygen", "rotate"], nargs="?", default="list")
    sp.add_argument("id", nargs="?")

    sp = add("doctor", cmd_doctor, "diagnose IronTax installation, KB health, optional extras, env, and probes")
    sp.add_argument("--check-llm", action="store_true", help="probe configured local vLLM/Ollama/local LLM endpoint")
    sp.add_argument("--url", help="probe a running IronTax server URL (/api/health and /api/ready)")

    sp = add("serve", cmd_serve, "REST API + Streamable HTTP MCP (/mcp) + local GUI (127.0.0.1)")
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8765)
    sp.add_argument("--allowed-hosts", default=None,
                    help="comma-separated allowed Host headers (default: IRONTAX_ALLOWED_HOSTS or localhost only)")
    sp.add_argument("--api-key", default=None,
                    help="Bearer API key (prefer IRONTAX_API_KEY env var over CLI flag)")
    sp.add_argument("--cors-origins", default=None,
                    help="comma-separated allowed CORS origins (default: IRONTAX_CORS_ORIGINS)")

    add("mcp", cmd_mcp, "MCP server over stdio")
    return p


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except Exception as exc:  # report, don't dump a traceback on the user
        from .errors import IronTaxError
        if isinstance(exc, (IronTaxError, ValueError, KeyError, TypeError, json.JSONDecodeError, OSError)):
            print(f"error: {exc}", file=sys.stderr)
            return 1
        raise
