"""Dependency-free MCP server: JSON-RPC 2.0 over stdio and Streamable HTTP (``POST /mcp``).

Same engine as the CLI and SDK. Results are JSON. Document extraction accepts base64 PDFs
(safe for remote Docker/AI servers) or sandboxed local paths (blocking UNC paths and enforcing
``IRONTAX_EXTRACT_ROOT`` when configured or in server mode).
"""
from __future__ import annotations

import base64
from contextvars import ContextVar
import difflib
import inspect
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Iterable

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

_RETURN_PREFIXES: dict[str, tuple[str, ...]] = {
    "1040": ("fed.ind.",),
    "1120": ("fed.corp.",),
    "1041": ("fed.fid.",),
    "1065": ("fed.pship.",),
    "1120S": ("fed.scorp.",),
    "941": ("fed.f941.",),
    "944": ("fed.f944.",),
    "940": ("fed.f940.",),
    "945": ("fed.f945.",),
    "943": ("fed.f943.",),
    "941X": ("fed.f941x.",),
    "944X": ("fed.f944x.",),
    "943X": ("fed.f943x.",),
    "CT1X": ("fed.ct1x.",),
    "CT1": ("fed.ct1.",),
    "709": ("fed.gift.",),
    "706": ("fed.estate.",),
    "990T": ("fed.eo.",),
    "2290": ("fed.hvut.",),
    "720": ("fed.excise.",),
    "8849": ("fed.f8849.",),
    "CA": ("ca.ind.",),
    "540": ("ca.ind.",),
    "540NR": ("ca.ind.",),
    "US-CA": ("ca.ind.",),
    "1040-CA": ("fed.ind.", "ca.ind."),
}

_RETURN_ALIASES: dict[str, str] = {
    "1120-S": "1120S",
    "990-T": "990T",
    "941-X": "941X",
    "944-X": "944X",
    "943-X": "943X",
    "CT-1": "CT1",
    "CT-1X": "CT1X",
}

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
    "IronTax computes tax returns from facts and never guesses. Work efficiently within context limits: "
    "(1) call irontax_kb_status for fast metadata (or read irontax://kb/status); avoid calling bare "
    "irontax_fact_schema({}) because the full cross-return catalog has ~2,300 inputs (~160K tokens) — instead "
    "filter irontax_fact_schema with return_type, search, prefix, names, or limit, OR call irontax_resolve / "
    "irontax_calculate directly; "
    "(2) pass compact=true on irontax_resolve by default (~95% smaller response: omits full trace, authority "
    "excerpts, and verbose default-zero conditions while preserving conclusions, missing_facts, escalations, "
    "and assumptions_summary); request include_trace=true or include_excerpts=true only when auditing details; "
    "(3) when the result lists missing_facts, or a calculation abstains with a reason, ask the user for exactly "
    "those facts in plain words using each fact's description, and call again with the answers. Never fill a "
    "missing fact with an assumption the user did not make. A reason that names a provision IronTax does not "
    "figure is a refusal: tell the user, do not work around it. Report figures with the authorities IronTax cites. "
    "Use irontax_explain / irontax_constraints to inspect rule logic, irontax_simulate for flow-through "
    "entity+owner/beneficiary cases, and irontax_payroll for employer/household payroll cases.")

