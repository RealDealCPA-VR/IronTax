"""Regression tests for opt-rules-docs improvements:
1. Direct-input excess IRA contribution guard (fed.ind.guard.excess_ira_contributions)
2. 2026 Schedule A intermediate cent rounding (deductions.json)
3. KB hygiene: 0 assumption/election conflicts, 0 stale/duplicate guard TODOs, 0 dead steps/orphan inputs,
   0 stale rule-ID notes, accurate coverage/federal.json
4. End-user examples/*.json polish (payroll-household.json, trust-beneficiaries.json, headers)
5. Docker / Compose / .env.example / CI / docs alignment checks
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal as D
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

from irontax.capabilities import validate_coverage
from irontax.engine import evaluate
from irontax.flowthrough import simulate
from irontax.payroll import figure as payroll_figure
from irontax.pipeline import resolve

REPO_ROOT = Path(__file__).resolve().parents[1]
RULES_DIR = REPO_ROOT / "src" / "irontax" / "knowledge" / "rules"
EXAMPLES_DIR = REPO_ROOT / "examples"


def _iter_rules(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and "id" in data:
        return [data]
    return data.get("rules", [])


def _fired(res) -> set[str]:
    return {g["rule"] for g in res.guards_fired}


def _undetermined(res) -> set[str]:
    return {g["rule"] for g in res.guards_undetermined}


def _trace(res) -> dict:
    return {s.step: s.result for s in res.trace}


# ------------------------------------------------------------------ 1. Excess IRA contribution guard
def test_ira_limits_exposed_across_years(kb):
    # Verified from irs-i5329-2024/2025/2026.txt & irs-p590a-2025.txt:
    # 2024-2025: $7,000 (<50) / $8,000 (50+); 2026: $7,500 (<50) / $8,600 (50+).
    for year, u50, a50 in ((2024, 7000, 8000), (2025, 7000, 8000), (2026, 7500, 8600)):
        r_u = evaluate(kb.registry, year, {"ira_age_50_you": False, "ira_age_50_spouse": False},
                       ["ira_limit_a", "ira_limit_b"], guards=False)
        assert r_u.values == {"ira_limit_a": u50, "ira_limit_b": u50}
        r_a = evaluate(kb.registry, year, {"ira_age_50_you": True, "ira_age_50_spouse": True},
                       ["ira_limit_a", "ira_limit_b"], guards=False)
        assert r_a.values == {"ira_limit_a": a50, "ira_limit_b": a50}


def test_excess_ira_guard_zero_contrib_never_asks_age_or_roth(kb):
    # Zero IRA contributions must short-circuit without demanding ira_age_50_* or ira_roth_*.
    r = evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 60000}, ["total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" not in _fired(r)
    assert "fed.ind.guard.excess_ira_contributions" not in _undetermined(r)
    assert not r.missing


def test_excess_ira_guard_allows_lawful_nondeductible_form_8606(kb):
    # Taxpayer covered by workplace plan above MAGI phase-out: ira_deduction == 0,
    # but $7,000 (2025) or $7,500 (2026) nondeductible contribution is LAWFUL (Form 8606).
    for year, limit in ((2024, 7000), (2025, 7000), (2026, 7500)):
        facts = {
            "filing_status": "single",
            "wages": 200000,
            "federal_withholding": 45000,
            "ira_contributions_you": limit,
            "ira_covered_you": True,
            "ira_age_50_you": False,
        }
        r = evaluate(kb.registry, year, facts, ["ira_deduction", "total_tax"])
        assert r.values["ira_deduction"] == 0
        assert "fed.ind.guard.excess_ira_contributions" not in _fired(r)
        assert "fed.ind.guard.excess_ira_contributions" not in _undetermined(r)


def test_excess_ira_guard_fires_on_over_limit_and_over_comp(kb):
    # 1. Under age 50 exceeding $7,000 in 2025
    r1 = evaluate(kb.registry, 2025, {
        "filing_status": "single", "wages": 80000, "federal_withholding": 12000,
        "ira_contributions_you": 7500, "ira_covered_you": False, "ira_age_50_you": False,
    }, ["ira_deduction", "total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" in _fired(r1)

    # 2. Age 50+ at exact $8,000 (2025) and $8,600 (2026) does NOT fire; $8,601 (2026) DOES fire
    r2 = evaluate(kb.registry, 2025, {
        "filing_status": "single", "wages": 80000, "ira_contributions_you": 8000,
        "ira_covered_you": False, "ira_age_50_you": True,
    }, ["ira_deduction", "total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" not in _fired(r2)

    r3 = evaluate(kb.registry, 2026, {
        "filing_status": "single", "wages": 80000, "ira_contributions_you": 8600,
        "ira_covered_you": False, "ira_age_50_you": True,
    }, ["ira_deduction", "total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" not in _fired(r3)

    r4 = evaluate(kb.registry, 2026, {
        "filing_status": "single", "wages": 80000, "ira_contributions_you": 8601,
        "ira_covered_you": False, "ira_age_50_you": True,
    }, ["ira_deduction", "total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" in _fired(r4)

    # 3. Contribution exceeding taxable compensation (ira_line10)
    r5 = evaluate(kb.registry, 2025, {
        "filing_status": "single", "wages": 3000, "ira_contributions_you": 5000,
        "ira_covered_you": False, "ira_age_50_you": False,
    }, ["ira_deduction", "total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" in _fired(r5)


def test_excess_ira_guard_mfj_short_circuit_roth_and_f5329_suppression(kb):
    # MFJ where only spouse A contributes: must NOT ask ira_age_50_spouse or go undetermined
    r_one = evaluate(kb.registry, 2026, {
        "filing_status": "mfj", "wages": 140000,
        "ira_contributions_you": 7500, "ira_covered_you": True,
        "ira_covered_spouse": True, "ira_age_50_you": False,
    }, ["ira_deduction", "total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" not in _fired(r_one)
    assert "fed.ind.guard.excess_ira_contributions" not in _undetermined(r_one)

    # MFJ spouse exceeds limit
    r_sp = evaluate(kb.registry, 2025, {
        "filing_status": "mfj", "wages": 140000,
        "ira_contributions_you": 7000, "ira_contributions_spouse": 8500,
        "ira_covered_you": False, "ira_covered_spouse": False,
        "ira_age_50_you": False, "ira_age_50_spouse": True,
    }, ["ira_deduction", "total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" in _fired(r_sp)

    # Combined Traditional + Roth IRA exceeds individual age limit
    r_roth = evaluate(kb.registry, 2025, {
        "filing_status": "single", "wages": 100000,
        "ira_contributions_you": 4000, "ira_roth_contributions_too": True,
        "ira_roth_you": 4000, "ira_covered_you": False, "ira_age_50_you": False,
    }, ["ira_deduction", "total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" in _fired(r_roth)

    # Combined Traditional + Roth IRA exceeds taxable compensation (even within age limit)
    r_roth_comp = evaluate(kb.registry, 2025, {
        "filing_status": "single", "wages": 5000,
        "ira_contributions_you": 3000, "ira_roth_contributions_too": True,
        "ira_roth_you": 3000, "ira_covered_you": False, "ira_age_50_you": False,
    }, ["ira_deduction", "total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" in _fired(r_roth_comp)

    # Explicit f5329_part3=True suppresses guard (Form 5329 Part III computes the 6% tax)
    r_5329 = evaluate(kb.registry, 2025, {
        "filing_status": "single", "wages": 80000,
        "ira_contributions_you": 9000, "ira_covered_you": False, "ira_age_50_you": False,
        "f5329_part3": True, "f5329_line15": 2000, "f5329_trad_value": 50000,
    }, ["ira_deduction", "f5329_excess_contribution_tax", "total_tax"])
    assert "fed.ind.guard.excess_ira_contributions" not in _fired(r_5329)
    assert r_5329.values["f5329_excess_contribution_tax"] == 120


def test_excess_ira_guard_pipeline_blocks_release(kb):
    wp = resolve({
        "tax_year": 2025,
        "facts": {
            "filing_status": "single",
            "wages": 80000,
            "federal_withholding": 12000,
            "ira_contributions_you": 9000,
            "ira_covered_you": False,
            "ira_age_50_you": False,
        },
    }, kb)
    assert wp.classification == "uncertain"
    assert wp.releasable is False
    assert any(u["rule"] == "fed.ind.guard.excess_ira_contributions" for u in wp.unsupported)


# ------------------------------------------------------------------ 2. 2026 Schedule A rounding
def test_schedule_a_2026_intermediate_rounding_no_subcent_leakage(kb):
    # Charitable 0.5% floor & 5.4% overall limitation with odd dollar AGI (itemizing beats $16,100 standard)
    r1 = evaluate(kb.registry, 2026, {
        "filing_status": "single",
        "wages": 800001,
        "gifts_by_cash_or_check": 10000,
        "salt_real_estate_taxes": 25000,
        "mortgage_interest_form_1098": 15000,
    }, ["schedule_a_total", "taxable_income"])
    t1 = _trace(r1)
    # 0.5% * 800,001 = 4,000.005 -> rounds half-up to 4,000.01 -> gifts_deduction = 5,999.99
    assert t1["gifts_deduction"] == D("5999.99")
    # SALT floor 10,000 + mortgage 15,000 + gifts 5,999.99 = 30,999.99
    # overall reduction = round(0.054 * 30,999.99) = round(1,673.99946) = 1,674.00
    assert t1["schedule_a_overall_reduction"] == D("1674.00")
    assert r1.values["schedule_a_total"] == D("29325.99")
    assert r1.values["taxable_income"] == D("770675.01")
    for k in ("schedule_a_total", "taxable_income"):
        assert r1.values[k] == r1.values[k].quantize(D("0.01"))

    # 2026 Mortgage Insurance Premiums (line 8d) phasedown rounding
    r2 = evaluate(kb.registry, 2026, {
        "filing_status": "single",
        "wages": 101234,
        "mortgage_insurance_premiums": D("1233.33"),
    }, ["mip_deduction"])
    # Excess = 1,234 -> ceil to 1,000 = 2,000 -> share = 0.2 -> round(1233.33 * 0.2) = 246.67 -> 986.66
    assert r2.values["mip_deduction"] == D("986.66")

    # 2026 MFS SALT phasedown rounding
    r3 = evaluate(kb.registry, 2026, {
        "filing_status": "mfs",
        "wages": D("260001.33"),
        "salt_real_estate_taxes": 30000,
    }, ["salt_deduction_phased"])
    t3 = _trace(r3)
    # Excess over 252,500 = 7,501.33 -> 0.30 * 7,501.33 = 2,250.399 -> round_cents = 2,250.40
    # salt_reduced_limit = 40,400 - 2,250.40 = 38,149.60 -> MFS / 2 = 19,074.80
    assert t3["salt_reduced_limit"] == D("38149.60")
    assert r3.values["salt_deduction_phased"] == D("19074.80")

    # Pub. 936 Table 1 fractional qualified_loan_share rounding (2025)
    r4 = evaluate(kb.registry, 2025, {
        "filing_status": "single",
        "wages": 200000,
        "mortgage_interest_form_1098": 30001,
        "mortgage_post_2017_debt_average": 900000,
    }, ["schedule_a_total"])
    hmi = _trace(r4)["home_mortgage_interest"]
    assert hmi == hmi.quantize(D("0.01"))
    assert r4.values["schedule_a_total"] == hmi


# ------------------------------------------------------------------ 3. KB hygiene invariants
def test_kb_zero_assumption_or_election_conflicts():
    by_input: dict[str, list[tuple[str, str, bool]]] = defaultdict(list)
    for path in sorted(RULES_DIR.rglob("*.json")):
        for rule in _iter_rules(path):
            for name, spec in rule.get("inputs", {}).items():
                by_input[name].append((rule["id"], spec.get("assumption", ""), bool(spec.get("election", False))))

    assumption_conflicts = {k: v for k, v in by_input.items() if len({e[1] for e in v}) > 1}
    election_conflicts = {k: v for k, v in by_input.items() if len({e[2] for e in v}) > 1}
    assert assumption_conflicts == {}, f"Conflicting assumptions: {assumption_conflicts}"
    assert election_conflicts == {}, f"Conflicting elections: {election_conflicts}"


def test_kb_guards_no_stale_or_duplicate_todos_and_clear_990t_message(kb):
    todo_txt = (REPO_ROOT / "TODO.md").read_text(encoding="utf-8")
    todo_status = {m.group(2): m.group(1) for m in re.finditer(r"^- \[([ x~])\] \*?\*?(\d+\.\d+)\*?\*?", todo_txt, re.M)}

    for rule in kb.registry.guards():
        if rule.todo:
            assert todo_status.get(rule.todo) != "x", f"Guard {rule.id} points to completed TODO {rule.todo}"
            assert f"TODO {rule.todo}" not in rule.message, f"Guard {rule.id} duplicates TODO {rule.todo} in message"

    eo_guard = kb.registry.rules["fed.eo.guard.other"]
    for phrase in ("private foundation", "consolidated Form 990-T", "170(b)(1)(G)", "specific deduction"):
        assert phrase.lower() in eo_guard.message.lower()


def test_kb_no_dead_steps_orphan_inputs_or_stale_rule_id_notes(kb):
    # Removed dead steps & global orphan input
    assert "ira_supported" not in kb.registry.rules["fed.ind.ira_deduction"].steps
    assert "f2210_l16d" not in kb.registry.rules["fed.ind.form_2210"].steps
    assert "f2210_l18d" not in kb.registry.rules["fed.ind.form_2210"].steps
    assert "ca_5805ai_22d" not in kb.registry.rules["ca.ind.form_540"].steps
    assert "ca_nr_5805ai_22d" not in kb.registry.rules["ca.ind.form_540nr"].steps
    assert "fid_accounting_income" not in kb.registry.inputs

    # Zero nonexistent fed.*/ca.* rule/guard IDs referenced in any rule's notes
    all_ids = set(kb.registry.rules)
    bad_refs = {}
    for rid, rule in kb.registry.rules.items():
        if not rule.notes:
            continue
        refs = re.findall(r"\b(?:fed|ca)\.[a-z0-9_]+(?:\.[a-z0-9_]+)+\b", rule.notes)
        missing = [x for x in refs if x not in all_ids]
        if missing:
            bad_refs[rid] = missing
    assert bad_refs == {}, f"Stale rule/guard refs in notes: {bad_refs}"


def test_coverage_map_clean_and_no_completed_13_21(kb):
    assert validate_coverage(kb) == []
    assert len(kb.registry.rules) == 212
    cov = json.loads((REPO_ROOT / "src" / "irontax" / "knowledge" / "coverage" / "federal.json").read_text(encoding="utf-8"))
    out_todos = [o.get("todo") for t in cov["tax_types"] for o in t.get("out_of_scope", [])]
    assert "13.21" not in out_todos


# ------------------------------------------------------------------ 4. Examples polish
def test_examples_payroll_household_and_trust_beneficiaries_succeed_cleanly(kb):
    hh_case = json.loads((EXAMPLES_DIR / "payroll-household.json").read_text(encoding="utf-8"))
    hh_res = payroll_figure(hh_case, kb)
    assert hh_res["work_product"].releasable is True
    assert not hh_res["work_product"].unsupported

    tb_case = json.loads((EXAMPLES_DIR / "trust-beneficiaries.json").read_text(encoding="utf-8"))
    tb_res = simulate(tb_case, kb)
    assert tb_res["entity"].releasable is True
    assert not tb_res["entity"].missing_facts
    w_owner = next(o for o in tb_res["owners"] if o["name"] == "W")
    assert w_owner["work_product"].releasable is True
    assert not w_owner["work_product"].unsupported

    # CLI exit 0 for both end-user commands
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")}
    for args in (
        ["payroll", str(EXAMPLES_DIR / "payroll-household.json")],
        ["simulate", str(EXAMPLES_DIR / "trust-beneficiaries.json")],
    ):
        proc = subprocess.run([sys.executable, "-B", "-m", "irontax", *args],
                              capture_output=True, text=True, cwd=REPO_ROOT, env=env, timeout=60)
        assert proc.returncode == 0, f"{args} exited {proc.returncode}: {proc.stderr}"


def test_resolve_examples_have_id_and_question_headers():
    for path in sorted(EXAMPLES_DIR.glob("*.json")):
        if path.name.startswith("payroll-"):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data.get("id"), f"{path.name} missing id"
        assert data.get("question"), f"{path.name} missing question"


# ------------------------------------------------------------------ 5. Docker / CI / Docs checks
def test_docker_compose_env_ci_and_docs_hardening():
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "GUNICORN_CMD_ARGS" in dockerfile
    assert "--workers 2 --threads 4 --timeout 180" in dockerfile
    assert "--access-logfile" not in dockerfile

    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert compose.count("pids_limit: 256") == 2
    assert compose.count('max-size: "10m"') == 2
    assert compose.count('max-file: "5"') == 2
    assert "trap 'exit 0' TERM INT" in compose
    assert 'sleep "$$INTERVAL" &' in compose and "wait $$!" in compose
    assert "latest-watch.json.tmp" in compose and "mv -f /data/watch/latest-watch.json.tmp" in compose
    assert "latest-newlaw.json.tmp" in compose and "mv -f /data/watch/latest-newlaw.json.tmp" in compose
    assert "GUNICORN_CMD_ARGS" in compose
    assert "IRONTAX_LLM_TIMEOUT" in compose and "IRONTAX_LLM_MAX_TOKENS" in compose

    env_ex = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for var in ("GUNICORN_CMD_ARGS", "IRONTAX_LLM_TIMEOUT", "IRONTAX_LLM_MAX_TOKENS",
                "IRONTAX_NEWLAW_ALL_FEEDS", "IRONTAX_NEWLAW_STATE", "client keygen", "client rotate"):
        assert var in env_ex

    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert '".[dev,pdf,llm,crypto]"' in ci
    assert '".[server]"' in ci

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    for needle in ("1,395 / 1,395", "711", "212", "20 MCP tools", "/api/openapi.json",
                   "irontax.rest:wsgi_app", "claude-opus-5-5", "irontax doctor",
                   "docs/DEPLOYMENT.md", "vllm:"):
        assert needle in readme, f"README missing {needle!r}"
    assert "TODO 12.6" not in readme

    deploy = (REPO_ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8")
    for needle in ("2,291", "20 MCP tools", "Claude Code", "Claude Desktop", "Cursor",
                   "Antigravity", "OpenWebUI", "--quantization fp8", "OLLAMA_HOST=0.0.0.0:11434",
                   "br-+", "172.16.0.0/12", "client_max_body_size 30m", "client rotate",
                   "Troubleshooting", "GUNICORN_CMD_ARGS"):
        assert needle in deploy, f"DEPLOYMENT.md missing {needle!r}"

    arch = (REPO_ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
    assert "Streamable HTTP /mcp" in arch and "WSGI/Gunicorn" in arch and "workspace.py" in arch

    decisions = (REPO_ROOT / "docs" / "DECISIONS.md").read_text(encoding="utf-8")
    assert "fed.ind.schedule_3a" in decisions
    assert "Schedule 3-A, which exists only as a draft, is a guard rather than a computed rule." not in decisions
