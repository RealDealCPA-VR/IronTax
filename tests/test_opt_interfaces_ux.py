"""Comprehensive regression tests for Agent-DX and End-User Interface upgrades:
- mcp_server.py (20 tools, filtering/pagination, compact resolve, fuzzy did_you_mean, resources & prompts)
- rest.py (query parsing, /api & /api/openapi.json, parity endpoints, GZip, UI ETag/304, HEAD)
- llm.py (return-type case normalization, trimmed core + form/IDF/non-alphabetical scoping, curated dicts,
  vLLM/Ollama <think>/fence/brace parsing, finish_reason=length, HTTPError body + json_object fallback,
  URLError hints, IRONTAX_LLM_TIMEOUT/IRONTAX_LLM_MAX_TOKENS)
- ui/index.html (BC substrings, TY 2026, sessionStorage Bearer auth, return selector, Reset/Export/Print,
  CSS checkbox fix, NUMERIC_INPUTS clash check, rich showWork, lazy searchable facts)
- cli.py (traceback fixes, friendly JSON arg errors, validations, TY 2026 defaults, --compact/--feeds/
  --year/--jurisdiction/--search/--return, client rotate, irontax doctor)
"""
from __future__ import annotations

import gzip
import http.client
import io
import json
from pathlib import Path
import threading
from types import SimpleNamespace
import urllib.error

import pytest

from irontax import capabilities, cli, llm, mcp_server, rest
from irontax.errors import IronTaxError
from irontax.workspace import Workspace, generate_key

REPO_ROOT = Path(__file__).resolve().parents[1]
SINGLE_50K = {"filing_status": "single", "wages": 50000, "federal_withholding": 5000}


def _wsgi_call(app, method: str, path: str, body: bytes = b"", headers: dict[str, str] | None = None,
               server_name: str = "127.0.0.1", server_port: str = "8765"):
    hdrs = {k.lower(): v for k, v in (headers or {}).items()}
    qs = ""
    if "?" in path:
        path, qs = path.split("?", 1)
    env: dict[str, object] = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": qs,
        "SERVER_NAME": server_name,
        "SERVER_PORT": server_port,
        "REMOTE_ADDR": "127.0.0.1",
        "wsgi.version": (1, 0),
        "wsgi.url_scheme": "http",
        "wsgi.input": io.BytesIO(body),
        "wsgi.errors": io.StringIO(),
        "wsgi.multithread": True,
        "wsgi.multiprocess": False,
        "wsgi.run_once": False,
    }
    if "content-type" in hdrs:
        env["CONTENT_TYPE"] = hdrs.pop("content-type")
    if "content-length" in hdrs:
        env["CONTENT_LENGTH"] = hdrs.pop("content-length")
    elif body:
        env["CONTENT_LENGTH"] = str(len(body))
    for k, v in hdrs.items():
        env["HTTP_" + k.upper().replace("-", "_")] = v

    captured: dict[str, object] = {}

    def start_response(status_str, resp_headers, exc_info=None):
        captured["status"] = int(status_str.split(" ", 1)[0])
        captured["headers"] = {k.lower(): v for k, v in resp_headers}

    chunks = app(env, start_response)
    return captured["status"], captured["headers"], b"".join(chunks)


def _mcp(method: str, params: dict | None = None, mid: int = 1) -> dict:
    msg: dict = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    return mcp_server.handle(msg)


# ------------------------------------------------------------------ 1. MCP Server (20 tools, filters, compact, resources, prompts)
def test_mcp_20_tools_and_instructions():
    assert len(mcp_server.TOOLS) == 20
    for expected in ("irontax_explain", "irontax_constraints", "irontax_kb_status"):
        assert expected in mcp_server.TOOLS
    instr = mcp_server.INSTRUCTIONS
    assert "missing_facts" in instr
    assert "compact=true" in instr
    assert "irontax_fact_schema" in instr
    assert "irontax_kb_status" in instr


