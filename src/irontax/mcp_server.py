"""Dependency-free MCP server: JSON-RPC 2.0 over stdio and Streamable HTTP (``POST /mcp``).

Same engine as the CLI and SDK. Results are JSON. Document extraction accepts base64 PDFs
(safe for remote Docker/AI servers) or sandboxed local paths (blocking UNC paths and enforcing
``IRONTAX_EXTRACT_ROOT`` when configured or in server mode).
"""
from __future__ import annotations

import base64
from contextvars import ContextVar
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from . import __version__
from .money import to_jsonable

PROTOCOL = "2025-06-18"
MAX_PLAN_ACTIONS = 20
MAX_JSON_DEPTH = 64
MAX_BATCH_SIZE = 50
DEFAULT_AUTHORITY_TAX_YEAR = 2026

_IN_HTTP_TRANSPORT: ContextVar[bool] = ContextVar("_IN_HTTP_TRANSPORT", default=False)

_WINDOWS_RESERVED = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})

_FACTS = {
    "type": "object",
    "description": "Facts keyed by name (see irontax_fact_schema). A value may be plain or "
                   "{value, source: document|client_statement|assumption|computed|user, ref}.",
}

_RETURN_TYPES = (
    "1040", "1120", "1041", "1065", "1120S",
    "941", "944", "940", "945", "943",
    "941X", "944X", "943X", "CT1X", "CT1",
    "709", "706", "990T", "2290", "720", "8849",
)

# Case array keys accepted across IronTax returns (Form 1040, 1120, 1041, 709, 706, 990-T, 2290, 720, 8849, etc.).
CASE_LISTS = (
    "transactions", "partnership_k1s", "s_corporation_k1s", "estate_trust_k1s", "fiduciary_k1s",
    "rentals", "assets", "casualties", "property_sales", "installment_sales", "like_kind_exchanges",
    "form_8814_children", "students", "vehicles", "weight_increases", "credits", "automobiles",
    "pfics", "cfcs", "fuel_claims", "gifts", "spouse_gifts", "prior_periods", "lifetime_gifts",
    "schedule_r1", "unrelated_trades", "distributions", "debt_financed_stock", "positions",
    "client_decisions", "chemicals", "imported_substances", "odcs", "odc_products", "odc_floor_stocks",
    "owners", "employees", "beneficiaries",
)

INSTRUCTIONS = (
    "IronTax computes tax returns from facts and never guesses. Work in this order: (1) call irontax_fact_schema "
    "once to learn the fact names; (2) call irontax_resolve (or irontax_calculate) with the facts the user gave; "
    "(3) when the result lists missing_facts, or a calculation abstains with a reason, ask the user for exactly those "
    "facts in plain words, using each fact's description, and call again with the answers. Never fill a missing fact "
    "with an assumption the user did not make. A reason that names a provision IronTax does not figure is a refusal: "
    "tell the user, do not work around it. Report figures with the authorities IronTax cites. Use irontax_simulate "
    "for flow-through entity+owner/beneficiary cases and irontax_payroll for employer/household payroll cases.")

