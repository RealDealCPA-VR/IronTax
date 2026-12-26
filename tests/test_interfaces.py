"""SDK, CLI, MCP server and REST API all reach the same engine.

Expected value: single filer, $50,000 wages, 2024. Taxable income = 50,000 - 14,600 = 35,400.
Tax Table row 35,400-35,450 (snapshot irs-i1040tt-2024-raw) lists 4,019 for Single.
"""
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request

import pytest

import irontax
from irontax import cli, mcp_server, rest

SINGLE_50K = {"filing_status": "single", "wages": 50000}


# ------------------------------------------------------------------ SDK
def test_sdk_calculate_resolve_plan():
    r = irontax.calculate(2024, SINGLE_50K, ["regular_tax"])
    assert r.values["regular_tax"] == 4019
    wp = irontax.resolve({"tax_year": 2024, "facts": SINGLE_50K})
    assert wp.to_dict()["conclusions"]
    p = irontax.plan({"tax_year": 2024, "facts": SINGLE_50K})
    assert p.ranked[0]["result"]["total_tax"] is not None


# ------------------------------------------------------------------ CLI
def test_cli_calc_json(capsys):
    code = cli.main(["calc", "--year", "2024", "--facts", json.dumps(SINGLE_50K), "--target", "regular_tax", "--json"])
    assert code == 0
    assert json.loads(capsys.readouterr().out)["values"]["regular_tax"] == 4019


def test_cli_reports_missing_facts(capsys):
    assert cli.main(["calc", "--year", "2024", "--facts", '{"wages": 1}', "--target", "regular_tax"]) == 0
    assert "missing facts: filing_status" in capsys.readouterr().out


def test_cli_validate_and_verify(capsys):
    assert cli.main(["rules", "validate"]) == 0
    assert cli.main(["authorities", "verify"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("OK:") and "verified excerpts" in out


def test_cli_resolve_exit_code_reflects_releasability(capsys):
    # EIC eligibility facts are missing, so a conclusion is uncertain and policy blocks release -> exit 3
    code = cli.main(["resolve", json.dumps({"tax_year": 2024, "facts": {"filing_status": "single", "wages": 9000}})])
    assert code == 3
    assert "#" in capsys.readouterr().out
    # only assumptions remain: they require review but do not block -> exit 0 (withholding covers the tax, so the
    # estimated tax penalty guard does not fire)
    assert cli.main(["resolve", json.dumps({"tax_year": 2024, "facts": {**SINGLE_50K, "federal_withholding": 6000}})]) == 0


def test_cli_ask_without_facts_or_model_refuses(capsys):
    assert cli.main(["ask", "How much tax do I owe?"]) == 1
    assert "No facts were given" in capsys.readouterr().err


def test_cli_plan_and_bad_input(capsys):
    assert cli.main(["plan", json.dumps({"tax_year": 2024, "facts": SINGLE_50K}), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ranked"]
    assert cli.main(["rules", "show", "no.such.rule"]) == 1
    assert cli.main(["calc", "--year", "2024", "--facts", "{not json", "--target", "x"]) == 1


# ------------------------------------------------------------------ MCP
def _call(name, args, mid=1):
    return mcp_server.handle({"jsonrpc": "2.0", "id": mid, "method": "tools/call",
                              "params": {"name": name, "arguments": args}})


def test_mcp_handshake_and_tool_list():
    init = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "irontax"
    assert mcp_server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    tools = mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    assert {t["name"] for t in tools} == set(mcp_server.TOOLS)
    assert all(t["inputSchema"]["type"] == "object" for t in tools)


def test_mcp_tools_return_results_and_errors():
    r = _call("irontax_calculate", {"tax_year": 2024, "facts": SINGLE_50K, "targets": ["regular_tax"]})["result"]
    assert r["isError"] is False and r["structuredContent"]["values"]["regular_tax"] == 4019
    assert "trace" not in r["structuredContent"]
    for name, args in [("irontax_fact_schema", {}), ("irontax_rules", {}), ("irontax_capabilities", {}),
                       ("irontax_rules", {"rule_id": "fed.ind.regular_tax"}),
                       ("irontax_authority", {"ids": ["rp-2023-34-3.01-t1"]}),
                       ("irontax_plan", {"tax_year": 2024, "facts": SINGLE_50K}),
                       ("irontax_resolve", {"tax_year": 2024, "facts": SINGLE_50K, "format": "markdown"})]:
        res = _call(name, args)["result"]
        assert res["isError"] is False, (name, res["content"][0]["text"])
    bad = _call("no_such_tool", {})["result"]
    assert bad["isError"] is True and "unknown tool" in bad["content"][0]["text"]
    err = mcp_server.handle({"jsonrpc": "2.0", "id": 9, "method": "no/such"})
    assert err["error"]["code"] == -32601


def test_mcp_over_stdio(repo_root):
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "irontax_calculate",
                        "arguments": {"tax_year": 2024, "facts": SINGLE_50K, "targets": ["regular_tax"]}}}]
    stdin = "\n".join(json.dumps(m) for m in msgs) + "\nnot json\n"
    proc = subprocess.run([sys.executable, "-m", "irontax", "mcp"], input=stdin, capture_output=True, text=True,
                          cwd=repo_root, env={**__import__("os").environ, "PYTHONPATH": str(repo_root / "src")},
                          timeout=60)
    lines = [json.loads(x) for x in proc.stdout.splitlines() if x.strip()]
    assert [m.get("id") for m in lines] == [1, 2, None]
    assert lines[1]["result"]["structuredContent"]["values"]["regular_tax"] == 4019
    assert lines[2]["error"]["code"] == -32700


# ------------------------------------------------------------------ REST
@pytest.fixture(scope="module")
def server():
    srv = rest.make_server("127.0.0.1", 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def _req(url, body=None, headers=None):
    data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


def test_rest_get_endpoints(server):
    status, headers, body = _req(server + "/api/health")
    assert status == 200 and json.loads(body)["ok"] is True
    assert headers["X-Content-Type-Options"] == "nosniff" and headers["Cache-Control"] == "no-store"
    status, headers, body = _req(server + "/")
    assert status == 200 and headers["Content-Type"].startswith("text/html") and "IronTax" in body
    assert _req(server + "/api/rules/fed.ind.regular_tax")[0] == 200
    assert _req(server + "/api/rules/nope")[0] == 404
    assert _req(server + "/api/authorities/nope")[0] == 404
    assert _req(server + "/api/facts")[0] == 200


def test_rest_post_endpoints(server):
    status, _, body = _req(server + "/api/calculate",
                           {"tax_year": 2024, "facts": SINGLE_50K, "targets": ["regular_tax"]})
    assert status == 200 and json.loads(body)["values"]["regular_tax"] == 4019
    status, _, body = _req(server + "/api/resolve", {"tax_year": 2024, "facts": SINGLE_50K, "format": "markdown"})
    assert status == 200 and json.loads(body)["markdown"].startswith("#")
    assert _req(server + "/api/plan", {"tax_year": 2024, "facts": SINGLE_50K})[0] == 200
    assert _req(server + "/api/calculate", {"facts": {}})[0] == 400
    assert _req(server + "/api/calculate", b"{not json", {"Content-Type": "application/json"})[0] == 400


def test_rest_refuses_non_local_host_header(server):
    status, _, body = _req(server + "/api/health", headers={"Host": "evil.example.com"})
    assert status == 403 and "non-local" in body
