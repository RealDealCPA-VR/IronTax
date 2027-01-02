"""Comprehensive offline regression tests for US tax law watch, newlaw, sources, authority, courts, and research fixes."""
from __future__ import annotations

import dataclasses
import datetime as _dt
import email.message
import hashlib
import io
import json
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from irontax import courts, newlaw, research, sources, watch
from irontax.authority import AuthorityStore
from irontax.errors import AuthorityError, IronTaxError
from irontax.knowledge import KnowledgeBase
from irontax.llm import Assistant


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _fake_fetch(pages: dict[str, bytes]):
    def fetch(url: str) -> bytes:
        if url not in pages:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return pages[url]
    return fetch


def _extract_from(texts: dict[bytes, str]):
    return lambda data, suffix, mode: (texts[data], "test")


def _mini_store(tmp_path: Path, authorities: list[dict], snapshots: dict[str, str] | None = None,
                *, max_cache_size: int = 1024, source_overrides: dict[str, dict] | None = None) -> AuthorityStore:
    (tmp_path / "sources").mkdir(parents=True, exist_ok=True)
    (tmp_path / "authorities").mkdir(parents=True, exist_ok=True)
    snaps = snapshots or {"s": "The regulation is valid and the tax rate is 10% of taxable income."}
    index = []
    for sid, text in snaps.items():
        (tmp_path / "sources" / f"{sid}.txt").write_text(text, encoding="utf-8")
        digest = _sha(text.encode("utf-8"))
        row = {
            "id": sid, "title": f"Source {sid}", "url": f"https://www.irs.gov/{sid}.pdf",
            "retrieved": "2026-01-01", "original_sha256": digest, "original_bytes": len(text),
            "file": f"{sid}.txt", "text_sha256": digest,
        }
        if source_overrides and sid in source_overrides:
            row.update(source_overrides[sid])
        index.append(row)
    (tmp_path / "sources" / "index.json").write_text(json.dumps(index), encoding="utf-8")
    (tmp_path / "authorities" / "a.json").write_text(json.dumps(authorities), encoding="utf-8")
    store = AuthorityStore.load(tmp_path)
    store._max_cache_size = max_cache_size
    return store


# ---------------------------------------------------------------------------
# 1. .github/workflows/watch.yml
# ---------------------------------------------------------------------------

def test_watch_workflow_does_not_swallow_newlaw_exit_code():
    wf = Path(".github/workflows/watch.yml").read_text(encoding="utf-8")
    assert "|| [ $? -eq 2 ]" not in wf
    assert "|| true" not in wf
    assert "continue-on-error: true" not in wf
    assert "python -m irontax watch --report watch-report" in wf
    assert "python -m irontax newlaw --report watch-report" in wf
    assert "GITHUB_STEP_SUMMARY" in wf
    assert "actions/upload-artifact@v4" in wf
    assert "IRONTAX_NEWLAW_ALL_FEEDS" in wf
    assert "steps.watch.outcome == 'failure'" in wf


# ---------------------------------------------------------------------------
# 2. watch.py fixes
# ---------------------------------------------------------------------------

def test_watch_skips_unreferenced_superseded_drafts_eliminating_false_alarms(kb):
    # All 23 unreferenced -2026-draft sources whose final edition is already stored must be skipped.
    superseded = kb.store.sources["irs-f1120s-2026-draft"]
    superseded_month = kb.store.sources["irs-i8992-2026-draft"]
    active_draft = kb.store.sources["irs-f1120-2026-draft"]
    assert superseded.id not in {a.source_id for a in kb.store.authorities.values()}
    assert active_draft.id in {a.source_id for a in kb.store.authorities.values()}

    s1 = dataclasses.replace(superseded, original_sha256=_sha(b"d1"))
    s2 = dataclasses.replace(superseded_month, original_sha256=_sha(b"d2"))
    s3 = dataclasses.replace(active_draft, original_sha256=_sha(b"d3"))
    pages = {
        s1.url: b"d1",
        s2.url: b"d2",
        s3.url: b"d3",
        "https://www.irs.gov/pub/irs-pdf/f1120s.pdf": b"%PDF-1.7 f1120s",
        "https://www.irs.gov/pub/irs-pdf/i8992.pdf": b"%PDF-1.7 i8992",
        "https://www.irs.gov/pub/irs-pdf/f1120.pdf": b"%PDF-1.7 f1120",
    }
    texts = {
        b"%PDF-1.7 f1120s": "Form 1120-S 2026",
        b"%PDF-1.7 i8992": "2026 Instructions for Form 8992",
        b"%PDF-1.7 f1120": "Form 1120 U.S. Corporation Income Tax Return 2025",
    }
    rep = watch.watch(kb, fetch=_fake_fetch(pages), extract=_extract_from(texts), sources=[s1, s2, s3], probe=True)
    assert rep["skipped_drafts"] == 2
    assert [d["source"] for d in rep["drafts"]] == [active_draft.id]
    assert rep["finals_released"] == []