def test_mcp_fact_schema_bc_filtering_and_pagination(monkeypatch):
    # Bare {} returns plain {name: spec} (100% BC)
    bare = mcp_server.call_tool("irontax_fact_schema", {})
    assert isinstance(bare, dict) and "wages" in bare and "facts" not in bare
    assert len(bare) > 2000

    # Filter by return_type (case-insensitive)
    corp = mcp_server.call_tool("irontax_fact_schema", {"return_type": "1120"})
    assert "corp_gross_receipts" in corp and "wages" not in corp
    scorp = mcp_server.call_tool("irontax_fact_schema", {"return_type": "1120s"})
    assert len(scorp) < 150 and "wages" not in scorp

    # Filter by return_type=1040 + jurisdiction US-CA includes ca_resident & ca_withholding
    ca = mcp_server.call_tool("irontax_fact_schema", {"return_type": "1040", "jurisdiction": "US-CA", "prefix": "ca_"})
    assert "ca_resident" in ca and "ca_withholding" in ca

    # Search, names, elections_only, required_only
    found = mcp_server.call_tool("irontax_fact_schema", {"search": "california income tax withheld"})
    assert "ca_withholding" in found
    exact = mcp_server.call_tool("irontax_fact_schema", {"names": ["wages", "filing_status", "nonexistent_fact"]})
    assert set(exact) == {"wages", "filing_status"}
    elecs = mcp_server.call_tool("irontax_fact_schema", {"return_type": "1040", "elections_only": True})
    assert elecs and all(v.get("election") is True for v in elecs.values())
    reqs = mcp_server.call_tool("irontax_fact_schema", {"return_type": "1040", "required_only": True, "limit": 10})
    assert reqs["limit"] == 10 and reqs["offset"] == 0 and reqs["total"] >= 10
    assert all(v.get("required_when_relevant") is True for v in reqs["facts"].values())

    # Pagination returns wrapper only when limit is set
    p1 = mcp_server.call_tool("irontax_fact_schema", {"return_type": "1120", "limit": 5, "offset": 0})
    p2 = mcp_server.call_tool("irontax_fact_schema", {"return_type": "1120", "limit": 5, "offset": 5})
    assert len(p1["facts"]) == 5 and p1["has_more"] is True
    assert set(p1["facts"]).isdisjoint(set(p2["facts"]))

    # Auto-delegation when capabilities.fact_schema supports new kwargs (opt-perf-core merge readiness)
    called = []

    def upgraded_fact_schema(kb, *, return_type=None, search=None, prefix=None, names=None,
                             elections_only=False, required_only=False, limit=None, offset=0):
        called.append((return_type, search, limit, offset))
        return {"facts": {"wages": {"type": "money"}}, "total": 1, "offset": offset, "limit": limit, "has_more": False}

    monkeypatch.setattr(capabilities, "fact_schema", upgraded_fact_schema)
    delegated = mcp_server.call_tool("irontax_fact_schema", {"return_type": "1040", "search": "wages", "limit": 5})
    assert called == [("1040", "wages", 5, 0)] and delegated["facts"]["wages"]["type"] == "money"


def test_mcp_rules_sources_and_authority_search_and_fuzzy_errors():
    # irontax_rules filtering & pagination
    guards = mcp_server.call_tool("irontax_rules", {"return_type": "1040", "kind": "guard", "limit": 5, "offset": 0})
    assert len(guards["rules"]) == 5 and guards["has_more"] is True
    assert all(r["kind"] == "guard" and r["id"].startswith("fed.ind.") for r in guards["rules"])

    ca_rules = mcp_server.call_tool("irontax_rules", {"prefix": "ca.ind.", "search": "540"})
    assert any(r["id"] == "ca.ind.form_540" for r in ca_rules["rules"])

    # Fuzzy did_you_mean on unknown rule_id (no raw KeyError!)
    bad_rule = _mcp("tools/call", {"name": "irontax_rules", "arguments": {"rule_id": "fed.ind.regular_tx"}})["result"]
    assert bad_rule["isError"] is True
    assert "KeyError" not in bad_rule["content"][0]["text"]
    assert "did you mean" in bad_rule["content"][0]["text"] and "fed.ind.regular_tax" in bad_rule["content"][0]["text"]

    # irontax_sources(list) search & pagination
    srcs = mcp_server.call_tool("irontax_sources", {"action": "list", "search": "1120", "limit": 3, "offset": 0})
    assert len(srcs["sources"]) <= 3 and srcs["total"] >= 1
    assert all("1120" in (s["id"] + s["title"]).lower() for s in srcs["sources"])

    # irontax_authority list/search mode (no ids required!)
    drafts = mcp_server.call_tool("irontax_authority", {"type": "form_draft", "limit": 5})
    assert len(drafts["authorities"]) == 5 and drafts["total"] >= 50
    assert all(a["type"] == "form_draft" and "excerpts" not in a for a in drafts["authorities"])

    ca_auth = mcp_server.call_tool("irontax_authority", {"jurisdiction": "US-CA", "search": "540", "tax_year": 2025, "limit": 5})
    assert ca_auth["authorities"] and all(a["jurisdiction"] == "US-CA" for a in ca_auth["authorities"])

    # Fuzzy did_you_mean on unknown authority id, unknown tool, and unknown target
    bad_auth = _mcp("tools/call", {"name": "irontax_authority", "arguments": {"ids": ["rp-2023-34-3.01-t"]}})["result"]
    assert bad_auth["isError"] is True and "did you mean" in bad_auth["content"][0]["text"]
    bad_tool = _mcp("tools/call", {"name": "irontax_resolfe", "arguments": {}})["result"]
    assert bad_tool["isError"] is True and "irontax_resolve" in bad_tool["content"][0]["text"]
    bad_target = _mcp("tools/call", {"name": "irontax_calculate", "arguments": {
        "tax_year": 2025, "facts": SINGLE_50K, "targets": ["regular_tx"],
    }})["result"]
    assert bad_target["isError"] is True and "regular_tax" in bad_target["content"][0]["text"]


