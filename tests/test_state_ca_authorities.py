"""California authority records and the state hierarchy (TODO 1.11)."""
import hashlib
import json

from irontax.authority import AUTHORITY_TYPES, STATE_TYPES, AuthorityStore


def _store(tmp_path, authorities, snapshot="The tax is 10% of the taxable income."):
    (tmp_path / "sources").mkdir()
    (tmp_path / "authorities").mkdir()
    (tmp_path / "sources" / "s.txt").write_text(snapshot, encoding="utf-8")
    sha = hashlib.sha256(snapshot.encode()).hexdigest()
    (tmp_path / "sources" / "index.json").write_text(json.dumps([{
        "id": "s", "title": "t", "url": "u", "retrieved": "2026-01-01", "original_sha256": "x",
        "original_bytes": 1, "file": "s.txt", "text_sha256": sha}]), encoding="utf-8")
    (tmp_path / "authorities" / "a.json").write_text(json.dumps(authorities), encoding="utf-8")
    return AuthorityStore.load(tmp_path)


def test_california_records_verify_and_belong_to_us_ca(kb):
    ca = [a for a in kb.store.authorities.values() if a.jurisdiction == "US-CA"]
    assert {a.type for a in ca} >= {"ftb_publication", "ca_regulation", "ftb_legal_ruling", "ota_precedential"}
    assert all(a.verified for a in ca) and kb.store.verify() == []


def test_california_ranks_follow_the_federal_equivalents_the_ftb_and_ota_name():
    ca = STATE_TYPES["US-CA"]
    assert ca["ftb_legal_ruling"] == AUTHORITY_TYPES["revenue_ruling"]       # "equivalent to an IRS Revenue Ruling"
    assert ca["ftb_notice"] == AUTHORITY_TYPES["notice"]                     # Revenue Procedure or Notice: the lower
    assert ca["ota_precedential"] == AUTHORITY_TYPES["tax_court"]
    assert ca["ota_nonprecedential"][1] is False and ca["ca_regulation"][0] > ca["ota_precedential"][0]


def test_california_conflict_uses_the_state_hierarchy_and_excludes_federal(kb):
    ids = ["ftb-legal-rulings", "ftb-lr-2022-01", "ota-2020-ota-328p", "ccr-18-30502-b", "irc-4501-a"]
    r = kb.store.resolve_conflict(ids, 2024, jurisdiction="US-CA")
    assert r["ranking"] == ["ccr-18-30502-b", "ota-2020-ota-328p", "ftb-lr-2022-01", "ftb-legal-rulings"]
    assert {e["id"] for e in r["excluded"]} == {"irc-4501-a"}
    r = kb.store.resolve_conflict(ids, 2024)
    assert r["controlling"] == "irc-4501-a" and len(r["excluded"]) == 4


def test_a_state_type_outside_its_state_is_rejected(tmp_path):
    store = _store(tmp_path, [{"id": "a", "citation": "c", "title": "t", "type": "ftb_legal_ruling", "url": "u"}])
    assert any("belongs to jurisdiction US-CA" in p for p in store.verify())


def test_a_later_precedential_ota_opinion_takes_out_what_it_overrules(tmp_path):
    snapshot = "The tax is 10% of the taxable income. We overrule the earlier opinion."
    rows = [{"id": "boe", "citation": "BOE op.", "title": "", "type": "boe_precedential", "jurisdiction": "US-CA",
             "court": "Board of Equalization", "decided": "2010-01-01", "url": "u",
             "subsequent_history": [{"relation": "overruled", "by": "ota", "excerpt": "We overrule the earlier opinion."}]},
            {"id": "ota", "citation": "OTA op.", "title": "", "type": "ota_precedential", "jurisdiction": "US-CA",
             "court": "Office of Tax Appeals", "decided": "2021-01-01", "source_id": "s",
             "excerpts": ["The tax is 10% of the taxable income."], "verification": "verified"}]
    store = _store(tmp_path, rows, snapshot)
    assert store.verify() == []
    r = store.resolve_conflict(["boe", "ota"], 2024, jurisdiction="US-CA")
    assert r["controlling"] == "ota" and r["excluded"][0]["id"] == "boe"
