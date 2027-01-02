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

import contextlib
import datetime as _dt
import hashlib
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from .authority import Source, normalize
from .errors import IronTaxError
from .knowledge import KnowledgeBase

_ID = re.compile(r"^[a-z0-9][a-z0-9.-]{1,79}\Z")
MAX_BYTES = 50_000_000

# Official federal and state government hosts allowed for remote source ingestion and watch fetches.
ALLOWED_HOSTS = frozenset({
    "irs.gov",
    "govinfo.gov",
    "uscode.house.gov",
    "federalregister.gov",
    "ecfr.gov",
    "ustaxcourt.gov",
    "supremecourt.gov",
    "ftb.ca.gov",
    "ota.ca.gov",
    "ssa.gov",
    "treasury.gov",
    "congress.gov",
})
# U.S. Tax Court DAWSON public API returns short-lived presigned AWS S3 download URLs.
_DAWSON_S3_HOST = re.compile(r"^(?:[a-z0-9-]+\.)?s3(?:[.-][a-z0-9-]+)?\.amazonaws\.com$")
_WRITE_LOCK = threading.Lock()


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _is_forbidden_ip(ip_str: str) -> bool:
    """Return True for private, loopback, link-local, multicast, reserved or unspecified IPs."""
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


def _host_allowed(hostname: str, *, allow_dawson_s3: bool = False) -> bool:
    host = hostname.strip().lower().rstrip(".")
    if not host:
        return False
    if any(host == d or host.endswith("." + d) for d in ALLOWED_HOSTS):
        return True
    if allow_dawson_s3 and _DAWSON_S3_HOST.match(host):
        return True
    return False


def validate_url(url: str, *, allow_untrusted: bool = False, allow_dawson_s3: bool = False,
                 resolve_dns: bool = True) -> str:
    """Validate a remote source URL against SSRF, scheme, allowlist and private-IP rules.

    By default (``allow_untrusted=False``), only ``https://`` URLs on official government hosts in
    ``ALLOWED_HOSTS`` (and their subdomains, plus AWS S3 when ``allow_dawson_s3=True``) that do not
    resolve to private, loopback or link-local IP addresses are permitted.
    """
    parsed = urllib.parse.urlparse(url)
    scheme = (parsed.scheme or "").lower()
    if allow_untrusted:
        if scheme not in ("http", "https"):
            raise IronTaxError(f"unsupported URL scheme {scheme!r}: only http/https allowed")
    else:
        if scheme != "https":
            raise IronTaxError(f"insecure URL {url!r}: only https:// official sources are allowed")
    if parsed.username or parsed.password:
        raise IronTaxError(f"credentials in URL are not allowed: {url!r}")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise IronTaxError(f"URL is missing a host: {url!r}")
    if allow_untrusted:
        return url
    # Block literal IP addresses outright (including private/loopback/link-local/IPv6).
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise IronTaxError(f"IP address URLs are not allowed for official sources: {url!r}")
    if host in ("localhost", "localhost.localdomain") or host.endswith(".localhost"):
        raise IronTaxError(f"loopback host is not allowed: {url!r}")
    if not _host_allowed(host, allow_dawson_s3=allow_dawson_s3):
        raise IronTaxError(f"host {host!r} is not on the official government source allowlist")
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        except socket.gaierror:
            infos = []
        for _, _, _, _, sockaddr in infos:
            addr = sockaddr[0]
            if _is_forbidden_ip(addr):
                raise IronTaxError(f"host {host!r} resolved to forbidden non-public IP {addr}")
    return url


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validate every 3xx redirect target before urllib follows it (blocks SSRF redirects)."""

    def __init__(self, *, allow_untrusted: bool = False, allow_dawson_s3: bool = False):
        super().__init__()
        self.allow_untrusted = allow_untrusted
        self.allow_dawson_s3 = allow_dawson_s3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        validate_url(target, allow_untrusted=self.allow_untrusted, allow_dawson_s3=self.allow_dawson_s3)
        return super().redirect_request(req, fp, code, msg, headers, target)


def safe_opener(*, allow_untrusted: bool = False, allow_dawson_s3: bool = False) -> urllib.request.OpenerDirector:
    """Build a urllib opener whose redirect handler enforces ``validate_url`` on every hop."""
    return urllib.request.build_opener(
        _SafeRedirectHandler(allow_untrusted=allow_untrusted, allow_dawson_s3=allow_dawson_s3)
    )


@contextlib.contextmanager
def _file_lock(lock_path: Path):
    """Cross-platform advisory file lock (fcntl on POSIX, msvcrt on Windows) + in-process mutex."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _WRITE_LOCK:
        with open(lock_path, "a+b") as fh:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                if fh.tell() == 0 and os.fstat(fh.fileno()).st_size == 0:
                    fh.write(b"\0")
                    fh.flush()
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write ``data`` to a temp file in the same directory and atomically replace ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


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
        try:
            page = data.decode("cp1252")
        except UnicodeDecodeError:
            page = data.decode("latin-1", "replace")
    p = _HTMLText()
    p.feed(page)
    p.close()
    lines = (re.sub(r"[ \t\r\f\v\xa0]+", " ", line).strip() for line in "".join(p.parts).split("\n"))
    return "\n".join(line for line in lines if line) + "\n"


