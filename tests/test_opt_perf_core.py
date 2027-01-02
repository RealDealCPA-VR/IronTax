"""Comprehensive performance, algorithmic-invariant, and core UX/Agent-DX regression tests."""
from __future__ import annotations

import csv
import dataclasses
import io
import json
import re
import threading
import time
from decimal import Decimal
from pathlib import Path

import pytest

from irontax import bench, capabilities, carryforward, compliance, explain, integrations, planner, research, review, sources
from irontax.authority import Authority, AuthorityStore, normalize
from irontax.engine import Evaluation, Fact, evaluate
from irontax.errors import ExprError, Missing, RuleError
from irontax.expr import FUNCTIONS, compile_expr
from irontax.knowledge import load_knowledge, reload_knowledge
from irontax.money import D, round_half_up, to_jsonable
from irontax.pipeline import resolve
from irontax.rules import Registry, parse_rule


# ---------------------------------------------------------------------------
# 1. Performance & Algorithmic Correctness (P0-1 through P2-10)
# ---------------------------------------------------------------------------

def test_authority_applies_to_year_lazy_cache_and_invalidation(tmp_path):
    a = Authority(id="a1", citation="IRC 1", title="T", type="statute",
                  effective_from="2024-01-01", effective_to="2025-12-31")
    assert a.applies_to_year(2023) is False
    assert a.applies_to_year(2024) is True
    assert a.applies_to_year(2025) is True
    assert a.applies_to_year(2026) is False
    # Post-init mutation self-invalidates the cached year bounds
    a.effective_to = "2026-12-31"
    assert a.applies_to_year(2026) is True
    a.effective_from = None
    assert a.applies_to_year(1999) is True

    # Lazy parsing: invalid date does NOT raise at construction; verify() catches it
    bad = Authority(id="bad", citation="IRC bad", title="Bad", type="statute",
                    effective_from="not-a-date", url="https://www.irs.gov/x", verification="unverified")
    store = AuthorityStore({}, {"bad": bad}, tmp_path)
    assert any("bad date" in p for p in store.verify())
    with pytest.raises(ValueError):
        bad.applies_to_year(2025)


def test_registry_for_year_cache_and_rebind(kb):
    reg = kb.registry
    ids = ["f1040-2024", "f1040-2025", "f1040-2026"]
    first = reg.for_year(ids, 2025)
    second = reg.for_year(ids, 2025)
    assert first == second == ["f1040-2025"]
    # Returned list must be a fresh copy (mutating it must not corrupt the cache)
    first.append("corrupt")
    assert reg.for_year(ids, 2025) == ["f1040-2025"]

    # Re-binding authorities clears _for_year_cache
    reg2 = Registry(list(reg.rules.values()))
    reg2.bind_authorities(kb.store.authorities)
    assert reg2.for_year(ids, 2025) == ["f1040-2025"]
    reg2.bind_authorities({})
    assert reg2.for_year(ids, 2025) == ids  # unknown authorities kept when unbound
    assert len(reg2._guards) == len(reg2.guards())


def test_normalize_equivalence_and_bounded_norm_cache(tmp_path):
    samples = [
        "  hello\t\tworld\r\n\nfoo   bar  ",
        "line1\u00a0line2\u2003line3\x0b\x0c",
        "",
        "   ",
        "already clean",
    ]
    for s in samples:
        assert normalize(s) == re.sub(r"\s+", " ", s).strip()

    # Thread-safe bounded LRU on normalized_source_text + clear_text_cache + tamper detection
    import hashlib
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    srcs = {}
    for i in range(8):
        txt = f"  Line   {i}\n\twith   spaces  "
        raw = txt.encode("utf-8")
        (src_dir / f"s{i}.txt").write_bytes(raw)
        sha = hashlib.sha256(raw).hexdigest()
        from irontax.authority import Source
        srcs[f"s{i}"] = Source(id=f"s{i}", title=f"S{i}", url="https://www.irs.gov/x",
                               retrieved="2026-01-01", original_sha256=sha, original_bytes=len(raw),
                               file=f"s{i}.txt", text_sha256=sha)
    auth = Authority(id="a0", citation="C0", title="T0", type="statute", source_id="s0",
                     excerpts=["Line 0 with spaces"], verification="verified")
    store = AuthorityStore(srcs, {"a0": auth}, src_dir, max_cache_size=3)
    assert store.verify() == []
    assert len(store._norm_cache) <= 3

    errs = []
    def worker(n: int):
        try:
            for k in range(16):
                sid = f"s{(n + k) % 8}"
                assert store.normalized_source_text(sid) == f"Line {(n + k) % 8} with spaces"
        except Exception as exc:
            errs.append(exc)
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errs == []
    assert len(store._norm_cache) <= 3

    store.clear_text_cache("s0")
    assert "s0" not in store._norm_cache
    store.clear_text_cache()
    assert len(store._norm_cache) == 0 and len(store._text_cache) == 0

    # Tamper on disk must still be caught even after caching
    store.normalized_source_text("s0")
    (src_dir / "s0.txt").write_text("tampered content", encoding="utf-8")
    probs = store.verify()
    assert any("snapshot text changed" in p for p in probs)
    assert any("excerpt not found" in p for p in probs)


