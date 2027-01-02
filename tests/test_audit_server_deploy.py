"""Comprehensive regression tests for AI-server hardening, WSGI + Streamable HTTP MCP,
LLM scoping/auth/redaction, workspace locking/HKDF/rotation, CLI/UI fixes, and Docker packaging.
"""
from __future__ import annotations

import base64
import http.client
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import tomllib
import urllib.error
import urllib.request

import pytest

from irontax import cli, llm, mcp_server, rest
from irontax.errors import IronTaxError
from irontax.workspace import Workspace, generate_key

REPO_ROOT = Path(__file__).resolve().parents[1]
SINGLE_50K = {"filing_status": "single", "wages": 50000}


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


def _raw_http(port: int, raw_request: bytes) -> tuple[int, dict[str, str], bytes]:
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(raw_request)
        sock.shutdown(socket.SHUT_WR)
        buf = bytearray()
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf.extend(chunk)
    head, _, body = bytes(buf).partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    status = int(lines[0].split(" ")[1])
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return status, headers, body


# ------------------------------------------------------------------ 1. REST & WSGI Security
def test_wsgi_auth_enforcement_and_health_exemption(monkeypatch):
    monkeypatch.delenv("IRONTAX_API_KEY", raising=False)
    monkeypatch.delenv("IRONTAX_REQUIRE_AUTH", raising=False)
    app = rest.make_wsgi_app(api_key="super-secret-token-123", allowed_hosts="127.0.0.1,localhost")

    # /api/health remains unauthenticated for Docker/K8s liveness probes
    status, headers, raw = _wsgi_call(app, "GET", "/api/health")
    assert status == 200 and json.loads(raw)["ok"] is True
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["server"].startswith("IronTax/") and "Python/" not in headers["server"]
    assert headers.get("x-request-id")

    # Protected endpoints fail 401 without Bearer token or with wrong token
    for method, path, body in (
        ("GET", "/api/ready", b""),
        ("GET", "/api/facts", b""),
        ("POST", "/api/calculate", json.dumps({"tax_year": 2024, "facts": SINGLE_50K, "targets": ["regular_tax"]}).encode()),
        ("POST", "/api/admin/reload", b"{}"),
        ("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()),
    ):
        st, hdrs, _ = _wsgi_call(app, method, path, body, {"Content-Type": "application/json"})
        assert st == 401 and "Bearer" in hdrs.get("www-authenticate", ""), (method, path)
        st2, _, _ = _wsgi_call(app, method, path, body,
                               {"Content-Type": "application/json", "Authorization": "Bearer wrong"})
        assert st2 == 401

    # Valid Bearer token succeeds everywhere
    auth = {"Authorization": "Bearer super-secret-token-123", "Content-Type": "application/json"}
    st, _, raw = _wsgi_call(app, "GET", "/api/ready", headers=auth)
    ready = json.loads(raw)
    assert st == 200 and ready["ready"] is True and ready["rules"] > 100 and len(ready["knowledge_sha256"]) == 64

    st, _, raw = _wsgi_call(app, "POST", "/api/admin/reload", b"{}", headers=auth)
    reloaded = json.loads(raw)
    assert st == 200 and reloaded["reloaded"] is True and reloaded["knowledge_sha256"] == ready["knowledge_sha256"]


def test_wsgi_non_loopback_and_require_auth_fail_closed(monkeypatch):
    monkeypatch.delenv("IRONTAX_API_KEY", raising=False)
    app_remote = rest.make_wsgi_app(bind_host="0.0.0.0", allowed_hosts="*")
    st, _, _ = _wsgi_call(app_remote, "GET", "/api/ready", headers={"Host": "10.0.0.5:8765"})
    assert st == 401

    app_req = rest.make_wsgi_app(require_auth=True, allowed_hosts="127.0.0.1")
    st, _, _ = _wsgi_call(app_req, "GET", "/api/facts")
    assert st == 401


def test_host_case_ipv6_allowed_hosts_and_cors_csrf():
    app = rest.make_wsgi_app()
    # Case-insensitive localhost and IPv6 bracket Host headers (with and without port)
    for host in ("LOCALHOST:8765", "LocalHost", "[::1]", "[::1]:8765", "127.0.0.1:8765"):
        st, _, _ = _wsgi_call(app, "GET", "/api/health", headers={"Host": host})
        assert st == 200, host

    # Bad Host rejected
    st, _, raw = _wsgi_call(app, "GET", "/api/health", headers={"Host": "evil.example:8765"})
    assert st == 403 and b"non-local" in raw

    # Configurable IRONTAX_ALLOWED_HOSTS
    app_custom = rest.make_wsgi_app(allowed_hosts="tax.internal, 10.0.0.9")
    assert _wsgi_call(app_custom, "GET", "/api/health", headers={"Host": "TAX.INTERNAL:8765"})[0] == 200
    assert _wsgi_call(app_custom, "GET", "/api/health", headers={"Host": "10.0.0.9"})[0] == 200
    assert _wsgi_call(app_custom, "GET", "/api/health", headers={"Host": "127.0.0.1:8765"})[0] == 403

    # Wildcard allowed only when explicitly configured
    app_wild = rest.make_wsgi_app(allowed_hosts="*")
    assert _wsgi_call(app_wild, "GET", "/api/health", headers={"Host": "any.host.example:8765"})[0] == 200

    # CSRF blocking: text/plain POST & cross-origin Origin
    payload = json.dumps({"tax_year": 2024, "facts": SINGLE_50K, "targets": ["regular_tax"]}).encode()
    st, _, _ = _wsgi_call(app, "POST", "/api/calculate", payload,
                          {"Origin": "https://evil.example", "Content-Type": "text/plain"})
    assert st == 403
    st, _, _ = _wsgi_call(app, "POST", "/api/calculate", payload, {"Content-Type": "text/plain"})
    assert st == 415
    st, _, _ = _wsgi_call(app, "POST", "/api/calculate", payload,
                          {"Origin": "http://127.0.0.1:8765", "Content-Type": "application/x-www-form-urlencoded"})
    assert st == 415

    # CORS OPTIONS preflight when configured
    app_cors = rest.make_wsgi_app(cors_origins="https://ui.example.com")
    st, hdrs, body = _wsgi_call(app_cors, "OPTIONS", "/api/calculate",
                                headers={"Origin": "https://ui.example.com"})
    assert st == 204 and body == b""
    assert hdrs["access-control-allow-origin"] == "https://ui.example.com"
    assert "Authorization" in hdrs["access-control-allow-headers"]
    assert _wsgi_call(app_cors, "OPTIONS", "/api/calculate", headers={"Origin": "https://evil.example"})[0] == 403


def test_rest_dos_hardening_live_socket_and_headers(capsys):
    srv = rest.make_server("127.0.0.1", 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    port = srv.server_address[1]
    try:
        # 1. Negative Content-Length rejected with 400 (never bypasses MAX_BODY!)
        st, hdrs, raw = _raw_http(
            port,
            b"POST /api/calculate HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
            b"Content-Length: -1\r\n\r\n{}",
        )
        assert st == 400 and b"Content-Length" in raw
        assert hdrs["server"].startswith("IronTax/") and "Python/" not in hdrs["server"]

        # 2. Non-integer Content-Length rejected cleanly with 400 (no crash)
        st, _, _ = _raw_http(
            port,
            b"POST /api/calculate HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
            b"Content-Length: abc\r\n\r\n{}",
        )
        assert st == 400

        # 3. Oversized Content-Length -> 413
        st, _, _ = _raw_http(
            port,
            f"POST /api/calculate HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
            f"Content-Length: {rest.MAX_BODY + 1}\r\n\r\n".encode(),
        )
        assert st == 413

        # 4. Deeply nested JSON (5,000 levels) -> 400 (no RecursionError crash)
        deep = b"[" * 5000 + b"]" * 5000
        st, _, _ = _raw_http(
            port,
            f"POST /api/calculate HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(deep)}\r\n\r\n".encode() + deep,
        )
        assert st == 400

        # 5. Unbounded max_actions CPU DoS rejected cleanly with 400
        plan_body = json.dumps({"tax_year": 2024, "facts": SINGLE_50K, "max_actions": 200000}).encode()
        st, _, raw = _raw_http(
            port,
            f"POST /api/plan HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(plan_body)}\r\n\r\n".encode() + plan_body,
        )
        assert st == 400 and b"max_actions" in raw

        # 6. URL-decoded rule & authority lookup
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", "/api/rules/fed%2Eind%2Eregular_tax", headers={"Host": "LOCALHOST:8765"})
        resp = conn.getresponse()
        assert resp.status == 200
        resp.read()
        conn.request("GET", "/api/authorities/rp-2023-34-3%2E01-t1", headers={"Host": "[::1]"})
        resp = conn.getresponse()
        assert resp.status == 200
        resp.read()
        conn.close()
    finally:
        srv.shutdown()
        srv.server_close()

    # Structured JSON access logs were emitted to stderr
    stderr_lines = [line for line in capsys.readouterr().err.splitlines() if line.strip().startswith("{")]
    assert stderr_lines and all("request_id" in json.loads(l) and "duration_ms" in json.loads(l) for l in stderr_lines)


def test_rest_extract_sanitizes_errors_and_blocks_bad_filenames():
    app = rest.make_wsgi_app()
    hdrs = {"Content-Type": "application/json"}
    bad_pdf = base64.b64encode(b"not a pdf").decode()

    for bad_name in (".", "..", "CON", "con.pdf", "NUL.pdf", "PRN", "AUX", "COM1.pdf", "LPT9.pdf"):
        body = json.dumps({"documents": [{"name": bad_name, "data": bad_pdf}]}).encode()
        st, _, raw = _wsgi_call(app, "POST", "/api/extract", body, hdrs)
        assert st == 400, bad_name
        msg = raw.decode()
        assert "irontax-docs-" not in msg and tempfile.gettempdir() not in msg

    # Non-fillable PDF error must never leak temporary folder path
    body = json.dumps({"documents": [{"name": "scan.pdf", "data": bad_pdf}]}).encode()
    st, _, raw = _wsgi_call(app, "POST", "/api/extract", body, hdrs)
    assert st == 400
    msg = raw.decode()
    assert "irontax-docs-" not in msg and tempfile.gettempdir() not in msg


def test_rest_distinguishes_500_internal_errors(monkeypatch):
    def boom(method, path, body):
        raise RuntimeError("secret-db-password-leak")

    monkeypatch.setattr(rest, "route", boom)
    app = rest.make_wsgi_app()
    st, _, raw = _wsgi_call(app, "GET", "/api/facts")
    assert st == 500
    data = json.loads(raw)
    assert data["error"] == "internal server error" and "request_id" in data
    assert "secret-db-password-leak" not in raw.decode()


# ------------------------------------------------------------------ 2. Streamable HTTP MCP & Hardened MCP
def test_wsgi_streamable_http_mcp_and_jsonrpc_edge_cases():
    app = rest.make_wsgi_app(api_key="mcp-token")
    hdrs = {"Authorization": "Bearer mcp-token", "Content-Type": "application/json"}

    # Initialize & call tool over POST /mcp
    init_req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}).encode()
    st, _, raw = _wsgi_call(app, "POST", "/mcp", init_req, hdrs)
    assert st == 200 and json.loads(raw)["result"]["serverInfo"]["name"] == "irontax"

    # Notification -> 202 Accepted
    notif = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode()
    st, _, raw = _wsgi_call(app, "POST", "/mcp", notif, hdrs)
    assert st == 202 and raw == b""

    # Batch request -> 200 with array response
    batch = json.dumps([
        {"jsonrpc": "2.0", "id": 10, "method": "ping"},
        {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {
            "name": "irontax_calculate",
            "arguments": {"tax_year": 2024, "facts": SINGLE_50K, "targets": ["regular_tax"]},
        }},
    ]).encode()
    st, _, raw = _wsgi_call(app, "POST", "/mcp", batch, hdrs)
    assert st == 200
    arr = json.loads(raw)
    assert len(arr) == 2 and arr[0]["id"] == 10 and arr[1]["result"]["structuredContent"]["values"]["regular_tax"] == 4019

    # Malformed / non-object JSON-RPC payloads never crash -> 400 + -32600
    for bad in (b"[]", b"null", b'"hello"', b"123"):
        st, _, raw = _wsgi_call(app, "POST", "/mcp", bad, hdrs)
        assert st == 400 and json.loads(raw)["error"]["code"] == -32600, bad

    # GET /mcp -> 405
    st, hdrs_out, _ = _wsgi_call(app, "GET", "/mcp", headers=hdrs)
    assert st == 405 and "POST" in hdrs_out.get("allow", "")


