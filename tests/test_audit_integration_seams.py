"""Cross-branch integration seam tests verifying interactions across core, rules, modules, server, and watch/law."""
from __future__ import annotations

import dataclasses

from irontax import llm, mcp_server, research, rest, watch
from irontax.knowledge import load_knowledge, reload_knowledge
from irontax.pipeline import resolve
from irontax.rules import Registry, parse_rule


def test_rest_ready_and_reload_wire_knowledge_fingerprint_and_research_cache():
    kb = load_knowledge()
    st, ready = rest.route("GET", "/api/ready", None)
    assert st == 200
    assert ready["knowledge_sha256"] == kb.fingerprint()

    # Populate research BM25 index cache, then verify POST /api/admin/reload clears both KB and research caches
    res = research.search(kb, "standard deduction 2025", top=1)
    assert res and len(research._INDEX_CACHE) >= 1

    st_rel, reloaded = rest.route("POST", "/api/admin/reload", {})
    assert st_rel == 200
    assert reloaded["reloaded"] is True
    assert reloaded["knowledge_sha256"] == ready["knowledge_sha256"]
    assert len(research._INDEX_CACHE) == 0

    # Direct reload_knowledge() also clears research cache cleanly
    research.search(load_knowledge(), "standard deduction 2025", top=1)
    assert len(research._INDEX_CACHE) >= 1
    fresh = reload_knowledge()
    assert len(research._INDEX_CACHE) == 0
    assert fresh.fingerprint() == ready["knowledge_sha256"]


def test_pipeline_forwards_return_type_to_llm_extract_facts(kb, tmp_path):
    captured: list[dict] = []

    class CaptureModel:
        name, remote = "capture", False

        def complete_json(self, system, prompt, schema):
            captured.append(schema)
            if "facts" in schema.get("properties", {}):
                return {"facts": [{"name": "corp_gross_receipts", "value": "500000",
                                   "quote": "gross receipts of $500,000"}]}
            if "issue_ids" in schema.get("properties", {}):
                return {"issue_ids": []}
            return {"questions": []}

    assistant = llm.Assistant(CaptureModel(), home=tmp_path)
    wp = resolve({
        "tax_year": 2025,
        "return": "1120",
        "text": "The C corporation had gross receipts of $500,000 in 2025.",
        "facts": {},
    }, kb, assistant=assistant)
    assert wp.facts["model_proposed"].get("corp_gross_receipts") == 500000
    fact_schema_enum = captured[0]["properties"]["facts"]["items"]["properties"]["name"]["enum"]
    assert "corp_gross_receipts" in fact_schema_enum
    assert "wages" not in fact_schema_enum


def test_pipeline_validates_and_escalates_invalidated_subsequent_history(kb):
    # Clone KB with a rule citing reg-1.170A-14-g-6-ii (held invalid by Valley Park Ranch, 162 T.C. No. 6 (2024))
    extra_rule = parse_rule({
        "id": "fed.ind.test_hist_check",
        "kind": "calculation",
        "version": "1",
        "status": "validated",
        "years": [2025, 2025],
        "authorities": ["reg-1.170A-14-g-6-ii"],
        "inputs": {"hist_test_in": {"type": "money", "default": 0, "description": "Test amount"}},
        "steps": [{"name": "hist_test_out", "expr": "hist_test_in + 1", "authority": ["reg-1.170A-14-g-6-ii"]}],
        "outputs": ["hist_test_out"],
    })
    reg2 = Registry(list(kb.registry.rules.values()) + [extra_rule])
    reg2.bind_authorities(kb.store.authorities)

    from irontax.issues import Issue, IssueCatalog
    from irontax.expr import compile_expr
    extra_issue = Issue(
        id="fed.ind.test_hist_issue",
        title="Test subsequent history issue",
        triggers=[compile_expr("hist_test_in > 0")],
        targets=["hist_test_out"],
        years=(2025, 2025),
        return_type="1040",
    )
    issues2 = IssueCatalog(list(kb.issues.issues) + [extra_issue], list(kb.issues.conflicts))
    kb2 = dataclasses.replace(kb, registry=reg2, issues=issues2)

    wp = resolve({
        "tax_year": 2025,
        "facts": {"filing_status": "single", "wages": 50000, "federal_withholding": 5000, "hist_test_in": 100},
    }, kb2)
    hist_checks = [v for v in wp.validation if v["check"].endswith(" subsequent history")]
    assert hist_checks and hist_checks[0]["ok"] is False
    assert "Valley Park Ranch" in hist_checks[0]["detail"]
    assert any(e["kind"] == "invalidated authority" and e["level"] == "required" for e in wp.escalations)
    assert wp.classification == "uncertain"
    assert wp.releasable is False