DAWSON_LINK = re.compile(r"^https://public-api\.dawson\.ustaxcourt\.gov/public-api/[^/]+/[^/]+/"
                         r"public-document-download-url$")


def follow_link(url: str, data: bytes, get, *, allow_untrusted: bool = False) -> bytes:
    """The Tax Court's public API answers a document URL with a short-lived download link: fetch the document."""
    if not DAWSON_LINK.match(url):
        return data
    try:
        link = json.loads(data.decode("utf-8"))["url"]
    except (ValueError, KeyError, TypeError):
        raise IronTaxError(f"{url} did not return a download link") from None
    if not isinstance(link, str) or not link.strip():
        raise IronTaxError(f"{url} returned an unexpected link")
    validate_url(link, allow_untrusted=allow_untrusted, allow_dawson_s3=True)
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


def _fetch(location: str, *, allow_untrusted: bool = False) -> tuple[bytes, str, str]:
    """(bytes, url, suffix) from a local path or an official https:// URL."""
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", location):
        validate_url(location, allow_untrusted=allow_untrusted)
        opener = safe_opener(allow_untrusted=allow_untrusted, allow_dawson_s3=True)

        def get(url: str) -> bytes:
            validate_url(url, allow_untrusted=allow_untrusted, allow_dawson_s3=True)
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; IronTaxSourceIngest/1.0)"},
            )
            with opener.open(req, timeout=120) as r:
                data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise IronTaxError("source is larger than 50 MB")
            return data

        return (
            follow_link(location, get(location), get, allow_untrusted=allow_untrusted),
            location,
            Path(urllib.parse.urlparse(location).path).suffix,
        )
    path = Path(location)
    if not path.is_file():
        raise IronTaxError(f"no such file: {location}")
    if path.stat().st_size > MAX_BYTES:
        raise IronTaxError("source is larger than 50 MB")
    with path.open("rb") as fh:
        data = fh.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise IronTaxError("source is larger than 50 MB")
    return data, "", path.suffix