def test_mcp_resolve_compact_cuts_context_dramatically():
    full = mcp_server.call_tool("irontax_resolve", {"tax_year": 2025, "facts": SINGLE_50K})
    comp = mcp_server.call_tool("irontax_resolve", {"tax_year": 2025, "facts": SINGLE_50K, "compact": True})
    full_sz = len(json.dumps(full))
    comp_sz = len(json.dumps(comp))
    assert full_sz > 500_000
    assert comp_sz < full_sz * 0.15, f"compact payload too large: {comp_sz} vs {full_sz}"
    assert "trace" not in comp["calculation"]
    assert "assumed" not in comp["facts"]
    assert "assumptions_summary" in comp and comp["assumptions_summary"]["default_zero_count"] > 100
    assert isinstance(comp["validation"], dict) and comp["validation"]["passed_count"] > 0
    assert all("excerpts" not in a for a in comp["authorities"])
    assert all("conditions_count" in c for c in comp["conclusions"])

    # Explicit opt-ins restore trace and excerpts even in compact mode
    with_trace = mcp_server.call_tool("irontax_resolve", {
        "tax_year": 2025, "facts": SINGLE_50K, "compact": True, "include_trace": True, "include_excerpts": True,
    })
    assert len(with_trace["calculation"]["trace"]) > 100
    assert any("excerpts" in a for a in with_trace["authorities"])

    # Compact markdown works too
    md_full = mcp_server.call_tool("irontax_resolve", {"tax_year": 2025, "facts": SINGLE_50K, "format": "markdown"})["markdown"]
    md_comp = mcp_server.call_tool("irontax_resolve", {"tax_year": 2025, "facts": SINGLE_50K, "format": "markdown", "compact": True})["markdown"]
    assert len(md_comp) < len(md_full)

    # Auto-delegation when wp.to_dict / wp.to_markdown support compact (opt-perf-core merge readiness)
    class FakeUpgradedWP:
        def to_dict(self, *, compact=False, include_trace=None, include_excerpts=None):
            return {"delegated": True, "compact": compact, "include_trace": include_trace, "include_excerpts": include_excerpts}

        def to_markdown(self, *, compact=False):
            return f"delegated-md:{compact}"

    fwp = FakeUpgradedWP()
    assert mcp_server._wp_to_dict(fwp, compact=True, include_trace=False, include_excerpts=False) == {
        "delegated": True, "compact": True, "include_trace": False, "include_excerpts": False,
    }
    assert mcp_server._wp_to_markdown(fwp, compact=True) == "delegated-md:True"


def test_mcp_explain_constraints_kb_status_resources_and_prompts():
    # irontax_explain (json & text)
    exp_json = mcp_server.call_tool("irontax_explain", {"rule_id": "fed.ind.regular_tax"})
    assert exp_json["rule"] == "fed.ind.regular_tax" and "steps" in exp_json and "constraints" in exp_json
    exp_text = mcp_server.call_tool("irontax_explain", {
        "rule_id": "fed.ind.regular_tax", "format": "text", "include_constraints": False,
    })
    assert "fed.ind.regular_tax" in exp_text["text"] and "constraints" not in exp_text

    # irontax_constraints
    c_one = mcp_server.call_tool("irontax_constraints", {"rule_id": "fed.ind.regular_tax", "kind": "branch"})
    assert c_one["constraints"] and all(c["kind"] == "branch" for c in c_one["constraints"])
    c_page = mcp_server.call_tool("irontax_constraints", {"return_type": "1040", "kind": "abstains_when", "limit": 5})
    assert len(c_page["constraints"]) == 5 and c_page["has_more"] is True

    # irontax_kb_status
    st = mcp_server.call_tool("irontax_kb_status", {})
    assert len(st["knowledge_sha256"]) == 64
    assert 2025 in st["tax_years"] and 2026 in st["tax_years"]
    assert "1040" in st["return_types"] and "US-CA" in st["jurisdictions"]
    assert st["counts"]["rules"] > 200 and st["counts"]["guards"] > 20
    assert st["counts"]["inputs"] > 2000 and st["counts"]["verified"] > 1000
    assert st["counts"]["sources"] > 500 and st["counts"]["draft_authorities"] > 0

    # Initialize advertises resources & prompts
    init = _mcp("initialize", {})["result"]
    assert "resources" in init["capabilities"] and "prompts" in init["capabilities"]

    # resources/list, resources/templates/list, resources/read
    rlist = _mcp("resources/list")["result"]["resources"]
    uris = {r["uri"] for r in rlist}
    assert {"irontax://kb/status", "irontax://capabilities/summary", "irontax://facts/1040"} <= uris
    tmpls = _mcp("resources/templates/list")["result"]["resourceTemplates"]
    assert any(t["uriTemplate"] == "irontax://facts/{return_type}" for t in tmpls)

    for uri in ("irontax://kb/status", "irontax://capabilities/summary", "irontax://facts/1120"):
        rr = _mcp("resources/read", {"uri": uri})["result"]
        assert rr["contents"][0]["uri"] == uri and json.loads(rr["contents"][0]["text"])
    r_err = _mcp("resources/read", {"uri": "irontax://does/not/exist"})
    assert r_err["error"]["code"] == -32002

    # prompts/list, prompts/get
    plist = _mcp("prompts/list")["result"]["prompts"]
    assert {p["name"] for p in plist} == {"prepare_return", "review_work_product"}
    p1 = _mcp("prompts/get", {"name": "prepare_return", "arguments": {"tax_year": "2026", "return_type": "1120"}})["result"]
    assert "2026" in p1["messages"][0]["content"]["text"] and "1120" in p1["messages"][0]["content"]["text"]
    p2 = _mcp("prompts/get", {"name": "review_work_product", "arguments": {"case_id": "acme-2026"}})["result"]
    assert "acme-2026" in p2["messages"][0]["content"]["text"]
    p_err = _mcp("prompts/get", {"name": "nope"})
    assert p_err["error"]["code"] == -32602