def test_mcp_research_and_newlaw_expose_merged_filters_and_feeds(monkeypatch):
    # irontax_research forwards tax_year and jurisdiction filters cleanly
    ca_res = mcp_server.call_tool("irontax_research", {
        "question": "California standard deduction",
        "top": 3,
        "tax_year": 2025,
        "jurisdiction": "US-CA",
    })
    assert ca_res["passages"]
    assert all(p["source"].startswith(("ftb-", "ota-", "ca-", "ccr-")) or "ca.gov" in p["url"]
               for p in ca_res["passages"])

    # irontax_newlaw forwards feeds and include_extra_feeds cleanly
    monkeypatch.setattr(watch, "fetch_url", lambda url: b"<html></html>")
    nl = mcp_server.call_tool("irontax_newlaw", {
        "bulletins": 1,
        "year": 2026,
        "feeds": ["irb", "federal_register"],
    })
    assert set(nl["feeds"]) == {"irb", "federal_register"}
    nl_all = mcp_server.call_tool("irontax_newlaw", {
        "bulletins": 1,
        "year": 2026,
        "include_extra_feeds": True,
    })
    assert {"irb", "public_laws", "federal_register", "irs_newsroom", "tax_court"} <= set(nl_all["feeds"])


def test_form8949_accepts_1099b_source_provenance_key():
    from irontax.form8949 import prepare
    import pytest
    p = prepare([{
        "description": "100 sh. XYZ Co.", "date_acquired": "2024-03-15", "date_sold": "2025-06-20",
        "proceeds": 10000, "cost": 6000, "reported_on": "1099-B", "basis_reported": True,
        "source": "1099-B boxes 1a-1g, f1099b.pdf", "term": "long",
    }], 2025)
    assert p["facts"]["schedule_d_long_term_transactions"] == 4000
    with pytest.raises(ValueError, match="unknown keys"):
        prepare([{
            "description": "Typo", "date_acquired": "2024-03-15", "date_sold": "2025-06-20",
            "proceeds": 1000, "cost": 500, "bogus_typo_key": 1,
        }], 2025)


def test_docker_compose_watch_healthcheck_disabled_and_clean_json_logs():
    from pathlib import Path
    import yaml

    compose_path = Path(__file__).resolve().parents[1] / "docker-compose.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    watch_svc = compose["services"]["irontax-watch"]
    assert watch_svc.get("healthcheck") == {"disable": True}
    cmd = "\n".join(watch_svc["command"])
    assert ">/data/watch/latest-watch.json.tmp 2>/data/watch/latest-watch.log" in cmd
    assert "mv -f /data/watch/latest-watch.json.tmp /data/watch/latest-watch.json" in cmd
    assert ">/data/watch/latest-newlaw.json.tmp 2>/data/watch/latest-newlaw.log" in cmd
    assert "mv -f /data/watch/latest-newlaw.json.tmp /data/watch/latest-newlaw.json" in cmd
    assert "latest-watch.json 2>&1" not in cmd
    assert "latest-newlaw.json 2>&1" not in cmd


def test_input_spec_signature_rejects_conflicting_assumptions():
    import pytest
    from irontax.errors import RuleError

    r1 = parse_rule({
        "id": "fed.ind.test_assump_1", "kind": "calculation", "version": "1", "status": "validated",
        "years": [2025, 2025], "authorities": ["irc-1"],
        "inputs": {"shared_in": {"type": "money", "default": 0, "assumption": "Assumes A"}},
        "steps": [{"name": "out_a1", "expr": "shared_in"}], "outputs": ["out_a1"],
    })
    r2 = parse_rule({
        "id": "fed.ind.test_assump_2", "kind": "calculation", "version": "1", "status": "validated",
        "years": [2025, 2025], "authorities": ["irc-1"],
        "inputs": {"shared_in": {"type": "money", "default": 0, "assumption": "Assumes B"}},
        "steps": [{"name": "out_a2", "expr": "shared_in"}], "outputs": ["out_a2"],
    })
    with pytest.raises(RuleError, match="declared differently"):
        Registry([r1, r2])


