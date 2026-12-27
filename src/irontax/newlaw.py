"""New-law watch (TODO 11.7): new Internal Revenue Bulletin items and public laws amending Title 26.

``scan`` reads two official listings and returns review entries; it changes nothing in ``knowledge/``.

* The Internal Revenue Bulletin index (``https://www.irs.gov/irb``) lists the weekly bulletins. For each recent bulletin
  the "Highlights of this issue" synopses are split into items (revenue procedures, revenue rulings, notices,
  announcements, Treasury decisions, proposed regulations).
* The Office of the Law Revision Counsel's classification table for the year's session of Congress
  (``uscode.house.gov/classification/tbl<congress>pl_<session>.html``) lists each public law with the U.S. Code
  sections it amends, adds or repeals; the laws with title 26 rows are kept, with those sections.

Each item is mapped to what it may affect: the Internal Revenue Code sections and forms it names are matched against the
rules (the statutes they cite, the "section N" in their titles, their forms) and against the open TODO items. Every
item is a review entry with status ``open``: a human reads the item, and anything it changes is ingested through
``irontax sources add`` (CLAUDE.md rule 1). The mapping is a text match to point a reviewer somewhere, not a finding.
"""
from __future__ import annotations

import datetime as _dt
import html
import re
from typing import Callable

IRB_INDEX = "https://www.irs.gov/irb"
CLASSIFICATION = "https://uscode.house.gov/classification/tbl{congress}pl_{session}.html"
STATUTE_URL = "https://www.govinfo.gov/app/details/PLAW-{congress}publ{number}"
BULLETIN = re.compile(r'href="(https://www\.irs\.gov/irb/(\d{4}-\d{2})_irb)"', re.I)
ITEM = re.compile(r"((?:Rev\. Proc\.|Rev\. Rul\.|Notice|Announcement|T\.D\.)\s+\d{4}-\d+|T\.D\.\s+\d+|REG-\d+-\d+)"
                  r"(?:\s*,\s*page\s+\d+)?\.\s")