TOOLS = {
    "irontax_fact_schema": {
        "description": "List every fact IronTax rules can use: type, description, default (assumed if omitted), elections.",
        "inputSchema": {"type": "object", "properties": {}}},
    "irontax_calculate": {
        "description": "Deterministic calculation for a tax year with a full mathematical trace. Missing facts are "
                       "reported in missing_facts, never guessed: ask the user for them and call again. Unsupported "
                       "years and provisions abstain with a reason. Facts only; for K-1s, rentals and other lists use "
                       "irontax_resolve.",
        "inputSchema": {"type": "object", "required": ["tax_year", "facts", "targets"], "properties": {
            "tax_year": {"type": "integer"}, "facts": _FACTS,
            "targets": {"type": "array", "items": {"type": "string"}},
            "include_trace": {"type": "boolean"}}}},
    "irontax_resolve": {
        "description": "Full ten-stage case resolution: issues, authorities, calculations, alternatives, independent "
                       "challenge, validation, classified conclusions and escalations (a work product). Takes the "
                       "whole case across all supported returns ('return' defaults to '1040'): facts plus case lists "
                       "(Schedule K-1s, transactions, rentals, assets, gifts, unrelated_trades, distributions, vehicles, "
                       "fuel_claims, chemicals, etc.). When the work product lists missing facts or questions, ask the "
                       "user for those and call again.",
        "inputSchema": {"type": "object", "required": ["tax_year", "facts"], "properties": {
            "tax_year": {"type": "integer"},
            "return": {"type": "string", "enum": list(_RETURN_TYPES),
                       "description": "Return type to prepare (default '1040')."},
            "facts": _FACTS,
            "question": {"type": "string"},
            "text": {"type": "string"},
            "id": {"type": "string"},
            "jurisdiction": {"type": "string"},
            "format": {"type": "string", "enum": ["json", "markdown"]},
            "depreciation": {"type": "object", "description": "Form 4562 depreciation options (e.g. elect_40_percent)."},
            "split_gifts": {"type": "boolean", "description": "Form 709 gift-splitting election."},
            "form_8849_schedule": {"type": "integer", "enum": [1, 2, 3, 5, 6, 8],
                                   "description": "Schedule number for Form 8849 claims (1, 2, 3, 5, 6, or 8)."},
            "filed_electronically": {"type": "boolean", "description": "Whether Form 8849 claim is filed electronically."},
            **{name: {"type": "array", "items": {"type": "object"},
                      "description": (
                          f"Case list {name} (note: cases with owners/beneficiaries use irontax_simulate; "
                          f"cases with employees use irontax_payroll)"
                          if name in ("owners", "employees", "beneficiaries")
                          else f"Case list {name}, as in a case file for `irontax resolve`"
                      )}
               for name in CASE_LISTS}},
            "additionalProperties": True}},
    "irontax_plan": {
        "description": "Search lawful planning alternatives (elections and permitted actions) against an objective; "
                       "every step is reported as proposed, never as completed.",
        "inputSchema": {"type": "object", "required": ["tax_year", "facts"], "properties": {
            "tax_year": {"type": "integer"}, "facts": _FACTS,
            "objective": {"type": "string", "enum": ["minimize_total_tax", "maximize_refund"]},
            "max_actions": {"type": "integer", "minimum": 0, "maximum": MAX_PLAN_ACTIONS},
            "as_of": {"type": "string", "description": "today's date (YYYY-MM-DD): actions past their deadline are "
                                                       "rejected"},
            "calendar": {"type": "object", "description": "due dates that differ from the defaults (an extension)"}}}},
    "irontax_extract": {
        "description": "Facts from Forms W-2, W-2G, 1098, 1098-E, 1099-INT, 1099-DIV, 1099-G, 1099-MISC, 1099-NEC "
                       "and 1099-R, and Form 1099-B sales as transactions (pass transactions to irontax_resolve for "
                       "Form 8949), filled in on IRS fillable PDFs (needs pypdf). Pass {name, content_base64} for "
                       "remote/Docker servers, or {path} when running locally or within IRONTAX_EXTRACT_ROOT.",
        "inputSchema": {"type": "object", "required": ["documents"], "properties": {
            "documents": {"type": "array", "items": {"type": "object", "properties": {
                "name": {"type": "string", "description": "Filename for base64 PDF upload (e.g. w2.pdf)"},
                "content_base64": {"type": "string", "description": "Base64-encoded fillable IRS PDF bytes"},
                "data": {"type": "string", "description": "Alias for content_base64"},
                "path": {"type": "string", "description": "Local PDF path (disabled in server mode without IRONTAX_EXTRACT_ROOT)"},
                "owner": {"type": "string", "enum": ["taxpayer", "spouse"]},
                "ira": {"type": "boolean", "description": "Form 1099-R only: from an IRA (box 7 IRA/SEP/SIMPLE)"}}}}}}},
    "irontax_rules": {
        "description": "List rules, or show one rule's inputs, steps, parameters and authorities.",
        "inputSchema": {"type": "object", "properties": {"rule_id": {"type": "string"}}}},
    "irontax_authority": {
        "description": "Show an authority record (citation, type, binding, effective dates, verified excerpts), or "
                       "resolve which of several authorities controls for a tax year.",
        "inputSchema": {"type": "object", "required": ["ids"], "properties": {
            "ids": {"type": "array", "items": {"type": "string"}}, "tax_year": {"type": "integer"},
            "jurisdiction": {"type": "string"}, "circuit": {"type": "string"},
            "state": {"type": "string", "description": "legal residence or principal place of business (finds the circuit)"}}}},
    "irontax_capabilities": {
        "description": "What IronTax implements, what it only detects, and for which tax years.",
        "inputSchema": {"type": "object", "properties": {}}},
    "irontax_simulate": {
        "description": "Simulate a partnership (1065), S corporation (1120S), estate or trust (1041) return "
                       "together with its owners' or beneficiaries' Schedule K-1s and Forms 1040.",
        "inputSchema": {"type": "object", "required": ["tax_year"], "properties": {
            "tax_year": {"type": "integer"},
            "return": {"type": "string", "enum": ["1065", "1120S", "1041"]},
            "facts": _FACTS,
            "owners": {"type": "array", "items": {"type": "object"}},
            "beneficiaries": {"type": "array", "items": {"type": "object"}},
            "format": {"type": "string", "enum": ["json", "markdown"]}},
            "additionalProperties": True}},
    "irontax_payroll": {
        "description": "Compute employment tax returns (Forms 941 or 944, Form 940, Forms W-2 and W-3 with "
                       "reconciliation, or household Schedule H) from employee pay.",
        "inputSchema": {"type": "object", "required": ["tax_year", "employees"], "properties": {
            "tax_year": {"type": "integer"},
            "employer_return": {"type": "string", "enum": ["941", "944"]},
            "household": {"type": "boolean"},
            "state": {"type": "string"},
            "employees": {"type": "array", "items": {"type": "object"}},
            "format": {"type": "string", "enum": ["json", "markdown"]}},
            "additionalProperties": True}},
    "irontax_multiyear": {
        "description": "Run consecutive tax years in order, carrying forward losses, credits, K-1 basis, "
                       "depreciation, and installment sales automatically.",
        "inputSchema": {"type": "object", "required": ["years"], "properties": {
            "years": {"type": "array", "items": {"type": "object"}, "minItems": 2},
            "format": {"type": "string", "enum": ["json", "markdown"]}}}},
    "irontax_rollforward": {
        "description": "Resolve a return and produce next year's case skeleton with carryovers, K-1 carry keys, "
                       "rental carryovers, depreciable assets, and installment sales.",
        "inputSchema": {"type": "object", "required": ["tax_year", "facts"], "properties": {
            "tax_year": {"type": "integer"},
            "return": {"type": "string", "enum": list(_RETURN_TYPES)},
            "facts": _FACTS,
            "format": {"type": "string", "enum": ["json", "markdown"]}},
            "additionalProperties": True}},
    "irontax_watch": {
        "description": "Re-fetch stored official IRS/state sources and probe for newer releases or draft finals "
                       "(read-only; modifies nothing in knowledge/).",
        "inputSchema": {"type": "object", "properties": {
            "only": {"type": "array", "items": {"type": "string"}, "description": "Optional list of source IDs"},
            "probe": {"type": "boolean", "description": "Probe for draft finals and next-year releases (default true)"},
            "workers": {"type": "integer", "minimum": 1, "maximum": 8}}}},
    "irontax_newlaw": {
        "description": "Scan recent Internal Revenue Bulletins, Title 26 public laws, and optional Federal Register, "
                       "IRS Newsroom, and Tax Court feeds and map items to IronTax rules (read-only; modifies nothing in knowledge/).",
        "inputSchema": {"type": "object", "properties": {
            "bulletins": {"type": "integer", "minimum": 1, "maximum": 20},
            "year": {"type": "integer"},
            "feeds": {"type": "array", "items": {"type": "string", "enum": [
                "irb", "public_laws", "federal_register", "irs_newsroom", "tax_court"
            ]}},
            "include_extra_feeds": {"type": "boolean"}}}},
    "irontax_sources": {
        "description": "Inspect stored official source snapshots: list all sources, verify snapshot hashes (check), "
                       "or trace authorities/rules affected by a source (impact).",
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["list", "check", "impact"]},
            "source_id": {"type": "string", "description": "Required when action is 'impact'"}}}},
    "irontax_research": {
        "description": "BM25 passage search over stored official tax documents for questions no rule covers "
                       "(research only; never certifies a computation).",
        "inputSchema": {"type": "object", "required": ["question"], "properties": {
            "question": {"type": "string"},
            "top": {"type": "integer", "minimum": 1, "maximum": 25},
            "tax_year": {"type": "integer"},
            "jurisdiction": {"type": "string"}}}},
    "irontax_authorities_verify": {
        "description": "Verify every stored authority excerpt against its recorded official source snapshot.",
        "inputSchema": {"type": "object", "properties": {}}},
}