def test_dag_attribution_matches_isolated_evaluation_on_complex_cases(kb):
    """Stage 6 track_deps DAG attribution must match isolated Evaluation.run([t], guards=False) bit-for-bit."""
    cases = [
        {"tax_year": 2025, "facts": {"filing_status": "mfj", "wages": 150000, "qualifying_children_under_17": 2,
                                     "federal_withholding": 20000}},
        # Multi-output rule with applies_if=False (otherwise) + exceptions (MFS spouse itemizes)
        {"tax_year": 2024, "facts": {"filing_status": "mfs", "wages": 85000, "spouse_itemizes": True}},
        # Missing facts + caller assumption + caller override
        {"tax_year": 2025, "facts": {"filing_status": "single",
                                     "wages": {"value": 90000, "source": "assumption", "ref": "estimate"},
                                     "schedule_c_net_profit": 25000, "total_tax": 1234}},
        # Abstention year (2027)
        {"tax_year": 2027, "facts": {"filing_status": "single", "wages": 50000}},
    ]
    for case in cases:
        wp = resolve(case, kb)
        ev = wp._eval
        assert ev is not None
        for c in wp.conclusions:
            t = c.name
            attr = ev.attribution(t)
            iso_ev = Evaluation(kb.registry, ev.tax_year, ev.facts)
            iso_r = iso_ev.run([t], guards=False)
            assert attr["value"] == iso_r.values.get(t)
            assert attr["abstained"] == iso_r.abstained.get(t)
            assert attr["unresolved"] == iso_r.unresolved.get(t, [])
            assert attr["touched"] == (iso_ev.touched() | {t})
            assert attr["rules_applied"] == iso_r.rules_applied
            assert attr["assumptions"] == iso_r.assumptions
            assert attr["overridden_outputs"] == iso_r.overridden_outputs
            assert attr["authorities"] == iso_r.authorities


def test_trace_false_matches_trace_true_and_skips_trace(kb):
    facts = {"filing_status": "mfj", "wages": 180000, "qualifying_children_under_17": 2,
             "federal_withholding": 25000, "schedule_c_net_profit": 30000, "ss_wages": 168600}
    targets = ["total_income", "agi", "taxable_income", "regular_tax", "se_tax", "total_tax", "refund", "amount_owed"]
    r_full = evaluate(kb.registry, 2025, facts, targets, guards=True, trace=True)
    r_fast = evaluate(kb.registry, 2025, facts, targets, guards=True, trace=False)
    assert r_fast.values == r_full.values
    assert r_fast.unresolved == r_full.unresolved
    assert r_fast.abstained == r_full.abstained
    assert r_fast.missing == r_full.missing
    assert r_fast.guards_fired == r_full.guards_fired
    assert r_fast.guards_undetermined == r_full.guards_undetermined
    assert r_fast.trace == []
    assert r_full.trace