# ------------------------------------------------------------------ 2. REST API (discovery, parity, GZip, ETag, HEAD)
def test_rest_discovery_parity_and_auth():
    app = rest.make_wsgi_app(api_key="tok-ux-test")
    auth = {"Authorization": "Bearer tok-ux-test", "Content-Type": "application/json"}

    # Discovery & parity endpoints require Bearer auth when configured
    for method, path in (
        ("GET", "/api"),
        ("GET", "/api/openapi.json"),
        ("GET", "/api/authorities?limit=3"),
        ("GET", "/api/explain/fed.ind.regular_tax"),
        ("POST", "/api/research"),
    ):
        st, _, _ = _wsgi_call(app, method, path, b"{}" if method == "POST" else b"", {"Content-Type": "application/json"})
        assert st == 401, (method, path)

    # GET /api and GET /api/openapi.json
    st, _, raw = _wsgi_call(app, "GET", "/api", headers=auth)
    idx = json.loads(raw)
    assert st == 200 and idx["openapi"] == "/api/openapi.json" and len(idx["endpoints"]) >= 20

    st, _, raw = _wsgi_call(app, "GET", "/api/openapi.json", headers=auth)
    spec = json.loads(raw)
    assert st == 200 and spec["openapi"] == "3.1.0"
    for p in ("/api/facts", "/api/rules", "/api/authorities", "/api/explain/{rule_id}",
              "/api/simulate", "/api/payroll", "/api/multiyear", "/api/rollforward", "/api/research", "/mcp"):
        assert p in spec["paths"], p

    # Query-string filtering on GET /api/facts, /api/rules, /api/authorities, /api/explain/{rule_id}, /api/capabilities
    st, _, raw = _wsgi_call(app, "GET", "/api/facts?return_type=1120&search=receipts&limit=5&offset=0", headers=auth)
    facts_page = json.loads(raw)
    assert st == 200 and "facts" in facts_page and "corp_gross_receipts" in facts_page["facts"]

    st, _, raw = _wsgi_call(app, "GET", "/api/rules?return_type=1040&kind=guard&limit=4", headers=auth)
    rules_page = json.loads(raw)
    assert st == 200 and len(rules_page["rules"]) == 4

    st, _, raw = _wsgi_call(app, "GET", "/api/authorities?type=form_draft&limit=3", headers=auth)
    auth_page = json.loads(raw)
    assert st == 200 and len(auth_page["authorities"]) == 3

    st, _, raw = _wsgi_call(app, "GET", "/api/explain/fed.ind.regular_tax", headers=auth)
    exp = json.loads(raw)
    assert st == 200 and exp["rule"] == "fed.ind.regular_tax" and "constraints" in exp

    st, _, raw = _wsgi_call(app, "GET", "/api/explain/fed.ind.regular_tx", headers=auth)
    assert st == 404 and "fed.ind.regular_tax" in json.loads(raw).get("did_you_mean", [])

    st, _, raw = _wsgi_call(app, "GET", "/api/capabilities?summary=1", headers=auth)
    assert st == 200 and "coverage" in json.loads(raw) and len(raw) < 30_000

    # POST /api/resolve compact & fiduciary_k1s alias
    body = json.dumps({"tax_year": 2025, "facts": SINGLE_50K, "compact": True}).encode()
    st, _, raw = _wsgi_call(app, "POST", "/api/resolve", body, headers=auth)
    assert st == 200 and len(raw) < 100_000 and "trace" not in json.loads(raw)["calculation"]

    fid_body = json.dumps({
        "tax_year": 2025,
        "facts": SINGLE_50K,
        "compact": True,
        "fiduciary_k1s": [{"estate_or_trust": "T", "box1": 1000}],
    }).encode()
    st, _, raw = _wsgi_call(app, "POST", "/api/resolve", fid_body, headers=auth)
    assert st == 200 and json.loads(raw)["calculation"]["values"]["total_income"] == 51000

    # Parity POST endpoints: simulate, payroll, multiyear, rollforward, research
    sim_body = json.dumps({
        "tax_year": 2025, "return": "1120S",
        "facts": {"scorp_gross_receipts": 100000, "scorp_other_deductions": 20000},
        "owners": [{"name": "A", "share": 100,
                    "k1": {"beginning_stock_basis": 50000, "material_participation": True,
                           "trading_business": False, "all_at_risk": True},
                    "case": {"facts": {"filing_status": "single", "wages": 40000}}}],
    }).encode()
    st, _, raw = _wsgi_call(app, "POST", "/api/simulate", sim_body, headers=auth)
    assert st == 200 and json.loads(raw)["entity"]["meta"]["return"] == "1120S"

    emp_case = json.loads((REPO_ROOT / "examples" / "payroll-employer.json").read_text(encoding="utf-8"))
    st, _, raw = _wsgi_call(app, "POST", "/api/payroll", json.dumps(emp_case).encode(), headers=auth)
    assert st == 200 and json.loads(raw)["reconciled"] is True

    my_body = json.dumps({"years": [
        {"tax_year": 2024, "facts": SINGLE_50K},
        {"tax_year": 2025, "facts": SINGLE_50K},
    ]}).encode()
    st, _, raw = _wsgi_call(app, "POST", "/api/multiyear", my_body, headers=auth)
    assert st == 200 and len(json.loads(raw)["years"]) == 2

    rf_body = json.dumps({"tax_year": 2024, "facts": SINGLE_50K}).encode()
    st, _, raw = _wsgi_call(app, "POST", "/api/rollforward", rf_body, headers=auth)
    assert st == 200 and json.loads(raw)["next_year"]["tax_year"] == 2025

    res_body = json.dumps({"question": "California standard deduction", "top": 2, "tax_year": 2025, "jurisdiction": "US-CA"}).encode()
    st, _, raw = _wsgi_call(app, "POST", "/api/research", res_body, headers=auth)
    assert st == 200 and len(json.loads(raw)["passages"]) == 2


