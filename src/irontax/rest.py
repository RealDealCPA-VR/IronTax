"""Hardened REST API, local GUI, Streamable HTTP MCP (``POST /mcp``), and PEP 3333 WSGI app.

Zero-config local mode binds to ``127.0.0.1`` with no API key required and restricts ``Host`` to
loopback addresses. Production / Docker mode runs ``gunicorn irontax.rest:wsgi_app`` with:

* Bearer authentication (``IRONTAX_API_KEY`` / ``IRONTAX_REQUIRE_AUTH=1`` / non-loopback bind)
  using constant-time comparison (``hmac.compare_digest``) on all ``/api/*`` (except
  ``/api/health``) and ``/mcp`` endpoints;
* Configurable Host allow-list (``IRONTAX_ALLOWED_HOSTS``), case-normalized & IPv6-safe;
* Strict CORS / Origin validation (``IRONTAX_CORS_ORIGINS``) and ``application/json`` CSRF guard;
* Strict Content-Length, body size, JSON nesting depth, and ``max_actions`` limits;
* Security headers, structured JSON access logs to ``stderr``, ``SIGTERM`` graceful drain,
  liveness (``/api/health``), readiness with KB provenance (``/api/ready``), and authenticated
  KB hot-reload (``POST /api/admin/reload``).
"""
from __future__ import annotations

import base64
from functools import lru_cache
import hashlib
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import signal
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.parse import unquote, urlparse

from . import __version__
from .errors import IronTaxError
from .money import to_jsonable

MAX_BODY = 1_000_000
MAX_DOCUMENTS_BODY = 25_000_000   # /api/extract and /mcp: base64 PDFs (a filled IRS W-2 is ~2.3 MB)
MAX_PLAN_ACTIONS = 20
MAX_JSON_DEPTH = 64
DEFAULT_SOCKET_TIMEOUT = 30.0
UI_FILE = Path(__file__).parent / "ui" / "index.html"
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})
_LOOPBACK_BIND_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})

_WINDOWS_RESERVED = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})
_CONTENT_LENGTH_RE = re.compile(r"\A\d+\Z")
_IPV6_HOST_RE = re.compile(r"\A\[([^\]]+)\](?::(\d+))?\Z")
_REQ_ID_RE = re.compile(r"\A[A-Za-z0-9._-]{1,64}\Z")

_CSP_HTML = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
_CSP_API = "default-src 'none'; frame-ancestors 'none'"

_KB_FINGERPRINT_LOCK = threading.Lock()
_KB_FINGERPRINT_CACHE: dict[str, str] = {}
_RELOAD_STAMP_SENTINEL = object()
_LAST_RELOAD_STAMP: Any = _RELOAD_STAMP_SENTINEL


def _reload_stamp_path() -> Path | None:
    home = os.environ.get("IRONTAX_HOME", "").strip()
    if not home:
        return None
    return Path(home) / ".kb_reload_stamp"


def _read_reload_stamp() -> tuple[str, int, str] | None:
    stamp = _reload_stamp_path()
    if stamp is None:
        return None
    try:
        st = stamp.stat()
        token = stamp.read_text(encoding="utf-8").strip()
        return (str(stamp), st.st_mtime_ns, token)
    except OSError:
        return None