def test_mcp_stdio_utf8_and_non_object_resilience():
    # Send UTF-8 section sign (§) + invalid non-object JSON-RPC messages + valid ping
    msgs = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
        "[]",
        "null",
        '"hello"',
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "irontax_research", "arguments": {"question": "IRC §1040", "top": 1},
        }}, ensure_ascii=False),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"}),
    ]
    payload = ("\n".join(msgs) + "\n").encode("utf-8")
    proc = subprocess.run(
        [sys.executable, "-m", "irontax", "mcp"],
        input=payload,
        capture_output=True,
        cwd=REPO_ROOT,
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")},
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    lines = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines() if line.strip()]
    assert [m.get("id") for m in lines] == [1, None, None, None, 2, 3]
    assert [lines[i]["error"]["code"] for i in (1, 2, 3)] == [-32600, -32600, -32600]
    assert lines[4]["result"]["structuredContent"]["question"] == "IRC §1040"
    assert "Â§" not in proc.stdout.decode("utf-8")


def test_mcp_extract_security_sandbox_and_base64(tmp_path, monkeypatch):
    # 1. UNC paths always blocked
    for unc in (r"\\attacker.example\share\w2.pdf", "//attacker.example/share/w2.pdf"):
        with pytest.raises(ValueError, match="UNC"):
            mcp_server.call_tool("irontax_extract", {"documents": [{"path": unc}]})

    # 2. IRONTAX_EXTRACT_ROOT blocks traversal and non-PDFs
    safe_dir = tmp_path / "allowed"
    safe_dir.mkdir()
    outside = tmp_path / "secret.pdf"
    outside.write_bytes(b"%PDF-1.4")
    monkeypatch.setenv("IRONTAX_EXTRACT_ROOT", str(safe_dir))
    with pytest.raises(ValueError, match="escapes IRONTAX_EXTRACT_ROOT"):
        mcp_server.call_tool("irontax_extract", {"documents": [{"path": str(outside)}]})
    with pytest.raises(ValueError, match="escapes IRONTAX_EXTRACT_ROOT"):
        mcp_server.call_tool("irontax_extract", {"documents": [{"path": "../secret.pdf"}]})
    txt = safe_dir / "note.txt"
    txt.write_text("hi", encoding="utf-8")
    with pytest.raises(ValueError, match="only .pdf"):
        mcp_server.call_tool("irontax_extract", {"documents": [{"path": str(txt)}]})

    # 3. Server mode without IRONTAX_EXTRACT_ROOT refuses local path reads
    monkeypatch.delenv("IRONTAX_EXTRACT_ROOT", raising=False)
    monkeypatch.setenv("IRONTAX_SERVER_MODE", "1")
    with pytest.raises(ValueError, match="content_base64"):
        mcp_server.call_tool("irontax_extract", {"documents": [{"path": str(outside)}]})

    # 4. Base64 PDF extraction works cleanly over HTTP /mcp in server mode!
    pytest.importorskip("pypdf")
    from tests.test_documents import fill
    w2 = fill(tmp_path, "fw2.pdf", {"1.": "52000", "2.": "4100"})
    b64 = base64.b64encode(w2.read_bytes()).decode()
    out = mcp_server.call_tool("irontax_extract", {
        "documents": [{"name": "remote-w2.pdf", "content_base64": b64}]
    })
    assert out["facts"]["wages"]["value"] == 52000
    assert out["documents"][0]["path"] == "remote-w2.pdf"