def test_rest_gzip_etag_304_and_head():
    app = rest.make_wsgi_app()

    # GZip compression on responses >= 1 KB
    st_plain, hdrs_plain, raw_plain = _wsgi_call(app, "GET", "/api/facts")
    st_gz, hdrs_gz, raw_gz = _wsgi_call(app, "GET", "/api/facts", headers={"Accept-Encoding": "gzip, deflate"})
    assert st_plain == 200 and st_gz == 200
    assert hdrs_gz.get("content-encoding") == "gzip"
    assert "accept-encoding" in hdrs_gz.get("vary", "").lower()
    assert len(raw_gz) < len(raw_plain) * 0.25
    assert json.loads(gzip.decompress(raw_gz)) == json.loads(raw_plain)

    # Small responses (< 1 KB) and gzip;q=0 are NOT compressed
    st_h, hdrs_h, _ = _wsgi_call(app, "GET", "/api/health", headers={"Accept-Encoding": "gzip"})
    assert st_h == 200 and "content-encoding" not in hdrs_h and hdrs_h["cache-control"] == "no-store"
    st_q0, hdrs_q0, _ = _wsgi_call(app, "GET", "/api/facts", headers={"Accept-Encoding": "gzip;q=0"})
    assert st_q0 == 200 and "content-encoding" not in hdrs_q0

    # UI ETag + If-None-Match -> 304 Not Modified + Cache-Control: no-cache (while /api/* stays no-store)
    st_ui, hdrs_ui, raw_ui = _wsgi_call(app, "GET", "/")
    assert st_ui == 200 and hdrs_ui["cache-control"] == "no-cache" and hdrs_ui.get("etag")
    etag = hdrs_ui["etag"]
    st_304, hdrs_304, raw_304 = _wsgi_call(app, "GET", "/index.html", headers={"If-None-Match": etag})
    assert st_304 == 304 and raw_304 == b"" and hdrs_304["etag"] == etag and hdrs_304["cache-control"] == "no-cache"
    st_weak, _, _ = _wsgi_call(app, "GET", "/", headers={"If-None-Match": f"W/{etag}"})
    assert st_weak == 304

    # HEAD on GET routes (WSGI + live stdlib HTTP server)
    st_head, hdrs_head, raw_head = _wsgi_call(app, "HEAD", "/api/facts")
    assert st_head == 200 and raw_head == b"" and int(hdrs_head["content-length"]) == len(raw_plain)

    srv = rest.make_server("127.0.0.1", 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
        conn.request("HEAD", "/api/health")
        resp = conn.getresponse()
        assert resp.status == 200 and resp.read() == b"" and int(resp.getheader("Content-Length")) > 0
        conn.request("HEAD", "/")
        resp2 = conn.getresponse()
        assert resp2.status == 200 and resp2.read() == b"" and resp2.getheader("ETag") == etag
        conn.close()
    finally:
        srv.shutdown()
        srv.server_close()


# ------------------------------------------------------------------ 3. LLM Scoping & Local vLLM/Ollama DX
def test_llm_scoping_fixes_bugs_1_2_3(kb):
    # Bug 1: case-insensitive return_type normalization (never falls back to 2,292 inputs!)
    for low_rt in ("1120s", "990t", "ct1", "941x"):
        scoped = llm._scope_inputs(kb.registry.inputs, "gross receipts", return_type=low_rt)
        assert 0 < len(scoped) < 200 and "wages" not in scoped, low_rt
    all_scoped = llm._scope_inputs(kb.registry.inputs, "anything", return_type="all")
    assert len(all_scoped) > 2000

    # Bug 2: trimmed _CORE_1040_RULES (80-115 inputs, all valid), non-alphabetical ranking, CA/Schedule F/forms
    core_inputs = {n for rid in llm._CORE_1040_RULES for n, s in kb.registry.rules[rid].inputs.items() if not s.election}
    assert 75 <= len(core_inputs) <= 120

    ca_text = llm._scope_inputs(kb.registry.inputs, "California Form 540 withholding $5,000", return_type="1040")
    assert "ca_resident" in ca_text and "ca_withholding" in ca_text and len(ca_text) <= llm.DEFAULT_MAX_EXTRACT_INPUTS

    ca_jur = llm._scope_inputs(kb.registry.inputs, "Single filer with wages $90,000", return_type="1040", jurisdiction="US-CA")
    assert "ca_resident" in ca_jur and "ca_withholding" in ca_jur

    ca_q = llm._scope_inputs(kb.registry.inputs, "Single filer wages $90,000", return_type="1040", question="What is my California 540 tax?")
    assert "ca_resident" in ca_q and "ca_withholding" in ca_q

    sched_f = llm._scope_inputs(kb.registry.inputs, "Schedule F net farm profit of $40,000", return_type="1040")
    assert "schedule_f_net_profit" in sched_f
    assert sum(1 for k in sched_f if "cfc" in k) == 0

    for prompt, expected_key in (
        ("Form 6251 AMT ISO adjustment", "amt_iso_adjustment"),
        ("Form 8863 AOTC tuition expenses", "aotc_line1"),
        ("Form 5329 early IRA withdrawal", "early_distributions"),
        ("Form 8962 marketplace premium tax credit", "received_form_1095a"),
        ("Form 2555 foreign earned income exclusion", "files_form_2555"),
        ("Form 8889 HSA contribution $4,000", "hsa_contributions"),
        ("Form 8889 HSA coverage", "hsa_coverage"),
    ):
        s = llm._scope_inputs(kb.registry.inputs, prompt, return_type="1040")
        assert expected_key in s, (prompt, expected_key)
        assert len(s) <= llm.DEFAULT_MAX_EXTRACT_INPUTS

    # Bug 3: small caller-curated inputs dict handled consistently across all return types
    curated = {
        "wages": kb.registry.inputs["wages"],
        "custom_curated_field": SimpleNamespace(type="money", description="Custom", values=None, election=False, has_default=False),
    }
    for rt in ("1040", "1120", "1065"):
        res = llm._scope_inputs(curated, "text", return_type=rt)
        assert set(res) == set(curated), rt


def test_llm_local_vllm_ollama_resilience_and_env_knobs(monkeypatch):
    class FakeResp:
        def __init__(self, payload: bytes):
            self._payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return self._payload[:n] if n >= 0 else self._payload

    # 1. Strip <think>...</think>, unmatched </think>, markdown ```json``` fences, and prose wrapper
    for raw_content in (
        '<think>Let me think step by step.\n{"wrong": 1}</think>\n{"facts": []}',
        'internal reasoning here...</think>\n```json\n{"facts": [{"name": "wages"}]}\n```',
        'Here is the JSON:\n```json\n{"ok": true}\n```\nDone.',
        'Result: {"ok": true} (verified)',
    ):
        m = llm.LocalModel("qwen3", "http://127.0.0.1:8000/v1", max_retries=0, provider="vllm")
        body = json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": raw_content}}]}).encode()
        m._opener.open = lambda req, timeout=0, b=body: FakeResp(b)
        parsed = m.complete_json("sys", "p", {"type": "object"})
        assert isinstance(parsed, dict) and parsed, raw_content

    # Also works in AnthropicModel
    resp = SimpleNamespace(
        stop_reason="end_turn",
        content=[SimpleNamespace(type="text", text='```json\n{"questions": ["Check basis"]}\n```')],
    )
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: resp)))
    am = llm.AnthropicModel(allow_remote=True, client=client)
    assert am.complete_json("s", "p", {}) == {"questions": ["Check basis"]}

    # 2. Detect finish_reason == "length"
    m_len = llm.LocalModel("qwen3", "http://127.0.0.1:8000/v1", max_retries=0, max_tokens=2048, provider="vllm")
    trunc = json.dumps({"choices": [{"finish_reason": "length", "message": {"content": '{"facts": ['}}]}).encode()
    m_len._opener.open = lambda req, timeout=0: FakeResp(trunc)
    assert m_len.complete_json("s", "p", {}) is None
    assert "finish_reason=length" in m_len.last_error and "IRONTAX_LLM_MAX_TOKENS" in m_len.last_error

    # 3. HTTPError includes truncated response body AND one-shot fallback from json_schema -> json_object
    sent_formats = []

    def open_with_fallback(req, timeout=0):
        payload = json.loads(req.data.decode())
        sent_formats.append(payload["response_format"]["type"])
        if len(sent_formats) == 1:
            raise urllib.error.HTTPError(
                req.full_url, 400, "Bad Request", {},
                io.BytesIO(b'{"error": "response_format json_schema is unsupported for this model"}'),
            )
        return FakeResp(json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": '{"ok": true}'}}]}).encode())

    m_fb = llm.LocalModel("llama3.1", "http://127.0.0.1:11434/v1", max_retries=0, provider="ollama")
    m_fb._opener.open = open_with_fallback
    assert m_fb.complete_json("s", "p", {"type": "object"}) == {"ok": True}
    assert sent_formats == ["json_schema", "json_object"]

    # Non-schema 404 HTTPError exposes body text in last_error
    m_404 = llm.LocalModel("missing", "http://127.0.0.1:8000/v1", max_retries=0, provider="vllm")
    m_404._opener.open = lambda req, timeout=0: (_ for _ in ()).throw(
        urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b"model 'missing' not found"))
    )
    assert m_404.complete_json("s", "p", {}) is None
    assert "model 'missing' not found" in m_404.last_error

    # 4. URLError includes actionable base_url & env var hint
    m_url = llm.LocalModel("qwen3", "http://127.0.0.1:8000/v1", max_retries=0, provider="vllm")
    m_url._opener.open = lambda req, timeout=0: (_ for _ in ()).throw(urllib.error.URLError("connection refused"))
    assert m_url.complete_json("s", "p", {}) is None
    assert "http://127.0.0.1:8000/v1" in m_url.last_error and "IRONTAX_VLLM_URL" in m_url.last_error

    # 5. IRONTAX_LLM_TIMEOUT & IRONTAX_LLM_MAX_TOKENS in make_model()
    monkeypatch.setenv("IRONTAX_LLM_TIMEOUT", "45.5")
    monkeypatch.setenv("IRONTAX_LLM_MAX_TOKENS", "8192")
    m_env = llm.make_model("vllm:Qwen/Qwen3-32B")
    assert m_env.timeout == 45.5 and m_env.max_tokens == 8192

    monkeypatch.setenv("IRONTAX_LLM_MAX_TOKENS", "not-an-int")
    with pytest.raises(IronTaxError, match="IRONTAX_LLM_MAX_TOKENS"):
        llm.make_model("vllm:Qwen/Qwen3-32B")