def test_expr_fast_paths_unicode_and_multi_missing():
    # Non-ASCII expressions must slice numeric literals safely (UTF-8 byte offsets vs char indices)
    assert compile_expr("'IRC §1' + ' test'").evaluate(lambda n: None) == "IRC §1 test"
    assert compile_expr("100.50 if s == '§63' else 200.25").evaluate(lambda n: "§63") == Decimal("100.50")
    assert compile_expr("-12.5 + x").evaluate(lambda n: Decimal("20")) == Decimal("7.5")

    # Multi-missing aggregation preserved on BinOp, Compare, Subscript, 2-arg Call
    for src, expected_missing in [
        ("a + b", {"a", "b"}),
        ("a < b", {"a", "b"}),
        ("t[k]", {"t", "k"}),
        ("min(a, b)", {"a", "b"}),
        ("max(a, b + c)", {"a", "b", "c"}),
    ]:
        with pytest.raises(Missing) as exc:
            compile_expr(src).evaluate(lambda n: (_ for _ in ()).throw(Missing({n})))
        assert exc.value.names == expected_missing


def test_money_round_half_up_cache_and_to_jsonable():
    assert round_half_up(Decimal("12.345"), 2) == Decimal("12.35")
    assert round_half_up(Decimal("1250"), -2) == Decimal("1300")
    assert round_half_up(Decimal("1.23456789012345"), 12) == Decimal("1.234567890123")
    with pytest.raises(ValueError):
        round_half_up(Decimal("1"), True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        round_half_up(Decimal("1"), 200)
    assert to_jsonable({"a": Decimal("5.00"), "b": Decimal("5.25"), "c": [1, "x", True, None]}) == {
        "a": 5, "b": 5.25, "c": [1, "x", True, None]
    }


def test_planner_cached_actions_and_touched_for_parity(kb):
    a1, p1 = kb.actions()
    a2, p2 = kb.actions()
    assert a1 is a2 and p1 is p2
    case = json.loads(Path("examples/mfj-two-children.json").read_text(encoding="utf-8"))
    pl_tax = planner.plan(case, kb, objective="minimize_total_tax", max_actions=2)
    pl_ref = planner.plan(case, kb, objective="maximize_refund", max_actions=2)
    assert pl_tax.ranked and pl_ref.ranked
    assert pl_tax.baseline == pl_ref.baseline


def test_research_index_array_postings_and_lazy_phrase_matching(kb):
    hits1 = research.search(kb, "child tax credit phaseout threshold", top=5)
    hits2 = research.search(kb, "child tax credit phaseout threshold", top=5)
    assert hits1 == hits2
    assert len(hits1) == 5
    # Verify phrase boost works for multi-word statutory phrases
    hits_pub = research.search(kb, "deduction for dividends paid on preferred stock of public utilities", top=5)
    assert any(h["source"] == "irs-i1120-2025" for h in hits_pub)


def test_challenges_never_bypassed_by_overrides_with_cache_seeding(kb):
    # Clean run (seeded) passes independent challenge
    clean = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 120000,
                                                 "federal_withholding": 20000}}, kb)
    assert all(c["ok"] for c in clean.challenges)
    # Overridden taxable_income=0 must NOT seed from Stage 6 and MUST fail independent challenge
    overridden = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 120000,
                                                      "federal_withholding": 20000, "taxable_income": 0}}, kb)
    assert any(c["id"] == "regular-tax-independent" and not c["ok"] for c in overridden.challenges)
    assert not overridden.releasable


# ---------------------------------------------------------------------------
# 2. Core UX & Agent-DX Upgrades (#62 & #63)
# ---------------------------------------------------------------------------

def test_capabilities_includes_exception_authorities(kb):
    cap = capabilities.capabilities(kb)
    std = next(r for r in cap["rules"] if r["id"] == "fed.ind.standard_deduction")
    assert "irc-63-c-6-a" in std["verified_authorities"]


