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
    assert out["tax_table_2025"]["matched"] == out["tax_table_2025"]["points"] == 8248
    assert out["eic_table_2025"]["matched"] == out["eic_table_2025"]["points"] == 10998
    assert out["tax_table_2026"]["matched"] == out["tax_table_2026"]["points"] == 8248
    assert out["eic_table_2026"]["matched"] == out["eic_table_2026"]["points"] == 11256
    json.dumps(out, default=str)


def test_fabricated_benchmark_evidence_rejected(kb):
    case = {"id": "x", "evidence": {"kind": "source", "source_id": "irs-f1040s8-2024",
                                    "quote": "Multiply line 4 by $3,000"}}
    kind, problem = check_evidence(case, kb)
    assert kind == "source" and "quote not found" in problem
    assert check_evidence({"id": "y"}, kb)[1] == "case has no evidence for its expected values"