def _sanitize_upload_filename(raw_name: object, index: int) -> str:
    if raw_name is None or str(raw_name).strip() == "":
        return f"document-{index}.pdf"
    s = str(raw_name).strip()
    # Reject path traversal segments or bare dots explicitly
    if s in (".", "..") or "/" in s or "\\" in s:
        base = re.split(r"[/\\]", s)[-1]
        if base in ("", ".", ".."):
            raise ValueError(f"invalid document name: {raw_name!r}")
        s = base
    if s in (".", "..") or s.startswith("."):
        raise ValueError(f"invalid document name: {raw_name!r}")
    stem = s.split(".", 1)[0].upper()
    if stem in _WINDOWS_RESERVED:
        raise ValueError(f"invalid document name (reserved device name): {raw_name!r}")
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", s)[:100].strip()
    if not cleaned or cleaned in (".", "..") or cleaned.startswith("."):
        raise ValueError(f"invalid document name: {raw_name!r}")
    if cleaned.split(".", 1)[0].upper() in _WINDOWS_RESERVED:
        raise ValueError(f"invalid document name (reserved device name): {raw_name!r}")
    return cleaned


def _scrub_temp_paths(msg: str, tmp_dir: str, mapping: dict[str, str]) -> str:
    out = msg
    for full_path, safe_name in mapping.items():
        out = out.replace(full_path, safe_name)
        out = out.replace(full_path.replace("\\", "/"), safe_name)
    out = out.replace(tmp_dir, "<upload>")
    out = out.replace(tmp_dir.replace("\\", "/"), "<upload>")
    return out