TOOLS = {
    "irontax_fact_schema": {
        "description": "Search, filter, or list input facts IronTax rules can use (type, description, default, "
                       "elections). Prefer passing return_type, search, prefix, names, or limit instead of a bare "
                       "call (the unfiltered catalog has ~2,300 facts). Bare {} returns {name: spec}; setting limit "
                       "returns {facts, total, offset, limit, has_more}.",
        "inputSchema": {"type": "object", "properties": {
            "return_type": {"type": "string", "description": "Filter to a return type (e.g. '1040', '1120', '1065', '1120S', '1041', 'CA')."},
            "prefix": {"type": "string", "description": "Filter by rule ID prefix (e.g. 'ca.ind.', 'fed.corp.') or fact name prefix (e.g. 'ca_', 'hsa_')."},
            "search": {"type": "string", "description": "Case-insensitive substring/keyword search over fact names and descriptions."},
            "names": {"type": "array", "items": {"type": "string"}, "description": "Return only these exact fact names."},
            "elections_only": {"type": "boolean", "description": "Only return taxpayer election facts."},
            "required_only": {"type": "boolean", "description": "Only return facts without defaults (required when relevant)."},
            "jurisdiction": {"type": "string", "description": "Optional jurisdiction hint (e.g. 'US-CA' includes California Form 540 facts)."},
            "limit": {"type": "integer", "minimum": 1, "description": "Page size; when set, wraps results with total/offset/limit/has_more."},
            "offset": {"type": "integer", "minimum": 0, "description": "Zero-based pagination offset (default 0)."}}}},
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
                       "fuel_claims, chemicals, etc.). Pass compact=true (recommended for AI agents) to cut response "
                       "size by ~95%. When the work product lists missing facts or questions, ask the user for those "
                       "and call again.",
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
            "compact": {"type": "boolean",
                        "description": "Compact output (~95% smaller): summarizes default-zero assumptions/conditions "
                                       "and passing validation checks, omits full trace and authority excerpts unless "
                                       "explicitly requested."},
            "include_trace": {"type": "boolean",
                              "description": "Explicitly include (true) or omit (false) calculation.trace."},
            "include_excerpts": {"type": "boolean",
                                 "description": "Explicitly include (true) or omit (false) authority excerpts."},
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
        "description": "List/search/filter rules, or show one rule's inputs, steps, parameters and authorities.",
        "inputSchema": {"type": "object", "properties": {
            "rule_id": {"type": "string", "description": "Exact rule id to inspect in detail."},
            "return_type": {"type": "string", "description": "Filter list mode by return type (e.g. '1040', '1120', 'CA')."},
            "prefix": {"type": "string", "description": "Filter list mode by rule id prefix (e.g. 'fed.ind.', 'ca.ind.')."},
            "kind": {"type": "string", "enum": ["calculation", "guard"], "description": "Filter by rule kind."},
            "search": {"type": "string", "description": "Case-insensitive keyword search across rule id, title, forms, outputs."},
            "limit": {"type": "integer", "minimum": 1, "description": "Page size for list mode."},
            "offset": {"type": "integer", "minimum": 0, "description": "Zero-based pagination offset."}}}},
    "irontax_authority": {
        "description": "Show an authority record (citation, type, binding, effective dates, verified excerpts), "
                       "resolve which of several authorities controls for a tax year (pass ids), OR search/list "
                       "stored authorities (omit ids and pass search/type/jurisdiction/tax_year/limit/offset).",
        "inputSchema": {"type": "object", "properties": {
            "ids": {"type": "array", "items": {"type": "string"},
                    "description": "Authority ID(s) to fetch (1 id) or resolve conflicts among (2+ ids). Omit to search/list."},
            "search": {"type": "string", "description": "List/search mode: case-insensitive search over id, citation, title, notes."},
            "type": {"type": "string", "description": "List/search mode: filter by authority type (e.g. 'statute', 'form_draft', 'regulation_final')."},
            "tax_year": {"type": "integer", "description": "Conflict resolution year, or list/search effective-year filter."},
            "jurisdiction": {"type": "string", "description": "Conflict jurisdiction (default 'US') or list/search filter (e.g. 'US', 'US-CA')."},
            "circuit": {"type": "string"},
            "state": {"type": "string", "description": "legal residence or principal place of business (finds the circuit)"},
            "limit": {"type": "integer", "minimum": 1, "description": "List/search mode page size."},
            "offset": {"type": "integer", "minimum": 0, "description": "List/search mode pagination offset."}}}},
    "irontax_capabilities": {
        "description": "What IronTax implements, what it only detects, and for which tax years (pass summary=true "
                       "for a compact overview; full output is ~350 KB).",
        "inputSchema": {"type": "object", "properties": {
            "summary": {"type": "boolean", "description": "Return compact summary instead of full rule-by-rule matrix."}}}},
    "irontax_explain": {
        "description": "Explain a single rule as a nested decision tree (JSON or readable text) plus its branch "
                       "and abstention constraints, built directly from the compiled rule expressions.",
        "inputSchema": {"type": "object", "required": ["rule_id"], "properties": {
            "rule_id": {"type": "string", "description": "Rule ID to explain (e.g. 'fed.ind.regular_tax')."},
            "format": {"type": "string", "enum": ["json", "text"], "description": "Output format (default 'json')."},
            "include_constraints": {"type": "boolean", "description": "Include branch/abstention constraints (default true)."}}}},
    "irontax_constraints": {
        "description": "Inspect rule predicates (branch conditions, applies_if, guard_condition, exceptions, and "
                       "abstains_when paths) for one rule or filtered across rules.",
        "inputSchema": {"type": "object", "properties": {
            "rule_id": {"type": "string", "description": "Exact rule ID."},
            "return_type": {"type": "string", "description": "Filter rules by return type (e.g. '1040', '1120', 'CA')."},
            "prefix": {"type": "string", "description": "Filter rules by rule ID prefix."},
            "kind": {"type": "string",
                     "enum": ["branch", "abstains_when", "guard_condition", "applies_if", "exception"],
                     "description": "Filter constraints by kind."},
            "limit": {"type": "integer", "minimum": 1, "description": "Page size."},
            "offset": {"type": "integer", "minimum": 0, "description": "Zero-based pagination offset."}}}},
    "irontax_kb_status": {
        "description": "Fast, tiny knowledge-base status metadata: version, knowledge_sha256, supported tax years, "
                       "return types, jurisdictions, and counts of rules, guards, inputs, authorities, verified "
                       "authorities, sources, and draft authorities.",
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
        "description": "Inspect stored official source snapshots: list/search sources, verify snapshot hashes (check), "
                       "or trace authorities/rules affected by a source (impact).",
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["list", "check", "impact"]},
            "source_id": {"type": "string", "description": "Required when action is 'impact'"},
            "search": {"type": "string", "description": "Filter list mode by substring match on id, title, url, or publisher."},
            "limit": {"type": "integer", "minimum": 1, "description": "Page size for list mode."},
            "offset": {"type": "integer", "minimum": 0, "description": "Zero-based pagination offset for list mode."}}}},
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

