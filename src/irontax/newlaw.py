"""New-law watch (TODO 11.7): Federal-first US tax law change tracking across official feeds.

``scan`` reads official federal tax law listings and returns review entries; it changes nothing in ``knowledge/``.

Core feeds (always enabled by default):
* The Internal Revenue Bulletin index (``https://www.irs.gov/irb``) lists weekly bulletins; "Highlights of this issue"
  synopses are split into items (revenue procedures, revenue rulings, notices, announcements, Treasury decisions,
  proposed regulations).
* The Office of the Law Revision Counsel's classification table
  (``uscode.house.gov/classification/tbl<congress>pl_<session>.html``) lists public laws amending Title 26. During
  Jan–Mar, both the prior session (catching lame-duck Dec enactments) and the current session are checked, with
  pre-convening 404s on the new session handled gracefully.

Additional Federal-first feeds (selectable via ``feeds=...``, ``include_extra_feeds=True``, or env
``IRONTAX_NEWLAW_ALL_FEEDS=1``):
* Federal Register API (``federalregister.gov/api/v1/documents.json``) for IRS final & temporary rules / Treasury
  Decisions.
* IRS Newsroom RSS (``irs.gov/rss/irs-rss-news-releases.rss``) for quarterly underpayment interest rate Revenue
  Rulings (IRC §6621), annual inflation adjustments, and breaking IRS guidance.
* U.S. Tax Court opinions feed (DAWSON public API / RSS / HTML with graceful error isolation).

Optional persistent triage state (``state_path`` or ``IRONTAX_NEWLAW_STATE``) tracks newly-seen vs already-seen
items and prevents dropping IRB bulletins after >4-week server outages.
"""
from __future__ import annotations

import datetime as _dt
import html
import json
import os
import re
import tempfile
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable, Iterable

IRB_ORIGIN = "https://www.irs.gov"
IRB_INDEX = "https://www.irs.gov/irb"
CLASSIFICATION = "https://uscode.house.gov/classification/tbl{congress}pl_{session}.html"
STATUTE_URL = "https://www.govinfo.gov/app/details/PLAW-{congress}publ{number}"
FEDERAL_REGISTER_API = (
    "https://www.federalregister.gov/api/v1/documents.json"
    "?conditions%5Bagencies%5D%5B%5D=internal-revenue-service"
    "&conditions%5Btype%5D%5B%5D=RULE&per_page={limit}&order=newest"
)
IRS_NEWSROOM_RSS = "https://www.irs.gov/rss/irs-rss-news-releases.rss"
TAX_COURT_OPINIONS_URL = "https://public-api.dawson.ustaxcourt.gov/public-api/todays-opinions"

CORE_FEEDS = ("irb", "public_laws")
EXTRA_FEEDS = ("federal_register", "irs_newsroom", "tax_court")
ALL_FEEDS = CORE_FEEDS + EXTRA_FEEDS

BULLETIN = re.compile(r'href="((?:https://www\.irs\.gov)?/irb/(\d{4}-\d{2})_irb)"', re.I)
ITEM = re.compile(r"((?:Rev\. Proc\.|Rev\. Rul\.|Notice|Announcement|T\.D\.)\s+\d{4}-\d+|T\.D\.\s+\d+|REG-\d+-\d+)"
                  r"(?:\s*,\s*page\s+\d+)?\.\s")
