"""Exports for the other Iron tools. IronTax stays usable on its own; these only read a work product.

* ``to_irontrace(wp)``: one resolution as an IronTrace v1 run (JSONL; IronTools docs/IRONTRACE.md),
  so the Flight Recorder can replay it and other tools can verify or distill it independently.
* ``to_workpaper_csv(wp)``: the calculation trace as one table (one row per computed line), a data
  source IronXL can bind to a workpaper region.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import time

from . import __version__
from .money import to_jsonable


def _as_dict(wp) -> dict:
    return wp.to_dict() if hasattr(wp, "to_dict") else wp


def to_irontrace(wp, ts: float | None = None) -> str:
    d = _as_dict(wp)
    calc = d["calculation"]
    facts = to_jsonable(d["facts"])
    run_id = "irontax-" + hashlib.sha256(json.dumps([d["meta"], facts], sort_keys=True, default=str)
                                         .encode()).hexdigest()[:16]
    base = time.time() if ts is None else ts
    events: list[dict] = []

    def emit(type_: str, data: dict, **extra) -> None:
        events.append({"v": 1, "run_id": run_id, "seq": len(events), "ts": round(base + len(events) / 1000, 3),
                       "type": type_, **extra, "data": data})

    meta = d.get("meta") or {}
    question = meta.get("question") or f"Resolve tax year {calc['tax_year']} case"
    emit("run_start", {"goal": question, "agent": "irontax", "inputs": {"tax_year": calc["tax_year"], "facts": facts},
                       "env": {"irontax_version": __version__,
                               "knowledge_sha256": meta.get("knowledge_sha256", ""),
                               "return": meta.get("return", "1040"),
                               "jurisdiction": meta.get("jurisdiction", "US")}})
    for st in d["stages"]:
        emit("observation", {"source": f"irontax.stage.{st['stage']}", "content": st["detail"]})
    for i, step in enumerate(calc["trace"], 1):
        call_id = f"c{i}"
        emit("tool_call", {"tool": step["rule"], "call_id": call_id,
                           "args": {"step": step["step"], "line": step["line"], "expr": step["expr"],
                                    "used": step["used"]}}, span_id=f"s{i}")
        emit("tool_result", {"call_id": call_id, "ok": True, "output": step["result"], "latency_ms": 0.0}, span_id=f"s{i}")
    for c in d["conclusions"]:
        emit("decision", {"thought": f"classify {c['name']}: " + ("; ".join(c["reasons"]) or "no open reasons"),
                          "options": ["established", "conditional", "uncertain", "unsupported"],
                          "chosen": c["classification"]})
    status = ("success" if d["releasable"]
              else "unsupported" if d["classification"] == "unsupported"
              else "blocked")
    emit("run_end", {"status": status, "summary": f"{d['classification_label']}; releasable={d['releasable']}",
                     "outcome": {"classification": d["classification"], "releasable": d["releasable"],
                                 "values": calc["values"], "missing_facts": d.get("missing_facts", []),
                                 "inference": d["inference"]}})
    return "".join(json.dumps(e, default=str) + "\n" for e in events)


WORKPAPER_COLUMNS = ["seq", "rule", "rule_version", "step", "form_line", "expression", "inputs", "result",
                     "authorities", "note"]
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value):
    """Neutralize spreadsheet formula prefixes on string cells (Excel/IronXL CSV injection defense)."""
    if isinstance(value, str) and value:
        stripped = value.lstrip(" ")
        if value[0] in _CSV_FORMULA_PREFIXES or (stripped and stripped[0] in ("=", "+", "-", "@")):
            return "'" + value
    return value


def to_workpaper_csv(wp) -> str:
    calc = _as_dict(wp)["calculation"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(WORKPAPER_COLUMNS)
    for i, s in enumerate(calc["trace"], 1):
        row = [i, s["rule"], s["version"], s["step"], s["line"], s["expr"],
               json.dumps(s["used"], sort_keys=True, default=str), s["result"], ";".join(s["authorities"]),
               "; ".join(x for x in (s.get("note", ""), s.get("exception") or "") if x)]
        w.writerow([_csv_safe(cell) for cell in row])
    return buf.getvalue()