def _is_server_mode() -> bool:
    return (_IN_HTTP_TRANSPORT.get()
            or os.environ.get("IRONTAX_SERVER_MODE", "").strip().lower() in ("1", "true", "yes")
            or os.environ.get("IRONTAX_DISABLE_LOCAL_EXTRACT", "").strip().lower() in ("1", "true", "yes"))


def _validate_local_extract_path(raw_path: str) -> Path:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("document path must be a non-empty string")
    if raw_path.startswith("\\\\") or raw_path.startswith("//"):
        raise ValueError("UNC/network paths are not allowed in irontax_extract")
    extract_root = os.environ.get("IRONTAX_EXTRACT_ROOT", "").strip()
    if extract_root:
        root_resolved = Path(extract_root).resolve()
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = root_resolved / candidate
        resolved = candidate.resolve()
        if not resolved.is_relative_to(root_resolved):
            raise ValueError("document path escapes IRONTAX_EXTRACT_ROOT")
        if resolved.suffix.lower() != ".pdf":
            raise ValueError("only .pdf documents are allowed under IRONTAX_EXTRACT_ROOT")
        return resolved
    if _is_server_mode():
        raise ValueError("local file path extraction is disabled in server mode without IRONTAX_EXTRACT_ROOT; "
                         "pass {name, content_base64} instead")
    return Path(raw_path)