def test_mcp_complete_resolve_schema_and_new_tools(monkeypatch):
    # Complete irontax_resolve schema includes all 28+ case keys
    resolve_props = set(mcp_server.TOOLS["irontax_resolve"]["inputSchema"]["properties"])
    expected_keys = {
        "return", "transactions", "gifts", "unrelated_trades", "distributions", "debt_financed_stock",
        "positions", "client_decisions", "depreciation", "rentals", "partnership_k1s", "s_corporation_k1s",
        "fiduciary_k1s", "installment_sales", "like_kind_exchanges", "assets", "casualties", "pfics",
        "cfcs", "vehicles", "automobiles", "chemicals", "fuel_claims", "prior_periods", "lifetime_gifts",
        "schedule_r1", "owners", "employees", "beneficiaries",
    }
    assert expected_keys <= resolve_props

    # All 9 new AI-server tools exist
    new_tools = {
        "irontax_simulate", "irontax_payroll", "irontax_multiyear", "irontax_rollforward",
        "irontax_watch", "irontax_newlaw", "irontax_sources", "irontax_research", "irontax_authorities_verify",
    }
    assert new_tools <= set(mcp_server.TOOLS)

    # Cap max_actions on irontax_plan
    with pytest.raises(ValueError, match="max_actions"):
        mcp_server.call_tool("irontax_plan", {"tax_year": 2024, "facts": SINGLE_50K, "max_actions": 100})

    # Exercise live read-only tools directly
    ver = mcp_server.call_tool("irontax_authorities_verify", {})
    assert ver["ok"] is True and ver["verified"] > 1000

    srcs = mcp_server.call_tool("irontax_sources", {"action": "list"})
    assert len(srcs["sources"]) > 100
    chk = mcp_server.call_tool("irontax_sources", {"action": "check"})
    assert chk["ok"] is True
    imp = mcp_server.call_tool("irontax_sources", {"action": "impact", "source_id": "irs-i1120-2025"})
    assert "i1120-2025" in imp["authorities"]

    res = mcp_server.call_tool("irontax_research", {"question": "public utility preferred stock dividend", "top": 2})
    assert len(res["passages"]) == 2

    rf = mcp_server.call_tool("irontax_rollforward", {"tax_year": 2024, "facts": SINGLE_50K})
    assert rf["next_year"]["tax_year"] == 2025

    my = mcp_server.call_tool("irontax_multiyear", {"years": [
        {"tax_year": 2024, "facts": SINGLE_50K},
        {"tax_year": 2025, "facts": SINGLE_50K},
    ]})
    assert len(my["years"]) == 2

    emp_case = json.loads((REPO_ROOT / "examples" / "payroll-employer.json").read_text(encoding="utf-8"))
    pay = mcp_server.call_tool("irontax_payroll", emp_case)
    assert pay["reconciled"] is True

    # Simulate flow-through entity + owner
    sim = mcp_server.call_tool("irontax_simulate", {
        "tax_year": 2025,
        "return": "1120S",
        "facts": {"scorp_gross_receipts": 100000, "scorp_other_deductions": 20000},
        "owners": [{"name": "A", "share": 100,
                    "k1": {"beginning_stock_basis": 50000, "material_participation": True,
                           "trading_business": False, "all_at_risk": True},
                    "case": {"facts": {"filing_status": "single", "wages": 40000}}}],
    })
    assert sim["entity"]["meta"]["return"] == "1120S" and len(sim["owners"]) == 1

    # Watch & newlaw with mocked network fetch
    from irontax import watch
    monkeypatch.setattr(watch, "fetch_url", lambda url: b"<html>stub</html>")
    wrep = mcp_server.call_tool("irontax_watch", {"only": ["irs-f1120-2025"], "probe": False})
    assert wrep["sources_checked"] == 1 and wrep["placeholder"][0]["source"] == "irs-f1120-2025"
    nlrep = mcp_server.call_tool("irontax_newlaw", {"bulletins": 1, "year": 2025})
    assert "entries" in nlrep and "errors" in nlrep