def test_watch_probe_next_year_checks_both_prior_and_current_irs_pdf(kb):
    # f1120s has 2024/2025 in irs-prior/ AND 2026 in irs-pdf/, so it must probe 2027 (not 2026!).
    s = kb.store.sources["irs-f1120s-2024"]
    same = dataclasses.replace(s, original_sha256=_sha(b"x"))
    y26 = "https://www.irs.gov/pub/irs-prior/f1120s--2026.pdf"
    y27 = "https://www.irs.gov/pub/irs-prior/f1120s--2027.pdf"

    # Only 2026 exists -> should NOT trigger newer_years because 2026 is already stored in irs-pdf/
    rep1 = watch.watch(kb, fetch=_fake_fetch({s.url: b"x", y26: b"%PDF-1.7"}), sources=[same], probe=True)
    assert rep1["newer_years"] == []

    # 2027 exists -> MUST report 2027
    rep2 = watch.watch(kb, fetch=_fake_fetch({s.url: b"x", y26: b"%PDF-1.7", y27: b"%PDF-1.7"}), sources=[same], probe=True)
    assert rep2["newer_years"] == [{"source": s.id, "year": 2027, "url": y27}]


def test_final_names_year_zero_false_positives_on_stored_2025_pdfs(kb):
    known_fp_2025 = [
        "ftb-540nr-2025",
        "irs-f2290-2025-07",
        "irs-i1040gi-2025-raw",
        "irs-i1120-2025",
        "irs-i1120s-2025",
        "irs-i2210-2025",
        "irs-i2210f-2025",
        "irs-i2290-2025-07",
        "irs-i3468-2025",
        "irs-p590a-2025",
    ]
    for sid in known_fp_2025:
        head = kb.store.source_text(sid)[:1000]
        assert watch.final_names_year(head, 2026) is False, f"false positive on {sid}"

    # Real 2026 finals (including 2-column publications) must return True.
    for sid in ("irs-f1040-2026", "irs-f1120s-2026", "irs-i6251-2026", "irs-p523-2026", "irs-p596-2026"):
        head = kb.store.source_text(sid)[:1000]
        assert watch.final_names_year(head, 2026) is True, f"false negative on {sid}"


def test_watch_mutable_url_collisions_do_not_cause_permanent_changed_failure(kb, tmp_path):
    old_6251 = dataclasses.replace(kb.store.sources["irs-i6251-2025"], original_sha256=_sha(b"old-2025"))
    new_6251 = dataclasses.replace(kb.store.sources["irs-i6251-2026"], original_sha256=_sha(b"cur-2026"))
    assert old_6251.url == new_6251.url

    # Live URL matches 2026 -> 0 changed, 1 unchanged, 1 mutable_url_warning for stale 2025 entry
    rep = watch.watch(kb, fetch=_fake_fetch({new_6251.url: b"cur-2026"}), sources=[old_6251, new_6251], probe=False)
    assert rep["changed"] == []
    assert rep["unchanged"] == 1
    assert rep["sources_checked"] == 1
    assert len(rep["mutable_url_warnings"]) == 1
    w = rep["mutable_url_warnings"][0]
    assert w["source"] == old_6251.id and w["superseded_by"] == new_6251.id
    assert "MUTABLE URL" in watch.render(rep)

    # Live URL changes from 2026 -> real 2026 change is caught, while 2025 remains a warning
    revised = b"%PDF-1.7 revised-2026"
    rep2 = watch.watch(
        kb,
        fetch=_fake_fetch({new_6251.url: revised}),
        extract=_extract_from({revised: kb.store.source_text("irs-i6251-2026")}),
        sources=[old_6251, new_6251],
        probe=False,
    )
    assert [c["source"] for c in rep2["changed"]] == [new_6251.id]
    assert [x["source"] for x in rep2["mutable_url_warnings"]] == [old_6251.id]
    _, mpath = watch.write_report(rep2, kb, tmp_path / "watch", [])
    assert "## Mutable URL warnings" in mpath.read_text(encoding="utf-8")