# ------------------------------------------------------------------ 4. Web UI (ui/index.html)
def test_web_ui_modernization_and_bc_invariants():
    html = (REPO_ROOT / "src" / "irontax" / "ui" / "index.html").read_text(encoding="utf-8")

    # Critical backward-compatibility substrings
    for needle in (
        'id="lists"',
        'id="casefile"',
        "Questions to answer",
        "askMissing(out, wp.missing_facts)",
        "...gatherLists()",
        'for (const id of NUMERIC_INPUTS) $(id).value = "";',
        "catch (err)",
        "Could not load fact schema",
    ):
        assert needle in html, f"missing BC substring: {needle}"

    # Upgrades verified
    assert 'value="2026"' in html
    assert "sessionStorage" in html and "localStorage" not in html
    assert "Authorization" in html and "Bearer " in html
    assert 'id="return_type"' in html
    assert 'rt === "1040" ? {filing_status:' in html
    assert 'input:not([type="checkbox"])' in html
    assert "NUMERIC_INPUTS.filter(" in html
    assert 'id="reset"' in html and "Copy JSON" in html and "Export JSON" in html and "window.print()" in html
    assert "draft_authorities" in html and "esc-required" in html
    assert "wp.facts.unknown" in html and "unknown_fact_suggestions" in html
    assert "wp.positions" in html and "wp.reviewer_questions" in html and "wp.conflicts" in html
    assert "Default-zero conditions assumed" in html
    assert 'id="fact_search"' in html and "renderFactsTable" in html


