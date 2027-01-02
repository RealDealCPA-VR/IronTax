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
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable

from .authority import normalize
from .errors import IronTaxError

USER_AGENT = "Mozilla/5.0 (compatible; IronTaxWatch/1.0; +https://www.irs.gov/; official-tax-source-monitor)"
DRAFT = re.compile(r"^(https://www\.irs\.gov/pub/)irs-dft/([a-z0-9]+)--dft\.pdf$")
CURRENT = re.compile(r"^(https://www\.irs\.gov/pub/)irs-pdf/([a-z0-9]+)\.pdf$")
PRIOR = re.compile(r"^(https://www\.irs\.gov/pub/irs-prior/[a-z0-9]+)--(\d{4})\.pdf$")
YEAR_IN_ID = re.compile(r"-(\d{4})(?:-\d{2})?(?:-draft)?(?:-[a-z]+)?$")
LITTLE_TEXT = 1000          # characters: a snapshot this short may be a placeholder
RETRIABLE_HTTP = frozenset({429, 500, 502, 503, 504})
_MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
          r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")


class _HostRateLimiter:
    """Thread-safe polite per-host rate limiter."""

    def __init__(self):
        self._lock = threading.Lock()
        self._last: dict[str, float] = {}

    def wait(self, url: str, min_interval: float, *,
             clock: Callable[[], float] = time.monotonic,
             sleep: Callable[[float], None] = time.sleep) -> None:
        if min_interval <= 0:
            return
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        if not host:
            return
        with self._lock:
            now = clock()
            prev = self._last.get(host)
            delay = (prev + min_interval - now) if prev is not None else 0.0
            if delay > 0:
                self._last[host] = prev + min_interval
            else:
                self._last[host] = now
        if delay > 0:
            sleep(delay)

    def reset(self) -> None:
        with self._lock:
            self._last.clear()


_RATE_LIMITER = _HostRateLimiter()


def _retry_after(err: urllib.error.HTTPError, default: float) -> float:
    hdrs = getattr(err, "headers", None)
    if hdrs is not None:
        val = hdrs.get("Retry-After")
        if val is not None:
            try:
                return min(60.0, max(0.0, float(val)))
            except ValueError:
                pass
    return default


def fetch_url(url: str, timeout: int = 60, *, retries: int = 3, backoff: float = 1.0,
              rate_limit: float = 0.25, sleep: Callable[[float], None] = time.sleep,
              opener=None, allow_untrusted: bool = False) -> bytes:
    """Fetch an official URL with MAX_BYTES enforcement, retries with backoff, rate limiting, and SSRF checks."""
    from .sources import MAX_BYTES, follow_link, safe_opener, validate_url

    validate_url(url, allow_untrusted=allow_untrusted)
    op = opener or safe_opener(allow_untrusted=allow_untrusted, allow_dawson_s3=True)

    def get(u: str) -> bytes:
        validate_url(u, allow_untrusted=allow_untrusted, allow_dawson_s3=True)
        last_exc: Exception | None = None
        for attempt in range(max(1, retries + 1)):
            _RATE_LIMITER.wait(u, rate_limit, sleep=sleep)
            req = urllib.request.Request(u, headers={"User-Agent": USER_AGENT})
            try:
                with op.open(req, timeout=timeout) as r:
                    data = r.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise IronTaxError(f"response from {u} exceeds {MAX_BYTES} bytes")
                return data
            except urllib.error.HTTPError as e:
                last_exc = e
                if e.code in RETRIABLE_HTTP and attempt < retries:
                    delay = _retry_after(e, backoff * (2 ** attempt))
                    if delay > 0:
                        sleep(delay)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last_exc = e
                if attempt < retries:
                    delay = backoff * (2 ** attempt)
                    if delay > 0:
                        sleep(delay)
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    return follow_link(url, get(url), get, allow_untrusted=allow_untrusted)


def _mode(extracted_with: str) -> str:
    if "-layout" in extracted_with:
        return "layout"
    if "-raw" in extracted_with:
        return "raw"
    return "flow"


def _source_year(source_id: str) -> int | None:
    m = YEAR_IN_ID.search(source_id)
    return int(m.group(1)) if m else None