# Matches 1- or 2-letter IRC suffixes (e.g. 45AA, 199a), case-insensitively, and hyphenated sections (1400Z-2).
SECTION = re.compile(r"(?:\b(?:IRC\s+|Code\s+)?sections?\s+|(?:IRC\s+)?§+\s*)(\d+[A-Za-z]{0,2}(?:-\d+)?)(?!\.\d)\b", re.I)
REG_SECTION = re.compile(
    r"(?:Treas\.\s*Reg\.|26\s*CFR)\s*§?\s*(?:1|15a|20|25|26|31|40|41|46|48|49|53|54|301)\.(\d+[A-Za-z]{0,2})(?:\([a-z0-9]+\))?-\d+",
    re.I,
)
# Matches IRS Forms, Schedules, alpha-prefixed forms (CT-1, CT-1 X, FTB 540), FinCEN 114, and IRS Publications.
FORM = re.compile(
    r"\b(?:"
    r"Forms?\s+(FTB\s+\d{3,4}[A-Z]{0,2}|CT-1(?:\s+X)?|(?:W|SS|1099|1098|1095|1094)-[0-9A-Z]+|\d{3,4}(?:-[A-Z0-9]+)?[A-Z]{0,2})"
    r"|FinCEN(?:\s+Form)?\s+(114[a-z]?)"
    r"|Schedules?\s+((?:[A-Z]{1,3}|[0-9]{1,4})(?:-[A-Z0-9]+)?)"
    r"|Pub(?:lication|\.)\s+(\d+(?:-[A-Z])?)"
    r")\b"
)
_NEWS_TAX_LAW_RE = re.compile(
    r"\b(?:interest\s+rates?|underpayment|overpayment|6621|inflation|cost[- ]of[- ]living|standard\s+deduction|"
    r"tax\s+brackets?|mileage|contribution\s+limits?|Rev\.\s*(?:Rul|Proc)\.?|Notice\s+\d{4}-\d+|T\.D\.\s+\d+|"
    r"Treasury\s+Decision|final\s+regulations?|temporary\s+regulations?|proposed\s+regulations?|"
    r"guidance|section\s+\d+|§\s*\d+|Form\s+\d|Schedule\s+[A-Z0-9])\b",
    re.I,
)
_NEWS_INTEREST_RE = re.compile(r"\b(?:interest\s+rates?|underpayment|overpayment|6621)\b", re.I)
_NEWS_INFLATION_RE = re.compile(r"\b(?:inflation|cost[- ]of[- ]living|standard\s+deduction|tax\s+brackets?|mileage|contribution\s+limits?)\b", re.I)
_GUIDANCE_ID_RE = re.compile(r"\b((?:IR|Rev\.\s*Proc\.|Rev\.\s*Rul\.|Notice|Announcement)\s*[-]?\s*\d{4}-\d+|T\.D\.\s+\d+)\b")


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1252")
        except UnicodeDecodeError:
            return data.decode("latin-1", "replace")


