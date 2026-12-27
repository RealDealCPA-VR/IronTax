import dataclasses
import hashlib
import json
import urllib.error

import pytest

from irontax import watch
from irontax.cli import main


def _src(kb, sid):
    return kb.store.sources[sid]


def _fake(pages: dict):
    """A fetch that serves ``pages`` (url -> bytes) and raises a 404 for anything else."""
    def fetch(url):
        if url not in pages:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return pages[url]
    return fetch


def _extract_from(texts: dict):
    """An extractor that maps document bytes to the given text (no pdftotext needed)."""
    return lambda data, suffix, mode: (texts[data], "test")


def _stored_text(kb, s):
    return (kb.store.source_dir / s.file).read_text(encoding="utf-8")


def test_unchanged_changed_and_unreachable(kb):
    a, b, c = (_src(kb, i) for i in ("irs-f1120-2025", "irs-i1120-2025", "irs-f8995-2025"))
    same = b"same bytes"
    a = dataclasses.replace(a, original_sha256=hashlib.sha256(same).hexdigest())
    new = b"%PDF-1.7 new"
    text = _stored_text(kb, b).replace("allows public utilities a deduction of 40%", "allows a deduction")
    rep = watch.watch(kb, fetch=_fake({a.url: same, b.url: new}), extract=_extract_from({new: text}),
                      sources=[a, b, c], probe=False)
    assert rep["sources_checked"] == 3 and rep["unchanged"] == 1
    (ch,) = rep["changed"]
    assert ch["source"] == b.id and ch["new_sha256"] == hashlib.sha256(new).hexdigest()
    assert "i1120-2025" in ch["impact"]["authorities"] and "fed.corp.special_deductions" in ch["impact"]["rules"]
    assert [x["authority"] for x in ch["broken_excerpts"]] == ["i1120-2025"] and not ch.get("placeholder_filled")
    (un,) = rep["unreachable"]
    assert un["source"] == c.id and "404" in un["error"]


def test_a_pdf_replaced_by_a_page_is_a_placeholder(kb):
    s = _src(kb, "irs-f1120-2025")
    rep = watch.watch(kb, fetch=_fake({s.url: b"<html>Page not found</html>"}), sources=[s], probe=False)
    assert [p["source"] for p in rep["placeholder"]] == [s.id] and not rep["changed"]


def test_a_placeholder_snapshot_that_now_holds_the_document(kb, tmp_path):
    s = _src(kb, "irs-f1120-2025")
    short = dataclasses.replace(s, file="short.txt")
    rep = watch.watch(kb, fetch=_fake({s.url: b"%PDF-1.7 doc"}), extract=_extract_from({b"%PDF-1.7 doc": "x" * 5000}),
                      sources=[short], probe=False)
    (ch,) = rep["changed"]
    assert ch["placeholder_filled"] is True        # no stored text (or very little) and now a full document


def test_a_draft_is_checked_against_its_final_release(kb):
    d = _src(kb, "irs-f1120-2026-draft")
    final = "https://www.irs.gov/pub/irs-pdf/f1120.pdf"
    same = dataclasses.replace(d, original_sha256=hashlib.sha256(b"draft").hexdigest())
    for head, released in (("Form 1120 U.S. Corporation Income Tax Return 2025", False),
                           ("Form 1120 U.S. Corporation Income Tax Return 2026", True)):
        rep = watch.watch(kb, fetch=_fake({d.url: b"draft", final: b"%PDF-1.7 final"}),
                          extract=_extract_from({b"%PDF-1.7 final": head}), sources=[same])
        (dr,) = rep["drafts"]
        assert (dr["final_url"], dr["year"], dr["final_names_year"]) == (final, 2026, released)
        assert bool(rep["finals_released"]) is released and rep["unchanged"] == 1


def test_a_newer_year_of_a_prior_year_document(kb):
    s = _src(kb, "irs-f1120-2024")
    assert s.url == "https://www.irs.gov/pub/irs-prior/f1120--2024.pdf"
    same = dataclasses.replace(s, original_sha256=hashlib.sha256(b"x").hexdigest())
    # The 2025 edition is stored too (irs-f1120-2025), so the probe asks for 2026, not 2025.
    y25, y26 = s.url.replace("--2024", "--2025"), s.url.replace("--2024", "--2026")
    rep = watch.watch(kb, fetch=_fake({s.url: b"x", y25: b"%PDF-1.7", y26: b"%PDF-1.7"}), sources=[same])
    assert rep["newer_years"] == [{"source": s.id, "year": 2026, "url": y26}]
    rep = watch.watch(kb, fetch=_fake({s.url: b"x", y25: b"%PDF-1.7", y26: b"<html>"}), sources=[same])
    assert rep["newer_years"] == []


def test_only_names_stored_sources(kb):
    with pytest.raises(ValueError, match="no-such"):
        watch.watch(kb, fetch=_fake({}), only=["no-such"])


def test_watch_changes_nothing_on_disk(kb, monkeypatch, capsys):
    before = {p: p.read_bytes() for p in kb.store.source_dir.glob("*.json")}
    s = _src(kb, "irs-f1120-2025")
    monkeypatch.setattr(watch, "fetch_url", _fake({s.url: b"<html>gone</html>"}))
    assert main(["watch", "--only", s.id, "--no-probe"]) == 2
    out = capsys.readouterr().out
    assert f"PLACEHOLDER {s.id}" in out and "Nothing in knowledge/ was changed" in out
    assert "0 drafts checked, 0 final releases, 0 newer years" in out
    assert main(["watch", "--only", s.id, "--no-probe", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["placeholder"][0]["source"] == s.id
    assert {p: p.read_bytes() for p in kb.store.source_dir.glob("*.json")} == before



def test_report_files_name_the_affected_benchmark_cases(kb, tmp_path):
    b = _src(kb, "irs-i1120-2025")
    new = b"%PDF-1.7 new"
    rep = watch.watch(kb, fetch=_fake({b.url: new}), extract=_extract_from({new: _stored_text(kb, b)}),
                      sources=[b], probe=False)
    cases = [{"id": "uses-line-29b", "expect": {"values": {"corp_line29b": 1}}},
             {"id": "quotes-it", "evidence": {"kind": "source", "source_id": b.id}, "expect": {"values": {}}},
             {"id": "unrelated", "expect": {"values": {"total_income": 1}}}]
    j, m = watch.write_report(rep, kb, tmp_path / "watch", cases)
    data = json.loads(j.read_text(encoding="utf-8"))
    assert j.name == f"{rep['date']}.json" and data["affected_benchmark_cases"] == {b.id: ["quotes-it", "uses-line-29b"]}
    md = m.read_text(encoding="utf-8")
    assert "## Changed sources" in md and "fed.corp.special_deductions" in md and "quotes-it, uses-line-29b" in md


def test_cli_report_option(kb, monkeypatch, tmp_path, capsys):
    s = _src(kb, "irs-f1120-2025")
    monkeypatch.setattr(watch, "fetch_url", _fake({s.url: b"<html>gone</html>"}))
    assert main(["watch", "--only", s.id, "--no-probe", "--report", str(tmp_path)]) == 2
    (md,) = tmp_path.glob("*.md")
    assert "## Placeholders" in md.read_text(encoding="utf-8") and str(md) in capsys.readouterr().err