def test_fact_schema_filtering_search_and_pagination(kb):
    # Bare call returns plain {name: spec} dict (100% BC)
    full = capabilities.fact_schema(kb)
    assert isinstance(full, dict) and "wages" in full and "facts" not in full

    # Return type filtering (case-insensitive)
    corp = capabilities.fact_schema(kb, return_type="1120")
    assert "corp_gross_receipts" in corp and "wages" not in corp
    scorp = capabilities.fact_schema(kb, return_type="1120s")
    assert scorp and all(not k.startswith("corp_") for k in scorp)
    ca_only = capabilities.fact_schema(kb, return_type="CA")
    assert "ca_resident" in ca_only and "corp_gross_receipts" not in ca_only
    fed_only_1040 = capabilities.fact_schema(kb, return_type="1040", jurisdiction="US")
    assert "wages" in fed_only_1040 and "ca_resident" not in fed_only_1040
    ca_1040 = capabilities.fact_schema(kb, return_type="1040", jurisdiction="US-CA")
    assert "wages" in ca_1040 and "ca_resident" in ca_1040

    # Search, prefix, names, elections_only, required_only
    hsa = capabilities.fact_schema(kb, search="HSA")
    assert hsa and all("hsa" in k or "hsa" in v["description"].lower() for k, v in hsa.items())
    pref = capabilities.fact_schema(kb, prefix="eic_")
    assert pref and all(k.startswith("eic_") for k in pref)
    named = capabilities.fact_schema(kb, names=["wages", "filing_status"])
    assert set(named) == {"wages", "filing_status"}
    elecs = capabilities.fact_schema(kb, elections_only=True)
    assert elecs and all(v.get("election") is True for v in elecs.values())
    req = capabilities.fact_schema(kb, return_type="1040", required_only=True)
    assert req and all(v.get("required_when_relevant") is True for v in req.values())

    # Pagination returns envelope only when limit is set
    page1 = capabilities.fact_schema(kb, return_type="1120", limit=10, offset=0)
    assert set(page1) == {"facts", "total", "offset", "limit", "has_more"}
    assert len(page1["facts"]) == 10 and page1["offset"] == 0 and page1["limit"] == 10
    assert page1["has_more"] is (page1["total"] > 10)
    page2 = capabilities.fact_schema(kb, return_type="1120", limit=10, offset=10)
    assert set(page1["facts"]).isdisjoint(page2["facts"])

    with pytest.raises(ValueError, match="unknown return_type"):
        capabilities.fact_schema(kb, return_type="NOPE")


def test_explain_no_builtin_leaks_and_nested_ifexp_constraints(kb):
    builtins_banned = set(FUNCTIONS) | {"supplied", "true", "false", "True", "False", "None"}
    for rule in kb.registry.rules.values():
        for c in explain.constraints(rule):
            leaked = set(c["reads"]) & builtins_banned
            assert not leaked, (rule.id, c, leaked)

    # Nested IfExp inside BinOp & BoolOp now emit accurate branch & abstains_when predicates
    c990 = explain.constraints(kb.registry.rules["fed.eo.form_990t"])
    l10_abst = [c for c in c990 if c["where"] == "step eo_line10" and c["kind"] == "abstains_when"]
    assert len(l10_abst) == 1
    assert "eo_org_type" in l10_abst[0]["reads"] and "eo_trust_199a" in l10_abst[0]["reads"]
    assert l10_abst[0]["predicate"] != "true"

    c7206 = explain.constraints(kb.registry.rules["fed.ind.form_7206"])
    l10_7206 = [c for c in c7206 if c["where"] == "step f7206_line10" and c["kind"] == "abstains_when"]
    assert len(l10_7206) == 1 and "f7206_line9" in l10_7206[0]["reads"]

    c8962 = explain.constraints(kb.registry.rules["fed.ind.form_8962"])
    ptc_abst = [c for c in c8962 if c["where"] == "step ptc_supported" and c["kind"] == "abstains_when"]
    assert len(ptc_abst) == 3
    assert all(c["predicate"] != "true" for c in ptc_abst)
    assert any("ptc_form_1095a" in c["reads"] for c in ptc_abst)
    assert any("ptc_allocation_more" in c["reads"] for c in ptc_abst)
    assert any("ptc_income_based_sep" in c["reads"] for c in ptc_abst)

    # walk_exc walks e.value branches/unsupported too
    r_exc = parse_rule({
        "id": "r.exc_test", "version": "1", "status": "validated", "years": [2024, 2024],
        "authorities": ["a"], "inputs": {"x": {"type": "money"}, "f1": {"type": "bool"}, "f2": {"type": "bool"}},
        "steps": [{"name": "out", "expr": "x"}], "outputs": ["out"],
        "exceptions": [{"id": "e1", "target": "out", "when": "f1",
                        "value": "unsupported('bad') if f2 else 0", "authority": ["a"]}],
    })
    ce = explain.constraints(r_exc)
    exc_abst = [c for c in ce if c["kind"] == "abstains_when"]
    assert len(exc_abst) == 1 and set(exc_abst[0]["reads"]) == {"f1", "f2"}