def test_watch_fetch_url_max_bytes_retry_backoff_and_rate_limit():
    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    # 1) Oversized response raises IronTaxError instead of hashing truncated bytes
    class _OversizeOpener:
        def open(self, req, timeout=None):
            assert "IronTaxWatch" in req.get_header("User-agent")
            return _Resp(b"x" * (sources.MAX_BYTES + 1))

    with pytest.raises(IronTaxError, match="exceeds"):
        watch.fetch_url("https://www.irs.gov/pub/irs-pdf/f1040.pdf",
                        opener=_OversizeOpener(), rate_limit=0, retries=0)

    # 2) Retries 429 (honoring Retry-After) and 503 with exponential backoff, then succeeds
    attempts = []
    sleeps = []

    class _FlakyOpener:
        def open(self, req, timeout=None):
            attempts.append(req.full_url)
            if len(attempts) == 1:
                hdrs = email.message.Message()
                hdrs["Retry-After"] = "2"
                raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", hdrs, None)
            if len(attempts) == 2:
                raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", None, None)
            return _Resp(b"%PDF-1.7 ok")

    got = watch.fetch_url("https://www.irs.gov/pub/irs-pdf/f1040.pdf",
                          opener=_FlakyOpener(), retries=3, backoff=0.5, rate_limit=0, sleep=sleeps.append)
    assert got == b"%PDF-1.7 ok"
    assert len(attempts) == 3
    assert sleeps == [2.0, 1.0]

    # 3) 404 fails fast without retrying
    n404 = []

    class _NotFoundOpener:
        def open(self, req, timeout=None):
            n404.append(1)
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", None, None)

    with pytest.raises(urllib.error.HTTPError):
        watch.fetch_url("https://www.irs.gov/pub/irs-pdf/missing.pdf",
                        opener=_NotFoundOpener(), retries=3, rate_limit=0, sleep=lambda _: None)
    assert len(n404) == 1

    # 4) Rate limiter spaces consecutive calls to the same host
    limiter = watch._HostRateLimiter()
    t = [100.0]
    waits = []
    limiter.wait("https://www.irs.gov/a", 0.5, clock=lambda: t[0], sleep=waits.append)
    t[0] = 100.1
    limiter.wait("https://www.irs.gov/b", 0.5, clock=lambda: t[0], sleep=waits.append)
    limiter.wait("https://www.govinfo.gov/c", 0.5, clock=lambda: t[0], sleep=waits.append)
    assert len(waits) == 1 and abs(waits[0] - 0.4) < 1e-6


def test_watch_affected_cases_scans_multiyear_expectations(kb):
    from irontax.bench import load_cases
    src = kb.store.sources["irs-f1040-2024"]
    fake_rep = {"changed": [{"source": src.id, "impact": sources.impact(src.id, kb)}]}
    cases = [
        {
            "id": "multiyear-expect-years",
            "expect": {"years": {"2024": {"values": {"agi": -68000}}, "2025": {"values": {"taxable_income": 16850}}}},
        },
        {
            "id": "multiyear-years-list",
            "years": [{"tax_year": 2024, "expect": {"values": {"agi": 10000}}}],
        },
        {
            "id": "unrelated",
            "expect": {"values": {"nonexistent_field_xyz": 1}},
        },
    ]
    affected = watch.affected_cases(fake_rep, kb, cases)
    assert affected[src.id] == ["multiyear-expect-years", "multiyear-years-list"]
    # Also verify against the real packaged multiyear benchmark case!
    real_cases = load_cases(Path("benchmarks/cases"))
    real_affected = watch.affected_cases(fake_rep, kb, real_cases)
    assert "multiyear-nol-carried-2024-to-2025" in real_affected[src.id]


# ---------------------------------------------------------------------------
# 3. newlaw.py fixes
# ---------------------------------------------------------------------------

def test_newlaw_january_lame_duck_checks_prior_congress_and_handles_404(kb):
    table_119_2nd = (
        '<pre>\n'
        '26    179       amended        119-88   201      <a href="/s">1</a>\n'
        '26    199A      nt             119-88   202      <a href="/s">2</a>\n'
        '</pre>'
    )
    table_120_1st = (
        '<pre>\n'
        '26    45AA      added          120-1    10       <a href="/s">1</a>\n'
        '</pre>'
    )
    url_119_2 = newlaw.CLASSIFICATION.format(congress=119, session="2nd")
    url_120_1 = newlaw.CLASSIFICATION.format(congress=120, session="1st")
    jan2 = _dt.date(2027, 1, 2)

    # Pre-convening: 120th 1st session 404s, 119th 2nd session returns Dec 2026 enactments cleanly!
    laws = newlaw.public_laws(_fake_fetch({url_119_2: table_119_2nd.encode()}), 2027, today=jan2)
    assert [x["id"] for x in laws] == ["Pub. L. 119-88"]
    assert laws[0]["sections"] == ["179"] and laws[0]["notes"] == ["199A"]

    # scan() maps BOTH sections AND notes ('nt' rows) to rules, with zero errors
    rep = newlaw.scan(
        kb,
        _fake_fetch({newlaw.IRB_INDEX: b"", url_119_2: table_119_2nd.encode()}),
        count=1,
        year=2027,
        today=jan2,
    )
    assert rep["errors"] == []
    (pl,) = rep["entries"]
    assert pl["id"] == "Pub. L. 119-88"
    assert "fed.ind.form_4562" in pl["rules"]
    assert any("qbi" in rid for rid in pl["rules"])  # matched via notes ('199A')!

    # Once 120th Congress convenes (e.g. Feb 2027), BOTH sessions are merged
    laws_both = newlaw.public_laws(
        _fake_fetch({url_119_2: table_119_2nd.encode(), url_120_1: table_120_1st.encode()}),
        2027,
        today=_dt.date(2027, 2, 15),
    )
    assert [x["id"] for x in laws_both] == ["Pub. L. 119-88", "Pub. L. 120-1"]


