"""Starter watchdog (TODO 11.6): re-fetch every stored source and look for newer IRS releases.

``watch(kb)`` changes nothing in ``knowledge/``: a human reviews the report and ingests anything new through
``irontax sources add`` (CLAUDE.md rule 1). For each stored source it fetches the recorded URL and reports:

* ``unchanged``: the bytes have the SHA-256 recorded when the snapshot was taken;
* ``changed``: they differ. The entry carries ``sources.impact`` (authorities quoting the source, the rules and
  planning actions citing them) and, when the new document's text can be extracted, the excerpts it would break,
  so the change feeds the revalidation of TODO 1.8. A snapshot with little text that now has much more is marked
  ``placeholder_filled`` (a placeholder page that now holds the real document);
* ``placeholder``: the URL now serves something other than the PDF it served (a page in place of the document);
* ``unreachable``: the fetch failed (the error is given).

Two release probes look for documents IronTax does not have yet:

* an early-release draft (``/pub/irs-dft/<name>--dft.pdf``) is checked against its final URL
  (``/pub/irs-pdf/<name>.pdf``): ``final_names_year`` says whether the top of the final names the draft's year,
  which is how a final release is told from last year's edition still posted there (TODO 12.19);
* a prior-year document (``/pub/irs-prior/<name>--YYYY.pdf``) is checked for the year after the latest year of it
  stored: a newer year of a form, publication or instruction IronTax cites.

A current-year URL (``/pub/irs-pdf/<name>.pdf``) is re-fetched like every other source, so a new revision posted
there shows as ``changed``.

``write_report`` (``irontax watch --report``) saves the report as ``knowledge/watch/<date>.json`` and ``.md``, with the
benchmark cases each changed source may affect (TODO 11.8).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable

from .authority import normalize

USER_AGENT = "irontax-watch"
DRAFT = re.compile(r"^(https://www\.irs\.gov/pub/)irs-dft/([a-z0-9]+)--dft\.pdf$")
PRIOR = re.compile(r"^(https://www\.irs\.gov/pub/irs-prior/[a-z0-9]+)--(\d{4})\.pdf$")
YEAR_IN_ID = re.compile(r"-(\d{4})(?:-draft)?(?:-[a-z]+)?$")
LITTLE_TEXT = 1000          # characters: a snapshot this short may be a placeholder


def fetch_url(url: str, timeout: int = 60) -> bytes:
    from .sources import follow_link

    def get(u: str) -> bytes:
        req = urllib.request.Request(u, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(50_000_001)
    return follow_link(url, get(url), get)


def _mode(extracted_with: str) -> str:
    if "-layout" in extracted_with:
        return "layout"
    if "-raw" in extracted_with:
        return "raw"
    return "flow"


def _check(s, kb, fetch: Callable[[str], bytes], extract, stored_text: Callable[[object], str]) -> dict:
    row = {"source": s.id, "url": s.url}
    try:
        data = fetch(s.url)
    except Exception as e:                      # network errors, HTTP errors, timeouts
        return {**row, "status": "unreachable", "error": f"{type(e).__name__}: {e}"}
    if hashlib.sha256(data).hexdigest() == s.original_sha256:
        return {**row, "status": "unchanged"}
    was_pdf = s.extracted_with.startswith(("pdftotext", "pypdf"))
    if was_pdf and data[:5] != b"%PDF-":
        return {**row, "status": "placeholder", "detail": "the URL no longer serves a PDF"}
    from .sources import impact
    out = {**row, "status": "changed", "new_sha256": hashlib.sha256(data).hexdigest(), "impact": impact(s.id, kb)}
    try:
        text, _ = extract(data, ".pdf" if was_pdf else ".txt", _mode(s.extracted_with))
    except Exception as e:
        out["extract_error"] = f"{type(e).__name__}: {e}"
        return out
    norm = normalize(text)
    out["broken_excerpts"] = [{"authority": a.id, "excerpt": ex[:120]} for a in kb.store.authorities.values()
                              if a.source_id == s.id for ex in a.excerpts if normalize(ex) not in norm]
    old = len(stored_text(s).strip())
    if old < LITTLE_TEXT and len(text.strip()) > 5 * max(old, 1):
        out["placeholder_filled"] = True
    return out


def _probe_draft(s, fetch, extract) -> dict | None:
    m = DRAFT.match(s.url)
    y = YEAR_IN_ID.search(s.id)
    if not m or not y:
        return None
    final = f"{m.group(1)}irs-pdf/{m.group(2)}.pdf"
    row = {"source": s.id, "year": int(y.group(1)), "final_url": final}
    try:
        data = fetch(final)
    except Exception as e:
        return {**row, "available": False, "error": f"{type(e).__name__}: {e}"}
    if data[:5] != b"%PDF-":
        return {**row, "available": False, "error": "not a PDF"}
    try:
        head = extract(data, ".pdf", "layout")[0][:600]
    except Exception as e:
        return {**row, "available": True, "final_names_year": None, "error": f"{type(e).__name__}: {e}"}
    return {**row, "available": True, "final_names_year": bool(re.search(rf"(?<!\d){row['year']}(?!\d)", head))}


def _probe_next_year(s, fetch, latest: int) -> dict | None:
    """``s`` is a prior-year document; ``latest`` the latest year of it stored. Probe the year after."""
    m = PRIOR.match(s.url)
    if not m:
        return None
    nxt = f"{m.group(1)}--{latest + 1}.pdf"
    try:
        data = fetch(nxt)
    except Exception:
        return None
    if data[:5] != b"%PDF-":
        return None
    return {"source": s.id, "year": latest + 1, "url": nxt}


def watch(kb, fetch: Callable[[str], bytes] = fetch_url, extract=None, only: Iterable[str] | None = None,
          sources: Iterable | None = None, probe: bool = True, workers: int = 4) -> dict:
    """Re-fetch the stored sources (``only`` some ids) and probe for newer releases. Changes nothing on disk."""
    if extract is None:
        from .sources import _extract as extract
    pool = list(sources if sources is not None else kb.store.sources.values())
    if only:
        wanted = set(only)
        missing = wanted - {s.id for s in pool}
        if missing:
            raise ValueError(f"no stored source {', '.join(sorted(missing))}")
        pool = [s for s in pool if s.id in wanted]

    def stored_text(s) -> str:
        path = kb.store.source_dir / s.file
        return path.read_text(encoding="utf-8") if path.exists() else ""

    latest: dict[str, int] = {}                 # prior-year document -> latest year stored
    for s in [*kb.store.sources.values(), *pool]:
        m = PRIOR.match(s.url)
        if m:
            latest[m.group(1)] = max(latest.get(m.group(1), 0), int(m.group(2)))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        checks = list(ex.map(lambda s: _check(s, kb, fetch, extract, stored_text), pool))
        drafts = [d for d in ex.map(lambda s: _probe_draft(s, fetch, extract), pool if probe else []) if d]
        seen, firsts = set(), []
        for s in pool:                          # one probe per document, for the year after its latest stored
            m = PRIOR.match(s.url)
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                firsts.append(s)
        newer = [d for d in ex.map(lambda s: _probe_next_year(s, fetch, latest[PRIOR.match(s.url).group(1)]),
                                   firsts if probe else []) if d]
    by = {k: [c for c in checks if c["status"] == k] for k in ("changed", "placeholder", "unreachable")}
    return {"date": _dt.date.today().isoformat(), "sources_checked": len(checks),
            "unchanged": sum(1 for c in checks if c["status"] == "unchanged"), **by,
            "drafts": drafts, "finals_released": [d for d in drafts if d.get("final_names_year")],
            "newer_years": newer,
            "note": "Nothing in knowledge/ was changed. Review each item and ingest with `irontax sources add` "
                    "(CLAUDE.md rule 1); `final_names_year` is a heuristic for a human to confirm."}


def render(report: dict) -> str:
    """The report as plain text."""
    lines = [f"irontax watch {report['date']}: {report['sources_checked']} sources checked, "
             f"{report['unchanged']} unchanged, {len(report['changed'])} changed, "
             f"{len(report['placeholder'])} placeholder, {len(report['unreachable'])} unreachable; "
             f"{len(report['drafts'])} drafts checked, {len(report['finals_released'])} final releases, "
             f"{len(report['newer_years'])} newer years"]
    for c in report["changed"]:
        imp = c["impact"]
        lines.append(f"CHANGED {c['source']} {c['url']}: {len(imp['authorities'])} authorities, "
                     f"{len(imp['rules'])} rules, {len(c.get('broken_excerpts', []))} broken excerpts"
                     + (" (placeholder now filled)" if c.get("placeholder_filled") else ""))
    for c in report["placeholder"]:
        lines.append(f"PLACEHOLDER {c['source']} {c['url']}: {c['detail']}")
    for c in report["unreachable"]:
        lines.append(f"UNREACHABLE {c['source']} {c['url']}: {c['error']}")
    for d in report["finals_released"]:
        lines.append(f"FINAL RELEASED {d['source']}: {d['final_url']} names {d['year']}")
    for d in report["newer_years"]:
        lines.append(f"NEWER YEAR {d['source']}: {d['url']}")
    lines.append(report["note"])
    return "\n".join(lines)


def affected_cases(report: dict, kb, cases: list[dict]) -> dict[str, list[str]]:
    """Benchmark cases each changed source may affect, by id.

    A case is affected when it is source-proven from that source, or when one of its expected values is a step or
    output of a rule citing the source."""
    out = {}
    for c in report["changed"]:
        names = set()
        for rid in c["impact"]["rules"]:
            r = kb.registry.rules.get(rid)
            if r is not None:
                names |= set(r.outputs) | set(r.steps)
        out[c["source"]] = sorted(case["id"] for case in cases
                                  if (case.get("evidence") or {}).get("source_id") == c["source"]
                                  or names & set((case.get("expect") or {}).get("values", {})))
    return out


def write_report(report: dict, kb, directory, cases: list[dict]) -> list:
    """Write ``<date>.json`` and ``<date>.md`` under ``directory``. Returns the two paths."""
    from pathlib import Path
    import json
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    full = {**report, "affected_benchmark_cases": affected_cases(report, kb, cases)}
    jpath, mpath = d / f"{report['date']}.json", d / f"{report['date']}.md"
    jpath.write_text(json.dumps(full, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    md = [f"# IronTax watch report, {report['date']}", "", render(report).splitlines()[0], ""]
    if report["changed"]:
        md += ["## Changed sources", "", "| Source | Authorities | Rules | Broken excerpts | Benchmark cases |",
               "|---|---|---|---|---|"]
        for c in report["changed"]:
            imp = c["impact"]
            md.append(f"| [{c['source']}]({c['url']}) | {', '.join(imp['authorities']) or '-'} | "
                      f"{', '.join(imp['rules']) or '-'} | {len(c.get('broken_excerpts', []))} | "
                      f"{', '.join(full['affected_benchmark_cases'][c['source']]) or '-'} |")
        md.append("")
    for key, head in (("placeholder", "Placeholders"), ("unreachable", "Unreachable")):
        if report[key]:
            md += [f"## {head}", ""] + [f"- [{c['source']}]({c['url']}): {c.get('detail') or c.get('error')}"
                                        for c in report[key]] + [""]
    if report["finals_released"]:
        md += ["## Final releases of stored drafts", ""] + [
            f"- {x['source']}: [{x['final_url']}]({x['final_url']}) names {x['year']}" for x in report["finals_released"]] + [""]
    if report["newer_years"]:
        md += ["## Newer years of stored documents", ""] + [
            f"- {x['source']}: [{x['url']}]({x['url']})" for x in report["newer_years"]] + [""]
    md += [report["note"], ""]
    mpath.write_text("\n".join(md), encoding="utf-8")
    return [jpath, mpath]