# ------------------------------------------------------------------ 5. CLI (crash-free, flags, client rotate, doctor)
def test_cli_fixes_tracebacks_and_friendly_errors(tmp_path, capsys):
    # 1. authorities show with empty ids & conflict with <2 ids -> exit 1 cleanly
    assert cli.main(["authorities", "show"]) == 1
    assert "usage:" in capsys.readouterr().err
    assert cli.main(["authorities", "conflict", "f1040-2025"]) == 1
    assert "usage:" in capsys.readouterr().err

    # 2. calc --facts '[1,2]' -> exit 1 cleanly (no AttributeError traceback)
    assert cli.main(["calc", "--year", "2025", "--facts", "[1,2]", "--target", "regular_tax"]) == 1
    assert "JSON object" in capsys.readouterr().err

    # 3. knowledge save without case -> exit 1 cleanly (no TypeError traceback)
    assert cli.main(["knowledge", "save"]) == 1
    assert "usage:" in capsys.readouterr().err

    # 4. Directory passed as case/facts -> exit 1 cleanly (no IsADirectoryError traceback)
    assert cli.main(["resolve", str(tmp_path)]) == 1
    assert "directory" in capsys.readouterr().err

    # 5. Friendly missing file error in _load_json_arg
    with pytest.raises(ValueError, match="file not found"):
        cli._load_json_arg("definitely-missing-case.json")

    # 6. sources impact missing location & extract empty docs
    assert cli.main(["sources", "impact"]) == 1
    assert "usage:" in capsys.readouterr().err
    assert cli.main(["extract"]) == 1
    assert "usage:" in capsys.readouterr().err

    # 7. _answer validates YYYY-MM-DD date format
    assert cli._answer({"type": "date"}, "2026-04-15") == "2026-04-15"
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        cli._answer({"type": "date"}, "04/15/2026")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        cli._answer({"type": "date"}, "not-a-date")


