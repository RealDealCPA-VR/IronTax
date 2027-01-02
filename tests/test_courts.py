"""Judicial decisions with subsequent history, circuits, and the Golsen rule (TODO 1.9, 1.10).

The conservation-easement proceeds regulation, Treas. Reg. 1.170A-14(g)(6)(ii), is the worked example. Expected
outcomes come from the opinions themselves: the Tax Court upheld it (Oakbrook, 154 T.C. 180); the Eleventh Circuit
held it invalid (Hewitt); the Sixth Circuit affirmed Oakbrook; and in Valley Park Ranch (162 T.C. No. 6), a case
appealable to the Tenth Circuit, the Tax Court said it was bound by neither circuit, held the regulation invalid
and stopped following Oakbrook. Under Golsen the Tax Court follows the circuit to which a case is appealable.
"""
import json

import pytest

from irontax.authority import AuthorityStore
from irontax.courts import circuit_for, circuit_table
from irontax.errors import AuthorityError, IronTaxError
from irontax.sources import _extract, follow_link

POINT = ["reg-1.170A-14-g-6-ii", "case-oakbrook-tc-2020", "case-hewitt-ca11-2021", "case-oakbrook-ca6-2022",
         "case-valley-park-ranch-2024"]


def test_circuits_from_28_usc_41(kb):
    table = circuit_table(kb.store)
    assert len(table) >= 50 + 1 + 3                     # states, D.C. and territories
    assert [circuit_for(p, kb.store) for p in ("Florida", "TN", "colorado", "Puerto Rico", "Guam", "DC", "Texas")] == \
        ["11", "6", "10", "1", "9", "DC", "5"]
    with pytest.raises(AuthorityError, match="28 U.S.C. 41"):
        circuit_for("Atlantis", kb.store)


def test_case_records_carry_court_status_and_history(kb):
    a = kb.store.get("case-oakbrook-tc-2020").to_dict()
    assert a["court"] == "United States Tax Court" and a["precedential"] is True and a["decided"] == "2020-05-12"
    assert [h["relation"] for h in a["subsequent_history"]] == ["affirmed", "overruled"]
    assert kb.store.get("irc-7482-b-1").to_dict()["precedential"] is None


def test_eleventh_circuit_follows_hewitt(kb):
    r = kb.store.resolve_conflict(POINT, 2024, place="Florida")
    assert r["circuit"] == "11" and r["controlling"] == "case-hewitt-ca11-2021"
    why = {e["id"]: e["reason"] for e in r["excluded"]}
    assert "Eleventh Circuit" in why["reg-1.170A-14-g-6-ii"] and "held invalid" in why["reg-1.170A-14-g-6-ii"]
    assert "Sixth Circuit does not bind" in why["case-oakbrook-ca6-2022"]
    assert "overruled (in part)" in why["case-oakbrook-tc-2020"]
    assert any("Golsen" in x for x in r["reasoning"])


def test_sixth_circuit_keeps_the_regulation(kb):
    # Golsen: in the Sixth Circuit the Tax Court follows Oakbrook II, so its own later contrary view does not apply.
    r = kb.store.resolve_conflict(POINT, 2024, circuit="6")
    assert r["controlling"] == "reg-1.170A-14-g-6-ii"
    assert {e["id"] for e in r["excluded"]} == {"case-hewitt-ca11-2021"}
    assert any("Golsen" in n for n in r["notes"])


def test_a_circuit_that_has_not_ruled(kb):
    # Valley Park Ranch was appealable to the Tenth Circuit, which had not ruled: the Tax Court's own holding controls.
    r = kb.store.resolve_conflict(POINT, 2024, place="CO")
    assert r["circuit"] == "10" and r["controlling"] == "case-valley-park-ranch-2024"
    assert {e["id"] for e in r["excluded"]} == {"reg-1.170A-14-g-6-ii", "case-oakbrook-tc-2020",
                                                "case-hewitt-ca11-2021", "case-oakbrook-ca6-2022"}