SECTION = re.compile(r"(?:\bsections?\s+|§+\s*)(\d+[A-Z]?)\b")
FORM = re.compile(r"\bForms?\s+((?:W|SS|1099|1098|1095|1094)-[0-9A-Z]+|\d{3,4}(?:-[A-Z]+)?[A-Z]?)\b")


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _text(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def _sections(text: str) -> list[str]:
    return sorted(set(SECTION.findall(text)), key=lambda s: (int(re.match(r"\d+", s).group()), s))


def _forms(text: str) -> list[str]:
    return sorted({f"Form {f}" for f in FORM.findall(text)})


def highlights(page: str) -> list[dict]:
    """The items in a bulletin's "Highlights of this issue": [{id, synopsis, sections, forms}]."""
    text = _text(page)
    start = text.find("These synopses are intended only as aids")
    if start < 0:
        return []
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


def bulletins(fetch: Callable[[str], bytes], count: int = 4) -> list[dict]:
    """The ``count`` latest bulletins, newest first, each with its highlighted items."""
    index = _decode(fetch(IRB_INDEX))
    seen, out = set(), []
    for url, number in BULLETIN.findall(index):
        if number in seen:
            continue
        seen.add(number)
        out.append((number, url))
    out.sort(reverse=True)
    result = []
    for number, url in out[:count]:
        page = _decode(fetch(url))
        result.append({"bulletin": number, "url": url, "items": highlights(page)})
    return result


def congress_session(year: int) -> tuple[int, str]:
    """The Congress and session meeting in ``year`` (2025: the 119th, 1st session)."""
    return (year - 1789) // 2 + 1, "1st" if year % 2 else "2nd"


def public_laws(fetch: Callable[[str], bytes], year: int) -> list[dict]:
    """Public laws of ``year``'s session that the Office of the Law Revision Counsel classifies to title 26.

    The classification table lists, for each law, the sections of the Code it amends, adds or repeals, and the
    sections whose notes it affects ("nt")."""
    congress, session = congress_session(year)
    table = _decode(fetch(CLASSIFICATION.format(congress=congress, session=session)))
    laws: dict[str, dict] = {}
    row = re.compile(rf"^26\s+(\S+)\s+(.*?)\s*\b({congress}-\d+)\s+(.*?)\s*<a\b", re.M)
    for sec, status, pl, pl_sec in row.findall(table):
        law = laws.setdefault(pl, {"id": f"Pub. L. {pl}", "url": STATUTE_URL.format(congress=congress,
                                   number=pl.split("-")[1]), "sections": set(), "notes": set(), "law_sections": set()})
        (law["notes"] if re.search(r"\bnt\b", status) else law["sections"]).add(sec)
        if pl_sec.strip():
            law["law_sections"].add(pl_sec.strip())
    key = lambda s: (int(re.match(r"\d+", s).group()) if s[:1].isdigit() else 0, s)
    return [{**law, "sections": sorted(law["sections"], key=key), "notes": sorted(law["notes"], key=key),
             "law_sections": len(law["law_sections"]), "forms": [], "title": f"{len(law['sections'])} sections of title 26 "
             f"amended, added or repealed; notes to {len(law['notes'])}"}
            for _, law in sorted(laws.items(), key=lambda kv: int(kv[0].split("-")[1]))]


def _rule_index(kb) -> list[tuple[str, set, set]]:
    """(rule id, IRC sections, forms) for every rule."""
    out = []
    for r in kb.registry.rules.values():
        cited = set(r.authorities) | {x for s in r.steps.values() for x in s.authority}
        secs = set()
        for aid in cited:
            a = kb.store.authorities.get(aid)
            if a is not None and a.type == "statute":
                m = re.search(r"§\s*(\d+[A-Z]?)", a.citation)
                if m:
                    secs.add(m.group(1))
        secs |= set(SECTION.findall(" ".join([r.title, r.provision, r.message])))
        out.append((r.id, secs, set(_forms(" ".join(r.forms)))))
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
    secs, forms = set(item["sections"]), set(item["forms"])
    hit_rules = sorted(rid for rid, rs, rf in rules if secs & rs or forms & rf)
    hit_todo = sorted({n for n, t in todos
                       if any(re.search(rf"\b(?:section|§)\s*{re.escape(s)}\b", t) for s in secs)
                       or any(re.search(rf"\b{re.escape(f)}\b", t) for f in forms)}, key=lambda n: tuple(map(int, n.split("."))))
    return {**item, "rules": hit_rules, "todo": hit_todo, "review": "open"}


def scan(kb, fetch: Callable[[str], bytes], todo_text: str = "", count: int = 4, year: int | None = None) -> dict:
    """Review entries for the latest ``count`` bulletins and the title 26 public laws of ``year``'s session."""
    year = year or _dt.date.today().year
    rules, todos = _rule_index(kb), _todo_items(todo_text)
    entries, errors = [], []
    try:
        for b in bulletins(fetch, count):
            for it in b["items"]:
                entries.append(map_item({"kind": "bulletin", "bulletin": b["bulletin"], "url": b["url"], **it}, rules, todos))
    except Exception as e:
        errors.append({"listing": IRB_INDEX, "error": f"{type(e).__name__}: {e}"})
    try:
        for law in public_laws(fetch, year):
            entries.append(map_item({"kind": "public_law", **law}, rules, todos))
    except Exception as e:
        congress, session = congress_session(year)
        errors.append({"listing": CLASSIFICATION.format(congress=congress, session=session),
                       "error": f"{type(e).__name__}: {e}"})
    return {"date": _dt.date.today().isoformat(), "entries": entries, "errors": errors,
            "note": "Review entries only: nothing in knowledge/ was changed. Rules and TODO items are matched by the "
                    "Code sections and forms each item names, to point a reviewer somewhere; read the item itself."}


def render(report: dict) -> str:
    lines = [f"irontax newlaw {report['date']}: {len(report['entries'])} items to review, "
             f"{sum(1 for e in report['entries'] if e['rules'] or e['todo'])} touching rules or TODO items"]
    for e in report["entries"]:
        where = e.get("bulletin") or "public law"
        what = e.get("title") if e["kind"] == "public_law" else e["synopsis"][:110]
        lines.append(f"- {e['id']} ({where}): {what}")
        if e["sections"] or e["forms"]:
            names = [f"section {s}" for s in e["sections"]] + e["forms"]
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
    from pathlib import Path
    import json
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    jpath, mpath = d / f"new-law-{report['date']}.json", d / f"new-law-{report['date']}.md"
    jpath.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    md = [f"# IronTax new-law watch, {report['date']}", "", render(report).splitlines()[0], ""]
    for e in report["entries"]:
        md += [f"## {e['id']}", "", f"- Source: [{e.get('bulletin') and 'Internal Revenue Bulletin ' + e['bulletin'] or e['id']}]"
               f"({e['url']})", f"- Review: {e['review']}"]
        if e["kind"] == "bulletin":
            md.append(f"- Synopsis: {e['synopsis']}")
        else:
            md.append(f"- {e['title']}")
        names = [f"section {s}" for s in e["sections"]] + e["forms"]
        md.append(f"- Names: {', '.join(names) or '-'}")
        md.append(f"- May affect rules: {', '.join(e['rules']) or '-'}; TODO items: {', '.join(e['todo']) or '-'}")
        md.append("")
    for err in report["errors"]:
        md.append(f"- Unreachable: {err['listing']}: {err['error']}")
    md += ["", report["note"], ""]
    mpath.write_text("\n".join(md), encoding="utf-8")
    return [jpath, mpath]