def add_source(location: str, source_id: str, title: str, kb: KnowledgeBase, url: str = "",
               publisher: str = "", replace: bool = False, mode: str = "layout",
               *, allow_untrusted: bool = False) -> dict:
    if not _ID.match(source_id or ""):
        raise IronTaxError(f"invalid source id {source_id!r}: lowercase letters, digits, '.', '-'")
    if not title:
        raise IronTaxError("a source needs a title")
    src_dir = kb.store.source_dir
    index_path = src_dir / "index.json"
    # Fast fail before network fetch if already present and not replacing.
    pre_index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
    if any(r["id"] == source_id for r in pre_index) and not replace:
        raise IronTaxError(f"source {source_id} exists; use replace to record a new version")

    data, fetched_url, suffix = _fetch(location, allow_untrusted=allow_untrusted)
    text, how = _extract(data, suffix, mode)
    if not text.strip():
        raise IronTaxError("no text could be extracted (a scanned PDF needs OCR first)")
    text_bytes = text.encode("utf-8")

    with _file_lock(src_dir / ".index.lock"):
        index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else []
        existing = next((r for r in index if r["id"] == source_id), None)
        if existing and not replace:
            raise IronTaxError(f"source {source_id} exists; use replace to record a new version")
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
                _atomic_write_bytes(hist, old_file.read_bytes())
            row["history"] = existing.get("history", []) + [
                {k: existing[k] for k in ("retrieved", "original_sha256", "text_sha256", "url")}
                | {"file": f"history/{hist.name}"}]
            report = {**report, "status": "replaced", "impact": impact(source_id, kb, new_text=text)}
            index = [row if r["id"] == source_id else r for r in index]
        else:
            index.append(row)
        _atomic_write_bytes(src_dir / row["file"], text_bytes)
        _atomic_write_bytes(index_path, (json.dumps(index, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
        # Keep in-memory AuthorityStore consistent with disk.
        kb.store.sources[source_id] = Source(**row)
        if hasattr(kb.store, "clear_text_cache"):
            kb.store.clear_text_cache(source_id)
    return report


def _case_expected_keys(case: dict) -> set[str]:
    """Expected output/step names from single-year and multiyear benchmark cases."""
    keys = set((case.get("expect") or {}).get("values", {}))
    for yr_exp in ((case.get("expect") or {}).get("years") or {}).values():
        if isinstance(yr_exp, dict):
            keys |= set(yr_exp.get("values", {}))
    for yr in case.get("years") or []:
        if isinstance(yr, dict):
            keys |= set((yr.get("expect") or {}).get("values", {}))
    return keys


def _case_source_ids(case: dict) -> set[str]:
    sids = set()
    ev = case.get("evidence") or {}
    if isinstance(ev, dict) and ev.get("source_id"):
        sids.add(ev["source_id"])
    for yr in case.get("years") or []:
        if isinstance(yr, dict):
            yev = yr.get("evidence") or {}
            if isinstance(yev, dict) and yev.get("source_id"):
                sids.add(yev["source_id"])
    return sids


def _affected_policies(aset: set[str], kb: KnowledgeBase) -> list[str]:
    policies_dir = kb.root / "policies"
    if not policies_dir.is_dir():
        return []
    hits = set()
    for path in sorted(policies_dir.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        items = raw.get("policies", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        for pol in items:
            if isinstance(pol, dict) and set(pol.get("authorities", [])) & aset:
                if pol.get("id"):
                    hits.add(pol["id"])
    return sorted(hits)


def _affected_benchmarks(source_id: str, rules: list[str], kb: KnowledgeBase,
                         cases_dir: Path | None = None) -> list[str]:
    hits = set()
    # Check published table benchmarks (Tax Tables, EIC Tables, CA Tax Tables).
    try:
        from . import bench
        for yr, (sid, _, _) in bench.TAX_TABLES.items():
            if sid == source_id:
                hits.add(f"irs-{yr}-tax-table")
        for yr, (sid, _, _) in bench.EIC_TABLES.items():
            if sid == source_id:
                hits.add(f"irs-{yr}-eic-table")
        for yr, sid in bench.CA_TAX_TABLES.items():
            if sid == source_id:
                hits.add(f"ca-{yr}-tax-table")
    except Exception:
        pass
    # Locate benchmark cases directory.
    cdir = cases_dir
    if cdir is None:
        for cand in (kb.root.parent.parent.parent / "benchmarks" / "cases", Path("benchmarks") / "cases"):
            if cand.is_dir():
                cdir = cand
                break
    if cdir is None or not cdir.is_dir():
        return sorted(hits)
    names = set()
    for rid in rules:
        r = kb.registry.rules.get(rid)
        if r is not None:
            names |= set(r.outputs) | set(r.steps)
    for path in sorted(cdir.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(raw, dict) and isinstance(raw.get("cases"), list):
            items = raw["cases"]
        elif isinstance(raw, list):
            items = raw
        else:
            items = [raw]
        for case in items:
            if not isinstance(case, dict) or not case.get("id"):
                continue
            if source_id in _case_source_ids(case) or (names and (names & _case_expected_keys(case))):
                hits.add(case["id"])
    return sorted(hits)


def impact(source_id: str, kb: KnowledgeBase, new_text: str | None = None,
           *, cases_dir: Path | None = None) -> dict:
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
           "policies": _affected_policies(aset, kb),
           "benchmarks": _affected_benchmarks(source_id, rules, kb, cases_dir=cases_dir),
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