def _extract_documents(docs: list) -> dict:
    from .documents import facts_from
    if not isinstance(docs, list) or not docs:
        raise ValueError("documents must be a non-empty list of {name, content_base64} or {path}")
    with tempfile.TemporaryDirectory(prefix="irontax-mcp-docs-") as tmp:
        given = []
        path_to_display: dict[str, str] = {}
        used_temp = False
        for n, d in enumerate(docs, 1):
            if not isinstance(d, dict):
                raise ValueError("each document entry must be an object")
            extra = {k: d[k] for k in ("owner", "ira") if k in d}
            b64 = d.get("content_base64") if "content_base64" in d else d.get("data")
            if b64 is not None:
                used_temp = True
                safe_name = _sanitize_upload_filename(d.get("name"), n)
                if not isinstance(b64, str) or not b64.strip():
                    raise ValueError(f"{safe_name}: content_base64 must be a non-empty base64 string")
                try:
                    raw = base64.b64decode(b64, validate=True)
                except Exception:
                    raise ValueError(f"{safe_name}: invalid base64 PDF content") from None
                sub = Path(tmp) / str(n)
                sub.mkdir(parents=True, exist_ok=True)
                target = sub / safe_name
                target.write_bytes(raw)
                path_to_display[str(target)] = safe_name
                given.append({"path": str(target), **extra})
            elif "path" in d:
                resolved = _validate_local_extract_path(d["path"])
                given.append({"path": str(resolved), **extra})
            else:
                raise ValueError("each document must provide either 'content_base64' (with optional 'name') or 'path'")
        try:
            out = facts_from(given)
        except Exception as exc:
            if used_temp:
                clean_msg = _scrub_temp_paths(str(exc), tmp, path_to_display)
                raise type(exc)(clean_msg) from None
            raise
    docs_out = [
        {**r, "path": path_to_display.get(r["path"], Path(r["path"]).name if used_temp else r["path"])}
        for r in out["documents"]
    ]
    return {
        "facts": {k: v.to_dict() for k, v in out["facts"].items()},
        "documents": docs_out,
        "transactions": out["transactions"],
        "not_placed": out["not_placed"],
    }


def _check_json_depth(raw: str, max_depth: int = MAX_JSON_DEPTH) -> None:
    depth = 0
    in_str = False
    escape = False
    for ch in raw:
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
            if depth > max_depth:
                raise ValueError(f"JSON nesting depth exceeds limit ({max_depth})")
        elif ch in "}]":
            depth = max(0, depth - 1)


