"""Dependency-free MCP server: JSON-RPC 2.0 over stdio, one message per line.

Same engine as the CLI and SDK. Results are JSON. No tool writes files or reaches the network; irontax_extract
reads the local PDFs it is given.
"""
from __future__ import annotations

import json
import sys

from . import __version__
from .money import to_jsonable

PROTOCOL = "2025-06-18"

_FACTS = {"type": "object", "description": "Facts keyed by name (see irontax_fact_schema). A value may be "
          "plain or {value, source: document|client_statement|assumption|computed|user, ref}."}

# The case lists irontax.pipeline.resolve prepares before the rules run (the same keys as a case file for
# `irontax resolve`; see examples/*.json and the README). Each is a list of objects; IronTax asks for what one lacks.
CASE_LISTS = ("partnership_k1s", "s_corporation_k1s", "estate_trust_k1s", "rentals", "assets", "casualties",
              "property_sales", "installment_sales", "like_kind_exchanges", "form_8814_children", "students",
              "vehicles", "automobiles", "pfics", "cfcs", "fuel_claims")

INSTRUCTIONS = (
    "IronTax computes tax returns from facts and never guesses. Work in this order: (1) call irontax_fact_schema "
    "once to learn the fact names; (2) call irontax_resolve (or irontax_calculate) with the facts the user gave; "
    "(3) when the result lists missing_facts, or a calculation abstains with a reason, ask the user for exactly those "
    "facts in plain words, using each fact's description, and call again with the answers. Never fill a missing fact "
    "with an assumption the user did not make. A reason that names a provision IronTax does not figure is a refusal: "
    "tell the user, do not work around it. Report figures with the authorities IronTax cites.")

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
                       "whole case: facts plus any of the case lists (Schedule K-1s, rentals, assets, sales and the "
                       "rest), each prepared before the rules run. When the work product lists missing facts or "
                       "questions, ask the user for those and call again.",
        "inputSchema": {"type": "object", "required": ["tax_year", "facts"], "properties": {
            "tax_year": {"type": "integer"}, "facts": _FACTS, "question": {"type": "string"},
            "format": {"type": "string", "enum": ["json", "markdown"]},
            **{name: {"type": "array", "items": {"type": "object"},
                      "description": f"Case list {name}, as in a case file for `irontax resolve` (README)"}
               for name in CASE_LISTS}},
            "additionalProperties": True}},
    "irontax_plan": {
        "description": "Search lawful planning alternatives (elections and permitted actions) against an objective; "
                       "every step is reported as proposed, never as completed.",
        "inputSchema": {"type": "object", "required": ["tax_year", "facts"], "properties": {
            "tax_year": {"type": "integer"}, "facts": _FACTS,
            "objective": {"type": "string", "enum": ["minimize_total_tax", "maximize_refund"]},
            "max_actions": {"type": "integer"},
            "as_of": {"type": "string", "description": "today's date (YYYY-MM-DD): actions past their deadline are "
                                                       "rejected"},
            "calendar": {"type": "object", "description": "due dates that differ from the defaults (an extension)"}}}},
    "irontax_extract": {
        "description": "Facts from Forms W-2, W-2G, 1098, 1098-E, 1099-INT, 1099-DIV, 1099-G, 1099-MISC, 1099-NEC "
                       "and 1099-R, and the sale on a Form 1099-B as a transaction (pass transactions to irontax_resolve for Form 8949), filled in on the "
                       "IRS's fillable PDFs (local "
                       "files the user names; needs pypdf). Each box is read from the caption the form itself carries; "
                       "each fact comes back as {value, source: document, ref: form, box and file}, ready for "
                       "irontax_resolve. Boxes it does not place are listed in not_placed: ask the user about them. A "
                       "scan or flattened PDF is refused; read it yourself, confirm with the user, and give the facts "
                       "with source document.",
        "inputSchema": {"type": "object", "required": ["documents"], "properties": {
            "documents": {"type": "array", "items": {"type": "object", "required": ["path"], "properties": {
                "path": {"type": "string"},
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
}


def call_tool(name: str, args: dict) -> dict:
    if name not in TOOLS:
        raise ValueError(f"unknown tool {name!r}; tools/list gives {', '.join(TOOLS)}")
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
        case.setdefault("question", "")
        wp = resolve(case, kb)
        return {"markdown": wp.to_markdown()} if args.get("format") == "markdown" else wp.to_dict()
    if name == "irontax_plan":
        from .planner import plan
        return plan({k: args[k] for k in ("tax_year", "facts", "as_of", "calendar") if k in args}, kb,
                    objective=args.get("objective", "minimize_total_tax"),
                    max_actions=int(args.get("max_actions", 2))).to_dict()
    if name == "irontax_extract":
        from .documents import facts_from
        out = facts_from(list(args["documents"]))
        return {"facts": {k: v.to_dict() for k, v in out["facts"].items()}, "documents": out["documents"],
                "transactions": out["transactions"], "not_placed": out["not_placed"]}
    if name == "irontax_rules":
        if args.get("rule_id"):
            r = kb.registry.rules[args["rule_id"]]
            return {**r.summary(), "notes": r.notes, "inputs": {k: v.description for k, v in r.inputs.items()},
                    "steps": [{"name": s.name, "line": s.line, "expr": s.expr.source} for s in r.steps.values()],
                    "params": {k: {str(y): to_jsonable(v) for y, v in p.by_year.items()} for k, p in r.params.items()}}
        return {"rules": [r.summary() for r in kb.registry.rules.values()]}
    if name == "irontax_authority":
        ids = list(args["ids"])
        if len(ids) == 1:
            return kb.store.get(ids[0]).to_dict()
        return kb.store.resolve_conflict(ids, int(args.get("tax_year", 2024)), args.get("jurisdiction", "US"),
                                         args.get("circuit"), args.get("state"))
    if name == "irontax_capabilities":
        return capabilities(kb)
    raise ValueError(f"unknown tool {name}")


def handle(msg: dict) -> dict | None:
    mid, method = msg.get("id"), msg.get("method")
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
        params = msg.get("params", {})
        try:
            result = json.loads(json.dumps(to_jsonable(call_tool(params.get("name"), params.get("arguments") or {})),
                                           default=str))
            return _ok(mid, {"content": [{"type": "text", "text": json.dumps(result)}],
                             "structuredContent": result, "isError": False})
        except Exception as exc:  # tool errors are results, not protocol failures
            return _ok(mid, {"content": [{"type": "text", "text": f"error: {type(exc).__name__}: {exc}"}],
                             "isError": True})
    if mid is None:
        return None
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}


def _ok(mid, result) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":  # pragma: no cover
    main()