RESOURCES = [
    {
        "uri": "irontax://kb/status",
        "name": "Knowledge Base Status",
        "description": "Fast metadata: IronTax version, knowledge_sha256, supported tax years, return types, "
                       "jurisdictions, and rule/guard/authority/source/draft counts.",
        "mimeType": "application/json",
    },
    {
        "uri": "irontax://capabilities/summary",
        "name": "Capabilities Summary",
        "description": "Concise summary of supported tax types, computed/guarded forms, and tax years.",
        "mimeType": "application/json",
    },
    {
        "uri": "irontax://facts/1040",
        "name": "Form 1040 Fact Schema",
        "description": "Fact schema scoped to Form 1040 individual income tax rules.",
        "mimeType": "application/json",
    },
]

RESOURCE_TEMPLATES = [
    {
        "uriTemplate": "irontax://facts/{return_type}",
        "name": "Fact Schema by Return Type",
        "description": "Fact schema scoped to a specific return type (1040, 1120, 1065, 1120S, 1041, 990T, "
                       "709, 706, 941, CA, etc.).",
        "mimeType": "application/json",
    },
]

PROMPTS = {
    "prepare_return": {
        "name": "prepare_return",
        "description": "Guided IronTax workflow for preparing and resolving a tax return without guessing missing facts.",
        "arguments": [
            {"name": "tax_year", "description": "Tax year (e.g. 2025 or 2026)", "required": False},
            {"name": "return_type", "description": "Return type (default '1040')", "required": False},
            {"name": "jurisdiction", "description": "Jurisdiction (e.g. 'US' or 'US-CA')", "required": False},
        ],
    },
    "review_work_product": {
        "name": "review_work_product",
        "description": "CPA reviewer checklist for inspecting an IronTax work product (escalations, draft authorities, "
                       "conditions, missing facts, tax positions, and sign-off readiness).",
        "arguments": [
            {"name": "case_id", "description": "Optional case identifier", "required": False},
            {"name": "focus", "description": "Optional review focus (e.g. 'escalations', 'positions', 'draft_authorities')", "required": False},
        ],
    },
}


# ---------------------------------------------------------------------------- shared catalog / compact helpers
def _did_you_mean(query: str, candidates: Iterable[str], n: int = 3, cutoff: float = 0.5) -> list[str]:
    q = str(query or "").strip()
    if not q:
        return []
    pool = sorted(set(candidates))
    matches = difflib.get_close_matches(q, pool, n=n, cutoff=cutoff)
    if len(matches) < n:
        q_low = q.lower()
        for c in pool:
            if c not in matches and q_low in c.lower():
                matches.append(c)
                if len(matches) >= n:
                    break
    return matches


def _format_unknown_error(kind: str, missing_id: str, candidates: Iterable[str]) -> str:
    sugg = _did_you_mean(missing_id, candidates)
    if sugg:
        return f"unknown {kind} {missing_id!r}; did you mean: {', '.join(sugg)}?"
    return f"unknown {kind} {missing_id!r}"


def _normalize_return_type(raw: str | None) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    if s.lower() == "all":
        return "all"
    up = s.upper()
    return _RETURN_ALIASES.get(up, up)


def _prefixes_for_return(
    return_type: str | None,
    *,
    jurisdiction: str | None = None,
    search: str | None = None,
) -> tuple[str, ...] | None:
    rt = _normalize_return_type(return_type)
    jur = (jurisdiction or "").strip().upper()
    if rt is None or rt == "all":
        if jur in ("US-CA", "CA"):
            return ("ca.ind.",)
        return None
    prefixes = _RETURN_PREFIXES.get(rt)
    if prefixes is None:
        return (f"{rt.lower()}.",)
    if rt == "1040":
        s_low = (search or "").lower()
        if jur in ("US-CA", "CA") or any(k in s_low for k in ("california", "ca_", "540", "ftb")):
            return ("fed.ind.", "ca.ind.")
    return prefixes


def _text_matches(query: str, *fields: str) -> bool:
    q = query.strip().lower()
    if not q:
        return True
    hay = " ".join(f for f in fields if f).lower()
    if q in hay:
        return True
    parts = [p for p in q.split() if p]
    return bool(parts) and all(p in hay for p in parts)


def _parse_pagination(limit: Any, offset: Any) -> tuple[int | None, int]:
    if offset is None or offset == "":
        off = 0
    else:
        if isinstance(offset, bool):
            raise ValueError("offset must be an integer")
        off = int(offset)
        if off < 0:
            raise ValueError("offset must be non-negative")
    if limit is None or limit == "":
        lim = None
    else:
        if isinstance(limit, bool):
            raise ValueError("limit must be an integer")
        lim = int(limit)
        if lim < 1:
            raise ValueError("limit must be a positive integer")
    return lim, off