def _touch_reload_stamp() -> tuple[str, int, str] | None:
    stamp = _reload_stamp_path()
    if stamp is None:
        return None
    token = f"{time.time_ns()}:{secrets.token_hex(8)}"
    try:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".kb_reload_", suffix=".tmp", dir=str(stamp.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(token + "\n")
                fh.flush()
            os.replace(tmp_path, stamp)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        st = stamp.stat()
        return (str(stamp), st.st_mtime_ns, token)
    except OSError:
        return None


def _kb():
    """Return the KnowledgeBase, auto-reloading if another Gunicorn worker touched the reload stamp."""
    global _LAST_RELOAD_STAMP
    from .knowledge import load_knowledge, reload_knowledge
    current = _read_reload_stamp()
    should_reload = False
    with _KB_FINGERPRINT_LOCK:
        if _LAST_RELOAD_STAMP is _RELOAD_STAMP_SENTINEL:
            _LAST_RELOAD_STAMP = current
        elif current != _LAST_RELOAD_STAMP:
            _LAST_RELOAD_STAMP = current
            _KB_FINGERPRINT_CACHE.clear()
            should_reload = True
    return reload_knowledge() if should_reload else load_knowledge()


@lru_cache(maxsize=1)
def _ui_html() -> bytes:
    return UI_FILE.read_text(encoding="utf-8").encode("utf-8")


def _kb_sha256(kb) -> str:
    """Return a deterministic SHA-256 fingerprint for the loaded knowledge base."""
    fp = getattr(kb, "fingerprint", None)
    if callable(fp):
        fp = fp()
    if isinstance(fp, str) and fp:
        return fp
    if isinstance(fp, dict):
        for key in ("knowledge_sha256", "sha256", "digest", "hash"):
            if isinstance(fp.get(key), str) and fp[key]:
                return fp[key]
    cache_key = str(getattr(kb, "root", ""))
    with _KB_FINGERPRINT_LOCK:
        cached = _KB_FINGERPRINT_CACHE.get(cache_key)
        if cached:
            return cached
        h = hashlib.sha256()
        for rid in sorted(kb.registry.rules):
            r = kb.registry.rules[rid]
            h.update(f"rule:{rid}:{r.version}:{r.years[0]}-{r.years[1]}:{r.status}\n".encode("utf-8"))
        for aid in sorted(kb.store.authorities):
            a = kb.store.authorities[aid]
            h.update(f"auth:{aid}:{a.verification}:{a.source_id}\n".encode("utf-8"))
        for sid in sorted(kb.store.sources):
            s = kb.store.sources[sid]
            h.update(f"src:{sid}:{s.original_sha256}\n".encode("utf-8"))
        digest = h.hexdigest()
        _KB_FINGERPRINT_CACHE[cache_key] = digest
        return digest


def _clear_kb_cache() -> None:
    from .knowledge import load_knowledge
    from . import research
    if hasattr(load_knowledge, "cache_clear"):
        load_knowledge.cache_clear()
    research.clear_cache()
    with _KB_FINGERPRINT_LOCK:
        _KB_FINGERPRINT_CACHE.clear()


# ---------------------------------------------------------------------------- Host / CORS / Auth helpers
def _parse_host(raw_host: str | None) -> str | None:
    """Normalize an HTTP Host header into a lowercased host without port (preserving IPv6 brackets)."""
    if not raw_host:
        return None
    val = raw_host.strip().lower()
    if not val or any(c.isspace() for c in val):
        return None
    if val.startswith("["):
        m = _IPV6_HOST_RE.match(val)
        if not m:
            return None
        if m.group(2) is not None and not (1 <= int(m.group(2)) <= 65535):
            return None
        return f"[{m.group(1)}]"
    if ":" in val:
        parts = val.split(":")
        if len(parts) != 2 or not parts[0] or not parts[1].isdigit():
            return None
        port = int(parts[1])
        if not (1 <= port <= 65535):
            return None
        return parts[0]
    return val


def _normalize_allowed_host_entry(entry: str) -> str | None:
    e = entry.strip().lower()
    if not e:
        return None
    if e == "*":
        return "*"
    if e == "::1":
        return "[::1]"
    if ":" in e and not e.startswith("[") and e.count(":") > 1:
        return f"[{e}]"
    return _parse_host(e)


def _resolve_allowed_hosts(explicit: str | set[str] | list[str] | tuple[str, ...] | None) -> frozenset[str]:
    if explicit is None:
        raw = os.environ.get("IRONTAX_ALLOWED_HOSTS", "").strip()
        if not raw:
            return LOCAL_HOSTS
        items = raw.split(",")
    elif isinstance(explicit, str):
        if not explicit.strip():
            return LOCAL_HOSTS
        items = explicit.split(",")
    else:
        items = list(explicit)
    parsed = {_normalize_allowed_host_entry(x) for x in items}
    parsed.discard(None)
    return frozenset(parsed) if parsed else LOCAL_HOSTS


def _resolve_cors_origins(explicit: str | set[str] | list[str] | tuple[str, ...] | None) -> frozenset[str]:
    if explicit is None:
        raw = os.environ.get("IRONTAX_CORS_ORIGINS", "").strip()
        if not raw:
            return frozenset()
        items = raw.split(",")
    elif isinstance(explicit, str):
        if not explicit.strip():
            return frozenset()
        items = explicit.split(",")
    else:
        items = list(explicit)
    out = set()
    for item in items:
        s = item.strip().rstrip("/")
        if not s:
            continue
        if s == "*":
            out.add("*")
            continue
        u = urlparse(s)
        if u.scheme in ("http", "https") and u.hostname:
            host = f"[{u.hostname.lower()}]" if ":" in u.hostname else u.hostname.lower()
            port = f":{u.port}" if u.port else ""
            out.add(f"{u.scheme.lower()}://{host}{port}")
    return frozenset(out)


def _normalize_origin(origin: str) -> tuple[str | None, str | None]:
    """Return (normalized_origin, normalized_host) or (None, None) if invalid."""
    s = (origin or "").strip().rstrip("/")
    if not s or s.lower() == "null":
        return None, None
    u = urlparse(s)
    if u.scheme not in ("http", "https") or not u.hostname:
        return None, None
    host = f"[{u.hostname.lower()}]" if ":" in u.hostname else u.hostname.lower()
    port = f":{u.port}" if u.port else ""
    return f"{u.scheme.lower()}://{host}{port}", host


def _is_loopback_bind(host: str | None) -> bool:
    if not host:
        return True
    h = host.strip().lower()
    return h in _LOOPBACK_BIND_HOSTS


def _auth_required(api_key: str, require_auth: bool | None, bind_host: str | None) -> bool:
    if api_key:
        return True
    if require_auth is not None:
        return bool(require_auth)
    if os.environ.get("IRONTAX_REQUIRE_AUTH", "").strip().lower() in ("1", "true", "yes"):
        return True
    if bind_host and not _is_loopback_bind(bind_host):
        return True
    return False


def _verify_bearer(auth_header: str | None, expected_key: str) -> bool:
    if not expected_key or not auth_header:
        return False
    scheme, _, token = auth_header.strip().partition(" ")
    if scheme.lower() != "bearer" or not token:
        return False
    return hmac.compare_digest(token.strip().encode("utf-8"), expected_key.encode("utf-8"))


def _check_json_depth(raw: bytes, max_depth: int = MAX_JSON_DEPTH) -> None:
    depth = 0
    in_str = False
    escape = False
    for b in raw:
        if in_str:
            if escape:
                escape = False
            elif b == 0x5C:  # backslash
                escape = True
            elif b == 0x22:  # "
                in_str = False
            continue
        if b == 0x22:
            in_str = True
        elif b in (0x7B, 0x5B):  # { [
            depth += 1
            if depth > max_depth:
                raise ValueError(f"JSON nesting depth exceeds limit ({max_depth})")
        elif b in (0x7D, 0x5D):  # } ]
            depth = max(0, depth - 1)


# ---------------------------------------------------------------------------- route & extract
def route(method: str, path: str, body: dict | None) -> tuple[int, dict | str]:
    global _LAST_RELOAD_STAMP
    from .capabilities import capabilities, fact_schema
    from .knowledge import reload_knowledge

    if method == "GET":
        if path == "/api/health":
            return 200, {"ok": True, "version": __version__}
        if path == "/api/ready":
            try:
                kb = _kb()
                return 200, {
                    "ok": True,
                    "ready": True,
                    "version": __version__,
                    "rules": len(kb.registry.rules),
                    "authorities": len(kb.store.authorities),
                    "sources": len(kb.store.sources),
                    "knowledge_sha256": _kb_sha256(kb),
                }
            except Exception:
                return 503, {"ok": False, "ready": False, "error": "knowledge base unavailable"}

    if method == "POST" and path == "/api/admin/reload":
        if body is None:
            body = {}
        if not isinstance(body, dict):
            return 400, {"error": "JSON body must be an object"}
        stamp = _touch_reload_stamp()
        with _KB_FINGERPRINT_LOCK:
            _KB_FINGERPRINT_CACHE.clear()
            _LAST_RELOAD_STAMP = stamp
        fresh = reload_knowledge()
        return 200, {
            "ok": True,
            "reloaded": True,
            "version": __version__,
            "rules": len(fresh.registry.rules),
            "authorities": len(fresh.store.authorities),
            "sources": len(fresh.store.sources),
            "knowledge_sha256": _kb_sha256(fresh),
        }

    kb = _kb()
    if method == "GET":
        if path == "/api/capabilities":
            return 200, capabilities(kb)
        if path == "/api/facts":
            return 200, fact_schema(kb)
        if path == "/api/rules":
            return 200, {"rules": [r.summary() for r in kb.registry.rules.values()]}
        if path.startswith("/api/rules/"):
            rid = unquote(path.split("/", 3)[3])
            r = kb.registry.rules.get(rid)
            if r is None:
                return 404, {"error": "unknown rule"}
            return 200, {**r.summary(), "notes": r.notes,
                         "steps": [{"name": s.name, "line": s.line, "expr": s.expr.source} for s in r.steps.values()]}
        if path.startswith("/api/authorities/"):
            aid = unquote(path.split("/", 3)[3])
            if aid not in kb.store.authorities:
                return 404, {"error": "unknown authority"}
            return 200, kb.store.get(aid).to_dict()
        return 404, {"error": "not found"}

    if method == "POST":
        if body is None:
            body = {}
        if not isinstance(body, dict):
            return 400, {"error": "JSON body must be an object"}
        if path == "/api/extract":
            return 200, extract(body)
        if "tax_year" not in body or "facts" not in body:
            return 400, {"error": "tax_year and facts are required"}
        if path == "/api/calculate":
            from .engine import evaluate
            d = evaluate(kb.registry, int(body["tax_year"]), body["facts"], list(body.get("targets") or [])).to_dict()
            if not body.get("include_trace"):
                d.pop("trace")
            return 200, d
        if path == "/api/resolve":
            from .pipeline import resolve
            case = {k: v for k, v in body.items() if k != "format"}
            case.setdefault("question", "")
            wp = resolve(case, kb)
            return 200, ({"markdown": wp.to_markdown()} if body.get("format") == "markdown" else wp.to_dict())
        if path == "/api/plan":
            from .planner import plan
            raw_max = body.get("max_actions", 2)
            if isinstance(raw_max, bool) or not isinstance(raw_max, int):
                return 400, {"error": f"max_actions must be an integer between 0 and {MAX_PLAN_ACTIONS}"}
            if raw_max < 0 or raw_max > MAX_PLAN_ACTIONS:
                return 400, {"error": f"max_actions must be between 0 and {MAX_PLAN_ACTIONS}"}
            return 200, plan({k: body[k] for k in ("tax_year", "facts", "as_of", "calendar") if k in body}, kb,
                             objective=body.get("objective", "minimize_total_tax"),
                             max_actions=raw_max).to_dict()
        return 404, {"error": "not found"}
    return 405, {"error": "method not allowed"}


def _safe_extract_filename(raw_name: object, index: int) -> str:
    if raw_name is None or str(raw_name).strip() == "":
        return f"document-{index}.pdf"
    s = str(raw_name).strip()
    if s in (".", ".."):
        raise ValueError(f"invalid document name: {raw_name!r}")
    base = re.split(r"[/\\]", s)[-1]
    if base in ("", ".", "..") or base.startswith("."):
        raise ValueError(f"invalid document name: {raw_name!r}")
    if base.split(".", 1)[0].upper() in _WINDOWS_RESERVED:
        raise ValueError(f"invalid document name (reserved device name): {raw_name!r}")
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", base)[:100].strip()
    if not name or name in (".", "..") or name.startswith("."):
        raise ValueError(f"invalid document name: {raw_name!r}")
    if name.split(".", 1)[0].upper() in _WINDOWS_RESERVED:
        raise ValueError(f"invalid document name (reserved device name): {raw_name!r}")
    return name


def _scrub_paths(text: str, tmp_dir: str, mapping: dict[str, str]) -> str:
    out = text
    for full_path, safe_name in mapping.items():
        out = out.replace(full_path, safe_name)
        out = out.replace(full_path.replace("\\", "/"), safe_name)
    out = out.replace(tmp_dir, "<upload>")
    out = out.replace(tmp_dir.replace("\\", "/"), "<upload>")
    return out


def extract(body: dict) -> dict:
    """Uploaded PDFs are written to a temporary folder only while read, then deleted.

    Rejects '.', '..', and Windows reserved names and scrubs temporary directory paths from errors.
    """
    from .documents import facts_from
    docs = body.get("documents")
    if not isinstance(docs, list) or not docs:
        raise ValueError("documents: a list of {name, data (base64 PDF), owner?, ira?}")
    with tempfile.TemporaryDirectory(prefix="irontax-docs-") as tmp:
        given = []
        path_map: dict[str, str] = {}
        for n, d in enumerate(docs, 1):
            if not isinstance(d, dict):
                raise ValueError("each document entry must be an object")
            name = _safe_extract_filename(d.get("name"), n)
            raw_b64 = d.get("data") if "data" in d else d.get("content_base64")
            if not isinstance(raw_b64, str) or not raw_b64.strip():
                raise ValueError(f"{name}: data must be a non-empty base64 PDF string")
            try:
                raw_bytes = base64.b64decode(raw_b64, validate=True)
            except Exception:
                raise ValueError(f"{name}: invalid base64 PDF data") from None
            path = Path(tmp) / str(n) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw_bytes)
            path_map[str(path)] = name
            given.append({"path": str(path), **{k: d[k] for k in ("owner", "ira") if k in d}})
        try:
            out = facts_from(given)
        except Exception as exc:
            clean = _scrub_paths(str(exc), tmp, path_map)
            raise type(exc)(clean) from None
    return {"facts": {k: v.to_dict() for k, v in out["facts"].items()},
            "documents": [{**r, "path": path_map.get(r["path"], Path(r["path"]).name)} for r in out["documents"]],
            "transactions": out["transactions"], "not_placed": out["not_placed"]}


