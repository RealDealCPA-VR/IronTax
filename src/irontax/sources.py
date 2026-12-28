"""Source snapshots: adding official documents, and tracing what a changed document affects.

``add_source`` stores a document's text in ``knowledge/sources/`` with the SHA-256 of the
original bytes and of the text, and records it in ``index.json``. A local file (PDF or text) or a
URL can be given. Replacing a source keeps the earlier snapshot under ``sources/history/`` and
returns an impact report.

``impact(source_id)`` lists every authority quoting the source, every rule and planning action
citing those authorities, and every knowledge asset that relied on them; ``check()`` finds
sources whose stored text no longer matches its recorded hash.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
from html.parser import HTMLParser
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

from .authority import normalize
from .errors import IronTaxError
from .knowledge import KnowledgeBase

_ID = re.compile(r"^[a-z0-9][a-z0-9.-]{1,79}$")
MAX_BYTES = 50_000_000


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


MODES = {"layout": ["-layout"], "flow": [], "raw": ["-raw"]}


class _HTMLText(HTMLParser):
    BLOCKS = {"address", "article", "blockquote", "br", "dd", "div", "dl", "dt", "h1", "h2", "h3", "h4", "h5", "h6",
              "hr", "li", "ol", "p", "pre", "section", "table", "td", "th", "title", "tr", "ul"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_text(data: bytes) -> str:
    """Readable text of an HTML page: script and style dropped, block tags as line breaks, entities decoded."""
    try:
        page = data.decode("utf-8")
    except UnicodeDecodeError:
        raise IronTaxError("HTML source is not UTF-8") from None
    p = _HTMLText()
    p.feed(page)
    p.close()
    lines = (re.sub(r"[ \t\r\f\v\xa0]+", " ", line).strip() for line in "".join(p.parts).split("\n"))
    return "\n".join(line for line in lines if line) + "\n"


DAWSON_LINK = re.compile(r"^https://public-api\.dawson\.ustaxcourt\.gov/public-api/[^/]+/[^/]+/"
                         r"public-document-download-url$")


def follow_link(url: str, data: bytes, get) -> bytes:
    """The Tax Court's public API answers a document URL with a short-lived download link: fetch the document."""
    if not DAWSON_LINK.match(url):
        return data
    try:
        link = json.loads(data.decode("utf-8"))["url"]
    except (ValueError, KeyError, TypeError):
        raise IronTaxError(f"{url} did not return a download link") from None
    if not str(link).startswith("https://"):
        raise IronTaxError(f"{url} returned an unexpected link")
    return get(link)


def _extract(data: bytes, suffix: str, mode: str = "layout") -> tuple[str, str]:
    """(text, how). PDF via poppler's pdftotext (the snapshots' tool) or the optional pypdf.

    ``layout`` keeps columns side by side (forms, tables); ``flow`` reads multi-column pages in
    reading order (the U.S. Code); ``raw`` keeps content-stream order (one table row per line)."""
    if mode not in MODES:
        raise IronTaxError(f"unknown extraction mode {mode!r}; use {', '.join(MODES)}")
    if data[:5] == b"%PDF-":
        note, body = "", data.rstrip(b"\0")
        if len(body) < len(data) and body.rstrip().endswith(b"%%EOF"):
            # Some servers pad a complete PDF with NUL bytes, which pdftotext refuses; the hash stays the served bytes.
            note, data = f"; {len(data) - len(body)} NUL bytes after the final %%EOF dropped", body
        exe = shutil.which("pdftotext")
        if exe:
            with tempfile.TemporaryDirectory() as td:
                pdf = Path(td) / "in.pdf"
                pdf.write_bytes(data)
                subprocess.run([exe, *MODES[mode], "-enc", "UTF-8", str(pdf), str(Path(td) / "out.txt")],
                               check=True, capture_output=True, timeout=300)
                text = (Path(td) / "out.txt").read_bytes().decode("utf-8")
            return text.replace("\r\n", "\n"), f"pdftotext {' '.join(MODES[mode] + ['-enc', 'UTF-8'])}, CRLF -> LF{note}"
        if mode != "layout":
            raise IronTaxError(f"extraction mode {mode!r} needs poppler's pdftotext on PATH")
        try:
            import io

            from pypdf import PdfReader
        except ImportError:
            raise IronTaxError("PDF text extraction needs poppler's pdftotext on PATH or pip install 'irontax[pdf]'") from None
        text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
        return text.replace("\r\n", "\n"), f"pypdf extract_text{note}"
    if suffix.lower() in (".htm", ".html") or data.lstrip()[:14].lower().startswith((b"<!doctype html", b"<html")):
        return html_text(data), "HTML text (html.parser: script and style dropped, block tags as line breaks)"
    if suffix.lower() in (".txt", ".text", ""):
        try:
            return data.decode("utf-8").replace("\r\n", "\n"), "verbatim UTF-8 text, CRLF -> LF"
        except UnicodeDecodeError:
            raise IronTaxError("text source is not UTF-8") from None
    raise IronTaxError(f"unsupported source type {suffix!r}: give a PDF, an HTML page or a UTF-8 .txt file")


