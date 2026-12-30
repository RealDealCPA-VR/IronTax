"""REST API and local GUI on the standard library's http.server.

Binds to 127.0.0.1 by default and rejects requests whose Host header is not local, so a web
page elsewhere cannot reach it through DNS rebinding. No authentication: it is a local tool.

  GET  /                      the GUI
  GET  /api/health | /api/capabilities | /api/facts | /api/rules | /api/rules/<id> | /api/authorities/<id>
  POST /api/calculate  {tax_year, facts, targets, include_trace?}
  POST /api/resolve    the whole case (as a case file: tax_year, facts, question?, partnership_k1s?, rentals?, ...),
                       format?: "json"|"markdown"
  POST /api/plan       {tax_year, facts, objective?, max_actions?, as_of?, calendar?}
  POST /api/extract    {documents: [{name, data: base64 PDF, owner?: "taxpayer"|"spouse", ira?: bool}]} -> facts
                       and Form 1099-B transactions from fillable IRS Forms W-2, 1098 and 1099 (irontax.documents;
                       needs pypdf)
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from .money import to_jsonable

MAX_BODY = 1_000_000
MAX_DOCUMENTS_BODY = 25_000_000   # /api/extract: base64 PDFs (a filled IRS W-2 is about 2.3 MB)
UI_FILE = Path(__file__).parent / "ui" / "index.html"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}


def route(method: str, path: str, body: dict | None) -> tuple[int, dict | str]:
    from .capabilities import capabilities, fact_schema
    from .knowledge import load_knowledge
    kb = load_knowledge()
    if method == "GET":
        if path == "/api/health":
            return 200, {"ok": True, "version": __version__}
        if path == "/api/capabilities":
            return 200, capabilities(kb)
        if path == "/api/facts":
            return 200, fact_schema(kb)
        if path == "/api/rules":
            return 200, {"rules": [r.summary() for r in kb.registry.rules.values()]}
        if path.startswith("/api/rules/"):
            r = kb.registry.rules.get(path.split("/", 3)[3])
            if r is None:
                return 404, {"error": "unknown rule"}
            return 200, {**r.summary(), "notes": r.notes,
                         "steps": [{"name": s.name, "line": s.line, "expr": s.expr.source} for s in r.steps.values()]}
        if path.startswith("/api/authorities/"):
            aid = path.split("/", 3)[3]
            if aid not in kb.store.authorities:
                return 404, {"error": "unknown authority"}
            return 200, kb.store.get(aid).to_dict()
        return 404, {"error": "not found"}
    if method == "POST":
        body = body or {}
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
            return 200, plan({k: body[k] for k in ("tax_year", "facts", "as_of", "calendar") if k in body}, kb,
                             objective=body.get("objective", "minimize_total_tax"),
                             max_actions=int(body.get("max_actions", 2))).to_dict()
        return 404, {"error": "not found"}
    return 405, {"error": "method not allowed"}


def extract(body: dict) -> dict:
    """The uploaded PDFs are written to a temporary folder only while they are read, then deleted."""
    import base64
    import re
    import tempfile
    from .documents import facts_from
    docs = body.get("documents")
    if not isinstance(docs, list) or not docs:
        raise ValueError("documents: a list of {name, data (base64 PDF), owner?, ira?}")
    with tempfile.TemporaryDirectory(prefix="irontax-docs-") as tmp:
        given = []
        for n, d in enumerate(docs, 1):
            name = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(str(d.get("name") or f"document-{n}.pdf")).name)[:100]
            path = Path(tmp) / f"{n}" / name
            path.parent.mkdir()
            path.write_bytes(base64.b64decode(str(d.get("data", "")), validate=True))
            given.append({"path": str(path), **{k: d[k] for k in ("owner", "ira") if k in d}})
        out = facts_from(given)
    return {"facts": {k: v.to_dict() for k, v in out["facts"].items()},
            "documents": [{**r, "path": Path(r["path"]).name} for r in out["documents"]],
            "transactions": out["transactions"], "not_placed": out["not_placed"]}


class Handler(BaseHTTPRequestHandler):
    server_version = f"IronTax/{__version__}"

    def log_message(self, fmt, *args):  # keep client data out of console logs
        pass

    def _local(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in LOCAL_HOSTS

    def _send(self, status: int, payload, content_type: str = "application/json") -> None:
        data = payload.encode("utf-8") if isinstance(payload, str) else \
            json.dumps(to_jsonable(payload), default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "non-local Host header refused"})
        if self.path in ("/", "/index.html"):
            return self._send(200, UI_FILE.read_text(encoding="utf-8"), "text/html")
        self._dispatch("GET", None)

    def do_POST(self):
        if not self._local():
            return self._send(403, {"error": "non-local Host header refused"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > (MAX_DOCUMENTS_BODY if self.path.split("?")[0] == "/api/extract" else MAX_BODY):
            return self._send(413, {"error": "request too large"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self._send(400, {"error": "body is not JSON"})
        self._dispatch("POST", body)

    def _dispatch(self, method, body):
        try:
            status, payload = route(method, self.path.split("?")[0], body)
        except Exception as exc:  # report errors as JSON; never crash the server
            status, payload = 400, {"error": f"{type(exc).__name__}: {exc}"}
        self._send(status, payload)


def make_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    srv = make_server(host, port)
    print(f"IronTax {__version__} on http://{host}:{port}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