def test_compact_work_product_assumptions_summary_missing_specs_and_typos(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 80000,
                                              "federal_withholding": 12000}}, kb)
    full_json = json.dumps(wp.to_dict())
    compact_d = wp.to_dict(compact=True)
    compact_json = json.dumps(compact_d)

    # Dramatic payload reduction (~95% reduction: ~785 KB -> ~38 KB)
    assert len(compact_json) < len(full_json) * 0.15
    assert "trace" not in compact_d["calculation"]
    assert "assumed" not in compact_d["facts"]
    assert "assumptions" not in compact_d["calculation"]
    assert isinstance(compact_d["validation"], dict) and "passed_count" in compact_d["validation"]
    assert all("excerpts" not in a for a in compact_d["authorities"])
    assert all("conditions_count" in c for c in compact_d["conclusions"])
    assert compact_d["assumptions_summary"]["total"] > 0
    assert compact_d["assumptions_summary"]["default_zero_count"] > 0

    # include_trace / include_excerpts overrides work
    with_trace = wp.to_dict(compact=True, include_trace=True)
    assert "trace" in with_trace["calculation"] and len(with_trace["calculation"]["trace"]) > 0
    with_ex = wp.to_dict(compact=True, include_excerpts=True)
    assert any("excerpts" in a for a in with_ex["authorities"])

    # Markdown compact vs full
    md_full = wp.to_markdown(compact=False)
    md_compact = wp.to_markdown(compact=True)
    assert "<details><summary>" in md_full and "| Rule | Line | Step |" in md_full
    assert "omitted in compact mode" in md_compact and len(md_compact) < len(md_full) * 0.35

    # Missing fact specs preserve wp.missing_facts 3-key shape AND add typed specs
    wp_miss = resolve({"tax_year": 2025, "facts": {"filing_status": "mfj", "wages": 80000,
                                                   "schedule_c_net_profit": 40000}}, kb)
    assert all(set(m.keys()) == {"name", "description", "needed_for"} for m in wp_miss.missing_facts)
    assert wp_miss.missing_fact_specs[0]["name"] == "ss_wages"
    assert wp_miss.missing_fact_specs[0]["type"] == "money"
    assert "## Missing facts" in wp_miss.to_markdown()

    # Fuzzy unknown fact suggestions preserve facts["unknown"] as list[str]
    wp_typo = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wage": 50000,
                                                   "federal_witholding": 5000}}, kb)
    assert wp_typo.facts["unknown"] == ["federal_witholding", "wage"]
    assert "wages" in wp_typo.unknown_fact_suggestions["wage"]
    assert "federal_withholding" in wp_typo.unknown_fact_suggestions["federal_witholding"]
    assert any("did you mean:" in e["action"] for e in wp_typo.escalations if e["kind"] == "unrecognized fact")
    assert any("did you mean:" in v["detail"] for v in wp_typo.validation if v["check"] == "all supplied facts recognized")
    assert "## Unrecognized facts" in wp_typo.to_markdown()


def test_engine_unknown_target_fuzzy_suggestion(kb):
    with pytest.raises(RuleError, match=r"unknown target 'regular_tx'.*did you mean:.*regular_tax"):
        evaluate(kb.registry, 2025, {"filing_status": "single", "wages": 50000}, ["regular_tx"])