def _fetch(location: str) -> tuple[bytes, str, str]:
    """(bytes, url, suffix) from a local path or an http(s) URL."""
    if re.match(r"^https?://", location):
        def get(url: str) -> bytes:
            req = urllib.request.Request(url, headers={"User-Agent": "irontax-source-ingest"})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise IronTaxError("source is larger than 50 MB")
            return data
        return follow_link(location, get(location), get), location, Path(location.split("?")[0]).suffix
    path = Path(location)
    if not path.is_file():
        raise IronTaxError(f"no such file: {location}")
    return path.read_bytes(), "", path.suffix


def add_source(location: str, source_id: str, title: str, kb: KnowledgeBase, url: str = "",
               publisher: str = "", replace: bool = False, mode: str = "layout") -> dict:
    if not _ID.match(source_id or ""):
        raise IronTaxError(f"invalid source id {source_id!r}: lowercase letters, digits, '.', '-'")
    if not title:
        raise IronTaxError("a source needs a title")
    src_dir = kb.store.source_dir
    index_path = src_dir / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
    existing = next((r for r in index if r["id"] == source_id), None)
    if existing and not replace:
        raise IronTaxError(f"source {source_id} exists; use replace to record a new version")

    data, fetched_url, suffix = _fetch(location)
    text, how = _extract(data, suffix, mode)
    if not text.strip():
        raise IronTaxError("no text could be extracted (a scanned PDF needs OCR first)")
    text_bytes = text.encode("utf-8")
    row = {"id": source_id, "title": title, "url": url or fetched_url or (existing or {}).get("url", ""),
           "retrieved": _dt.date.today().isoformat(), "original_sha256": _sha(data), "original_bytes": len(data),
           "file": f"{source_id}.txt", "text_sha256": _sha(text_bytes), "extracted_with": how,
           "publisher": publisher or (existing or {}).get("publisher", "")}
    if not row["url"]:
        raise IronTaxError("give the official URL the document came from (url=...)")

    report = {"source": source_id, "status": "added", "impact": None}
    if existing:
        if existing["original_sha256"] == row["original_sha256"] and existing["text_sha256"] == row["text_sha256"]:
            return {**report, "status": "unchanged"}
        old_file = src_dir / existing["file"]
        hist = src_dir / "history" / f"{source_id}-{existing['text_sha256'][:12]}.txt"
        if old_file.exists():
            hist.parent.mkdir(exist_ok=True)
            shutil.copyfile(old_file, hist)
        row["history"] = existing.get("history", []) + [
            {k: existing[k] for k in ("retrieved", "original_sha256", "text_sha256", "url")}
            | {"file": f"history/{hist.name}"}]
        report = {**report, "status": "replaced", "impact": impact(source_id, kb, new_text=text)}
        index = [row if r["id"] == source_id else r for r in index]
    else:
        index.append(row)
    (src_dir / row["file"]).write_bytes(text_bytes)
    index_path.write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def impact(source_id: str, kb: KnowledgeBase, new_text: str | None = None) -> dict:
    """Everything that depends on a source. With ``new_text``, also which excerpts it would break."""
    from .assets import list_assets
    from .planner import load_actions
    auths = sorted(a.id for a in kb.store.authorities.values() if a.source_id == source_id)
    aset = set(auths)

    def cites(r) -> bool:
        cited = set(r.authorities) | {x for s in r.steps.values() for x in s.authority}
        cited |= {x for p in r.params.values() for x in p.authority}

        def walk(excs):
            for e in excs:
                cited.update(e.authority)
                walk(e.unless)
        walk(r.exceptions)
        return bool(cited & aset)

    rules = sorted(r.id for r in kb.registry.rules.values() if cites(r))
    actions, _ = load_actions(kb.root / "planning")
    out = {"source": source_id, "authorities": auths, "rules": rules,
           "planning_actions": sorted(a.id for a in actions if set(a.authority) & aset),
           "assets": sorted(x["id"] for x in list_assets(kb=kb)
                            if set(x.get("authorities", [])) & aset or set(x.get("rules", [])) & set(rules))}
    if new_text is not None:
        norm = normalize(new_text)
        out["broken_excerpts"] = [{"authority": a.id, "excerpt": ex[:120]}
                                  for a in kb.store.authorities.values() if a.source_id == source_id
                                  for ex in a.excerpts if normalize(ex) not in norm]
    return out


def check(kb: KnowledgeBase) -> list[dict]:
    """Sources whose stored snapshot differs from the recorded hash, each with its impact."""
    changed = []
    for s in kb.store.sources.values():
        path = kb.store.source_dir / s.file
        if not path.exists():
            changed.append({"source": s.id, "problem": "snapshot missing", "impact": impact(s.id, kb)})
        elif _sha(path.read_bytes()) != s.text_sha256:
            changed.append({"source": s.id, "problem": "snapshot text changed",
                            "impact": impact(s.id, kb, new_text=path.read_text(encoding="utf-8"))})
    return changed