def test_newlaw_regex_rule_index_notes_and_relative_irb_links(kb):
    # SECTION: 2-letter suffix, lowercase suffix, hyphenated section
    secs = newlaw._sections("Amends section 45AA, section 199a(b), §1400Z-2, and Treas. Reg. §1.170A-14.")
    assert {"45AA", "199A", "1400Z-2", "170", "170A"} <= set(secs)

    # FORM: Schedules, CT-1, CT-1 X, FTB 540, 540NR, FinCEN 114, Pub. 936
    forms = newlaw._forms(
        "Update Schedule A, Schedule 1-A, Schedule 3-A, Schedule SE, Schedule 8812, "
        "Form CT-1, Form CT-1 X, Form FTB 540, Form 540NR, FinCEN 114, and Pub. 936."
    )
    for expected in (
        "Schedule A", "Schedule 1-A", "Schedule 3-A", "Schedule SE", "Schedule 8812",
        "Form CT-1", "Form CT-1 X", "Form FTB 540", "Form 540NR", "FinCEN 114", "Pub. 936",
    ):
        assert expected in forms, f"missing {expected} from {forms}"

    # Relative /irb/... links resolved against https://www.irs.gov
    rel_index = '<a href="/irb/2026-52_irb">2026-52</a>'
    bull_html = (
        "<p>These synopses are intended only as aids</p>"
        "<p>Notice 2026-99, page 10. Guidance on section 199a and Schedule 1-A.</p>"
        "<p>The IRS Mission</p>"
    )
    bs = newlaw.bulletins(
        _fake_fetch({
            newlaw.IRB_INDEX: rel_index.encode(),
            "https://www.irs.gov/irb/2026-52_irb": bull_html.encode(),
        }),
        count=1,
    )
    assert bs[0]["url"] == "https://www.irs.gov/irb/2026-52_irb"
    assert bs[0]["items"][0]["sections"] == ["199A"]
    assert bs[0]["items"][0]["forms"] == ["Schedule 1-A"]

    # _rule_index extracts IRC sections far above the legacy 31% baseline, and covers >=99% of rules
    idx = newlaw._rule_index(kb)
    with_sec = sum(1 for _, s, _ in idx if s)
    with_any = sum(1 for _, s, f in idx if s or f)
    assert with_sec / len(idx) > 0.50
    assert with_any == len(idx)