# ---------------------------------------------------------------------------- Shared HTTP / WSGI core
def _log_access(request_id: str, method: str, path: str, status: int, duration_ms: float,
                client: str, error: str | None = None) -> None:
    rec: dict[str, Any] = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "level": "ERROR" if status >= 500 else "INFO",
        "request_id": request_id,
        "method": method,
        "path": path,
        "status": status,
        "duration_ms": round(duration_ms, 2),
        "client": client,
    }
    if error:
        rec["error"] = error
    try:
        sys.stderr.write(json.dumps(rec) + "\n")
        sys.stderr.flush()
    except OSError:
        pass


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(to_jsonable(payload), default=str).encode("utf-8")


def _build_headers(content_type: str, length: int, request_id: str, *, is_html: bool = False,
                   extra: list[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    hdrs: list[tuple[str, str]] = []
    if content_type:
        hdrs.append(("Content-Type", f"{content_type}; charset=utf-8"))
    hdrs.extend([
        ("Content-Length", str(length)),
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "no-referrer"),
        ("Content-Security-Policy", _CSP_HTML if is_html else _CSP_API),
        ("Cache-Control", "no-store"),
        ("X-Request-Id", request_id),
    ])
    if extra:
        hdrs.extend(extra)
    return hdrs


def _handle_request(
    method: str,
    raw_path: str,
    headers: dict[str, str],
    read_body,
    client_addr: str,
    *,
    api_key: str | None = None,
    require_auth: bool | None = None,
    allowed_hosts: str | set[str] | list[str] | tuple[str, ...] | None = None,
    cors_origins: str | set[str] | list[str] | tuple[str, ...] | None = None,
    bind_host: str | None = None,
) -> tuple[int, list[tuple[str, str]], bytes]:
    start = time.monotonic()
    path = raw_path.split("?", 1)[0]
    incoming_rid = (headers.get("x-request-id") or "").strip()
    request_id = incoming_rid if _REQ_ID_RE.match(incoming_rid) else secrets.token_hex(8)
    error_note: str | None = None

    def finish(status: int, payload: Any, content_type: str = "application/json",
               *, is_html: bool = False, extra: list[tuple[str, str]] | None = None):
        if payload is None:
            data = b""
            ct = ""
        elif isinstance(payload, bytes):
            data = payload
            ct = content_type
        elif isinstance(payload, str):
            data = payload.encode("utf-8")
            ct = content_type
        else:
            data = _json_bytes(payload)
            ct = content_type
        hdrs = _build_headers(ct, len(data), request_id, is_html=is_html, extra=extra)
        _log_access(request_id, method, path, status, (time.monotonic() - start) * 1000.0,
                    client_addr, error=error_note)
        return status, hdrs, data

    # 1. Host validation
    eff_hosts = _resolve_allowed_hosts(allowed_hosts)
    parsed_host = _parse_host(headers.get("host"))
    if parsed_host is None or ("*" not in eff_hosts and parsed_host not in eff_hosts):
        return finish(403, {"error": "non-local Host header refused"})

    # 2. CORS & Origin validation
    eff_cors = _resolve_cors_origins(cors_origins)
    cors_headers: list[tuple[str, str]] = []
    raw_origin = headers.get("origin")
    if raw_origin is not None:
        norm_origin, origin_host = _normalize_origin(raw_origin)
        cors_match = norm_origin is not None and ("*" in eff_cors or norm_origin in eff_cors)
        host_match = origin_host is not None and ("*" in eff_hosts or origin_host in eff_hosts)
        if not (cors_match or host_match):
            return finish(403, {"error": "Origin header refused"})
        if cors_match:
            cors_headers.append(("Access-Control-Allow-Origin", "*" if "*" in eff_cors else norm_origin))
            cors_headers.append(("Vary", "Origin"))

    if method == "OPTIONS":
        if raw_origin is None:
            return finish(403, {"error": "CORS preflight requires Origin"})
        norm_origin, origin_host = _normalize_origin(raw_origin)
        cors_match = norm_origin is not None and ("*" in eff_cors or norm_origin in eff_cors)
        host_match = origin_host is not None and ("*" in eff_hosts or origin_host in eff_hosts)
        if not (cors_match or host_match):
            return finish(403, {"error": "Origin header refused"})
        preflight = [
            ("Access-Control-Allow-Origin", "*" if "*" in eff_cors else norm_origin),
            ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
            ("Access-Control-Allow-Headers", "Authorization, Content-Type, Accept, Mcp-Session-Id, X-Request-Id"),
            ("Access-Control-Max-Age", "600"),
            ("Vary", "Origin"),
        ]
        return finish(204, None, "", extra=preflight)

    # 3. Authentication on /api/* (except /api/health) and /mcp
    eff_key = (api_key if api_key is not None else os.environ.get("IRONTAX_API_KEY", "")).strip()
    auth_needed = _auth_required(eff_key, require_auth, bind_host)
    protected = (path.startswith("/api/") and path != "/api/health") or path == "/mcp"
    if auth_needed and protected:
        if not _verify_bearer(headers.get("authorization"), eff_key):
            return finish(
                401,
                {"error": "unauthorized"},
                extra=[*cors_headers, ("WWW-Authenticate", 'Bearer realm="IronTax"')],
            )

    # 4. GET endpoints
    if method == "GET":
        if path in ("/", "/index.html"):
            return finish(200, _ui_html(), "text/html", is_html=True, extra=cors_headers)
        if path == "/mcp":
            return finish(405, {"error": "method not allowed; use POST /mcp"},
                          extra=[*cors_headers, ("Allow", "POST, OPTIONS")])
        try:
            status, payload = route("GET", path, None)
        except (ValueError, KeyError, TypeError, IronTaxError) as exc:
            return finish(400, {"error": f"{type(exc).__name__}: {exc}"}, extra=cors_headers)
        except Exception as exc:
            error_note = f"{type(exc).__name__}: {exc}"
            return finish(500, {"error": "internal server error", "request_id": request_id}, extra=cors_headers)
        return finish(status, payload, extra=cors_headers)

    # 5. POST endpoints
    if method == "POST":
        # Content-Type CSRF guard
        raw_ct = (headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        is_browser_req = raw_origin is not None or "sec-fetch-site" in headers
        if raw_ct != "application/json":
            # Block text/plain, multipart/form-data, and ALL browser/authenticated non-JSON POSTs.
            # Permit unauthenticated loopback non-browser clients (e.g. urllib default form header)
            # only when no Origin/Sec-Fetch-Site is present.
            legacy_urllib_ok = (not auth_needed and not is_browser_req
                                and raw_ct in ("", "application/x-www-form-urlencoded"))
            if not legacy_urllib_ok:
                return finish(415, {"error": "Content-Type must be application/json"}, extra=cors_headers)

        # Strict Content-Length & body size cap
        limit = MAX_DOCUMENTS_BODY if path in ("/api/extract", "/mcp") else MAX_BODY
        raw_cl = headers.get("content-length")
        cl_val: int | None = None
        if raw_cl is not None and raw_cl != "":
            if not _CONTENT_LENGTH_RE.match(raw_cl.strip()):
                return finish(400, {"error": "invalid Content-Length"}, extra=cors_headers)
            cl_val = int(raw_cl.strip())
            if cl_val > limit:
                return finish(413, {"error": "request too large"}, extra=cors_headers)

        try:
            raw_body = read_body(cl_val, limit)
        except _PayloadTooLarge:
            return finish(413, {"error": "request too large"}, extra=cors_headers)
        except _UnsupportedTransferEncoding:
            return finish(411, {"error": "Content-Length required"}, extra=cors_headers)
        except (OSError, TimeoutError) as exc:
            error_note = f"{type(exc).__name__}: {exc}"
            return finish(408, {"error": "request read timeout"}, extra=cors_headers)

        if len(raw_body) > limit:
            return finish(413, {"error": "request too large"}, extra=cors_headers)

        # Streamable HTTP MCP endpoint
        if path == "/mcp":
            from . import mcp_server
            _kb()  # sync multi-worker reload stamp before MCP tool calls
            token = mcp_server._IN_HTTP_TRANSPORT.set(True)
            try:
                mcp_res = mcp_server.handle_http_payload(raw_body)
            except Exception as exc:
                error_note = f"{type(exc).__name__}: {exc}"
                return finish(500, {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32603, "message": "internal server error"}},
                              extra=cors_headers)
            finally:
                mcp_server._IN_HTTP_TRANSPORT.reset(token)
            if mcp_res is None:
                return finish(202, None, "", extra=cors_headers)
            if isinstance(mcp_res, dict) and (mcp_res.get("error") or {}).get("code") in (-32700, -32600):
                return finish(400, mcp_res, extra=cors_headers)
            return finish(200, mcp_res, extra=cors_headers)

        # REST JSON parsing with nesting guard
        try:
            if raw_body:
                _check_json_depth(raw_body)
                body = json.loads(raw_body)
            else:
                body = {}
        except (ValueError, RecursionError, UnicodeDecodeError):
            return finish(400, {"error": "body is not valid JSON"}, extra=cors_headers)

        if not isinstance(body, dict):
            return finish(400, {"error": "JSON body must be an object"}, extra=cors_headers)

        try:
            status, payload = route("POST", path, body)
        except (ValueError, KeyError, TypeError, IronTaxError) as exc:
            return finish(400, {"error": f"{type(exc).__name__}: {exc}"}, extra=cors_headers)
        except Exception as exc:
            error_note = f"{type(exc).__name__}: {exc}"
            return finish(500, {"error": "internal server error", "request_id": request_id}, extra=cors_headers)
        return finish(status, payload, extra=cors_headers)

    return finish(405, {"error": "method not allowed"}, extra=[*cors_headers, ("Allow", "GET, POST, OPTIONS")])


class _PayloadTooLarge(Exception):
    pass


class _UnsupportedTransferEncoding(Exception):
    pass


# ---------------------------------------------------------------------------- WSGI application
def make_wsgi_app(
    *,
    api_key: str | None = None,
    require_auth: bool | None = None,
    allowed_hosts: str | set[str] | list[str] | tuple[str, ...] | None = None,
    cors_origins: str | set[str] | list[str] | tuple[str, ...] | None = None,
    bind_host: str | None = None,
):
    """Build a PEP 3333 WSGI application for Gunicorn/uWSGI sharing the exact REST + MCP core."""

    def app(environ: dict, start_response):
        method = str(environ.get("REQUEST_METHOD", "GET")).upper()
        path = environ.get("PATH_INFO", "/") or "/"
        qs = environ.get("QUERY_STRING", "")
        raw_path = f"{path}?{qs}" if qs else path

        headers: dict[str, str] = {}
        if environ.get("CONTENT_TYPE"):
            headers["content-type"] = str(environ["CONTENT_TYPE"])
        if environ.get("CONTENT_LENGTH"):
            headers["content-length"] = str(environ["CONTENT_LENGTH"])
        for k, v in environ.items():
            if k.startswith("HTTP_"):
                headers[k[5:].lower().replace("_", "-")] = str(v)
        if "host" not in headers and environ.get("SERVER_NAME"):
            port = environ.get("SERVER_PORT", "")
            headers["host"] = f"{environ['SERVER_NAME']}:{port}" if port else str(environ["SERVER_NAME"])

        stream = environ.get("wsgi.input")

        def read_body(cl_val: int | None, limit: int) -> bytes:
            if stream is None:
                return b""
            if cl_val is not None:
                if cl_val == 0:
                    return b""
                return stream.read(cl_val)
            # Chunked / unknown Content-Length (handled by Gunicorn): bounded streaming read
            chunks = []
            total = 0
            while True:
                chunk = stream.read(min(65536, limit - total + 1))
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise _PayloadTooLarge()
                chunks.append(chunk)
            return b"".join(chunks)

        eff_bind = bind_host if bind_host is not None else str(environ.get("SERVER_NAME") or "")
        client_addr = str(environ.get("REMOTE_ADDR") or "-")
        status, resp_headers, data = _handle_request(
            method, raw_path, headers, read_body, client_addr,
            api_key=api_key, require_auth=require_auth, allowed_hosts=allowed_hosts,
            cors_origins=cors_origins, bind_host=eff_bind,
        )
        try:
            phrase = HTTPStatus(status).phrase
        except ValueError:
            phrase = "Status"
        resp_headers = [("Server", f"IronTax/{__version__}"), *resp_headers]
        start_response(f"{status} {phrase}", resp_headers)
        return [data]

    return app


wsgi_app = make_wsgi_app()


# ---------------------------------------------------------------------------- stdlib server
class Handler(BaseHTTPRequestHandler):
    server_version = f"IronTax/{__version__}"
    sys_version = ""

    def version_string(self) -> str:
        return self.server_version

    def setup(self):
        super().setup()
        timeout = getattr(self.server, "socket_timeout", DEFAULT_SOCKET_TIMEOUT)
        if timeout:
            self.request.settimeout(timeout)

    def log_message(self, fmt, *args):  # access logging is emitted as structured JSON in _handle_request
        pass

    def _headers_dict(self) -> dict[str, str]:
        return {k.lower(): v for k, v in self.headers.items()}

    def _read_body(self, cl_val: int | None, limit: int) -> bytes:
        if (self.headers.get("Transfer-Encoding") or "").strip():
            raise _UnsupportedTransferEncoding()
        if not cl_val:
            return b""
        if cl_val > limit:
            raise _PayloadTooLarge()
        return self.rfile.read(cl_val)

    def _handle(self, method: str) -> None:
        cfg = getattr(self.server, "irontax_config", {})
        client_addr = self.client_address[0] if self.client_address else "-"
        status, hdrs, data = _handle_request(
            method, self.path, self._headers_dict(), self._read_body, client_addr,
            api_key=cfg.get("api_key"),
            require_auth=cfg.get("require_auth"),
            allowed_hosts=cfg.get("allowed_hosts"),
            cors_origins=cfg.get("cors_origins"),
            bind_host=cfg.get("bind_host"),
        )
        self.send_response(status)
        for k, v in hdrs:
            self.send_header(k, v)
        self.end_headers()
        if data:
            self.wfile.write(data)

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_OPTIONS(self):
        self._handle("OPTIONS")


class IronTaxHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def __init__(self, server_address, handler_cls=Handler, *, socket_timeout: float = DEFAULT_SOCKET_TIMEOUT,
                 irontax_config: dict[str, Any] | None = None):
        self.socket_timeout = socket_timeout
        self.irontax_config = irontax_config or {}
        super().__init__(server_address, handler_cls)


def make_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    api_key: str | None = None,
    require_auth: bool | None = None,
    allowed_hosts: str | set[str] | list[str] | tuple[str, ...] | None = None,
    cors_origins: str | set[str] | list[str] | tuple[str, ...] | None = None,
    socket_timeout: float = DEFAULT_SOCKET_TIMEOUT,
) -> IronTaxHTTPServer:
    cfg = {
        "api_key": api_key,
        "require_auth": require_auth,
        "allowed_hosts": allowed_hosts,
        "cors_origins": cors_origins,
        "bind_host": host,
    }
    return IronTaxHTTPServer((host, port), Handler, socket_timeout=socket_timeout, irontax_config=cfg)


def serve(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    api_key: str | None = None,
    require_auth: bool | None = None,
    allowed_hosts: str | set[str] | list[str] | tuple[str, ...] | None = None,
    cors_origins: str | set[str] | list[str] | tuple[str, ...] | None = None,
) -> None:
    srv = make_server(host, port, api_key=api_key, require_auth=require_auth,
                      allowed_hosts=allowed_hosts, cors_origins=cors_origins)
    prev_term = None

    def _on_sigterm(signum, frame):
        threading.Thread(target=srv.shutdown, daemon=True).start()

    if hasattr(signal, "SIGTERM") and threading.current_thread() is threading.main_thread():
        try:
            prev_term = signal.signal(signal.SIGTERM, _on_sigterm)
        except (ValueError, OSError):
            prev_term = None

    print(f"IronTax {__version__} on http://{host}:{port}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        if prev_term is not None:
            try:
                signal.signal(signal.SIGTERM, prev_term)
            except (ValueError, OSError):
                pass