def test_cli_defaults_flags_and_compact(capsys, monkeypatch):
    parser = cli.build_parser()
    assert parser.parse_args(["ask", "test?"]).year == 2026
    assert parser.parse_args(["authorities"]).year == 2026

    # resolve --compact --json
    case_json = json.dumps({"tax_year": 2025, "facts": SINGLE_50K})
    assert cli.main(["resolve", case_json, "--compact", "--json"]) == 0
    out_raw = capsys.readouterr().out
    out = json.loads(out_raw)
    assert len(out_raw) < 120_000 and "trace" not in out["calculation"] and "assumptions_summary" in out

    # rules list --return --search --kind
    assert cli.main(["rules", "list", "--return", "1040", "--kind", "guard", "--search", "estimated", "--json"]) == 0
    r_rows = json.loads(capsys.readouterr().out)
    assert r_rows and all(r["kind"] == "guard" for r in r_rows)

    # authorities list --search --type --jurisdiction
    assert cli.main(["authorities", "list", "--jurisdiction", "US-CA", "--search", "540", "--json"]) == 0
    a_rows = json.loads(capsys.readouterr().out)
    assert a_rows and any("540" in r["id"] for r in a_rows)

    # research --year --jurisdiction
    assert cli.main(["research", "California standard deduction", "--top", "2", "--year", "2025", "--jurisdiction", "US-CA", "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert len(res["passages"]) == 2

    # newlaw --feeds --include-extra-feeds
    from irontax import watch
    monkeypatch.setattr(watch, "fetch_url", lambda url: b"<html></html>")
    code = cli.main(["newlaw", "--bulletins", "1", "--year", "2026", "--feeds", "irb", "federal_register", "--json"])
    assert code in (0, 2)
    nl = json.loads(capsys.readouterr().out)
    assert set(nl["feeds"]) == {"irb", "federal_register"}


def test_cli_client_rotate(tmp_path, monkeypatch, capsys):
    pytest.importorskip("cryptography")
    k1 = generate_key()
    k2 = generate_key()
    monkeypatch.setenv("IRONTAX_CLIENTS", str(tmp_path))
    ws = Workspace("acme", root=tmp_path, key=k1)
    ws.save_case("c1", {"tax_year": 2025, "facts": SINGLE_50K})

    monkeypatch.setenv("IRONTAX_KEY", f"{k2},{k1}")
    assert cli.main(["client", "rotate", "acme", "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["client"] == "acme" and res["count"] == 1 and "c1.json.enc" in res["rotated"]
    # Readable with new key k2 alone
    assert Workspace("acme", root=tmp_path, key=k2).load_case("c1")["tax_year"] == 2025


def test_cli_doctor_json_masks_secrets_and_probes_server(monkeypatch, capsys):
    monkeypatch.setenv("IRONTAX_API_KEY", "super-secret-api-key-DO-NOT-PRINT")
    monkeypatch.setenv("IRONTAX_KEY", "super-secret-fernet-key-DO-NOT-PRINT")
    assert cli.main(["doctor", "--json"]) == 0
    raw = capsys.readouterr().out
    assert "super-secret-api-key-DO-NOT-PRINT" not in raw
    assert "super-secret-fernet-key-DO-NOT-PRINT" not in raw
    rep = json.loads(raw)
    assert rep["ok"] is True
    assert rep["knowledge"]["ok"] is True and len(rep["knowledge"]["knowledge_sha256"]) == 64
    assert rep["environment"]["IRONTAX_API_KEY"] == "set"
    assert rep["environment"]["IRONTAX_KEY"] == "set"
    assert set(rep["optional_dependencies"]) == {"pypdf", "anthropic", "cryptography", "gunicorn"}
    assert "pdftotext" in rep["tools"]

    # Live server reachability probe via --url
    srv = rest.make_server("127.0.0.1", 0, api_key="super-secret-api-key-DO-NOT-PRINT")
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}"
        assert cli.main(["doctor", "--url", url, "--json"]) == 0
        rep2 = json.loads(capsys.readouterr().out)
        assert rep2["probes"]["server"]["health"]["status"] == 200
        assert rep2["probes"]["server"]["ready"]["status"] == 200
    finally:
        srv.shutdown()
        srv.server_close()