def test_newlaw_dynamic_federal_feeds_and_error_isolation(kb):
    fr_url = newlaw.FEDERAL_REGISTER_API.format(limit=20)
    fr_json = json.dumps({
        "results": [{
            "document_number": "2026-29001",
            "title": "T.D. 10025: Qualified Business Income Deduction Under Section 199A",
            "abstract": "Final regulations under 26 CFR 1.199A-3 updating Form 8995 reporting.",
            "html_url": "https://www.federalregister.gov/d/2026-29001",
            "publication_date": "2026-12-28",
        }]
    }).encode()

    rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>IR-2026-210: Interest rates remain unchanged for Q1 2027 (Rev. Rul. 2026-20)</title>
        <link>https://www.irs.gov/newsroom/ir-2026-210</link>
        <description>Underpayment interest rates under section 6621 for Form 2210.</description>
        <pubDate>Tue, 01 Dec 2026 12:00:00 GMT</pubDate>
      </item>
      <item>
        <title>IRS warns taxpayers about holiday phishing emails</title>
        <link>https://www.irs.gov/newsroom/phishing</link>
        <description>Watch out for fake emails claiming to be from the IRS.</description>
      </item>
      <item>
        <title>IR-2026-215: IRS releases tax inflation adjustments for 2027 (Rev. Proc. 2026-45)</title>
        <link>https://www.irs.gov/newsroom/ir-2026-215</link>
        <description>Standard deduction and section 1 tax brackets for Form 1040.</description>
      </item>
    </channel></rss>"""

    tc_json = json.dumps([{
        "docketNumber": "12345-24",
        "caseCaption": "Smith v. Commissioner",
        "documentTitle": "T.C. Opinion addressing section 170 conservation easement deduction",
        "filingDate": "2026-12-30",
        "docketEntryId": "abc-999",
    }]).encode()

    pages = {
        newlaw.IRB_INDEX: b"",
        newlaw.CLASSIFICATION.format(congress=119, session="2nd"): b"<pre></pre>",
        fr_url: fr_json,
        newlaw.IRS_NEWSROOM_RSS: rss_xml,
        newlaw.TAX_COURT_OPINIONS_URL: tc_json,
    }
    rep = newlaw.scan(kb, _fake_fetch(pages), year=2026, today=_dt.date(2026, 12, 31), include_extra_feeds=True)
    assert rep["errors"] == []
    by_kind = {e["kind"]: e for e in rep["entries"]}
    assert set(by_kind) == {"federal_register", "irs_newsroom", "tax_court"}
    assert by_kind["federal_register"]["id"] == "T.D. 10025"
    assert "199A" in by_kind["federal_register"]["sections"]
    assert by_kind["federal_register"]["rules"]

    news = [e for e in rep["entries"] if e["kind"] == "irs_newsroom"]
    assert len(news) == 2  # phishing alert filtered out!
    assert {n["topic"] for n in news} == {"interest_rates", "inflation_adjustments"}
    assert any("6621" in n["sections"] for n in news)

    assert by_kind["tax_court"]["id"] == "USTC 12345-24"
    assert "170" in by_kind["tax_court"]["sections"]

    # Error isolation: if Tax Court is blocked/403, Federal Register & Newsroom still succeed!
    pages_no_tc = {k: v for k, v in pages.items() if k != newlaw.TAX_COURT_OPINIONS_URL}
    rep2 = newlaw.scan(kb, _fake_fetch(pages_no_tc), year=2026, today=_dt.date(2026, 12, 31), include_extra_feeds=True)
    assert len(rep2["errors"]) == 1 and rep2["errors"][0]["feed"] == "tax_court"
    assert any(e["kind"] == "federal_register" for e in rep2["entries"])
    assert any(e["kind"] == "irs_newsroom" for e in rep2["entries"])


def test_newlaw_persistent_state_tracks_seen_and_recovers_long_outage(kb, tmp_path):
    state_file = tmp_path / "newlaw_state.json"
    # Pre-seed state as if server went offline after bulletin 2026-45 (7 weeks ago!)
    newlaw.save_state(state_file, {
        "version": 1,
        "updated": "2026-11-10",
        "last_bulletin": "2026-45",
        "seen": {"bulletin:Notice 2026-46": {"first_seen": "2026-11-15", "kind": "bulletin", "status": "reviewed"}},
    })
    nums = [f"2026-{n}" for n in range(45, 53)]  # 45..52 -> 7 newer bulletins (46..52) > default count=4!
    idx_html = "\n".join(f'<a href="/irb/{num}_irb">IRB {num}</a>' for num in nums)
    pages = {
        newlaw.IRB_INDEX: idx_html.encode(),
        newlaw.CLASSIFICATION.format(congress=119, session="2nd"): b"<pre></pre>",
    }
    for num in nums:
        wk = num.split("-")[1]
        pages[f"https://www.irs.gov/irb/{num}_irb"] = (
            f"<p>These synopses are intended only as aids</p>"
            f"<p>Notice 2026-{wk}, page 1. Update on section 179.</p>"
            f"<p>The IRS Mission</p>"
        ).encode()

    # First run after 7-week outage: must catch up ALL 7 bulletins 46..52 (not just 4!)
    rep1 = newlaw.scan(kb, _fake_fetch(pages), count=4, year=2026,
                       today=_dt.date(2026, 12, 31), state_path=state_file)
    got_bulletins = sorted({e["bulletin"] for e in rep1["entries"]})
    assert got_bulletins == [f"2026-{n}" for n in range(46, 53)]
    by_id = {e["id"]: e for e in rep1["entries"]}
    assert by_id["Notice 2026-46"]["seen"] is True and by_id["Notice 2026-46"]["review"] == "reviewed"
    assert by_id["Notice 2026-52"]["seen"] is False
    assert rep1["new_entries"] == 6 and rep1["seen_entries"] == 1

    # Second run: all items now marked seen=True, new_entries == 0
    rep2 = newlaw.scan(kb, _fake_fetch(pages), count=4, year=2026,
                       today=_dt.date(2026, 12, 31), state_path=state_file)
    assert rep2["new_entries"] == 0 and rep2["seen_entries"] == len(rep2["entries"])
    assert newlaw.load_state(state_file)["last_bulletin"] == "2026-52"


# ---------------------------------------------------------------------------
# 4. sources.py fixes
# ---------------------------------------------------------------------------

def test_sources_ssrf_url_validation_and_redirect_blocking(monkeypatch):
    # Official HTTPS hosts allowed (without needing live DNS)
    for ok in (
        "https://www.irs.gov/pub/irs-pdf/f1040.pdf",
        "https://www.govinfo.gov/content/pkg/USCODE-2024-title26/pdf/x.pdf",
        "https://uscode.house.gov/classification/tbl119pl_2nd.html",
        "https://www.federalregister.gov/api/v1/documents.json",
        "https://www.ecfr.gov/api/versioner/v1/full/2026-01-01/title-26.xml",
        "https://public-api.dawson.ustaxcourt.gov/public-api/1-20/abc/public-document-download-url",
        "https://www.supremecourt.gov/opinions/25pdf/test.pdf",
        "https://www.ftb.ca.gov/forms/2025/2025-540.pdf",
        "https://ota.ca.gov/wp-content/uploads/sites/54/2020/11/test.pdf",
        "https://www.ssa.gov/oact/cola/cbb.html",
        "https://home.treasury.gov/news/press-releases/test",
        "https://www.congress.gov/bill/119th-congress/house-bill/1",
    ):
        assert sources.validate_url(ok, resolve_dns=False) == ok

    # Forbidden schemes, untrusted hosts, credentials, IP literals, loopback/metadata IPs
    for bad in (
        "http://www.irs.gov/pub/irs-pdf/f1040.pdf",
        "file:///etc/passwd",
        "ftp://www.irs.gov/pub/f1040.pdf",
        "https://evil.example/f1040.pdf",
        "https://irs.gov.evil.example/f1040.pdf",
        "https://irs.gov@evil.example/f1040.pdf",
        "https://127.0.0.1/admin",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/admin",
        "https://localhost/admin",
        "https://10.0.0.5/internal",
    ):
        with pytest.raises(IronTaxError):
            sources.validate_url(bad, resolve_dns=False)

    # DNS rebinding check: allowlisted host resolving to private/loopback IP must be blocked
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda host, port, type=0: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))],
    )
    with pytest.raises(IronTaxError, match="forbidden non-public IP"):
        sources.validate_url("https://www.irs.gov/pub/irs-pdf/f1040.pdf", resolve_dns=True)

    # follow_link blocks SSRF / untrusted hosts by default, allows DAWSON S3
    monkeypatch.setattr(
        socket, "getaddrinfo",
        lambda host, port, type=0: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("52.216.10.1", 443))],
    )
    dawson = "https://public-api.dawson.ustaxcourt.gov/public-api/1-20/abc/public-document-download-url"
    with pytest.raises(IronTaxError):
        sources.follow_link(dawson, b'{"url": "https://169.254.169.254/meta"}', lambda u: b"bad")
    with pytest.raises(IronTaxError):
        sources.follow_link(dawson, b'{"url": "https://evil.example/doc.pdf"}', lambda u: b"bad")
    got = sources.follow_link(
        dawson,
        b'{"url": "https://dawson-public.s3.us-east-1.amazonaws.com/doc.pdf"}',
        lambda u: b"%PDF-ok",
    )
    assert got == b"%PDF-ok"

    # Safe redirect handler blocks 302 from irs.gov -> evil/metadata IP
    handler = sources._SafeRedirectHandler(allow_untrusted=False)
    req = urllib.request.Request("https://www.irs.gov/pub/irs-pdf/f1040.pdf")
    with pytest.raises(IronTaxError):
        handler.redirect_request(req, None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/")
    with pytest.raises(IronTaxError):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/phish.pdf")


def test_sources_local_max_bytes_cp1252_html_atomic_locking_and_impact(kb, tmp_path, monkeypatch):
    # 1) cp1252 / latin-1 HTML fallback
    cp1252_html = b"<html><body><p>IRC \xa7179 \x93deduction\x94</p></body></html>"
    assert "IRC §179 “deduction”" in sources.html_text(cp1252_html)
    latin1_html = b"<html><body><p>Section \x81 test</p></body></html>"
    assert "Section" in sources.html_text(latin1_html)

    # 2) Local file MAX_BYTES enforcement
    big = tmp_path / "big.txt"
    big.write_bytes(b"a" * 200)
    monkeypatch.setattr(sources, "MAX_BYTES", 100)
    with pytest.raises(IronTaxError, match="larger than"):
        sources._fetch(str(big))
    monkeypatch.undo()

    # 3) Concurrent add_source writes atomically with locking and refreshes in-memory kb.store
    mini = tmp_path / "mini_kb"
    for d in ("sources", "authorities", "rules", "planning", "policies", "issues", "coverage"):
        (mini / d).mkdir(parents=True)
    (mini / "sources" / "index.json").write_text("[]\n", encoding="utf-8")
    (mini / "policies" / "default.json").write_text('{"policies": []}\n', encoding="utf-8")
    kb_mini = KnowledgeBase.load(mini)

    errors = []

    def worker(i: int):
        try:
            p = tmp_path / f"doc-{i}.txt"
            p.write_text(f"Official document body number {i}\n", encoding="utf-8")
            sources.add_source(str(p), f"doc-{i}", f"Doc {i}", kb_mini, url=f"https://www.irs.gov/doc-{i}.txt")
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    idx = json.loads((mini / "sources" / "index.json").read_text(encoding="utf-8"))
    assert {r["id"] for r in idx} == {f"doc-{i}" for i in range(6)}
    assert not list((mini / "sources").glob("*.tmp"))
    assert "Official document body number 3" in kb_mini.store.source_text("doc-3")

    # 4) impact() includes policies (default.json) and benchmarks
    circ230_sid = kb.store.get("circ230-10-34").source_id
    imp_pol = sources.impact(circ230_sid, kb)
    assert "circ230-no-reasonable-basis" in imp_pol["policies"]
    assert "circ230-unreasonable-position" in imp_pol["policies"]
    assert "circ230-penalty-advice" in imp_pol["policies"]

    imp_bench = sources.impact("irs-i1120-2025", kb)
    assert isinstance(imp_bench["benchmarks"], list) and len(imp_bench["benchmarks"]) > 0
    imp_tt = sources.impact("irs-i1040tt-2024-raw", kb)
    assert "irs-2024-tax-table" in imp_tt["benchmarks"]


# ---------------------------------------------------------------------------
# 5. authority.py fixes
# ---------------------------------------------------------------------------

def test_authority_subsequent_history_higher_court_supersedes_lower_court(tmp_path):
    snap = "The regulation is invalid. The Supreme Court upholds the regulation. Ninth Circuit upholds it."
    rows = [
        {
            "id": "tc-2021", "citation": "TC 2021", "title": "TC", "type": "tax_court",
            "court": "U.S. Tax Court", "decided": "2021-05-01", "source_id": "s",
            "excerpts": ["The regulation is invalid."], "verification": "verified",
        },
        {
            "id": "scotus-2025", "citation": "SCOTUS 2025", "title": "SCOTUS", "type": "supreme_court",
            "court": "Supreme Court of the United States", "decided": "2025-06-15", "source_id": "s",
            "excerpts": ["The Supreme Court upholds the regulation."], "verification": "verified",
        },
        {
            "id": "reg1", "citation": "Treas. Reg. 1.999-1", "title": "Reg 1", "type": "regulation_final",
            "source_id": "s", "excerpts": ["The Supreme Court upholds the regulation."], "verification": "verified",
            "subsequent_history": [
                {"relation": "held_invalid", "by": "tc-2021", "excerpt": "The regulation is invalid."},
                {"relation": "upheld", "by": "scotus-2025", "excerpt": "The Supreme Court upholds the regulation."},
            ],
        },
        {
            "id": "ca9-2023", "citation": "9th Cir. 2023", "title": "CA9", "type": "circuit_court",
            "circuit": "9", "court": "9th Cir.", "decided": "2023-04-01", "source_id": "s",
            "excerpts": ["Ninth Circuit upholds it."], "verification": "verified",
        },
        {
            "id": "reg2", "citation": "Treas. Reg. 1.999-2", "title": "Reg 2", "type": "regulation_final",
            "source_id": "s", "excerpts": ["Ninth Circuit upholds it."], "verification": "verified",
            "subsequent_history": [
                {"relation": "held_invalid", "by": "tc-2021", "excerpt": "The regulation is invalid."},
                {"relation": "upheld", "by": "ca9-2023", "excerpt": "Ninth Circuit upholds it."},
            ],
        },
    ]
    store = _mini_store(tmp_path, rows, {"s": snap})
    assert store.verify() == []

    # Later SCOTUS upheld supersedes earlier TC held_invalid everywhere!
    r = store.resolve_conflict(["reg1", "tc-2021"], 2025)
    assert r["controlling"] == "reg1"
    assert not any(e["id"] == "reg1" for e in r["excluded"])
    assert any("superseding" in n for n in r["notes"])

    # Later 9th Cir upheld supersedes earlier TC held_invalid in 9th Cir, but NOT in 2nd Cir!
    r9 = store.resolve_conflict(["reg2", "tc-2021"], 2025, circuit="9")
    assert r9["controlling"] == "reg2"
    r2 = store.resolve_conflict(["reg2", "tc-2021"], 2025, circuit="2")
    assert r2["controlling"] == "tc-2021" and any(e["id"] == "reg2" for e in r2["excluded"])


def test_authority_resolve_conflict_unverified_place_and_state_jurisdiction(kb, tmp_path):
    snap = "Supreme Court holds that the deduction applies."
    rows = [
        {"id": "unverified-stat", "citation": "IRC §999", "title": "Unverified", "type": "statute",
         "url": "https://uscode.house.gov/", "verification": "unverified"},
        {"id": "verified-scotus", "citation": "500 U.S. 1", "title": "Verified SCOTUS", "type": "supreme_court",
         "court": "Supreme Court", "decided": "2024-01-01", "source_id": "s",
         "excerpts": [snap], "verification": "verified"},
    ]
    store = _mini_store(tmp_path, rows, {"s": snap})
    r = store.resolve_conflict(["unverified-stat", "verified-scotus"], 2024)
    assert r["controlling"] == "verified-scotus"
    assert any("unverified; yields to verified authority" in x for x in r["reasoning"])

    # Conflicting place and circuit raises AuthorityError instead of silently ignoring place
    with pytest.raises(AuthorityError, match="conflicting circuit"):
        kb.store.resolve_conflict(["irc-7482-b-1"], 2024, circuit="6", place="Florida")

    # State conflict with place="California" must NOT inject federal 28 U.S.C. 41 reasoning
    r_ca = kb.store.resolve_conflict(["ccr-18-30502-b", "ota-2020-ota-328p"], 2024,
                                     jurisdiction="US-CA", place="California")
    assert r_ca["controlling"] == "ccr-18-30502-b"
    assert r_ca["circuit"] is None
    assert not any("28 U.S.C. 41" in x or "Tax Court" in x for x in r_ca["reasoning"])


def test_authority_verify_rejects_inverted_dates_and_bad_sha256_and_cache_is_bounded(tmp_path):
    store = _mini_store(
        tmp_path,
        [{
            "id": "bad-dates", "citation": "IRC §1", "title": "Bad", "type": "statute",
            "source_id": "s", "excerpts": ["The regulation is valid"], "verification": "verified",
            "effective_from": "2026-01-01", "effective_to": "2024-12-31",
        }],
        source_overrides={"s": {"original_sha256": "not-a-valid-sha256"}},
    )
    problems = store.verify()
    assert any("invalid original_sha256 format" in p for p in problems)
    assert any("effective_from (2026-01-01) is after effective_to (2024-12-31)" in p for p in problems)

    # Thread safety and bounded LRU cap on AuthorityStore._text_cache
    snaps = {f"s{i}": f"Snapshot content {i}" for i in range(10)}
    bounded = _mini_store(tmp_path / "lru", [], snaps, max_cache_size=3)
    errs = []

    def reader(n: int):
        try:
            for k in range(20):
                sid = f"s{(n + k) % 10}"
                assert f"Snapshot content {(n + k) % 10}" == bounded.source_text(sid)
        except Exception as exc:
            errs.append(exc)

    ts = [threading.Thread(target=reader, args=(i,)) for i in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert errs == []
    assert len(bounded._text_cache) <= 3


# ---------------------------------------------------------------------------
# 6. courts.py fixes
# ---------------------------------------------------------------------------

def test_courts_territories_and_obsolete_canal_zone(kb):
    table = courts.circuit_table(kb.store)
    assert "district of the canal zone" not in table
    assert "northern mariana islands" in table
    assert courts.circuit_for("Northern Mariana Islands", kb.store) == "9"
    assert courts.circuit_for("MP", kb.store) == "9"
    assert courts.circuit_for("CNMI", kb.store) == "9"
    assert courts.circuit_for("American Samoa", kb.store) == "DC"
    assert courts.circuit_for("AS", kb.store) == "DC"
    with pytest.raises(AuthorityError):
        courts.circuit_for("District of the Canal Zone", kb.store)


# ---------------------------------------------------------------------------
# 7. research.py fixes
# ---------------------------------------------------------------------------

def test_research_blocks_trivial_quote_bypass_supports_filters_and_caches(kb, tmp_path):
    class _Hallucinating:
        name, remote = "hallucinator", False

        def __init__(self, quote):
            self.quote = quote

        def complete_json(self, system, prompt, schema):
            return {
                "answer": "You can legally deduct 100% of personal vacations and yachts [1].",
                "citations": [{"passage": 1, "quote": self.quote}],
            }

    q = "deduction for dividends paid on preferred stock of public utilities"
    for trivial in ("the", "of the and", "tax", "a deduction"):
        rep = research.research(kb, q, Assistant(_Hallucinating(trivial), home=tmp_path), top=3)
        assert rep["answer"] is None
        assert rep["citations"] == []
        assert rep["status"].startswith("passages only")
        assert rep["rejected"]

    # Filters: jurisdiction & tax_year
    ca_hits = research.search(kb, "California standard deduction", top=5, tax_year=2025, jurisdiction="US-CA")
    assert ca_hits and all(h["source"].startswith("ftb-") for h in ca_hits)

    fed_2026 = research.search(kb, "standard deduction married filing jointly", top=5, tax_year=2026, jurisdiction="US")
    assert fed_2026 and all(not h["source"].startswith("ftb-") for h in fed_2026)

    # Cached warm queries are fast (<0.5s)
    t0 = time.perf_counter()
    research.search(kb, "alternative minimum tax exemption", top=5, tax_year=2026, jurisdiction="US")
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.5


# ---------------------------------------------------------------------------
# 8. index.json duplicate removal
# ---------------------------------------------------------------------------

def test_duplicate_unreferenced_i8995a_draft_removed_cleanly(kb):
    assert "irs-i8995a-2026-draft" not in kb.store.sources
    assert "irs-i8995a-2026" in kb.store.sources
    assert kb.store.verify() == []
    assert sources.check(kb) == []