def _query_fact_schema(
    kb,
    *,
    return_type: str | None = None,
    prefix: str | None = None,
    search: str | None = None,
    names: Iterable[str] | None = None,
    elections_only: bool = False,
    required_only: bool = False,
    jurisdiction: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> dict:
    """Filter, search, and paginate fact_schema; delegates to capabilities.fact_schema when upgraded."""
    from . import capabilities as cap_mod

    lim, off = _parse_pagination(limit, offset)
    names_list = [str(x).strip() for x in names if str(x).strip()] if names is not None else None
    norm_rt = _normalize_return_type(return_type)

    sig = inspect.signature(cap_mod.fact_schema)
    params = sig.parameters
    # Automatically delegate to capabilities.fact_schema when opt-perf-core's kwargs are present.
    if "return_type" in params and (jurisdiction is None or "jurisdiction" in params):
        kw: dict[str, Any] = {}
        if norm_rt is not None:
            kw["return_type"] = norm_rt
        if prefix is not None and "prefix" in params:
            kw["prefix"] = prefix
        if search is not None and "search" in params:
            kw["search"] = search
        if names_list is not None and "names" in params:
            kw["names"] = names_list
        if elections_only and "elections_only" in params:
            kw["elections_only"] = True
        if required_only and "required_only" in params:
            kw["required_only"] = True
        if jurisdiction is not None and "jurisdiction" in params:
            kw["jurisdiction"] = jurisdiction
        if lim is not None and "limit" in params:
            kw["limit"] = lim
        if off and "offset" in params:
            kw["offset"] = off
        return cap_mod.fact_schema(kb, **kw)

    full = cap_mod.fact_schema(kb)
    reg = kb.registry

    # Collect allowed names from return_type / jurisdiction rule prefixes
    prefixes = _prefixes_for_return(norm_rt, jurisdiction=jurisdiction, search=search)
    if prefixes is not None:
        allowed_by_rt = {
            n for r in reg.rules.values()
            if any(r.id.startswith(p) for p in prefixes)
            for n in r.inputs
        }
    else:
        allowed_by_rt = None

    # Prefix can match either rule ID prefix (e.g. 'ca.ind.') OR fact name prefix (e.g. 'ca_')
    prefix_str = (prefix or "").strip()
    if prefix_str:
        p_low = prefix_str.lower()
        rule_prefix_names = {
            n for r in reg.rules.values()
            if r.id.lower().startswith(p_low)
            for n in r.inputs
        }
    else:
        p_low = ""
        rule_prefix_names = set()

    names_set = set(names_list) if names_list is not None else None

    items: list[tuple[str, dict]] = []
    for name, spec in full.items():
        if allowed_by_rt is not None and name not in allowed_by_rt:
            continue
        if p_low and not (name.lower().startswith(p_low) or name in rule_prefix_names):
            continue
        if names_set is not None and name not in names_set:
            continue
        if elections_only and not spec.get("election"):
            continue
        if required_only and not spec.get("required_when_relevant"):
            continue
        if search and not _text_matches(
            search,
            name,
            spec.get("description", ""),
            spec.get("assumed_if_omitted", ""),
            " ".join(map(str, spec.get("values", ()))),
        ):
            continue
        items.append((name, spec))

    total = len(items)
    if lim is not None:
        page = items[off:off + lim]
        return {
            "facts": dict(page),
            "total": total,
            "offset": off,
            "limit": lim,
            "has_more": (off + len(page)) < total,
        }
    return dict(items[off:]) if off else dict(items)


def _query_rules(
    kb,
    *,
    return_type: str | None = None,
    prefix: str | None = None,
    kind: str | None = None,
    search: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> dict:
    lim, off = _parse_pagination(limit, offset)
    prefixes = _prefixes_for_return(return_type, search=search)
    p_low = (prefix or "").strip().lower()
    k_low = (kind or "").strip().lower()
    if k_low and k_low not in ("calculation", "guard"):
        raise ValueError(f"kind must be 'calculation' or 'guard', got {kind!r}")

    filtered = []
    for r in sorted(kb.registry.rules.values(), key=lambda x: x.id):
        if prefixes is not None and not any(r.id.startswith(p) for p in prefixes):
            continue
        if p_low and not r.id.lower().startswith(p_low):
            continue
        if k_low and r.kind != k_low:
            continue
        if search and not _text_matches(
            search,
            r.id,
            r.title,
            r.provision or "",
            r.notes or "",
            " ".join(r.forms),
            " ".join(r.outputs),
        ):
            continue
        filtered.append(r.summary())

    total = len(filtered)
    has_filters = any(x is not None and x != "" for x in (return_type, prefix, kind, search))
    if lim is not None:
        page = filtered[off:off + lim]
        return {
            "rules": page,
            "total": total,
            "offset": off,
            "limit": lim,
            "has_more": (off + len(page)) < total,
        }
    page = filtered[off:] if off else filtered
    if has_filters or off:
        return {"rules": page, "total": total}
    return {"rules": page}


def _authority_effective_in_year(a, year: int) -> bool:
    y = str(year)
    if a.effective_from and a.effective_from[:4] > y:
        return False
    if a.effective_to and a.effective_to[:4] < y:
        return False
    return True


def _query_authorities(
    kb,
    *,
    search: str | None = None,
    auth_type: str | None = None,
    jurisdiction: str | None = None,
    tax_year: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> dict:
    lim, off = _parse_pagination(limit, offset)
    t_low = (auth_type or "").strip().lower()
    j_low = (jurisdiction or "").strip().lower()
    yr = int(tax_year) if tax_year is not None and tax_year != "" else None

    rows = []
    for a in sorted(kb.store.authorities.values(), key=lambda x: x.id):
        if t_low and a.type.lower() != t_low:
            continue
        if j_low and a.jurisdiction.lower() != j_low:
            continue
        if yr is not None and not _authority_effective_in_year(a, yr):
            continue
        if search and not _text_matches(
            search,
            a.id,
            a.citation,
            a.title,
            a.locator or "",
            a.notes or "",
            a.source_id or "",
        ):
            continue
        rows.append({
            "id": a.id,
            "citation": a.citation,
            "title": a.title,
            "type": a.type,
            "jurisdiction": a.jurisdiction,
            "binding": a.binding,
            "verification": a.verification,
            "effective_from": a.effective_from,
            "effective_to": a.effective_to,
            "source_id": a.source_id,
        })

    total = len(rows)
    if lim is not None:
        page = rows[off:off + lim]
        return {
            "authorities": page,
            "total": total,
            "offset": off,
            "limit": lim,
            "has_more": (off + len(page)) < total,
        }
    page = rows[off:] if off else rows
    return {"authorities": page, "total": total}


def _query_sources(kb, *, search: str | None = None, limit: int | None = None, offset: int = 0) -> dict:
    lim, off = _parse_pagination(limit, offset)
    rows = []
    for s in kb.store.sources.values():
        if search and not _text_matches(search, s.id, s.title, s.url, s.publisher or ""):
            continue
        rows.append({"id": s.id, "title": s.title, "retrieved": s.retrieved, "url": s.url})
    total = len(rows)
    if lim is not None:
        page = rows[off:off + lim]
        return {
            "sources": page,
            "total": total,
            "offset": off,
            "limit": lim,
            "has_more": (off + len(page)) < total,
        }
    page = rows[off:] if off else rows
    if search or off:
        return {"sources": page, "total": total}
    return {"sources": page}


def _kb_status(kb) -> dict:
    rules = list(kb.registry.rules.values())
    auths = list(kb.store.authorities.values())
    tax_years = sorted({y for r in rules for y in range(r.years[0], r.years[1] + 1)})
    jurisdictions = sorted({r.jurisdiction for r in rules} | {a.jurisdiction for a in auths})
    calc_count = sum(1 for r in rules if r.kind == "calculation")
    guard_count = sum(1 for r in rules if r.kind == "guard")
    verified_count = sum(1 for a in auths if a.verified)
    draft_count = sum(1 for a in auths if a.type == "form_draft")
    fp = kb.fingerprint() if hasattr(kb, "fingerprint") and callable(kb.fingerprint) else ""
    return {
        "version": __version__,
        "knowledge_sha256": fp,
        "tax_years": tax_years,
        "return_types": list(_RETURN_TYPES),
        "jurisdictions": jurisdictions,
        "counts": {
            "rules": len(rules),
            "calculation_rules": calc_count,
            "guards": guard_count,
            "inputs": len(kb.registry.inputs),
            "authorities": len(auths),
            "verified": verified_count,
            "unverified": len(auths) - verified_count,
            "sources": len(kb.store.sources),
            "draft_authorities": draft_count,
            "issues": len(kb.issues.issues),
            "conflicts": len(kb.issues.conflicts),
        },
    }


def _capabilities_summary(kb) -> dict:
    from .capabilities import coverage
    status = _kb_status(kb)
    cov = []
    for t in coverage(kb):
        cov.append({
            "tax_type": t["tax_type"],
            "returns": t.get("returns", ""),
            "computed_count": len(t.get("computed", ())),
            "guarded_count": len(t.get("guarded", ())),
            "out_of_scope_count": len(t.get("out_of_scope", ())),
            "computed_forms": [item["form"] for item in t.get("computed", ())],
            "guarded_forms": [item["form"] for item in t.get("guarded", ())],
        })
    return {**status, "coverage": cov}


def _summarize_assumptions_fallback(assumptions: list[dict], kb=None) -> tuple[dict, set[str]]:
    reg_inputs = kb.registry.inputs if kb is not None else {}
    default_zero_count = 0
    default_zero_notes: set[str] = set()
    active_defaults: list[dict] = []
    election_defaults: list[dict] = []
    caller_assumptions: list[dict] = []

    for a in assumptions:
        origin = a.get("origin", "")
        val = a.get("value")
        name = a.get("name", "")
        note = a.get("note", "")
        spec = reg_inputs.get(name)
        is_election = origin == "election_default" or (bool(getattr(spec, "election", False)) if spec is not None else False)
        if origin == "election_default":
            election_defaults.append(a)
        elif origin == "default":
            if is_election:
                election_defaults.append(a)
            elif val in (0, 0.0, False, "", "none", None):
                default_zero_count += 1
                if note:
                    default_zero_notes.add(note)
            else:
                active_defaults.append(a)
        else:
            caller_assumptions.append(a)

    summary = {
        "total": len(assumptions),
        "default_zero_count": default_zero_count,
        "active_defaults": active_defaults,
        "election_defaults": election_defaults,
        "caller_assumptions": caller_assumptions,
    }
    return summary, default_zero_notes


def _wp_to_dict(
    wp,
    kb=None,
    *,
    compact: bool = False,
    include_trace: bool | None = None,
    include_excerpts: bool | None = None,
) -> dict:
    """Serialize a WorkProduct, delegating to wp.to_dict(compact=...) once merged or falling back cleanly."""
    sig = inspect.signature(wp.to_dict)
    params = sig.parameters
    if "compact" in params:
        kw: dict[str, Any] = {"compact": bool(compact)}
        if "include_trace" in params and include_trace is not None:
            kw["include_trace"] = bool(include_trace)
        if "include_excerpts" in params and include_excerpts is not None:
            kw["include_excerpts"] = bool(include_excerpts)
        return wp.to_dict(**kw)

    d = wp.to_dict()
    if not compact:
        if include_trace is False and isinstance(d.get("calculation"), dict):
            calc = dict(d["calculation"])
            calc.pop("trace", None)
            d = {**d, "calculation": calc}
        if include_excerpts is False and isinstance(d.get("authorities"), list):
            d = {**d, "authorities": [{k: v for k, v in a.items() if k != "excerpts"} for a in d["authorities"]]}
        return d

    # Compact fallback (~95% size reduction matching #62 Item #2)
    out = dict(d)
    calc = dict(out.get("calculation") or {})
    raw_assumptions = list(calc.get("assumptions") or (out.get("facts") or {}).get("assumed") or [])
    assumptions_summary, default_zero_notes = _summarize_assumptions_fallback(raw_assumptions, kb)
    out["assumptions_summary"] = assumptions_summary

    # Facts: remove duplicate assumed list
    facts = dict(out.get("facts") or {})
    facts.pop("assumed", None)
    out["facts"] = facts

    # Calculation: drop trace unless explicitly requested; drop full default-zero assumptions list
    if include_trace is not True:
        calc.pop("trace", None)
    calc.pop("assumptions", None)
    calc.pop("authorities", None)
    calc.pop("rules_applied", None)
    out["calculation"] = calc

    # Conclusions: replace bloated default-zero condition strings & duplicated authority/rule arrays
    compact_conclusions = []
    for c in out.get("conclusions") or []:
        conds = list(c.get("conditions") or [])
        active_conds = [x for x in conds if x not in default_zero_notes]
        c_out = dict(c)
        c_out["conditions_count"] = len(conds)
        c_out["conditions"] = active_conds
        if isinstance(c_out.get("authorities"), list):
            c_out["authorities_count"] = len(c_out.pop("authorities"))
        if isinstance(c_out.get("rules"), list):
            c_out["rules_count"] = len(c_out.pop("rules"))
        compact_conclusions.append(c_out)
    out["conclusions"] = compact_conclusions

    # Validation: summarize passing checks, keep all failures verbatim
    val_list = out.get("validation") or []
    if isinstance(val_list, list):
        out["validation"] = {
            "passed_count": sum(1 for v in val_list if v.get("ok")),
            "failed": [v for v in val_list if not v.get("ok")],
        }

    # Authorities: trim to essential citation metadata unless include_excerpts=True
    auths = out.get("authorities") or []
    if include_excerpts is True:
        out["authorities"] = auths
    else:
        keep_keys = ("id", "citation", "title", "type", "binding", "verification")
        out["authorities"] = [{k: a.get(k) for k in keep_keys} for a in auths]

    # Rules: compact summary without redundant per-rule title/authority/output arrays
    rules = out.get("rules") or []
    out["rules"] = [
        {k: r.get(k) for k in ("id", "version", "kind", "status", "years")}
        for r in rules
    ]
    return out


def _wp_to_markdown(wp, *, compact: bool = False) -> str:
    """Render WorkProduct markdown, delegating to wp.to_markdown(compact=...) when available."""
    sig = inspect.signature(wp.to_markdown)
    if "compact" in sig.parameters:
        return wp.to_markdown(compact=bool(compact))
    md = wp.to_markdown()
    if not compact:
        return md
    # Standalone compact fallback: omit the verbose calculation trace table
    marker = "\n## Calculation trace\n"
    idx = md.find(marker)
    if idx != -1:
        next_sec = md.find("\n## ", idx + len(marker))
        trace_steps = len((wp.calculation or {}).get("trace") or ())
        replacement = f"\n## Calculation trace\n\n_Omitted in compact mode ({trace_steps} steps)._\n"
        md = md[:idx] + replacement + (md[next_sec:] if next_sec != -1 else "")
    return md


# ---------------------------------------------------------------------------- document upload helpers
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


# ---------------------------------------------------------------------------- tool dispatch
def call_tool(name: str, args: dict) -> dict:
    if name not in TOOLS:
        sugg = _did_you_mean(str(name), TOOLS)
        hint = f"; did you mean: {', '.join(sugg)}?" if sugg else ""
        raise ValueError(f"unknown tool {name!r}{hint}; tools/list gives {', '.join(TOOLS)}")
    if not isinstance(args, dict):
        raise ValueError(f"{name} arguments must be a JSON object")
    missing = [k for k in TOOLS[name]["inputSchema"].get("required", ()) if k not in args]
    if missing:
        raise ValueError(f"{name} needs the argument(s) {', '.join(missing)} (tools/list gives the input schema)")
    from .capabilities import capabilities
    from .knowledge import load_knowledge
    kb = load_knowledge()

    if name == "irontax_fact_schema":
        return _query_fact_schema(
            kb,
            return_type=args.get("return_type"),
            prefix=args.get("prefix"),
            search=args.get("search"),
            names=args.get("names"),
            elections_only=bool(args.get("elections_only", False)),
            required_only=bool(args.get("required_only", False)),
            jurisdiction=args.get("jurisdiction"),
            limit=args.get("limit"),
            offset=args.get("offset", 0),
        )
    if name == "irontax_calculate":
        from .engine import evaluate
        targets = list(args["targets"])
        known_targets = set(kb.registry.producers) | set(kb.registry.inputs)
        for t in targets:
            if t not in known_targets:
                raise ValueError(_format_unknown_error("target", str(t), known_targets))
        d = evaluate(kb.registry, int(args["tax_year"]), args["facts"], targets).to_dict()
        if not args.get("include_trace"):
            d.pop("trace")
        return d
    if name == "irontax_resolve":
        from .pipeline import resolve
        ctrl_keys = {"format", "compact", "include_trace", "include_excerpts"}
        case = {k: v for k, v in args.items() if k not in ctrl_keys}
        if "fiduciary_k1s" in case and "estate_trust_k1s" not in case:
            case["estate_trust_k1s"] = case.pop("fiduciary_k1s")
        case.setdefault("question", "")
        wp = resolve(case, kb)
        compact = bool(args.get("compact", False))
        if args.get("format") == "markdown":
            return {"markdown": _wp_to_markdown(wp, compact=compact)}
        return _wp_to_dict(
            wp, kb,
            compact=compact,
            include_trace=args.get("include_trace"),
            include_excerpts=args.get("include_excerpts"),
        )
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
            rid = str(args["rule_id"])
            r = kb.registry.rules.get(rid)
            if r is None:
                raise ValueError(_format_unknown_error("rule", rid, kb.registry.rules))
            return {**r.summary(), "notes": r.notes, "inputs": {k: v.description for k, v in r.inputs.items()},
                    "steps": [{"name": s.name, "line": s.line, "expr": s.expr.source} for s in r.steps.values()],
                    "params": {k: {str(y): to_jsonable(v) for y, v in p.by_year.items()} for k, p in r.params.items()}}
        return _query_rules(
            kb,
            return_type=args.get("return_type"),
            prefix=args.get("prefix"),
            kind=args.get("kind"),
            search=args.get("search"),
            limit=args.get("limit"),
            offset=args.get("offset", 0),
        )
    if name == "irontax_authority":
        if "ids" in args and args["ids"] is not None:
            ids = list(args["ids"])
            if not ids:
                raise ValueError("ids must contain at least one authority id")
            for aid in ids:
                if aid not in kb.store.authorities:
                    raise ValueError(_format_unknown_error("authority", str(aid), kb.store.authorities))
            if len(ids) == 1:
                return kb.store.get(ids[0]).to_dict()
            return kb.store.resolve_conflict(
                ids, int(args.get("tax_year", DEFAULT_AUTHORITY_TAX_YEAR)),
                args.get("jurisdiction", "US"), args.get("circuit"), args.get("state"),
            )
        return _query_authorities(
            kb,
            search=args.get("search"),
            auth_type=args.get("type"),
            jurisdiction=args.get("jurisdiction"),
            tax_year=args.get("tax_year"),
            limit=args.get("limit"),
            offset=args.get("offset", 0),
        )
    if name == "irontax_capabilities":
        return _capabilities_summary(kb) if args.get("summary") else capabilities(kb)
    if name == "irontax_explain":
        from .explain import constraints, decision_tree, decision_tree_text
        rid = str(args["rule_id"])
        r = kb.registry.rules.get(rid)
        if r is None:
            raise ValueError(_format_unknown_error("rule", rid, kb.registry.rules))
        fmt = str(args.get("format") or "json").lower()
        if fmt not in ("json", "text"):
            raise ValueError(f"format must be 'json' or 'text', got {fmt!r}")
        inc = bool(args.get("include_constraints", True))
        if fmt == "text":
            out = {"rule": r.id, "text": decision_tree_text(r)}
        else:
            out = decision_tree(r)
        if inc:
            out["constraints"] = constraints(r)
        return out
    if name == "irontax_constraints":
        from .explain import constraints
        lim, off = _parse_pagination(args.get("limit"), args.get("offset", 0))
        kind_filter = (args.get("kind") or "").strip() or None
        if args.get("rule_id"):
            rid = str(args["rule_id"])
            r = kb.registry.rules.get(rid)
            if r is None:
                raise ValueError(_format_unknown_error("rule", rid, kb.registry.rules))
            target_rules = [r]
        else:
            prefixes = _prefixes_for_return(args.get("return_type"))
            p_low = (args.get("prefix") or "").strip().lower()
            target_rules = [
                r for r in sorted(kb.registry.rules.values(), key=lambda x: x.id)
                if (prefixes is None or any(r.id.startswith(p) for p in prefixes))
                and (not p_low or r.id.lower().startswith(p_low))
            ]
        rows = [
            c for r in target_rules for c in constraints(r)
            if kind_filter is None or c.get("kind") == kind_filter
        ]
        total = len(rows)
        if lim is not None:
            page = rows[off:off + lim]
            return {"constraints": page, "total": total, "offset": off, "limit": lim, "has_more": (off + len(page)) < total}
        page = rows[off:] if off else rows
        return {"constraints": page, "total": total}
    if name == "irontax_kb_status":
        return _kb_status(kb)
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
            return _query_sources(kb, search=args.get("search"), limit=args.get("limit"), offset=args.get("offset", 0))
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


# ---------------------------------------------------------------------------- resources & prompts
def _read_resource(uri: str) -> dict:
    from .knowledge import load_knowledge
    kb = load_knowledge()
    if uri == "irontax://kb/status":
        payload = _kb_status(kb)
    elif uri == "irontax://capabilities/summary":
        payload = _capabilities_summary(kb)
    elif uri.startswith("irontax://facts/"):
        raw_rt = uri[len("irontax://facts/"):].strip()
        norm_rt = _normalize_return_type(raw_rt)
        if not norm_rt or (norm_rt != "all" and norm_rt not in _RETURN_PREFIXES):
            raise KeyError(f"unknown return_type in resource URI: {uri!r}")
        payload = _query_fact_schema(kb, return_type=norm_rt)
    else:
        raise KeyError(f"resource not found: {uri}")
    return {
        "contents": [{
            "uri": uri,
            "mimeType": "application/json",
            "text": json.dumps(to_jsonable(payload), default=str),
        }]
    }


def _get_prompt(name: str, arguments: dict | None) -> dict:
    if name not in PROMPTS:
        raise KeyError(f"unknown prompt: {name}")
    args = arguments if isinstance(arguments, dict) else {}
    if name == "prepare_return":
        year = args.get("tax_year") or "2026"
        rt = args.get("return_type") or "1040"
        jur = args.get("jurisdiction") or "US"
        text = (
            f"Prepare a tax year {year} Form {rt} return (jurisdiction: {jur}) using IronTax.\n\n"
            "Follow this strict protocol:\n"
            f"1. Inspect metadata via `irontax_kb_status` and look up only the facts you need via "
            f"`irontax_fact_schema(return_type={rt!r}, search=...)` (never fetch the unfiltered ~2,300-fact dump).\n"
            "2. Call `irontax_resolve` with `compact=true` and ONLY facts explicitly stated by the client or extracted "
            "from official documents via `irontax_extract`.\n"
            "3. Never guess or fabricate missing facts. If `missing_facts` is non-empty or a rule abstains, ask the "
            "client for those exact facts in plain language and re-run `irontax_resolve`.\n"
            "4. Report every figure with its classification (`established`, `conditional`, `uncertain`, `unsupported`), "
            "cite the exact IronTax authorities, flag any `draft_authorities`, and surface all escalations and "
            "unsupported provisions honestly without working around them."
        )
        return {
            "description": PROMPTS[name]["description"],
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
        }
    case_id = args.get("case_id") or "(current case)"
    focus = args.get("focus") or "all areas"
    text = (
        f"Review the IronTax work product for {case_id} (focus: {focus}) as a skeptical CPA reviewer.\n\n"
        "Verify each item in order:\n"
        "1. **Releasability & Classification**: Confirm `releasable`, overall `classification`, and any `policy_actions` blocking release.\n"
        "2. **Draft & Unverified Authorities**: Check `meta.draft_authorities` (early-release forms not for filing) and any unverified or invalidated authorities.\n"
        "3. **Escalations & Unsupported Provisions**: Address every `required`, `review`, and `recommended` escalation and every guard/abstention in `unsupported`.\n"
        "4. **Facts Hygiene**: Verify `facts.unknown` (typos), `missing_facts`, `conflicts`, `facts.model_proposed` (must be confirmed against source documents), and non-zero items in `assumptions_summary`.\n"
        "5. **Positions & Schedules**: Check Circular 230 §10.34 / IRC §6694(a)(2) / Form 8275 findings in `positions` and inspect any schedule tables or elections in `alternatives`.\n"
        "6. **Rule Logic Audit**: Use `irontax_explain` or `irontax_constraints` on any material line item before recommending sign-off."
    )
    return {
        "description": PROMPTS[name]["description"],
        "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
    }


def handle(msg: object) -> dict | None:
    if not isinstance(msg, dict):
        return _err(None, -32600, "invalid request")
    mid, method = msg.get("id"), msg.get("method")
    if not isinstance(method, str) or not method:
        return _err(mid, -32600, "invalid request: missing method")
    if method == "initialize":
        return _ok(mid, {
            "protocolVersion": PROTOCOL,
            "capabilities": {
                "tools": {},
                "resources": {"subscribe": False, "listChanged": False},
                "prompts": {"listChanged": False},
            },
            "serverInfo": {"name": "irontax", "version": __version__},
            "instructions": INSTRUCTIONS,
        })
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
    if method == "resources/list":
        return _ok(mid, {"resources": list(RESOURCES)})
    if method == "resources/templates/list":
        return _ok(mid, {"resourceTemplates": list(RESOURCE_TEMPLATES)})
    if method == "resources/read":
        params = msg.get("params")
        if not isinstance(params, dict) or not isinstance(params.get("uri"), str) or not params["uri"].strip():
            return _err(mid, -32602, "invalid params: expected {uri: string}")
        try:
            return _ok(mid, _read_resource(params["uri"].strip()))
        except KeyError as exc:
            return _err(mid, -32002, str(exc.args[0] if exc.args else exc))
        except Exception as exc:
            return _err(mid, -32603, f"resource read error: {exc}")
    if method == "prompts/list":
        return _ok(mid, {"prompts": list(PROMPTS.values())})
    if method == "prompts/get":
        params = msg.get("params")
        if not isinstance(params, dict) or not isinstance(params.get("name"), str) or not params["name"].strip():
            return _err(mid, -32602, "invalid params: expected {name: string}")
        pargs = params.get("arguments")
        if pargs is not None and not isinstance(pargs, dict):
            return _err(mid, -32602, "invalid params: arguments must be an object")
        try:
            return _ok(mid, _get_prompt(params["name"].strip(), pargs))
        except KeyError as exc:
            return _err(mid, -32602, str(exc.args[0] if exc.args else exc))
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
