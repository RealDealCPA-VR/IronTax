"""Research over the stored source snapshots for questions no rule covers (TODO 10.6).

``search`` ranks passages of the stored official documents (``knowledge/sources/``) against a question with a
small BM25 score over words; it needs no model. ``research`` adds an optional synthesis: a model writes a short
answer citing passages by number with exact quotes, and every quote is checked by substring match against the
stored text of the passage it cites (whitespace normalized, as ``irontax authorities verify`` does). A citation
whose quote is not found is dropped; an answer left without a verified citation is dropped, and only the passages
are returned. Only stored sources can be cited, and the authority records that quote each source are named.

A synthesis is research, not a conclusion of the engine: it is never certified, and it changes no computation.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from .authority import normalize

WORD = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")
STOP = set("""a an and are as at be by can do does for from has have how i if in is it its may my of on or our
should that the their there these this to was what when where which who will with would you your""".split())
CHUNK = 900            # characters per passage, about
K1, B = 1.2, 0.75
PHRASE = 3.0          # added for each adjacent pair of question words found together


def terms(text: str) -> list[str]:
    return [w for w in WORD.findall(text.lower()) if w not in STOP and len(w) > 1]


def _chunks(text: str) -> list[str]:
    """Paragraphs merged up to about ``CHUNK`` characters (a long paragraph is cut at line ends)."""
    out, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        lines = para.splitlines() if len(para) > 2 * CHUNK else [para]
        for piece in lines:
            if cur and len(cur) + len(piece) > CHUNK:
                out.append(cur)
                cur = ""
            cur = f"{cur}\n{piece}" if cur else piece
    if cur:
        out.append(cur)
    return out


def search(kb, question: str, top: int = 8, sources: list[str] | None = None) -> list[dict]:
    """The ``top`` passages of the stored sources that best match ``question``."""
    words = terms(question)
    q = list(dict.fromkeys(words))
    if not q:
        return []
    pairs = list(dict.fromkeys(f"{a} {b}" for a, b in zip(words, words[1:])))
    quoted = {}
    for a in kb.store.authorities.values():
        if a.source_id:
            quoted.setdefault(a.source_id, []).append(a.id)
    rows = []                                   # (source id, chunk, lowered, term counts)
    for s in kb.store.sources.values():
        if sources and s.id not in sources:
            continue
        text = kb.store.source_text(s.id)
        low = text.lower()
        if not any(t in low for t in q):
            continue
        for ch in _chunks(text):
            lc = ch.lower()
            counts = {t: len(re.findall(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", lc)) for t in q if t in lc}
            counts = {t: n for t, n in counts.items() if n}
            if counts:
                rows.append((s.id, ch, counts))
    if not rows:
        return []
    n = len(rows)
    df = Counter(t for _, _, c in rows for t in c)
    avg = sum(len(ch) for _, ch, _ in rows) / n
    scored = []
    for sid, ch, counts in rows:
        score = sum(math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) * c * (K1 + 1) /
                    (c + K1 * (1 - B + B * len(ch) / avg)) for t, c in counts.items())
        flat = " ".join(WORD.findall(ch.lower()))
        score += PHRASE * sum(1 for pr in pairs if pr in flat)
        scored.append((score * len(counts) / len(q), sid, ch))
    scored.sort(key=lambda x: -x[0])
    out = []
    for score, sid, ch in scored[:top]:
        s = kb.store.sources[sid]
        out.append({"n": len(out) + 1, "source": sid, "title": s.title, "url": s.url, "retrieved": s.retrieved,
                    "authorities": sorted(quoted.get(sid, [])), "score": round(score, 3), "text": ch.strip()})
    return out


def research(kb, question: str, assistant=None, top: int = 8) -> dict:
    """Passages for ``question`` and, with a model, a synthesis whose every quote is verified."""
    passages = search(kb, question, top)
    out = {"question": question, "passages": passages, "answer": None, "citations": [], "rejected": [],
           "status": "passages only",
           "note": "Research over stored official sources, not a conclusion of the engine: nothing here is "
                   "certified or used in a computation. Read the cited passages."}
    if assistant is None or not passages:
        if not passages:
            out["status"] = "no stored source matches"
        return out
    reply = assistant.research(question, passages)
    if not reply:
        out["status"] = "passages only (the model gave no usable answer)"
        return out
    by = {p["n"]: p for p in passages}
    for c in reply.get("citations", []) if isinstance(reply.get("citations"), list) else []:
        if not isinstance(c, dict):
            continue
        p, quote = by.get(c.get("passage")), str(c.get("quote", ""))
        if p is None:
            out["rejected"].append(f"citation of passage {c.get('passage')!r}, which was not given")
        elif not quote.strip() or normalize(quote) not in normalize(p["text"]):
            out["rejected"].append(f"quote not found in passage {p['n']} ({p['source']}): {quote[:80]!r}")
        else:
            out["citations"].append({"passage": p["n"], "source": p["source"], "authorities": p["authorities"],
                                     "quote": quote})
    answer = str(reply.get("answer", "")).strip()
    if answer and out["citations"]:
        out["answer"], out["status"] = answer, "synthesized; every quote verified against the stored source"
    else:
        out["status"] = "passages only (no answer with a verified citation)"
    return out


def render(rep: dict) -> str:
    lines = [f"Question: {rep['question']}", f"Status: {rep['status']}", ""]
    if rep["answer"]:
        lines += ["Answer (research, not certified):", rep["answer"], "", "Verified citations:"]
        lines += [f"  [{c['passage']}] {c['source']}: \"{c['quote']}\"" for c in rep["citations"]] + [""]
    for p in rep["passages"]:
        auth = f" (quoted by {', '.join(p['authorities'][:4])})" if p["authorities"] else ""
        lines.append(f"[{p['n']}] {p['title']} - {p['source']}{auth}")
        lines.append(f"    {p['url']}")
        body = re.sub(r"\s+", " ", p["text"])
        lines.append(f"    {body[:400]}{'...' if len(body) > 400 else ''}")
    for r in rep["rejected"]:
        lines.append(f"REJECTED {r}")
    lines.append(rep["note"])
    return "\n".join(lines)
