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

import hashlib
import math
import re
import threading
from collections import Counter, OrderedDict

from .authority import normalize

WORD = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")
TOKEN = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")
STOP = set("""a an and are as at be by can do does for from has have how i if in is it its may my of on or our
should that the their there these this to was what when where which who will with would you your""".split())
CHUNK = 900            # characters per passage, about
K1, B = 1.2, 0.75
PHRASE = 3.0          # added for each adjacent pair of question words found together
MIN_QUOTE_CHARS = 15
MIN_QUOTE_WORDS = 3
_YEAR_RE = re.compile(r"(?:^|[-_])(20\d{2})(?:$|[-_])")
_INDEX_LOCK = threading.Lock()
_INDEX_CACHE: OrderedDict[str, "_CorpusIndex"] = OrderedDict()
_MAX_CACHED_INDEXES = 4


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


class _CorpusIndex:
    """In-memory inverted index over chunked source snapshots for fast repeated queries."""

    def __init__(self, kb):
        self.chunks: list[tuple[str, str, int, str]] = []   # (source_id, raw_chunk, length, flat_words)
        self.postings: dict[str, list[tuple[int, int]]] = {}  # term -> [(chunk_idx, tf), ...]
        self.quoted: dict[str, list[str]] = {}
        self.source_jurisdictions: dict[str, set[str]] = {}
        self.source_authorities: dict[str, list] = {}

        for a in kb.store.authorities.values():
            if a.source_id:
                self.quoted.setdefault(a.source_id, []).append(a.id)
                self.source_jurisdictions.setdefault(a.source_id, set()).add(a.jurisdiction.upper())
                self.source_authorities.setdefault(a.source_id, []).append(a)
        for sid in self.quoted:
            self.quoted[sid].sort()

        for s in kb.store.sources.values():
            if s.id not in self.source_jurisdictions:
                if s.id.startswith(("ftb-", "ota-", "ca-", "ccr-")) or "ftb.ca.gov" in s.url or "ota.ca.gov" in s.url:
                    self.source_jurisdictions[s.id] = {"US-CA"}
                else:
                    self.source_jurisdictions[s.id] = {"US"}
            text = kb.store.source_text(s.id)
            for ch in _chunks(text):
                idx = len(self.chunks)
                toks = WORD.findall(ch.lower())
                flat = " ".join(toks)
                self.chunks.append((s.id, ch, len(ch), flat))
                # Index individual tokens AND hyphen/dot sub-tokens so e.g. '990-t' or '1.170a' matches cleanly
                tf: Counter[str] = Counter(toks)
                for tok in toks:
                    if "-" in tok or "." in tok:
                        for sub in re.split(r"[.-]", tok):
                            if sub and sub != tok:
                                tf[sub] += 1
                for t, c in tf.items():
                    self.postings.setdefault(t, []).append((idx, c))


def _store_key(kb) -> str:
    h = hashlib.sha256()
    h.update(str(kb.store.source_dir).encode("utf-8"))
    for sid in sorted(kb.store.sources):
        s = kb.store.sources[sid]
        h.update(f"\0{sid}:{s.text_sha256}".encode("utf-8"))
    h.update(f"\0auths:{len(kb.store.authorities)}".encode("utf-8"))
    return h.hexdigest()


def _get_index(kb) -> _CorpusIndex:
    key = _store_key(kb)
    with _INDEX_LOCK:
        cached = _INDEX_CACHE.get(key)
        if cached is not None:
            _INDEX_CACHE.move_to_end(key)
            return cached
    built = _CorpusIndex(kb)
    with _INDEX_LOCK:
        _INDEX_CACHE[key] = built
        _INDEX_CACHE.move_to_end(key)
        while len(_INDEX_CACHE) > _MAX_CACHED_INDEXES:
            _INDEX_CACHE.popitem(last=False)
    return built


def clear_cache() -> None:
    """Drop the in-memory research index cache (e.g., after reloading sources)."""
    with _INDEX_LOCK:
        _INDEX_CACHE.clear()


