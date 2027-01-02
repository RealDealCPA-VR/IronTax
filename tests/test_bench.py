import json

from irontax.bench import check_evidence, parse_tax_table, run


def test_full_irs_tax_table_matches(kb):
    rows = parse_tax_table(kb.store.source_text("irs-i1040tt-2024-raw"))
    assert len(rows) == 2062  # 0-5, 5-15, 15-25, $25 rows to 3,000, $50 rows to 100,000


def test_benchmark_corpus(kb, repo_root):
    out = run(repo_root / "benchmarks" / "cases", kb)
    m = out["metrics"]
    assert m["evidence"]["invalid_cases"] == []
    failed = [r["id"] for r in out["cases"] if not r["ok"]]
    assert failed == []
    assert m["false_certification_rate"] == 0
    assert out["tax_table"]["matched"] == out["tax_table"]["points"] == 8248
    assert out["eic_table"]["matched"] == out["eic_table"]["points"] == 10712
    assert out["tax_table_2025"]["matched"] == out["tax_table_2025"]["points"] == 8248
    assert out["eic_table_2025"]["matched"] == out["eic_table_2025"]["points"] == 10998
    assert out["tax_table_2026"]["matched"] == out["tax_table_2026"]["points"] == 8248
    assert out["eic_table_2026"]["matched"] == out["eic_table_2026"]["points"] == 11256
    assert out["ca_tax_table_2024"]["matched"] == out["ca_tax_table_2024"]["points"] == 3003
    assert out["ca_tax_table_2025"]["matched"] == out["ca_tax_table_2025"]["points"] == 3003
    json.dumps(out, default=str)


def test_fabricated_benchmark_evidence_rejected(kb):
    case = {"id": "x", "evidence": {"kind": "source", "source_id": "irs-f1040s8-2024",
                                    "quote": "Multiply line 4 by $3,000"}}
    kind, problem = check_evidence(case, kb)
    assert kind == "source" and "quote not found" in problem
    assert check_evidence({"id": "y"}, kb)[1] == "case has no evidence for its expected values"


def test_bench_command_fails_on_any_table_mismatch(monkeypatch, capsys):
    import irontax.bench
    from irontax import cli

    def fake(metrics_extra):
        metrics = {"cases_run": 1, "cases_passed": 1, "tax_table_accuracy": 1.0,
                   "evidence": {"source_proven_cases": 1, "hand_worked_cases": 0, "invalid_cases": []}, **metrics_extra}
        return lambda *a, **k: {"metrics": metrics, "cases": [{"id": "c", "ok": True}]}
    monkeypatch.setattr(irontax.bench, "run", fake({}))
    assert cli.main(["bench"]) == 0
    monkeypatch.setattr(irontax.bench, "run", fake({"eic_table_2026_accuracy": 0.9999}))
    assert cli.main(["bench"]) == 2
    assert "FAIL eic_table_2026_accuracy" in capsys.readouterr().out