def test_unknown_circuit_sets_circuit_decisions_aside(kb):
    r = kb.store.resolve_conflict(POINT, 2024)
    assert r["circuit"] is None and r["controlling"] == "case-valley-park-ranch-2024"
    assert any("circuit is not known" in e["reason"] for e in r["excluded"])
    assert any("can differ by circuit" in x for x in r["reasoning"])


def _store(tmp_path, rows, text):
    import hashlib
    (tmp_path / "sources").mkdir()
    (tmp_path / "authorities").mkdir()
    (tmp_path / "sources" / "s.txt").write_text(text, encoding="utf-8")
    sha = hashlib.sha256(text.encode()).hexdigest()
    (tmp_path / "sources" / "index.json").write_text(json.dumps([{
        "id": "s", "title": "t", "url": "u", "retrieved": "2026-01-01", "original_sha256": sha, "original_bytes": 1,
        "file": "s.txt", "text_sha256": sha}]), encoding="utf-8")
    (tmp_path / "authorities" / "a.json").write_text(json.dumps(rows), encoding="utf-8")
    return AuthorityStore.load(tmp_path)


def test_history_must_quote_the_later_decision(tmp_path):
    later = {"id": "b", "citation": "B", "title": "", "type": "tax_court", "court": "T", "decided": "2024-01-01",
             "source_id": "s", "excerpts": ["We overrule A."], "verification": "verified"}
    earlier = {"id": "a", "citation": "A", "title": "", "type": "tax_court", "court": "T", "decided": "2020-01-01",
               "url": "u", "subsequent_history": [{"relation": "overruled", "by": "b", "excerpt": "We reverse A."}]}
    store = _store(tmp_path, [later, earlier], "We overrule A.")
    assert any("excerpt not found" in p for p in store.verify())
    earlier["subsequent_history"][0]["excerpt"] = "We overrule A."
    earlier["subsequent_history"][0]["relation"] = "frowned_upon"
    (tmp_path / "authorities" / "a.json").write_text(json.dumps([later, earlier]), encoding="utf-8")
    assert any("relation must be one of" in p for p in AuthorityStore.load(tmp_path).verify())
    nocourt = {"id": "c", "citation": "C", "title": "", "type": "circuit_court", "circuit": "12", "url": "u"}
    (tmp_path / "authorities" / "a.json").write_text(json.dumps([later, nocourt]), encoding="utf-8")
    problems = AuthorityStore.load(tmp_path).verify()
    assert any("court and decision date" in p for p in problems) and any("circuit must be one of" in p for p in problems)


def test_html_sources_and_tax_court_download_links():
    page = b"<!DOCTYPE html><html><head><style>x{}</style><script>var a;</script></head><body><table><tr><td>Ninth" \
           b"</td><td>Alaska, Guam &amp; Hawaii.</td></tr></table></body></html>"
    text, how = _extract(page, ".htm")
    assert text.split("\n")[:2] == ["Ninth", "Alaska, Guam & Hawaii."] and "var a" not in text and "HTML" in how
    url = "https://public-api.dawson.ustaxcourt.gov/public-api/1-20/abc/public-document-download-url"
    got = follow_link(url, b'{"url": "https://s3.example/doc"}', lambda u: b"%PDF-" + u.encode(), allow_untrusted=True)
    assert got == b"%PDF-https://s3.example/doc"
    assert follow_link("https://www.irs.gov/x.pdf", b"%PDF-1", None) == b"%PDF-1"
    with pytest.raises(IronTaxError, match="download link"):
        follow_link(url, b"<html>", None)


def test_cli_state_option(capsys):
    from irontax.cli import main
    assert main(["authorities", "conflict", *POINT, "--state", "AL"]) == 0
    out = capsys.readouterr().out
    assert "Eleventh Circuit" in out and "excluded reg-1.170A-14-g-6-ii" in out