def call_tool(name: str, args: dict) -> dict:
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; tools/list gives {', '.join(TOOLS)}")
    if not isinstance(args, dict):
        raise ValueError(f"{name} arguments must be a JSON object")
    missing = [k for k in TOOLS[name]["inputSchema"].get("required", ()) if k not in args]
    if missing:
        raise ValueError(f"{name} needs the argument(s) {', '.join(missing)} (tools/list gives the input schema)")
    from .capabilities import capabilities, fact_schema
    from .knowledge import load_knowledge
    kb = load_knowledge()
    if name == "irontax_fact_schema":
        return fact_schema(kb)
    if name == "irontax_calculate":
        from .engine import evaluate
        d = evaluate(kb.registry, int(args["tax_year"]), args["facts"], list(args["targets"])).to_dict()
        if not args.get("include_trace"):
            d.pop("trace")
        return d
    if name == "irontax_resolve":
        from .pipeline import resolve
        case = {k: v for k, v in args.items() if k != "format"}
        if "fiduciary_k1s" in case and "estate_trust_k1s" not in case:
            case["estate_trust_k1s"] = case.pop("fiduciary_k1s")
        case.setdefault("question", "")
        wp = resolve(case, kb)
        return {"markdown": wp.to_markdown()} if args.get("format") == "markdown" else wp.to_dict()
    if name == "irontax_plan":
        from .planner import plan
        raw_max = args.get("max_actions", 2)
        if isinstance(raw_max, bool) or not isinstance(raw_max, int):
            raise ValueError(f"max_actions must be an integer between 0 and {MAX_PLAN_ACTIONS}")
        if raw_max < 0 or raw_max > MAX_PLAN_ACTIONS:
            raise ValueError(f"max_actions must be between 0 and {MAX_PLAN_ACTIONS}")
        return plan({k: args[k] for k in ("tax_year", "facts", "as_of", "calendar") if k in args}, kb,
                    objective=args.get("objective", "minimize_total_tax"),
                    max_actions=raw_max).to_dict()
    if name == "irontax_extract":
        return _extract_documents(args["documents"])
    if name == "irontax_rules":
        if args.get("rule_id"):
            r = kb.registry.rules[args["rule_id"]]
            return {**r.summary(), "notes": r.notes, "inputs": {k: v.description for k, v in r.inputs.items()},
                    "steps": [{"name": s.name, "line": s.line, "expr": s.expr.source} for s in r.steps.values()],
                    "params": {k: {str(y): to_jsonable(v) for y, v in p.by_year.items()} for k, p in r.params.items()}}
        return {"rules": [r.summary() for r in kb.registry.rules.values()]}
    if name == "irontax_authority":
        ids = list(args["ids"])
        if not ids:
            raise ValueError("ids must contain at least one authority id")
        if len(ids) == 1:
            return kb.store.get(ids[0]).to_dict()
        return kb.store.resolve_conflict(
            ids, int(args.get("tax_year", DEFAULT_AUTHORITY_TAX_YEAR)),
            args.get("jurisdiction", "US"), args.get("circuit"), args.get("state"),
        )
    if name == "irontax_capabilities":
        return capabilities(kb)
    if name == "irontax_simulate":
        from . import flowthrough
        case = {k: v for k, v in args.items() if k != "format"}
        res = flowthrough.simulate(case, kb)
        return {"markdown": flowthrough.render_markdown(res)} if args.get("format") == "markdown" else flowthrough.to_dict(res)
    if name == "irontax_payroll":
        from . import payroll
        case = {k: v for k, v in args.items() if k != "format"}
        res = payroll.figure(case, kb)
        return {"markdown": payroll.render_markdown(res)} if args.get("format") == "markdown" else payroll.to_dict(res)
    if name == "irontax_multiyear":
        from . import multiyear
        case = {k: v for k, v in args.items() if k != "format"}
        res = multiyear.simulate_years(case, kb)
        return {"markdown": multiyear.render_markdown(res)} if args.get("format") == "markdown" else multiyear.to_dict(res)
    if name == "irontax_rollforward":
        from . import carryforward
        case = {k: v for k, v in args.items() if k != "format"}
        res = carryforward.roll_forward(case, kb)
        return {"markdown": carryforward.render_markdown(res)} if args.get("format") == "markdown" else carryforward.to_dict(res)
    if name == "irontax_watch":
        from . import watch
        workers = int(args.get("workers", 4))
        workers = max(1, min(workers, 8))
        return watch.watch(kb, fetch=watch.fetch_url, only=args.get("only") or None,
                           probe=bool(args.get("probe", True)), workers=workers)
    if name == "irontax_newlaw":
        from . import newlaw, watch
        count = max(1, min(int(args.get("bulletins", 4)), 20))
        year = int(args["year"]) if args.get("year") is not None else None
        feeds = list(args["feeds"]) if args.get("feeds") is not None else None
        include_extra = bool(args.get("include_extra_feeds", False))
        return newlaw.scan(kb, watch.fetch_url, "", count=count, year=year,
                           feeds=feeds, include_extra_feeds=include_extra)
    if name == "irontax_sources":
        from . import sources
        action = str(args.get("action") or "list")
        if action == "list":
            return {"sources": [{"id": s.id, "title": s.title, "retrieved": s.retrieved, "url": s.url}
                                for s in kb.store.sources.values()]}
        if action == "check":
            changed = sources.check(kb)
            return {"ok": not changed, "changed": changed, "total": len(kb.store.sources)}
        if action == "impact":
            sid = args.get("source_id")
            if not sid:
                raise ValueError("irontax_sources action 'impact' requires source_id")
            return sources.impact(str(sid), kb)
        raise ValueError(f"unknown action {action!r}; choose list, check, or impact")
    if name == "irontax_research":
        from . import research
        top = max(1, min(int(args.get("top", 8)), 25))
        tax_year = int(args["tax_year"]) if args.get("tax_year") is not None else None
        jurisdiction = str(args["jurisdiction"]) if args.get("jurisdiction") is not None else None
        return research.research(kb, str(args["question"]), top=top,
                                 tax_year=tax_year, jurisdiction=jurisdiction)
    if name == "irontax_authorities_verify":
        problems = kb.store.verify()
        verified = sum(1 for a in kb.store.authorities.values() if a.verified)
        return {"ok": not problems, "problems": problems,
                "total": len(kb.store.authorities), "verified": verified}
    raise ValueError(f"unknown tool {name}")