def test_llm_core_1040_rules_exist_and_scope_includes_core_facts(kb):
    missing_ids = sorted(rid for rid in llm._CORE_1040_RULES if rid not in kb.registry.rules)
    assert missing_ids == [], f"nonexistent rule IDs in _CORE_1040_RULES: {missing_ids}"

    scoped = llm._scope_inputs(
        kb.registry.inputs,
        "Single filer, salary $85,000, tax withheld $12,000.",
        return_type="1040",
    )
    assert len(scoped) <= llm.DEFAULT_MAX_EXTRACT_INPUTS
    for required in ("filing_status", "wages", "taxable_interest", "federal_withholding"):
        assert required in scoped, f"{required} missing from scoped 1040 inputs"


def test_knowledge_fingerprint_incorporates_sources_index(kb, tmp_path):
    from irontax.knowledge import KnowledgeBase

    root_a = tmp_path / "kb_a"
    root_b = tmp_path / "kb_b"
    for root, idx_content in (
        (root_a, '[{"id": "s1", "text_sha256": "aaa"}]\n'),
        (root_b, '[{"id": "s1", "text_sha256": "bbb"}]\n'),
    ):
        (root / "sources").mkdir(parents=True)
        (root / "sources" / "index.json").write_text(idx_content, encoding="utf-8")

    kb_a = KnowledgeBase(kb.store, kb.registry, kb.issues, kb.policies, root_a)
    kb_b = KnowledgeBase(kb.store, kb.registry, kb.issues, kb.policies, root_b)
    assert kb_a.fingerprint() != kb_b.fingerprint()
    assert len(kb_a.fingerprint()) == 64


def test_rest_admin_reload_propagates_across_workers_via_stamp(tmp_path, monkeypatch):
    monkeypatch.setenv("IRONTAX_HOME", str(tmp_path))
    monkeypatch.setattr(rest, "_LAST_RELOAD_STAMP", rest._RELOAD_STAMP_SENTINEL)

    # Worker A initializes and triggers POST /api/admin/reload
    st1, ready1 = rest.route("GET", "/api/ready", None)
    assert st1 == 200
    st_rel, reloaded = rest.route("POST", "/api/admin/reload", {})
    assert st_rel == 200 and reloaded["reloaded"] is True
    stamp_file = tmp_path / ".kb_reload_stamp"
    assert stamp_file.is_file() and stamp_file.read_text(encoding="utf-8").strip()

    # Simulate Worker B holding an older stamp + populated research cache
    research.search(load_knowledge(), "standard deduction 2025", top=1)
    assert len(research._INDEX_CACHE) >= 1
    monkeypatch.setattr(rest, "_LAST_RELOAD_STAMP", (str(stamp_file), 0, "old-token"))

    calls = []
    orig_reload = reload_knowledge

    def spy_reload(root=None):
        calls.append(root)
        return orig_reload(root)

    import irontax.knowledge as knowledge_mod
    monkeypatch.setattr(knowledge_mod, "reload_knowledge", spy_reload)

    st2, ready2 = rest.route("GET", "/api/ready", None)
    assert st2 == 200
    assert len(calls) == 1
    assert len(research._INDEX_CACHE) == 0
    assert ready2["knowledge_sha256"] == ready1["knowledge_sha256"]


def test_mcp_form_8849_schedule_schema_is_integer_enum_and_resolves():
    prop = mcp_server.TOOLS["irontax_resolve"]["inputSchema"]["properties"]["form_8849_schedule"]
    assert prop["type"] == "integer"
    assert prop["enum"] == [1, 2, 3, 5, 6, 8]

    out = mcp_server.call_tool("irontax_resolve", {
        "tax_year": 2025,
        "return": "8849",
        "form_8849_schedule": 1,
        "facts": {},
        "fuel_claims": [{"line": "1a", "type_of_use": 2, "gallons": 5000}],
    })
    assert out["meta"]["return"] == "8849"
    assert out["calculation"]["values"]["f8849_line1a"] > 0


def test_workspace_blocks_case_insensitive_client_id_collision(tmp_path):
    import pytest
    from irontax.errors import IronTaxError
    from irontax.workspace import Workspace, generate_key

    pytest.importorskip("cryptography")
    key = generate_key()
    case = {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000}}
    alice = Workspace("alice", root=tmp_path, key=key)
    alice.save_case("c1", case)

    with pytest.raises(IronTaxError, match="collides case-insensitively"):
        Workspace("Alice", root=tmp_path, key=key)

    # Original tenant ciphertext remains completely intact and readable
    assert alice.load_case("c1") == case