def test_dangling_empty_todo_and_unresolved_refund_policy_clean(kb):
    # Guard with empty todo must NOT print "(IronTax TODO ):"
    guard = parse_rule({
        "id": "fed.ind.guard.test_empty_todo", "kind": "guard", "version": "1", "status": "validated",
        "years": [2025, 2025], "authorities": ["f1040-2025"], "provision": "Empty TODO provision",
        "message": "Preparer check required.", "todo": "", "affects": ["total_tax"],
        "inputs": {"trigger_empty_todo": {"type": "bool", "default": False, "assumption": "off"}},
        "condition": "trigger_empty_todo",
    })
    reg2 = Registry(list(kb.registry.rules.values()) + [guard])
    reg2.bind_authorities(kb.store.authorities)
    kb2 = dataclasses.replace(kb, registry=reg2)
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000,
                                              "federal_withholding": 5000, "trigger_empty_todo": True}}, kb2)
    esc = [e for e in wp.escalations if "Empty TODO provision" in e["action"]]
    assert esc and "(IronTax TODO )" not in esc[0]["action"]

    # Unresolved refund / amount_owed (e.g. missing filing_status) must NOT emit "missing facts: refund"
    wp_inc = resolve({"tax_year": 2025, "facts": {"wages": 50000}}, kb)
    assert not any("missing facts: refund" in p["reason"] or "missing facts: amount_owed" in p["reason"]
                   for p in wp_inc.policy_actions)
    assert any(p["policy"] == "no-release-with-uncertain" and p["action"] == "block" for p in wp_inc.policy_actions)

    # Compliance policy evaluation failure includes p.authorities
    pol = compliance.Policy("p-auth", compile_expr("missing_metric > 0"), "require_review", "check", ["circ230-10-34"])
    acts = compliance.apply_policies([pol], {})
    assert acts[0]["authorities"] == ["circ230-10-34"]


@pytest.mark.parametrize("question", [
    "What is my New York State income tax?",
    "Calculate my Washington capital gains tax for 2025.",
    "How do I file Form IT-201 for 2025?",
    "Prepare my NJ-1040 return.",
    "Compute PA-40 state tax.",
    "What is my NY income tax return?",
    "Estimate my TX franchise tax.",
    "What is my New York City income tax?",
    "How much Philadelphia wage tax do I owe?",
    "Prepare California Form 540 for 2025.",
    "I am a resident of New Jersey, how much tax do I owe?",
    "I moved from Ohio to Florida, what is my tax?",
])
def test_free_text_state_local_detection_blocks_unsupported(kb, question):
    wp = resolve({"tax_year": 2025, "question": question,
                  "facts": {"filing_status": "single", "wages": 80000, "federal_withholding": 12000}}, kb)
    assert wp.classification == "unsupported"
    assert not wp.releasable
    assert any(u["kind"] == "unsupported jurisdiction" for u in wp.unsupported)


@pytest.mark.parametrize("question,extra", [
    ("I paid $10,000 in New York state taxes on Schedule A.", {}),
    ("Can I deduct SALT taxes paid to California?", {}),
    ("How does the FUTA credit reduction state work?", {}),
    ("Section 933 excluded Puerto Rico income on Form 1040.", {}),
    ("What is my tax in 2025 or 2026? Please tell me, oh and ok.", {}),
    ("I am a resident of New York. What is my federal Form 1040 tax?", {}),
    ("I moved from Ohio to Texas this year.", {"jurisdiction": "US"}),
    ("Calculate my California Form 540 tax.", {"jurisdiction": "US-CA",
                                               "facts_extra": {"ca_resident": True, "ca_other_subtractions": 0,
                                                               "ca_line16_additions": 0, "ca_withholding": 5000}}),
])
def test_free_text_state_local_detection_zero_false_positives(kb, question, extra):
    facts = {"filing_status": "single", "wages": 80000, "federal_withholding": 12000,
             **extra.get("facts_extra", {})}
    case = {"tax_year": 2025, "question": question, "facts": facts}
    if "jurisdiction" in extra:
        case["jurisdiction"] = extra["jurisdiction"]
    wp = resolve(case, kb)
    assert not any(u["kind"] == "unsupported jurisdiction" for u in wp.unsupported), (question, wp.unsupported)
    assert wp.classification != "unsupported"
    if "resident of New York" in question or "Ohio" in question:
        assert any(e["kind"] == "jurisdiction scope" and e["level"] == "recommended" for e in wp.escalations)