def _text(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def _sec_sort_key(s: str) -> tuple[int, str]:
    m = re.match(r"\d+", s)
    return (int(m.group()) if m else 0, s)


def _sections(text: str) -> list[str]:
    found = {m.upper() for m in SECTION.findall(text)}
    for m in REG_SECTION.finditer(text):
        sec = m.group(1).upper()
        found.add(sec)
        if sec == "170A":
            found.add("170")
    return sorted(found, key=_sec_sort_key)


def _forms(text: str) -> list[str]:
    out = set()
    for m in FORM.finditer(text):
        if m.group(1):
            out.add(f"Form {' '.join(m.group(1).split())}")
        elif m.group(2):
            out.add(f"FinCEN {m.group(2)}")
        elif m.group(3):
            out.add(f"Schedule {m.group(3)}")
        elif m.group(4):
            out.add(f"Pub. {m.group(4)}")
    return sorted(out)


def highlights(page: str) -> list[dict]:
    """The items in a bulletin's "Highlights of this issue": [{id, synopsis, sections, forms}]."""
    text = _text(page)
    start = text.find("These synopses are intended only as aids")
    if start < 0:
        m = re.search(r"\bHIGHLIGHTS\s+OF\s+THIS\s+ISSUE\b", text, re.I)
        if not m:
            return []
        start = m.end()
    end = text.find("The IRS Mission", start)
    body = text[start:end if end > 0 else None]
    marks = list(ITEM.finditer(body))
    items = []
    for i, m in enumerate(marks):
        synopsis = body[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(body)].strip()
        synopsis = re.sub(r"\s*\b(ADMINISTRATIVE|EMPLOYEE PLANS|EXEMPT ORGANIZATIONS|EXCISE TAX|ESTATE TAX|GIFT TAX|"
                          r"INCOME TAX|EMPLOYMENT TAX|TAX CONVENTIONS|SPECIAL ANNOUNCEMENT)\s*$", "", synopsis)
        items.append({"id": re.sub(r"\s+", " ", m.group(1)), "synopsis": synopsis,
                      "sections": _sections(synopsis), "forms": _forms(synopsis)})
    return items


def bulletins(fetch: Callable[[str], bytes], count: int = 4, *, since_bulletin: str | None = None,
              max_catchup: int = 26) -> list[dict]:
    """The ``count`` latest bulletins, newest first, each with its highlighted items.

    When ``since_bulletin`` is provided (from persistent state), fetches every bulletin newer than
    ``since_bulletin`` (up to ``max(count, max_catchup)``) so outages longer than ``count`` weeks do not
    drop bulletins.
    """
    index = _decode(fetch(IRB_INDEX))
    seen, out = set(), []
    for raw_url, number in BULLETIN.findall(index):
        if number in seen:
            continue
        seen.add(number)
        url = urllib.parse.urljoin(IRB_ORIGIN, raw_url)
        out.append((number, url))
    out.sort(reverse=True)
    if since_bulletin:
        newer = [x for x in out if x[0] > since_bulletin]
        limit = max(count, max_catchup)
        selected = newer[:limit] if len(newer) >= count else out[:count]
    else:
        selected = out[:count]
    result = []
    for number, url in selected:
        page = _decode(fetch(url))
        result.append({"bulletin": number, "url": url, "items": highlights(page)})
    return result


def congress_session(year: int) -> tuple[int, str]:
    """The Congress and session meeting in ``year`` (2025: the 119th, 1st session)."""
    return (year - 1789) // 2 + 1, "1st" if year % 2 else "2nd"


def congress_sessions_to_check(year: int, today: _dt.date | None = None,
                               include_prior_session: bool | None = None) -> list[tuple[int, str]]:
    """Sessions of Congress to check for ``year``.

    In Jan–Mar of ``year`` (lame-duck / session rollover window, e.g. 2027-01-02 before the 120th Congress
    convenes), returns BOTH the prior session ``(119, '2nd')`` and the current session ``(120, '1st')``.
    """
    cur = congress_session(year)
    now = today or _dt.date.today()
    want_prior = (now.year == year and now.month <= 3) if include_prior_session is None else include_prior_session
    if want_prior and year > 1789:
        prev = congress_session(year - 1)
        if prev != cur:
            return [prev, cur]
    return [cur]


def _parse_classification_table(table: str, congress: int) -> list[dict]:
    laws: dict[str, dict] = {}
    row = re.compile(rf"^26\s+(\S+)\s+(.*?)\s*\b({congress}-\d+)\s+(.*?)\s*<a\b", re.M)
    for sec, status, pl, pl_sec in row.findall(table):
        law = laws.setdefault(pl, {"id": f"Pub. L. {pl}", "url": STATUTE_URL.format(congress=congress,
                                   number=pl.split("-")[1]), "sections": set(), "notes": set(), "law_sections": set()})
        (law["notes"] if re.search(r"\bnt\b", status) else law["sections"]).add(sec.upper())
        if pl_sec.strip():
            law["law_sections"].add(pl_sec.strip())
    return [{**law, "sections": sorted(law["sections"], key=_sec_sort_key),
             "notes": sorted(law["notes"], key=_sec_sort_key),
             "law_sections": len(law["law_sections"]), "forms": [],
             "title": f"{len(law['sections'])} sections of title 26 amended, added or repealed; "
                      f"notes to {len(law['notes'])}"}
            for _, law in sorted(laws.items(), key=lambda kv: int(kv[0].split("-")[1]))]


def public_laws(fetch: Callable[[str], bytes], year: int, *, today: _dt.date | None = None,
                include_prior_session: bool | None = None) -> list[dict]:
    """Public laws of ``year``'s session(s) that the Office of the Law Revision Counsel classifies to title 26.

    During Jan–Mar of ``year``, checks BOTH the prior session (e.g. 119th Congress 2nd session for late Dec
    lame-duck enactments) and the current session (e.g. 120th Congress 1st session), treating a pre-convening
    HTTP 404 on the brand-new session gracefully whenever the prior session is fetched cleanly.
    """
    sessions = congress_sessions_to_check(year, today=today, include_prior_session=include_prior_session)
    cur_session = congress_session(year)
    merged: dict[str, dict] = {}
    fetched_any = False
    last_err: Exception | None = None
    for congress, session in sessions:
        url = CLASSIFICATION.format(congress=congress, session=session)
        try:
            table = _decode(fetch(url))
        except urllib.error.HTTPError as e:
            last_err = e
            # Pre-convening 404 on a brand-new session in Jan-Mar is expected when the prior session succeeded.
            if e.code == 404 and len(sessions) > 1 and (congress, session) == cur_session and fetched_any:
                continue
            if len(sessions) == 1:
                raise
            continue
        except Exception as e:
            last_err = e
            if len(sessions) == 1:
                raise
            continue
        fetched_any = True
        for law in _parse_classification_table(table, congress):
            merged[law["id"]] = law
    if not fetched_any and last_err is not None:
        raise last_err

    def _pl_key(item: dict) -> tuple[int, int]:
        m = re.search(r"(\d+)-(\d+)$", item["id"])
        return (int(m.group(1)), int(m.group(2))) if m else (0, 0)

    return sorted(merged.values(), key=_pl_key)


def federal_register(fetch: Callable[[str], bytes], limit: int = 20) -> list[dict]:
    """Fetch recent IRS final/temporary rules (Treasury Decisions) from the Federal Register API."""
    url = FEDERAL_REGISTER_API.format(limit=limit)
    payload = json.loads(_decode(fetch(url)))
    results = payload.get("results", []) if isinstance(payload, dict) else []
    items = []
    for doc in results:
        if not isinstance(doc, dict):
            continue
        title = str(doc.get("title") or "").strip()
        abstract = str(doc.get("abstract") or "").strip()
        doc_num = str(doc.get("document_number") or "").strip()
        html_url = str(doc.get("html_url") or url).strip()
        pub_date = str(doc.get("publication_date") or "").strip()
        blob = f"{title} {abstract}"
        td_match = re.search(r"\bT\.D\.\s*\d+\b", blob)
        item_id = re.sub(r"\s+", " ", td_match.group(0)) if td_match else (f"FR {doc_num}" if doc_num else title[:60])
        items.append({
            "kind": "federal_register",
            "id": item_id,
            "document_number": doc_num,
            "title": title,
            "synopsis": abstract or title,
            "published": pub_date,
            "url": html_url,
            "sections": _sections(blob),
            "forms": _forms(blob),
        })
    return items


def _strip_doctype(xml_text: str) -> str:
    return re.sub(r"<!DOCTYPE\b[^>]*>", "", xml_text, flags=re.I)


def irs_newsroom(fetch: Callable[[str], bytes], url: str = IRS_NEWSROOM_RSS, *,
                 limit: int = 25, tax_law_only: bool = True) -> list[dict]:
    """Fetch IRS Newsroom RSS (or Atom/HTML fallback) for interest rates, inflation adjustments & guidance."""
    raw = _decode(fetch(url)).strip()
    entries: list[tuple[str, str, str, str]] = []  # (title, link, summary, published)
    if raw.startswith("<") and ("<rss" in raw[:500].lower() or "<feed" in raw[:500].lower() or "<channel" in raw[:500].lower()):
        root = ET.fromstring(_strip_doctype(raw))
        # RSS 2.0 <item>
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = _text(item.findtext("description") or "")
            pub = (item.findtext("pubDate") or "").strip()
            entries.append((title, link, desc, pub))
        # Atom <entry>
        if not entries:
            for elem in root.iter():
                if elem.tag.endswith("entry"):
                    title = link = desc = pub = ""
                    for ch in elem:
                        tag = ch.tag.rsplit("}", 1)[-1]
                        if tag == "title":
                            title = (ch.text or "").strip()
                        elif tag == "link":
                            link = ch.attrib.get("href") or (ch.text or "").strip()
                        elif tag in ("summary", "content"):
                            desc = _text(ch.text or "")
                        elif tag in ("updated", "published"):
                            pub = (ch.text or "").strip()
                    entries.append((title, link, desc, pub))
    else:
        # HTML newsroom listing fallback
        for m in re.finditer(r'<a[^>]+href="((?:https://www\.irs\.gov)?/newsroom/[^"]+)"[^>]*>(.*?)</a>', raw, re.I | re.S):
            link = urllib.parse.urljoin(IRB_ORIGIN, m.group(1))
            title = _text(m.group(2))
            if title:
                entries.append((title, link, "", ""))

    out = []
    for title, link, desc, pub in entries:
        blob = f"{title} {desc}".strip()
        if not blob:
            continue
        if tax_law_only and not _NEWS_TAX_LAW_RE.search(blob):
            continue
        if _NEWS_INTEREST_RE.search(blob):
            topic = "interest_rates"
        elif _NEWS_INFLATION_RE.search(blob):
            topic = "inflation_adjustments"
        else:
            topic = "guidance"
        gid = _GUIDANCE_ID_RE.search(blob)
        item_id = re.sub(r"\s+", " ", gid.group(1)) if gid else title[:80]
        out.append({
            "kind": "irs_newsroom",
            "id": item_id,
            "topic": topic,
            "title": title,
            "synopsis": desc or title,
            "published": pub,
            "url": urllib.parse.urljoin(IRB_ORIGIN, link) if link else url,
            "sections": _sections(blob),
            "forms": _forms(blob),
        })
        if len(out) >= limit:
            break
    return out


def tax_court_opinions(fetch: Callable[[str], bytes], url: str = TAX_COURT_OPINIONS_URL,
                       limit: int = 25) -> list[dict]:
    """Fetch U.S. Tax Court opinions/orders from DAWSON public JSON API (with RSS/HTML fallback)."""
    raw = _decode(fetch(url)).strip()
    items = []
    if raw.startswith(("[", "{")):
        parsed = json.loads(raw)
        rows = parsed if isinstance(parsed, list) else (parsed.get("results") or parsed.get("opinions") or [])
        for row in rows[:limit]:
            if not isinstance(row, dict):
                continue
            docket = str(row.get("docketNumber") or row.get("docket_number") or "").strip()
            caption = str(row.get("caseCaption") or row.get("case_caption") or row.get("title") or "").strip()
            doc_title = str(row.get("documentTitle") or row.get("document_title") or row.get("documentType") or "").strip()
            filed = str(row.get("filingDate") or row.get("filing_date") or "").strip()
            doc_id = str(row.get("docketEntryId") or row.get("document_id") or "").strip()
            item_url = str(row.get("url") or "").strip()
            if not item_url and docket and doc_id:
                item_url = f"https://public-api.dawson.ustaxcourt.gov/public-api/{docket}/{doc_id}/public-document-download-url"
            item_id = f"USTC {docket}" if docket else (caption[:70] or doc_title[:70])
            blob = f"{caption} {doc_title}".strip()
            items.append({
                "kind": "tax_court",
                "id": item_id,
                "docket": docket,
                "title": caption or doc_title,
                "synopsis": doc_title or caption,
                "published": filed,
                "url": item_url or url,
                "sections": _sections(blob),
                "forms": _forms(blob),
            })
        return items
    if raw.startswith("<") and ("<rss" in raw[:500].lower() or "<feed" in raw[:500].lower()):
        root = ET.fromstring(_strip_doctype(raw))
        for item in root.findall(".//item")[:limit]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            desc = _text(item.findtext("description") or "")
            pub = (item.findtext("pubDate") or "").strip()
            blob = f"{title} {desc}"
            items.append({
                "kind": "tax_court",
                "id": title[:80],
                "title": title,
                "synopsis": desc or title,
                "published": pub,
                "url": link or url,
                "sections": _sections(blob),
                "forms": _forms(blob),
            })
        return items
    # HTML fallback
    for m in re.finditer(r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(.*?)</a>', raw, re.I | re.S):
        link = urllib.parse.urljoin("https://www.ustaxcourt.gov/", m.group(1))
        title = _text(m.group(2))
        if title:
            items.append({
                "kind": "tax_court",
                "id": title[:80],
                "title": title,
                "synopsis": title,
                "published": "",
                "url": link,
                "sections": _sections(title),
                "forms": _forms(title),
            })
        if len(items) >= limit:
            break
    return items


def _walk_exceptions(excs, cited: set[str]) -> None:
    for e in excs:
        cited.update(e.authority)
        _walk_exceptions(e.unless, cited)


def _authority_sections(a) -> set[str]:
    """Extract federal IRC section numbers from ANY authority type (statutes, regs, instructions, pubs, rev procs)."""
    if a.jurisdiction != "US":
        return set()
    secs: set[str] = set()
    if a.type == "statute":
        if "U.S.C." not in a.citation or "26 U.S.C." in a.citation:
            for m in re.finditer(r"(?:§+\s*|\bsections?\s+)(\d+[A-Za-z]{0,2}(?:-\d+)?)(?!\.\d)\b", a.citation, re.I):
                secs.add(m.group(1).upper())
    else:
        for txt in (a.citation, a.title):
            for m in re.finditer(r"(?:\b(?:IRC|Code)\s*(?:§+\s*|sections?\s+))(\d+[A-Za-z]{0,2}(?:-\d+)?)(?!\.\d)\b", txt, re.I):
                secs.add(m.group(1).upper())
            for m in REG_SECTION.finditer(txt):
                s = m.group(1).upper()
                secs.add(s)
                if s == "170A":
                    secs.add("170")
        if not any(non_irc in a.citation for non_irc in ("Circular 230", "28 U.S.C.", "31 CFR")):
            for m in SECTION.finditer(a.title):
                secs.add(m.group(1).upper())
        for ex in a.excerpts:
            for m in re.finditer(r"(?:\b(?:IRC|Code)\s*(?:§+\s*|sections?\s+)|\bsection\s+)(\d{2,4}[A-Za-z]{0,2}(?:-\d+)?)(?!\.\d)\b", ex, re.I):
                secs.add(m.group(1).upper())
            for m in REG_SECTION.finditer(ex):
                s = m.group(1).upper()
                secs.add(s)
                if s == "170A":
                    secs.add("170")
    return secs


def _rule_index(kb) -> list[tuple[str, set, set]]:
    """(rule id, IRC sections, forms) for every rule."""
    out = []
    for r in kb.registry.rules.values():
        cited = (set(r.authorities)
                 | {x for s in r.steps.values() for x in s.authority}
                 | {x for p in r.params.values() for x in p.authority})
        _walk_exceptions(r.exceptions, cited)
        secs: set[str] = set()
        form_texts = list(r.forms) + [r.title, r.provision, r.message]
        for aid in cited:
            a = kb.store.authorities.get(aid)
            if a is not None:
                secs |= _authority_sections(a)
                form_texts.extend([a.citation, a.title])
        secs |= {m.upper() for m in SECTION.findall(" ".join([r.title, r.provision, r.message]))}
        out.append((r.id, secs, set(_forms(" ".join(form_texts)))))
    return out


def _todo_items(todo_text: str) -> list[tuple[str, str]]:
    """(number, text) of each open TODO item."""
    items, cur = [], None
    for line in todo_text.splitlines():
        m = re.match(r"^- \[ \] (\d+\.\d+)\s+(.*)", line)
        if m:
            cur = [m.group(1), m.group(2)]
            items.append(cur)
        elif cur is not None and line.startswith("  "):
            cur[1] += " " + line.strip()
        else:
            cur = None
    return [(n, t) for n, t in items]


def map_item(item: dict, rules: list, todos: list) -> dict:
    secs = {s.upper() for s in item.get("sections", [])} | {s.upper() for s in item.get("notes", [])}
    forms = set(item.get("forms", []))
    hit_rules = sorted(rid for rid, rs, rf in rules if secs & rs or forms & rf)
    hit_todo = sorted({n for n, t in todos
                       if any(re.search(rf"\b(?:section|§)\s*{re.escape(s)}\b", t, re.I) for s in secs)
                       or any(re.search(rf"\b{re.escape(f)}\b", t, re.I) for f in forms)},
                      key=lambda n: tuple(map(int, n.split("."))))
    return {**item, "rules": hit_rules, "todo": hit_todo, "review": "open"}


def default_state_path() -> Path:
    """Default persistent seen/triage state path under ``IRONTAX_HOME``."""
    return Path(os.environ.get("IRONTAX_HOME", ".irontax")) / "newlaw_state.json"


def load_state(path: Path | str) -> dict:
    p = Path(path)
    if not p.is_file():
        return {"version": 1, "updated": None, "last_bulletin": None, "seen": {}}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("seen"), dict):
            return raw
    except (OSError, ValueError):
        pass
    return {"version": 1, "updated": None, "last_bulletin": None, "seen": {}}


def save_state(path: Path | str, state: dict) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write((json.dumps(state, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, p)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return p


def _selected_feeds(feeds: Iterable[str] | None, include_extra_feeds: bool) -> list[str]:
    if feeds is not None:
        chosen = list(dict.fromkeys(feeds))
        unknown = [f for f in chosen if f not in ALL_FEEDS]
        if unknown:
            raise ValueError(f"unknown feed(s): {', '.join(unknown)}; choose from {', '.join(ALL_FEEDS)}")
        return chosen
    if include_extra_feeds or os.environ.get("IRONTAX_NEWLAW_ALL_FEEDS") == "1":
        return list(ALL_FEEDS)
    return list(CORE_FEEDS)


def scan(kb, fetch: Callable[[str], bytes], todo_text: str = "", count: int = 4, year: int | None = None,
         *, today: _dt.date | None = None, feeds: Iterable[str] | None = None,
         include_extra_feeds: bool = False, state_path: Path | str | None = None) -> dict:
    """Review entries for official US tax-law feeds. Changes nothing in ``knowledge/``.

    By default runs core feeds (``irb``, ``public_laws``); pass ``include_extra_feeds=True`` or
    ``feeds=ALL_FEEDS`` (or set ``IRONTAX_NEWLAW_ALL_FEEDS=1``) to also scan Federal Register rules,
    IRS Newsroom RSS (interest rates & inflation adjustments), and U.S. Tax Court opinions.
    """
    now = today or _dt.date.today()
    year = year or now.year
    chosen_feeds = _selected_feeds(feeds, include_extra_feeds)

    effective_state_path = state_path or os.environ.get("IRONTAX_NEWLAW_STATE") or None
    state = load_state(effective_state_path) if effective_state_path else None
    since_bulletin = state.get("last_bulletin") if state else None

    rules, todos = _rule_index(kb), _todo_items(todo_text)
    entries, errors = [], []
    latest_bulletin = since_bulletin

    if "irb" in chosen_feeds:
        try:
            for b in bulletins(fetch, count, since_bulletin=since_bulletin):
                if not latest_bulletin or b["bulletin"] > latest_bulletin:
                    latest_bulletin = b["bulletin"]
                for it in b["items"]:
                    entries.append(map_item({"kind": "bulletin", "bulletin": b["bulletin"], "url": b["url"], **it}, rules, todos))
        except Exception as e:
            errors.append({"feed": "irb", "listing": IRB_INDEX, "error": f"{type(e).__name__}: {e}"})

    if "public_laws" in chosen_feeds:
        try:
            for law in public_laws(fetch, year, today=now):
                entries.append(map_item({"kind": "public_law", **law}, rules, todos))
        except Exception as e:
            congress, session = congress_session(year)
            errors.append({"feed": "public_laws",
                           "listing": CLASSIFICATION.format(congress=congress, session=session),
                           "error": f"{type(e).__name__}: {e}"})

    if "federal_register" in chosen_feeds:
        try:
            for doc in federal_register(fetch):
                entries.append(map_item(doc, rules, todos))
        except Exception as e:
            errors.append({"feed": "federal_register",
                           "listing": FEDERAL_REGISTER_API.format(limit=20),
                           "error": f"{type(e).__name__}: {e}"})

    if "irs_newsroom" in chosen_feeds:
        try:
            for item in irs_newsroom(fetch):
                entries.append(map_item(item, rules, todos))
        except Exception as e:
            errors.append({"feed": "irs_newsroom", "listing": IRS_NEWSROOM_RSS,
                           "error": f"{type(e).__name__}: {e}"})

    if "tax_court" in chosen_feeds:
        try:
            for op in tax_court_opinions(fetch):
                entries.append(map_item(op, rules, todos))
        except Exception as e:
            errors.append({"feed": "tax_court", "listing": TAX_COURT_OPINIONS_URL,
                           "error": f"{type(e).__name__}: {e}"})

    new_count = len(entries)
    seen_count = 0
    if state is not None and effective_state_path is not None:
        seen_map = state.setdefault("seen", {})
        new_count = 0
        for e in entries:
            skey = f"{e['kind']}:{e['id']}"
            prev = seen_map.get(skey)
            if prev is not None:
                e["seen"] = True
                e["review"] = prev.get("status", "open")
                seen_count += 1
            else:
                e["seen"] = False
                new_count += 1
                seen_map[skey] = {"first_seen": now.isoformat(), "kind": e["kind"], "status": "open"}
        state["updated"] = now.isoformat()
        if latest_bulletin:
            state["last_bulletin"] = latest_bulletin
        save_state(effective_state_path, state)

    report = {
        "date": now.isoformat(),
        "feeds": chosen_feeds,
        "entries": entries,
        "errors": errors,
        "new_entries": new_count,
        "seen_entries": seen_count,
        "note": "Review entries only: nothing in knowledge/ was changed. Rules and TODO items are matched by the "
                "Code sections and forms each item names, to point a reviewer somewhere; read the item itself.",
    }
    return report


def render(report: dict) -> str:
    lines = [f"irontax newlaw {report['date']}: {len(report['entries'])} items to review, "
             f"{sum(1 for e in report['entries'] if e['rules'] or e['todo'])} touching rules or TODO items"]
    for e in report["entries"]:
        where = e.get("bulletin") or e["kind"].replace("_", " ")
        what = e.get("title") if e["kind"] == "public_law" else (e.get("synopsis") or e.get("title") or "")[:110]
        seen_tag = " [seen]" if e.get("seen") else ""
        lines.append(f"- {e['id']} ({where}){seen_tag}: {what}")
        names = [f"section {s}" for s in e.get("sections", [])] + [f"section {s} nt" for s in e.get("notes", [])] + e.get("forms", [])
        if names:
            lines.append(f"    names: {', '.join(names[:12])}" + (f" and {len(names) - 12} more" if len(names) > 12 else ""))
        if e["rules"] or e["todo"]:
            rules = ", ".join(e["rules"][:8]) + (f" and {len(e['rules']) - 8} more" if len(e["rules"]) > 8 else "")
            lines.append(f"    may affect: rules {rules or '-'}; TODO {', '.join(e['todo']) or '-'}")
    for err in report["errors"]:
        lines.append(f"UNREACHABLE {err['listing']}: {err['error']}")
    lines.append(report["note"])
    return "\n".join(lines)


def write_report(report: dict, directory) -> list:
    """Write ``new-law-<date>.json`` and ``.md`` (one review entry per item) under ``directory``."""
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    jpath, mpath = d / f"new-law-{report['date']}.json", d / f"new-law-{report['date']}.md"
    jpath.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    md = [f"# IronTax new-law watch, {report['date']}", "", render(report).splitlines()[0], ""]
    for e in report["entries"]:
        src_label = (f"Internal Revenue Bulletin {e['bulletin']}" if e.get("bulletin")
                     else e.get("id") or e["kind"])
        md += [f"## {e['id']}", "", f"- Source: [{src_label}]({e['url']})", f"- Review: {e['review']}"]
        if e["kind"] == "public_law":
            md.append(f"- {e['title']}")
        else:
            md.append(f"- Synopsis: {e.get('synopsis') or e.get('title') or ''}")
        names = [f"section {s}" for s in e.get("sections", [])] + [f"section {s} nt" for s in e.get("notes", [])] + e.get("forms", [])
        md.append(f"- Names: {', '.join(names) or '-'}")
        md.append(f"- May affect rules: {', '.join(e['rules']) or '-'}; TODO items: {', '.join(e['todo']) or '-'}")
        md.append("")
    for err in report["errors"]:
        md.append(f"- Unreachable: {err['listing']}: {err['error']}")
    md += ["", report["note"], ""]
    mpath.write_text("\n".join(md), encoding="utf-8")
    return [jpath, mpath]
