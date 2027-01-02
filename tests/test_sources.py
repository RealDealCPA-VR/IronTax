import functools
import http.server
import json
import shutil
import threading

import pytest

from irontax import sources
from irontax.errors import IronTaxError
from irontax.knowledge import KnowledgeBase


@pytest.fixture()
def kb_copy(kb, tmp_path):
    root = tmp_path / "knowledge"
    shutil.copytree(kb.root, root)
    return KnowledgeBase.load(root)


def _minimal_pdf(text: str) -> bytes:
    """A one-page PDF with one line of text, built with a correct xref table."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def test_add_text_source_and_refuse_duplicates(kb_copy, tmp_path):
    f = tmp_path / "doc.txt"
    f.write_bytes(b"Line one\r\nLine two\r\n")
    rep = sources.add_source(str(f), "test-doc", "Test document", kb_copy, url="https://www.irs.gov/x.txt")
    assert rep["status"] == "added"
    kb2 = KnowledgeBase.load(kb_copy.root)
    assert kb2.store.source_text("test-doc") == "Line one\nLine two\n"
    assert kb2.store.verify() == []
    with pytest.raises(IronTaxError, match="exists"):
        sources.add_source(str(f), "test-doc", "Test document", kb2, url="https://www.irs.gov/x.txt")
    assert sources.add_source(str(f), "test-doc", "Test document", kb2, replace=True)["status"] == "unchanged"
    with pytest.raises(IronTaxError, match="official URL"):
        sources.add_source(str(f), "other-doc", "Other", kb2)
    with pytest.raises(IronTaxError, match="invalid source id"):
        sources.add_source(str(f), "../x", "Other", kb2, url="https://x")


def _pdf_extractor_available() -> bool:
    import importlib.util
    import shutil
    return bool(shutil.which("pdftotext")) or importlib.util.find_spec("pypdf") is not None


@pytest.mark.skipif(not _pdf_extractor_available(), reason="needs poppler's pdftotext or pip install 'irontax[pdf]'")
def test_pdf_source_is_extracted(kb_copy, tmp_path):
    f = tmp_path / "doc.pdf"
    f.write_bytes(_minimal_pdf("Standard deduction 14,600"))
    sources.add_source(str(f), "test-pdf", "Test PDF", kb_copy, url="https://www.irs.gov/x.pdf")
    kb2 = KnowledgeBase.load(kb_copy.root)
    assert "Standard deduction 14,600" in kb2.store.source_text("test-pdf")
    assert kb2.store.sources["test-pdf"].original_sha256 == __import__("hashlib").sha256(f.read_bytes()).hexdigest()


@pytest.mark.skipif(not _pdf_extractor_available(), reason="needs poppler's pdftotext or pip install 'irontax[pdf]'")
def test_pdf_padded_with_nul_bytes_is_extracted(kb_copy, tmp_path):
    f = tmp_path / "doc.pdf"
    f.write_bytes(_minimal_pdf("Penalty rate .05028767") + b"\0" * 4096)     # as the FTB serves its 2024 FTB 5805
    sources.add_source(str(f), "test-padded", "Padded PDF", kb_copy, url="https://www.ftb.ca.gov/x.pdf")
    kb2 = KnowledgeBase.load(kb_copy.root)
    assert "Penalty rate .05028767" in kb2.store.source_text("test-padded")
    s = kb2.store.sources["test-padded"]
    assert s.original_sha256 == __import__("hashlib").sha256(f.read_bytes()).hexdigest()
    assert "4096 NUL bytes after the final %%EOF dropped" in s.extracted_with


def test_pdf_without_an_extractor_is_refused(kb_copy, tmp_path, monkeypatch):
    import builtins
    real_import = builtins.__import__

    def no_pypdf(name, *a, **k):
        if name == "pypdf":
            raise ImportError(name)
        return real_import(name, *a, **k)
    monkeypatch.setattr(sources.shutil, "which", lambda _: None)
    monkeypatch.setattr(builtins, "__import__", no_pypdf)
    f = tmp_path / "doc.pdf"
    f.write_bytes(_minimal_pdf("Standard deduction 14,600"))
    with pytest.raises(IronTaxError, match="pdftotext on PATH or pip install"):
        sources.add_source(str(f), "test-pdf", "Test PDF", kb_copy, url="https://www.irs.gov/x.pdf")
    with pytest.raises(IronTaxError, match="needs poppler's pdftotext"):
        sources.add_source(str(f), "test-pdf", "Test PDF", kb_copy, url="https://www.irs.gov/x.pdf", mode="raw")


def test_replacing_a_source_reports_impact_and_keeps_history(kb_copy, tmp_path):
    f = tmp_path / "new.txt"
    f.write_text("A revised Schedule SE that no longer contains the old wording.\n", encoding="utf-8")
    rep = sources.add_source(str(f), "irs-f1040sse-2024", "Schedule SE (revised)", kb_copy, replace=True)
    assert rep["status"] == "replaced"
    imp = rep["impact"]
    assert imp["authorities"] == ["f1040sse-2024", "f1040sse-2024-k1"] and imp["rules"] == ["fed.ind.se_tax"]
    assert imp["broken_excerpts"] and imp["broken_excerpts"][0]["authority"] == "f1040sse-2024"
    kb2 = KnowledgeBase.load(kb_copy.root)
    s = kb2.store.sources["irs-f1040sse-2024"]
    assert len(s.history) == 1 and (kb2.store.source_dir / s.history[0]["file"]).exists()
    assert any("excerpt not found" in p for p in kb2.store.verify())  # verification now fails loudly


def test_check_finds_changed_snapshots(kb_copy):
    assert sources.check(kb_copy) == []
    path = kb_copy.store.source_dir / kb_copy.store.sources["irs-f1040s8-2024"].file
    path.write_text(path.read_text(encoding="utf-8") + "\nedited by hand\n", encoding="utf-8")
    changed = sources.check(kb_copy)
    assert [c["source"] for c in changed] == ["irs-f1040s8-2024"]
    assert "fed.ind.child_tax_credit" in changed[0]["impact"]["rules"]
    assert "decline-actc" in changed[0]["impact"]["planning_actions"]


def test_add_from_url(kb_copy, tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "notice.txt").write_text("Notice text\n", encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path / "web"))
    handler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/notice.txt"
        sources.add_source(url, "test-url", "Notice", kb_copy, allow_untrusted=True)
    finally:
        srv.shutdown()
        srv.server_close()
    idx = json.loads((kb_copy.store.source_dir / "index.json").read_text(encoding="utf-8"))
    row = next(r for r in idx if r["id"] == "test-url")
    assert row["url"] == url and (kb_copy.store.source_dir / "test-url.txt").read_text(encoding="utf-8") == "Notice text\n"