def test_pipeline_passes_jurisdiction_and_question_to_assistant_with_fallback(kb):
    seen = {}

    class ModernAssistant:
        def extract_facts(self, text, inputs, *, return_type="1040", jurisdiction="US", question=""):
            seen["modern"] = (return_type, jurisdiction, question)
            return {}
        def discover_issues(self, text, catalog):
            return []
        def challenge(self, summary):
            return []
        def stats(self):
            return {"calls": 0, "cached": 0, "model": "modern"}

    class LegacyAssistant:
        def extract_facts(self, text, inputs):
            seen["legacy"] = True
            return {}
        def discover_issues(self, text, catalog):
            return []
        def challenge(self, summary):
            return []
        def stats(self):
            return {"calls": 0, "cached": 0, "model": "legacy"}

    case = {"tax_year": 2025, "jurisdiction": "US-CA", "question": "Federal + CA?",
            "text": "Single filer earned $60,000 in California.",
            "facts": {"filing_status": "single", "wages": 60000, "ca_resident": True,
                      "ca_other_subtractions": 0, "ca_line16_additions": 0, "federal_withholding": 9000,
                      "ca_withholding": 3000}}
    resolve(case, kb, assistant=ModernAssistant())
    assert seen["modern"] == ("1040", "US-CA", "Federal + CA?")
    resolve(case, kb, assistant=LegacyAssistant())
    assert seen["legacy"] is True


def test_review_to_html_complete_memo_and_escaping(kb):
    # 2026 case -> draft authorities banner + KB sha + unknown/missing/conflicts/positions/schedules
    wp_2026 = resolve({
        "tax_year": 2026, "question": "2026 check <b>tag</b>",
        "facts": {"filing_status": "single", "wages": 100000, "federal_withholding": 15000,
                  "ordinary_dividends": 100, "qualified_dividends": 200, "wage": 50},
        "positions": [{"description": "Test <pos>", "authority": "substantial_authority"}],
        "transactions": [{"description": "AAPL", "date_acquired": "2020-01-01", "date_sold": "2026-03-01",
                          "proceeds": 10000, "cost": 6000, "basis_reported": True}],
    }, kb)
    html_out = review.to_html(wp_2026.to_dict())
    assert "banner-warn" in html_out and "Draft IRS authorities" in html_out
    assert kb.fingerprint()[:12] in html_out
    assert "<h2>Provided and model-proposed facts</h2>" in html_out
    assert "<h2>Unrecognized facts</h2>" in html_out and "did you mean:" in html_out
    assert "<h2>Conflicting facts</h2>" in html_out
    assert "<h2>Tax return positions" in html_out
    assert "<h2>Form 8949 (totals by check box)</h2>" in html_out
    assert "<details><summary>" in html_out
    assert "<b>tag</b>" not in html_out and "&lt;b&gt;tag&lt;/b&gt;" in html_out
    assert "Test &lt;pos&gt;" in html_out
    assert "<h2>Review and sign-off</h2>" in html_out and "Not reviewed" in html_out

    # Non-1040 return header (Form 1120) + schedule_c_line3 + form_5452
    wp_1120 = resolve({
        "tax_year": 2025, "return": "1120",
        "facts": {"corp_gross_receipts": 500000, "corp_other_deductions": 200000,
                  "corp_ep_federal_income_tax": 63000, "corp_accumulated_ep_begin": 100000},
        "distributions": [{"date": "2025-06-01", "amount": 50000}],
    }, kb)
    html_1120 = review.to_html(wp_1120)
    assert "(Form 1120)" in html_1120
    assert "<h2>Form 5452: distributions and earnings and profits</h2>" in html_1120


def test_integrations_accept_dict_or_workproduct_and_enrich_metadata(kb):
    wp = resolve({"tax_year": 2025, "facts": {"filing_status": "single", "wages": 50000,
                                              "federal_withholding": 5000}}, kb)
    d = wp.to_dict()
    trace_wp = integrations.to_irontrace(wp, ts=1700000000.0)
    trace_dict = integrations.to_irontrace(d, ts=1700000000.0)
    assert trace_wp == trace_dict
    events = [json.loads(line) for line in trace_wp.splitlines()]
    env = events[0]["data"]["env"]
    assert env["knowledge_sha256"] == kb.fingerprint()
    assert env["return"] == "1040"
    assert env["jurisdiction"] == "US"
    assert "missing_facts" in events[-1]["data"]["outcome"]

    csv_wp = integrations.to_workpaper_csv(wp)
    csv_dict = integrations.to_workpaper_csv(d)
    assert csv_wp == csv_dict
    rows = list(csv.reader(io.StringIO(csv_dict)))
    assert rows[0] == integrations.WORKPAPER_COLUMNS
    assert len(rows) - 1 == len(d["calculation"]["trace"])
