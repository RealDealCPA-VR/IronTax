"""TODO 7.7: the MCP server as an installed client drives it over stdio, with whole cases and the instructions that
tell an agent to ask for missing facts instead of guessing."""
import json
import os
import subprocess
import sys

from irontax import mcp_server

K1 = {"partnership": "P", "beginning_basis": 50000, "material_participation": False, "trading_business": False,
      "all_at_risk": True, "credits_from_passive_activity": True, "box1": 20000, "box15j": 5000}


def _drive(repo_root, msgs):
    stdin = "\n".join(json.dumps(m) for m in msgs) + "\n"
    proc = subprocess.run([sys.executable, "-m", "irontax", "mcp"], input=stdin, capture_output=True, text=True,
                          cwd=repo_root, env={**os.environ, "PYTHONPATH": str(repo_root / "src")}, timeout=120)
    return [json.loads(x) for x in proc.stdout.splitlines() if x.strip()]


def test_resolve_takes_the_whole_case_over_stdio(repo_root):
    # The Form 8582-CR case of tests/test_form_8582cr.py (hand-worked there): a passive K-1 with 20,000 of income and
    # a 5,000 credit; taxable income 64,250 and 3,980 of the credit allowed. The K-1 only reaches the engine when the
    # tool passes the case list through.
    out = _drive(repo_root, [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "irontax_resolve", "arguments": {
            "tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000}, "partnership_k1s": [K1]}}}])
    assert [m["id"] for m in out] == [1, 2, 3]
    assert "missing_facts" in out[0]["result"]["instructions"]
    tools = {t["name"]: t for t in out[1]["result"]["tools"]}
    assert "partnership_k1s" in tools["irontax_resolve"]["inputSchema"]["properties"]
    assert "ask the user" in tools["irontax_calculate"]["description"]
    result = out[2]["result"]
    assert result["isError"] is False
    values = result["structuredContent"]["calculation"]["values"]
    assert values["taxable_income"] == 64250 and values["general_business_credit"] == 3980


def test_a_missing_fact_comes_back_as_a_question():
    # A K-1 that does not say whether its credits are passive: the tool reports it as an error naming the fact to ask.
    r = mcp_server.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {
        "name": "irontax_resolve", "arguments": {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 1},
                                                 "partnership_k1s": [{**K1, "credits_from_passive_activity": None}]}}})
    assert r["result"]["isError"] and "credits_from_passive_activity" in r["result"]["content"][0]["text"]


def test_rest_resolve_takes_the_whole_case():
    # The same K-1 case through POST /api/resolve.
    import threading
    import urllib.request
    from irontax import rest
    srv = rest.make_server("127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        body = json.dumps({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 60000},
                           "partnership_k1s": [K1]}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/resolve", data=body,
                                     headers={"Content-Type": "application/json"})
        values = json.load(urllib.request.urlopen(req, timeout=120))["calculation"]["values"]
        assert values["taxable_income"] == 64250 and values["general_business_credit"] == 3980
    finally:
        srv.shutdown()


def test_the_gui_asks_for_missing_facts_and_takes_case_lists():
    # The page (checked by hand in a browser: a K-1 case list, a loaded case file, and a missing fact answered and
    # resolved again) sends the case lists with the facts and lists the missing facts as questions.
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "src" / "irontax" / "ui" / "index.html").read_text(encoding="utf-8")
    for needle in ('id="lists"', 'id="casefile"', "Questions to answer", "askMissing(out, wp.missing_facts)",
                   "...gatherLists()"):
        assert needle in html, needle


def test_resolve_points_a_payroll_case_to_irontax_payroll(kb):
    # A payroll case (employees by quarter) is not an individual return: resolve says where it goes instead of asking
    # for a filing status.
    import json
    from pathlib import Path

    import pytest

    from irontax.pipeline import resolve
    case = json.loads((Path(__file__).resolve().parents[1] / "examples" / "payroll-employer.json").read_text())
    with pytest.raises(ValueError, match="irontax payroll"):
        resolve(case, kb)