def _source_matches_year(sid: str, index: _CorpusIndex, tax_year: int) -> bool:
    auths = index.source_authorities.get(sid)
    if auths:
        return any(a.applies_to_year(tax_year) for a in auths)
    m = _YEAR_RE.search(sid)
    if m:
        return int(m.group(1)) == tax_year
    return True


def _quote_is_meaningful(quote: str, passage_text: str) -> bool:
    """Reject trivial/short quotes (e.g. 'the') that cannot meaningfully verify a synthesis claim."""
    nq = normalize(quote)
    np = normalize(passage_text)
    if not nq:
        return False
    if len(np) < MIN_QUOTE_CHARS or len(np.split()) < MIN_QUOTE_WORDS:
        return nq == np
    if len(nq) < MIN_QUOTE_CHARS and len(nq.split()) < MIN_QUOTE_WORDS:
        return False
    return bool(terms(nq))


def search(kb, question: str, top: int = 8, sources: list[str] | None = None,
           *, tax_year: int | None = None, jurisdiction: str | None = None) -> list[dict]:
    """The ``top`` passages of the stored sources that best match ``question``.

    Optional filters:
    * ``sources``: restrict to specific source IDs.
    * ``tax_year``: restrict to sources applicable to ``tax_year``.
    * ``jurisdiction``: restrict to sources for a jurisdiction (e.g. ``"US"`` or ``"US-CA"``).
    """
    words = terms(question)
    q = list(dict.fromkeys(words))
    if not q:
        return []
    pairs = list(dict.fromkeys(f"{a} {b}" for a, b in zip(words, words[1:])))
    index = _get_index(kb)

    allowed: set[str] | None = set(sources) if sources else None
    if jurisdiction is not None:
        want_j = jurisdiction.strip().upper()
        j_sids = {sid for sid, js in index.source_jurisdictions.items() if want_j in js}
        allowed = j_sids if allowed is None else (allowed & j_sids)
    if tax_year is not None:
        pool_sids = allowed if allowed is not None else kb.store.sources.keys()
        y_sids = {sid for sid in pool_sids if _source_matches_year(sid, index, tax_year)}
        allowed = y_sids
    if allowed is not None and not allowed:
        return []

    chunk_counts: dict[int, dict[str, int]] = {}
    for t in q:
        for idx, c in index.postings.get(t, ()):
            if allowed is not None and index.chunks[idx][0] not in allowed:
                continue
            chunk_counts.setdefault(idx, {})[t] = c
    if not chunk_counts:
        return []

    n = len(chunk_counts)
    df: Counter[str] = Counter()
    total_len = 0
    for idx, counts in chunk_counts.items():
        total_len += index.chunks[idx][2]
        for t in counts:
            df[t] += 1
    avg = total_len / n

    scored = []
    for idx, counts in chunk_counts.items():
        sid, ch, ch_len, flat = index.chunks[idx]
        score = sum(math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) * c * (K1 + 1) /
                    (c + K1 * (1 - B + B * ch_len / avg)) for t, c in counts.items())
        score += PHRASE * sum(1 for pr in pairs if pr in flat)
        scored.append((score * len(counts) / len(q), sid, ch))
    scored.sort(key=lambda x: -x[0])
    out = []
    for score, sid, ch in scored[:top]:
        s = kb.store.sources[sid]
        out.append({"n": len(out) + 1, "source": sid, "title": s.title, "url": s.url, "retrieved": s.retrieved,
                    "authorities": list(index.quoted.get(sid, [])), "score": round(score, 3), "text": ch.strip()})
    return out


def research(kb, question: str, assistant=None, top: int = 8, *, sources: list[str] | None = None,
             tax_year: int | None = None, jurisdiction: str | None = None) -> dict:
    """Passages for ``question`` and, with a model, a synthesis whose every quote is verified."""
    passages = search(kb, question, top, sources=sources, tax_year=tax_year, jurisdiction=jurisdiction)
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
        elif not _quote_is_meaningful(quote, p["text"]):
            out["rejected"].append(
                f"quote too short or uninformative in passage {p['n']} ({p['source']}): {quote[:80]!r}"
            )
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