def handle(msg: object) -> dict | None:
    if not isinstance(msg, dict):
        return _err(None, -32600, "invalid request")
    mid, method = msg.get("id"), msg.get("method")
    if not isinstance(method, str) or not method:
        return _err(mid, -32600, "invalid request: missing method")
    if method == "initialize":
        return _ok(mid, {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                         "serverInfo": {"name": "irontax", "version": __version__}, "instructions": INSTRUCTIONS})
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return _ok(mid, {})
    if method == "tools/list":
        return _ok(mid, {"tools": [{"name": k, **v} for k, v in TOOLS.items()]})
    if method == "tools/call":
        params = msg.get("params")
        if not isinstance(params, dict):
            return _err(mid, -32602, "invalid params: expected object")
        tname = params.get("name")
        targs = params.get("arguments")
        if targs is None:
            targs = {}
        if not isinstance(targs, dict):
            return _err(mid, -32602, "invalid params: arguments must be an object")
        try:
            result = json.loads(json.dumps(to_jsonable(call_tool(tname, targs)), default=str))
            return _ok(mid, {"content": [{"type": "text", "text": json.dumps(result)}],
                             "structuredContent": result, "isError": False})
        except Exception as exc:  # tool errors are results, not protocol failures
            return _ok(mid, {"content": [{"type": "text", "text": f"error: {type(exc).__name__}: {exc}"}],
                             "isError": True})
    if mid is None:
        return None
    return _err(mid, -32601, f"method not found: {method}")


def handle_http_payload(raw_bytes: bytes | str) -> dict | list | None:
    """Process a JSON-RPC 2.0 request or batch for Streamable HTTP (``POST /mcp``) or stdio.

    Never raises on malformed payloads: returns ``-32700`` (parse error) or ``-32600`` (invalid
    request), or ``None`` when only JSON-RPC notifications were sent.
    """
    try:
        text = raw_bytes.decode("utf-8") if isinstance(raw_bytes, (bytes, bytearray)) else str(raw_bytes)
    except UnicodeDecodeError:
        return _err(None, -32700, "parse error: invalid UTF-8")
    if not text.strip():
        return _err(None, -32600, "invalid request: empty body")
    try:
        _check_json_depth(text)
        parsed = json.loads(text)
    except (ValueError, RecursionError):
        return _err(None, -32700, "parse error")

    if isinstance(parsed, list):
        if not parsed:
            return _err(None, -32600, "invalid request: empty batch")
        if len(parsed) > MAX_BATCH_SIZE:
            return _err(None, -32600, f"invalid request: batch exceeds {MAX_BATCH_SIZE} items")
        responses = []
        for item in parsed:
            if not isinstance(item, dict):
                responses.append(_err(None, -32600, "invalid request"))
                continue
            r = handle(item)
            if r is not None:
                responses.append(r)
        return responses or None

    if not isinstance(parsed, dict):
        return _err(None, -32600, "invalid request")
    return handle(parsed)


def _ok(mid, result) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _err(mid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def main() -> None:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            resp = handle_http_payload(line)
        except Exception:  # never terminate stdio loop on unexpected error
            resp = _err(None, -32603, "internal error")
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":  # pragma: no cover
    main()
