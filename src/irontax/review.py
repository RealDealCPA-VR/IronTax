"""Reviewer sign-off and the client-file memo.

Sign-off (who approved what, when) is stored inside the work product JSON. Each record holds a
SHA-256 of the work product as it was reviewed, so any later change makes the sign-off *stale*.
The engine cannot sign its own work, and an approval cannot override a firm policy that blocks
release: the escalations must be resolved (and the case re-run) first.

``to_html`` renders a work product (signed or not) as a standalone, printable HTML memo.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import html
import json

from .compliance import LABELS
from .errors import IronTaxError

DECISIONS = ("approved", "changes_requested", "rejected")


def content_hash(wp: dict) -> str:
    body = {k: v for k, v in wp.items() if k != "signoffs"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def sign_off(wp: dict, reviewer: str, decision: str, role: str = "", notes: str = "",
             scope: list[str] | None = None) -> dict:
    """Append a sign-off to ``wp`` (a work product dict) and return the record."""
    reviewer = (reviewer or "").strip()
    if not reviewer or reviewer.lower().startswith("irontax"):
        raise IronTaxError("a sign-off needs a named human reviewer; the engine cannot sign its own work")
    if decision not in DECISIONS:
        raise IronTaxError(f"decision must be one of {', '.join(DECISIONS)}")
    names = {c["name"] for c in wp.get("conclusions", [])}
    scope = scope or ["all"]
    unknown = [s for s in scope if s != "all" and s not in names]
    if unknown:
        raise IronTaxError(f"scope names unknown conclusions: {', '.join(unknown)}")
    if decision == "approved":
        blocks = [p for p in wp.get("policy_actions", []) if p.get("action") == "block"]
        if blocks:
            raise IronTaxError("cannot approve: blocked by firm policy (" + "; ".join(
                p.get("policy", p.get("id", "?")) for p in blocks) + "). Resolve the escalations and re-run first.")
        if not wp.get("conclusions"):
            raise IronTaxError("cannot approve: work product has no conclusions. Resolve the escalations and re-run first.")
        if wp.get("classification") in ("uncertain", "unsupported"):
            raise IronTaxError(f"cannot approve: work product classification is {wp['classification']!r}. "
                               "Resolve the escalations and re-run first.")
        if wp.get("releasable") is False:
            raise IronTaxError("cannot approve: work product is not releasable. Resolve the escalations and re-run first.")
    rec = {"reviewer": reviewer, "role": role, "decision": decision, "scope": scope, "notes": notes,
           "at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
           "content_sha256": content_hash(wp)}
    wp.setdefault("signoffs", []).append(rec)
    return rec


def signoff_status(wp: dict) -> list[dict]:
    current = content_hash(wp)
    return [{**s, "valid": s["content_sha256"] == current} for s in wp.get("signoffs", [])]


# ---------------------------------------------------------------------------- memo
_CSS = """body{font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;max-width:900px;margin:2em auto;color:#111;padding:0 1em}
h1{font-size:22px}h2{font-size:16px;margin-top:1.6em;border-bottom:1px solid #ccc}
table{border-collapse:collapse;width:100%;font-size:13px}td,th{border:1px solid #ddd;padding:4px 6px;text-align:left;vertical-align:top}
.num{text-align:right;white-space:nowrap}.muted{color:#555}.badge{padding:1px 6px;border-radius:8px;font-size:12px;color:#fff}
.established{background:#166534}.conditional{background:#a16207}.uncertain{background:#c2410c}.unsupported{background:#991b1b}
code{font-size:12px}.stale{color:#991b1b}@media print{body{margin:0}a{color:inherit}}"""


def _e(x) -> str:
    return html.escape("" if x is None else str(x))


def _money(v) -> str:
    if isinstance(v, bool) or v is None:
        return _e(v if v is not None else "—")
    if isinstance(v, (int, float)):
        return f"{v:,.2f}"
    return _e(v)


def _list(title: str, items: list[str]) -> str:
    return f"<h2>{_e(title)}</h2><ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>" if items else ""


def to_html(wp: dict) -> str:
    m = wp["meta"]
    p = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>IronTax memo {_e(m.get('case_id') or '')} "
         f"TY{_e(m['tax_year'])}</title><style>{_CSS}</style></head><body>",
         f"<h1>Tax memorandum — tax year {_e(m['tax_year'])}</h1>"]
    if m.get("question"):
        p.append(f"<p><b>Question:</b> {_e(m['question'])}</p>")
    p.append(f"<p><b>Overall:</b> <span class='badge {_e(wp['classification'])}'>{_e(LABELS[wp['classification']])}</span> · "
             f"<b>Releasable:</b> {'yes' if wp['releasable'] else 'no (blocked by firm policy)'}<br>"
             f"<span class='muted'>IronTax {_e(m['irontax_version'])} · generated {_e(m['generated_at'])}"
             f"{' · case ' + _e(m['case_id']) if m.get('case_id') else ''}</span></p>")
    p.append("<h2>Conclusions</h2><table><tr><th>Item</th><th class='num'>Result</th><th>Classification</th><th>Why</th></tr>")
    for c in wp["conclusions"]:
        why = "; ".join(c["reasons"]) or (f"{len(c['conditions'])} condition(s)" if c["conditions"] else "")
        p.append(f"<tr><td>{_e(c['name'])}</td><td class='num'>{_money(c['value'])}</td>"
                 f"<td><span class='badge {_e(c['classification'])}'>{_e(c['label'])}</span></td><td>{_e(why)}</td></tr>")
    p.append("</table>")
    p.append(_list("Escalations", [f"[{_e(e['level'])}] {_e(e['kind'])}: {_e(e['action'])}" for e in wp["escalations"]]))
    conds = list(dict.fromkeys(x for c in wp["conclusions"] for x in c["conditions"]))
    p.append(_list("Conditions (assumed unless the client says otherwise)", [_e(x) for x in conds]))
    p.append(_list("Alternatives (client elections)", [
        f"{_e(a['election'])} = {_e(a['value'])}: total tax {_money(a['values'].get('total_tax'))}"
        for a in wp.get("alternatives", [])]))
    p.append(_list("Independent challenge", [f"{'PASS' if c['ok'] else 'FAIL'} {_e(c['id'])}: {_e(c['detail'])}"
                                             for c in wp.get("challenges", [])]))
    p.append("<h2>Calculation trace</h2><table><tr><th>Rule</th><th>Line</th><th>Expression</th><th class='num'>Result</th></tr>")
    for s in wp["calculation"]["trace"]:
        p.append(f"<tr><td>{_e(s['rule'])}</td><td>{_e(s['line'] or s['step'])}</td><td><code>{_e(s['expr'])}</code></td>"
                 f"<td class='num'>{_money(s['result'])}</td></tr>")
    p.append("</table>")
    p.append(_list("Authorities", [f"{_e(a['citation'])} — {_e(a['title'])} <span class='muted'>({_e(a['type'])}, "
                                   f"{'binding' if a['binding'] else 'interpretive'}, {_e(a['verification'])})</span>"
                                   for a in wp["authorities"]]))
    p.append(_list("Client decisions (documentation only)", [
        f"{_e(d['decision'])} — disclosed: {_e(', '.join(d['disclosed']) or 'nothing recorded')}"
        for d in wp.get("client_decisions", [])]))
    p.append(_list("Questions raised for the reviewer (model critic)", [_e(q) for q in wp.get("reviewer_questions", [])]))
    so = signoff_status(wp)
    p.append("<h2>Review and sign-off</h2>")
    if so:
        p.append("<table><tr><th>Reviewer</th><th>Role</th><th>Decision</th><th>Scope</th><th>When (UTC)</th><th>Notes</th></tr>")
        for s in so:
            stale = "" if s["valid"] else " <span class='stale'>(stale: work product changed after sign-off)</span>"
            p.append(f"<tr><td>{_e(s['reviewer'])}</td><td>{_e(s['role'])}</td><td>{_e(s['decision'])}{stale}</td>"
                     f"<td>{_e(', '.join(s['scope']))}</td><td>{_e(s['at'])}</td><td>{_e(s['notes'])}</td></tr>")
        p.append("</table>")
    else:
        p.append("<p class='stale'>Not reviewed. This memo is not tax advice until a qualified preparer signs off.</p>")
    p.append("</body></html>")
    return "\n".join(x for x in p if x)
