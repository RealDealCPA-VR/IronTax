import json
from pathlib import Path

from irontax.authority import AuthorityStore


def test_packaged_authorities_verify_against_snapshots(kb):
    assert kb.store.verify() == []


def test_verified_records_have_excerpts_and_sources(kb):
    for a in kb.store.authorities.values():
        if a.verified:
            assert a.excerpts and a.source_id in kb.store.sources


def test_errata_recorded_for_rev_proc_misprint(kb):
    a = kb.store.get("rp-2023-34-3.01-t3")
    assert a.errata and a.errata[0]["printed"] == "the excess over $191,150"


def _store(tmp_path, authorities, snapshot="The tax is 10% of the taxable income."):
    import hashlib
    (tmp_path / "sources").mkdir()
    (tmp_path / "authorities").mkdir()
    (tmp_path / "sources" / "s.txt").write_text(snapshot, encoding="utf-8")
    sha = hashlib.sha256(snapshot.encode()).hexdigest()
    (tmp_path / "sources" / "index.json").write_text(json.dumps([{
        "id": "s", "title": "t", "url": "u", "retrieved": "2026-01-01", "original_sha256": sha,
        "original_bytes": 1, "file": "s.txt", "text_sha256": sha}]), encoding="utf-8")
    (tmp_path / "authorities" / "a.json").write_text(json.dumps(authorities), encoding="utf-8")
    return AuthorityStore.load(tmp_path)


def test_fabricated_excerpt_is_rejected(tmp_path):
    store = _store(tmp_path, [{"id": "a", "citation": "c", "title": "t", "type": "statute",
                               "source_id": "s", "excerpts": ["The tax is 12%"], "verification": "verified"}])
    problems = store.verify()
    assert any("excerpt not found" in p for p in problems)


def test_tampered_snapshot_is_detected(tmp_path):
    store = _store(tmp_path, [])
    (tmp_path / "sources" / "s.txt").write_text("changed", encoding="utf-8")
    assert any("snapshot text changed" in p for p in store.verify())


def test_unverified_records_may_not_carry_excerpts(tmp_path):
    store = _store(tmp_path, [{"id": "a", "citation": "c", "title": "t", "type": "statute",
                               "url": "https://x", "excerpts": ["anything"], "verification": "unverified"}])
    assert any("must not carry excerpts" in p for p in store.verify())


def test_conflict_resolution_hierarchy_time_and_circuit(tmp_path):
    rows = [
        {"id": "stat", "citation": "IRC §1", "title": "", "type": "statute", "url": "u"},
        {"id": "pub", "citation": "Pub 17", "title": "", "type": "publication", "url": "u"},
        {"id": "rr1", "citation": "Rev. Rul. old", "title": "", "type": "revenue_ruling", "url": "u",
         "effective_from": "2010-01-01"},
        {"id": "rr2", "citation": "Rev. Rul. new", "title": "", "type": "revenue_ruling", "url": "u",
         "effective_from": "2020-01-01"},
        {"id": "ca9", "citation": "9th Cir.", "title": "", "type": "circuit_court", "url": "u", "circuit": "9"},
        {"id": "expired", "citation": "old reg", "title": "", "type": "regulation_final", "url": "u",
         "effective_to": "2017-12-31"},
        {"id": "ca", "citation": "Cal. R&TC", "title": "", "type": "statute", "url": "u", "jurisdiction": "US-CA"},
    ]
    store = _store(tmp_path, rows)
    r = store.resolve_conflict(["pub", "rr1", "stat"], 2024)
    assert r["controlling"] == "stat"
    r = store.resolve_conflict(["rr1", "rr2"], 2024)
    assert r["controlling"] == "rr2" and "earlier in time" in r["reasoning"][1]
    r = store.resolve_conflict(["ca9", "pub", "expired", "ca"], 2024, circuit="2")
    excluded = {e["id"] for e in r["excluded"]}
    assert excluded == {"ca9", "expired", "ca"} and r["controlling"] == "pub"
    assert any("no binding authority" in x for x in r["reasoning"])