def final_names_year(head: str, year: int) -> bool:
    """True when the header/cover banner of a PDF identifies tax year ``year``.

    Avoids false positives from incidental cover publication dates (e.g. ``Feb 25, 2026`` on 2025 Form 1040
    instructions), fiscal/tax-period ending dates (e.g. ``ending on June 30, 2026``), ``What's New`` notes,
    or guidance citations (e.g. ``Notice 2026-3``).
    """
    y = str(year)
    # Explicit tax-year cover banners (handles 2-column publications where 'Future Developments' or 'Contents'
    # appears alongside the cover title).
    explicit = (
        rf"\bFor\s+use\s+in\s+(?:preparing\s+)?{y}(?:\s*Returns\b|(?!\d))",
        rf"(?:^|\n)\s*{y}\s*Returns\b",
        rf"\bInstructions\s+for\s+(?:Form|Schedule)[^\n]{{0,60}}\({y}\)",
        rf"(?:^|\n)\s*{y}\s+(?:Instructions\s+for|Form\s+|Schedule\s+)",
        rf"(?:^|\n)\s*TAXABLE\s+YEAR[^\n]*\n\s*{y}\b",
        rf"\bFor\s+the\s+year\s+Jan\.\s*1[^\n]{{0,20}}{y}\b",
    )
    for pat in explicit:
        if re.search(pat, head, re.I):
            return True
    # Otherwise inspect only the cover/banner text preceding body prose sections (and bilingual coversheet repeats).
    cut = re.split(
        r"\b(?:What[’']s\s+New|Future\s+Developments|Section\s+references|Contents\b|Reminders\b|Nota\s*:)",
        head, maxsplit=1, flags=re.I,
    )[0]
    cleaned = re.sub(rf"\b{_MONTH}\.?\s+\d{{1,2}}\s*,\s*\d{{4}}\b", " ", cut, flags=re.I)
    cleaned = re.sub(r"\b(?:ending\s+(?:on\s+)?|termina\s+el\s+|year\s+end\s*:?\s*)[^\n.]{0,45}\b\d{4}\b", " ", cleaned, flags=re.I)
    cleaned = re.sub(r"\b(?:Notice|Rev\.\s*(?:Proc|Rul)\.?|Announcement|T\.D\.)\s+\d{4}-\d+\b", " ", cleaned, flags=re.I)
    cleaned = re.sub(r"\b(?:filed|due|before|after)\s+(?:in\s+)?\d{4}\b", " ", cleaned, flags=re.I)
    return bool(re.search(rf"(?<!\d){y}(?!\d)", cleaned))


def _check(s, kb, fetch: Callable[[str], bytes], extract, stored_text: Callable[[object], str]) -> dict:
    row = {"source": s.id, "url": s.url}
    try:
        data = fetch(s.url)
    except Exception as e:                      # network errors, HTTP errors, timeouts, oversize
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
    yr = _source_year(s.id)
    if not m or yr is None:
        return None
    final = f"{m.group(1)}irs-pdf/{m.group(2)}.pdf"
    row = {"source": s.id, "year": yr, "final_url": final}
    try:
        data = fetch(final)
    except Exception as e:
        return {**row, "available": False, "error": f"{type(e).__name__}: {e}"}
    if data[:5] != b"%PDF-":
        return {**row, "available": False, "error": "not a PDF"}
    try:
        head = extract(data, ".pdf", "layout")[0][:1000]
    except Exception as e:
        return {**row, "available": True, "final_names_year": None, "error": f"{type(e).__name__}: {e}"}
    return {**row, "available": True, "final_names_year": final_names_year(head, yr)}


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