# ------------------------------------------------------------------ 3. LLM Scoping, Providers, SSRF, ZDR, Redaction
def test_llm_extract_facts_scoping_fixes_prompt_blowup(kb, tmp_path):
    captured = []

    class CaptureModel:
        name, remote = "capture", False

        def complete_json(self, system, prompt, schema):
            captured.append((prompt, schema))
            return {"facts": []}

    a = llm.Assistant(CaptureModel(), home=tmp_path)
    # Default 1040 scoping must NOT dump all 2,289 inputs / 406 KB
    a.extract_facts("I am single with wages of $62,500.", kb.registry.inputs)
    prompt_1040, schema_1040 = captured[-1]
    enum_1040 = schema_1040["properties"]["facts"]["items"]["properties"]["name"]["enum"]
    assert len(enum_1040) <= llm.DEFAULT_MAX_EXTRACT_INPUTS
    assert len(prompt_1040) < 80_000
    assert "wages" in enum_1040 and "filing_status" in enum_1040
    assert "corp_gross_receipts" not in enum_1040

    # Corporate 1120 scoping keeps only corporate facts (tiny prompt)
    a.extract_facts("C corporation with $500,000 gross receipts.", kb.registry.inputs, return_type="1120")
    prompt_1120, schema_1120 = captured[-1]
    enum_1120 = schema_1120["properties"]["facts"]["items"]["properties"]["name"]["enum"]
    assert len(enum_1120) < 120 and len(prompt_1120) < 40_000
    assert "wages" not in enum_1120

    # Topic scoping narrows further (down from 2,289 to just HSA/Form 8889/5329 inputs)
    a.extract_facts("HSA contributions of $4,000.", kb.registry.inputs, return_type="1040", topics=["hsa"])
    _, schema_hsa = captured[-1]
    enum_hsa = schema_hsa["properties"]["facts"]["items"]["properties"]["name"]["enum"]
    assert len(enum_hsa) < 100 and any("hsa" in name for name in enum_hsa)