def _partition_mutable_collisions(pool: list, all_sources: list) -> tuple[list, list[dict]]:
    """Separate stale prior-year sources sharing a mutable URL with a newer stored edition.

    When multiple stored sources share the same URL with *different* ``original_sha256`` values
    (e.g. ``irs-i6251-2025`` and ``irs-i6251-2026`` both pointing to ``irs-pdf/i6251.pdf``), only the
    newest edition's hash is checked against the live URL; older colliding editions are surfaced in
    ``mutable_url_warnings`` so they neither mask current-year revisions nor cause permanent ``CHANGED`` failures.
    """
    by_url: dict[str, list] = {}
    for s in all_sources:
        by_url.setdefault(s.url, []).append(s)
    stale_reason: dict[str, dict] = {}
    for url, group in by_url.items():
        if len({s.original_sha256 for s in group}) <= 1:
            continue
        ranked = sorted(group, key=lambda x: (_source_year(x.id) or 0, x.retrieved or "", x.id), reverse=True)
        newest = ranked[0]
        for s in ranked[1:]:
            if s.original_sha256 != newest.original_sha256:
                stale_reason[s.id] = {
                    "source": s.id,
                    "url": url,
                    "superseded_by": newest.id,
                    "detail": f"prior edition pinned to mutable URL shared with {newest.id}; pin to irs-prior/",
                }
    active, warnings = [], []
    for s in pool:
        if s.id in stale_reason:
            warnings.append(stale_reason[s.id])
        else:
            active.append(s)
    return active, warnings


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

    # Deduplicate by source ID, preferring any explicit overrides in `pool`.
    all_by_id = {**kb.store.sources, **{s.id: s for s in pool}}
    all_sources = list(all_by_id.values())

    # Detect mutable URL collisions (same URL, multiple recorded hashes).
    active_pool, mutable_warnings = _partition_mutable_collisions(pool, all_sources)

    # Track stored final (non-draft) years per IRS stem across BOTH irs-prior/ and irs-pdf/.
    cited_sources = {a.source_id for a in kb.store.authorities.values() if a.source_id}
    stored_final_years: dict[str, set[int]] = {}
    latest_by_stem: dict[str, int] = {}
    for s in all_sources:
        mp = PRIOR.match(s.url)
        mc = CURRENT.match(s.url)
        if mp:
            stem = mp.group(1).rsplit("/", 1)[-1]
            yr = int(mp.group(2))
            if "-draft" not in s.id:
                stored_final_years.setdefault(stem, set()).add(yr)
                latest_by_stem[stem] = max(latest_by_stem.get(stem, 0), yr)
        elif mc and "-draft" not in s.id:
            stem = mc.group(2)
            yr = _source_year(s.id)
            if yr is not None:
                stored_final_years.setdefault(stem, set()).add(yr)
                latest_by_stem[stem] = max(latest_by_stem.get(stem, 0), yr)

    # Per-run URL memoization so paired layout/raw snapshots sharing an identical URL fetch only once.
    cache_lock = threading.Lock()
    url_events: dict[str, threading.Event] = {}
    url_results: dict[str, tuple[bool, object]] = {}

    def cached_fetch(u: str) -> bytes:
        with cache_lock:
            ev = url_events.get(u)
            if ev is None:
                ev = threading.Event()
                url_events[u] = ev
                owner = True
            else:
                owner = False
        if owner:
            try:
                res = fetch(u)
            except Exception as exc:
                url_results[u] = (False, exc)
            else:
                url_results[u] = (True, res)
            finally:
                ev.set()
        else:
            ev.wait()
        ok, payload = url_results[u]
        if ok:
            return payload  # type: ignore[return-value]
        raise payload       # type: ignore[misc]

    # Select draft sources to probe: skip unreferenced -draft entries whose non-draft final edition is already stored.
    draft_candidates = []
    skipped_drafts = 0
    if probe:
        for s in pool:
            md = DRAFT.match(s.url)
            if not md:
                continue
            stem = md.group(2)
            yr = _source_year(s.id)
            if s.id not in cited_sources and yr is not None and yr in stored_final_years.get(stem, ()):
                skipped_drafts += 1
                continue
            draft_candidates.append(s)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        checks = list(ex.map(lambda s: _check(s, kb, cached_fetch, extract, stored_text), active_pool))
        drafts = [d for d in ex.map(lambda s: _probe_draft(s, cached_fetch, extract), draft_candidates) if d]
        seen, firsts = set(), []
        for s in pool:                          # one probe per prior-year document, for the year after its latest stored
            m = PRIOR.match(s.url)
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                firsts.append(s)
        newer = [
            d for d in ex.map(
                lambda s: _probe_next_year(s, cached_fetch, latest_by_stem[PRIOR.match(s.url).group(1).rsplit("/", 1)[-1]]),
                firsts if probe else [],
            ) if d
        ]
    by = {k: [c for c in checks if c["status"] == k] for k in ("changed", "placeholder", "unreachable")}
    return {"date": _dt.date.today().isoformat(), "sources_checked": len(checks),
            "unchanged": sum(1 for c in checks if c["status"] == "unchanged"), **by,
            "mutable_url_warnings": mutable_warnings,
            "drafts": drafts, "skipped_drafts": skipped_drafts,
            "finals_released": [d for d in drafts if d.get("final_names_year")],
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
    for w in report.get("mutable_url_warnings", []):
        lines.append(f"MUTABLE URL {w['source']} {w['url']}: {w['detail']}")
    for d in report["finals_released"]:
        lines.append(f"FINAL RELEASED {d['source']}: {d['final_url']} names {d['year']}")
    for d in report["newer_years"]:
        lines.append(f"NEWER YEAR {d['source']}: {d['url']}")
    lines.append(report["note"])
    return "\n".join(lines)


def _case_expected_keys(case: dict) -> set[str]:
    """Expected value keys from both single-year (`expect.values`) and multiyear (`expect.years` / `years[]`) cases."""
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


def affected_cases(report: dict, kb, cases: list[dict]) -> dict[str, list[str]]:
    """Benchmark cases each changed source may affect, by id.

    A case is affected when it is source-proven from that source, or when one of its expected values (including
    multiyear ``expect.years`` / ``years[]`` expectations) is a step or output of a rule citing the source."""
    out = {}
    for c in report["changed"]:
        names = set()
        for rid in c["impact"]["rules"]:
            r = kb.registry.rules.get(rid)
            if r is not None:
                names |= set(r.outputs) | set(r.steps)
        out[c["source"]] = sorted(case["id"] for case in cases
                                  if c["source"] in _case_source_ids(case)
                                  or bool(names & _case_expected_keys(case)))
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
    if report.get("mutable_url_warnings"):
        md += ["## Mutable URL warnings", ""] + [
            f"- [{w['source']}]({w['url']}): {w['detail']}" for w in report["mutable_url_warnings"]] + [""]
    if report["finals_released"]:
        md += ["## Final releases of stored drafts", ""] + [
            f"- {x['source']}: [{x['final_url']}]({x['final_url']}) names {x['year']}" for x in report["finals_released"]] + [""]
    if report["newer_years"]:
        md += ["## Newer years of stored documents", ""] + [
            f"- {x['source']}: [{x['url']}]({x['url']})" for x in report["newer_years"]] + [""]
    md += [report["note"], ""]
    mpath.write_text("\n".join(md), encoding="utf-8")
    return [jpath, mpath]