def test_llm_providers_bearer_auth_retries_byte_cap_and_ssrf(monkeypatch):
    # Scheme validation blocks file:// even with allow_remote=True
    with pytest.raises(IronTaxError, match="http:// or https://"):
        llm.LocalModel("m", "file:///etc/passwd", allow_remote=True)
    with pytest.raises(IronTaxError, match="http:// or https://"):
        llm.LocalModel("m", "ftp://example.com/v1", allow_remote=True)

    # Cross-host redirect blocked
    handler = llm._SafeRedirectHandler("http", "127.0.0.1", 8000)
    with pytest.raises(urllib.error.HTTPError, match="cross-host"):
        handler.redirect_request(None, None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/")
    handler_https = llm._SafeRedirectHandler("https", "api.openai.com", None)
    with pytest.raises(urllib.error.HTTPError, match="downgrade"):
        handler_https.redirect_request(None, None, 302, "Found", {}, "http://api.openai.com/v1/chat/completions")

    # Provider constructors: openai, vllm, ollama, local with Bearer key
    monkeypatch.setenv("IRONTAX_LLM_API_KEY", "sk-local-vllm-secret")
    monkeypatch.setenv("IRONTAX_VLLM_URL", "http://127.0.0.1:8000/v1")
    v = llm.make_model("vllm:Qwen/Qwen2.5-32B-Instruct")
    assert isinstance(v, llm.LocalModel) and v.remote is False and v.api_key == "sk-local-vllm-secret"
    req = v._build_request("sys", "hi", {"type": "object"})
    assert req.get_header("Authorization") == "Bearer sk-local-vllm-secret"
    sent = json.loads(req.data.decode())
    assert sent["max_tokens"] == llm.DEFAULT_MAX_TOKENS

    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-test")
    o = llm.make_model("openai:gpt-4o-mini", allow_remote=True)
    assert isinstance(o, llm.LocalModel) and o.remote is True and o.api_key == "sk-openai-test"

    # Retries on transient 503 then succeeds + enforces max_response_bytes
    attempts = []

    class FakeResp:
        def __init__(self, payload: bytes):
            self._payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return self._payload[:n] if n >= 0 else self._payload

    def fake_open(request, timeout=0):
        attempts.append(request.get_header("Authorization"))
        if len(attempts) == 1:
            raise urllib.error.HTTPError(request.full_url, 503, "Unavailable", {}, None)
        body = json.dumps({"choices": [{"message": {"content": '{"ok": true}'}}]}).encode()
        return FakeResp(body)

    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    v._opener.open = fake_open
    assert v.complete_json("sys", "prompt", {"type": "object"}) == {"ok": True}
    assert len(attempts) == 2 and attempts[0] == "Bearer sk-local-vllm-secret"

    # Response byte cap
    v_small = llm.LocalModel("m", "http://127.0.0.1:8000/v1", max_response_bytes=1024, max_retries=0)
    v_small._opener.open = lambda req, timeout=0: FakeResp(b"x" * 2048)
    assert v_small.complete_json("s", "p", {}) is None and "byte limit" in v_small.last_error


def test_llm_anthropic_zero_retention_and_pii_redaction(monkeypatch):
    # make_model("anthropic") defaults to zero-retention-eligible claude-opus-5-5
    monkeypatch.delenv("IRONTAX_ANTHROPIC_MODEL", raising=False)
    monkeypatch.setenv("IRONTAX_ALLOW_REMOTE", "1")

    class DummyClient:
        pass

    m = llm.AnthropicModel(model=llm.ZERO_RETENTION_ANTHROPIC_MODEL, allow_remote=True, client=DummyClient())
    assert m.model == "claude-opus-5-5"

    # Under IRONTAX_ZERO_DATA_RETENTION=1, 30-day retention model claude-opus-5-6 is refused
    monkeypatch.setenv("IRONTAX_ZERO_DATA_RETENTION", "1")
    with pytest.raises(IronTaxError, match="30-day data retention"):
        llm.AnthropicModel(model="claude-opus-5-6", allow_remote=True, client=DummyClient())
    m_zdr = llm.AnthropicModel(allow_remote=True, client=DummyClient())
    assert m_zdr.model == "claude-opus-5-5"

    # Redaction preserves 9+ digit dollar amounts while redacting spaced SSN/EIN and dashed credit cards
    sample = (
        "Revenue was $100000000 and loss -$250000000.00. "
        "Spaced SSN 123 45 6789, spaced EIN 12 3456789, "
        "card 4111-1111-1111-1111 and 4111 2222 3333 4444, acct 000987654321."
    )
    redacted = llm.redact(sample)
    assert "$100000000" in redacted and "-$250000000.00" in redacted
    for secret in ("123 45 6789", "12 3456789", "4111-1111-1111-1111", "4111 2222 3333 4444", "000987654321"):
        assert secret not in redacted
    assert "[SSN]" in redacted and "[EIN]" in redacted and "[CARD]" in redacted and "[ACCOUNT]" in redacted


# ------------------------------------------------------------------ 4. Workspace Hardening
def test_workspace_id_validation_reserved_names_and_require_encryption(tmp_path, monkeypatch):
    for bad in ("alice\n", "CON", "con", "NUL", "PRN", "AUX", "COM1", "com9", "LPT1", "lpt9"):
        with pytest.raises(IronTaxError, match="invalid"):
            Workspace(bad, root=tmp_path, key="")

    monkeypatch.setenv("IRONTAX_REQUIRE_ENCRYPTION", "1")
    monkeypatch.delenv("IRONTAX_KEY", raising=False)
    with pytest.raises(IronTaxError, match="IRONTAX_REQUIRE_ENCRYPTION"):
        Workspace("alice", root=tmp_path)


def test_workspace_per_tenant_hkdf_context_binding_rotation_and_legacy_fallback(tmp_path):
    pytest.importorskip("cryptography")
    from cryptography.fernet import Fernet

    k1 = generate_key()
    k2 = generate_key()
    case = {"tax_year": 2024, "facts": SINGLE_50K}

    alice = Workspace("alice", root=tmp_path, key=k1)
    bob = Workspace("bob", root=tmp_path, key=k1)
    p_alice = alice.save_case("c1", case)
    assert alice.load_case("c1") == case

    # Cross-tenant ciphertext swap MUST fail even under the same master key!
    (bob.dir / "cases").mkdir(parents=True, exist_ok=True)
    (bob.dir / "cases" / "c1.json.enc").write_bytes(p_alice.read_bytes())
    with pytest.raises(IronTaxError, match="wrong key|context mismatch"):
        bob.load_case("c1")

    # Same-tenant cross-name swap MUST fail due to context binding!
    (alice.dir / "cases" / "c2.json.enc").write_bytes(p_alice.read_bytes())
    with pytest.raises(IronTaxError, match="context mismatch"):
        alice.load_case("c2")
    (alice.dir / "cases" / "c2.json.enc").unlink()

    # Legacy raw-Fernet encrypted file remains readable via fallback
    legacy_path = alice.dir / "cases" / "legacy.json.enc"
    legacy_path.write_bytes(Fernet(k1.encode()).encrypt(json.dumps(case).encode("utf-8")))
    assert alice.load_case("legacy") == case

    # MultiFernet key rotation: k2,k1 reads both k1 V2 and legacy, rotate_keys upgrades all to k2
    alice_rot = Workspace("alice", root=tmp_path, key=f"{k2},{k1}")
    assert alice_rot.load_case("c1") == case
    assert alice_rot.load_case("legacy") == case
    rotated = alice_rot.rotate_keys()
    assert len(rotated) == 2
    # Now readable with k2 alone (k1 retired)
    alice_new = Workspace("alice", root=tmp_path, key=k2)
    assert alice_new.load_case("c1") == case
    assert alice_new.load_case("legacy") == case


def test_workspace_concurrent_atomic_writes(tmp_path):
    ws = Workspace("concurrent", root=tmp_path, key="")
    ws.init()
    errors: list[Exception] = []

    def writer(i: int):
        try:
            for j in range(10):
                ws.save_case("shared", {"tax_year": 2024, "worker": i, "iter": j, "facts": SINGLE_50K})
                data = ws.load_case("shared")
                assert data["tax_year"] == 2024
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


# ------------------------------------------------------------------ 5. CLI, UI, Docker, Packaging, CI
def test_cli_utf8_bom_json_and_serve_flags(tmp_path, capsys):
    bom_file = tmp_path / "bom-case.json"
    bom_file.write_bytes(b"\xef\xbb\xbf" + json.dumps({"tax_year": 2024, "facts": SINGLE_50K}).encode("utf-8"))
    loaded = cli._load_json_arg(str(bom_file))
    assert loaded["tax_year"] == 2024

    args = cli.build_parser().parse_args([
        "serve", "--host", "0.0.0.0", "--port", "9000",
        "--allowed-hosts", "tax.internal", "--api-key", "tok", "--cors-origins", "https://ui.internal",
    ])
    assert (args.host, args.port, args.allowed_hosts, args.api_key, args.cors_origins) == (
        "0.0.0.0", 9000, "tax.internal", "tok", "https://ui.internal"
    )


def test_ui_clears_numeric_inputs_and_handles_errors():
    html = (REPO_ROOT / "src" / "irontax" / "ui" / "index.html").read_text(encoding="utf-8")
    assert "for (const id of NUMERIC_INPUTS) $(id).value = \"\";" in html
    assert "catch (err)" in html and "Could not load fact schema" in html


def test_packaging_docker_gitattributes_and_ci():
    # pyproject.toml keeps runtime dependencies = [] and adds server extra
    pyproj = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproj["project"]["dependencies"] == []
    assert any("gunicorn" in dep for dep in pyproj["project"]["optional-dependencies"]["server"])

    # .gitattributes protects sources/history/*.txt as well as sources/*.txt
    attrs = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "src/irontax/knowledge/sources/**/*.txt -text" in attrs

    # CI installs optional extras and runs a wheel smoke test
    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert '".[dev,pdf,llm,crypto]"' in ci
    assert "pip" in ci and "wheel" in ci

    # Dockerfile, docker-compose.yml, .dockerignore, .env.example, docs/DEPLOYMENT.md
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "python:3.12-slim" in dockerfile
    assert "poppler-utils" in dockerfile
    assert "10001" in dockerfile
    assert "irontax.rest:wsgi_app" in dockerfile
    assert "HEALTHCHECK" in dockerfile

    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "host.docker.internal:host-gateway" in compose
    assert "read_only: true" in compose
    assert "irontax-watch:" in compose and 'profiles: ["watch"]' in compose
    assert "/data/watch" in compose

    assert (REPO_ROOT / ".dockerignore").is_file()
    env_ex = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "IRONTAX_API_KEY" in env_ex and "IRONTAX_KEY" in env_ex and "IRONTAX_VLLM_URL" in env_ex
    deploy_doc = (REPO_ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8")
    assert "RTX 6000 Ada" in deploy_doc and "POST /mcp" in deploy_doc and "/api/admin/reload" in deploy_doc
