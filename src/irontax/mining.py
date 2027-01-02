"""Pattern mining (TODO 11.4): recurring model-resolved questions proposed as new draft rules.

Every research answer a model synthesizes with verified quotes (``irontax research --model``) is logged to
``<IRONTAX_HOME>/research.jsonl``: the question, the answer, and the sources and authorities it quoted. A question no
rule covers that keeps coming back is a gap in the rule registry. ``mine`` groups the logged questions that share most
of their words (Jaccard similarity of their word sets) or quote the same passage, and proposes a draft rule for each
group asked at least ``min_count`` times.

A proposal is a skeleton for a human to write: status ``draft``, the stored authorities the answers quoted, the
questions and the verified quotes, and a ``todo``. It is written under ``<IRONTAX_HOME>/proposals/``, outside
``knowledge/``, so the rule registry never loads it: a rule enters the registry only when a person writes its logic,
quotes its authorities from stored sources and validates it (CLAUDE.md rules 1 and 2).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
from pathlib import Path

from .research import terms

LOG = "research.jsonl"
SIMILAR = 0.5


def home(path: str | Path | None = None) -> Path:
    return Path(path or os.environ.get("IRONTAX_HOME", ".irontax"))


def log(rep: dict, directory: str | Path | None = None) -> Path | None:
    """Append a synthesized research answer to the log. Answers without a verified citation are not logged."""
    if not rep.get("answer") or not rep.get("citations"):
        return None
    d = home(directory)
    d.mkdir(parents=True, exist_ok=True)
    rec = {"time": _dt.datetime.now().isoformat(timespec="seconds"), "question": rep["question"],
           "answer": rep["answer"], "citations": rep["citations"]}
    path = d / LOG
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def _read(directory) -> list[dict]:
    path = home(directory) / LOG
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (isinstance(rec, dict) and isinstance(rec.get("question"), str) and rec["question"]
                and isinstance(rec.get("answer"), str) and isinstance(rec.get("time"), str)
                and isinstance(rec.get("citations"), list) and rec["citations"]
                and all(isinstance(c, dict) and isinstance(c.get("source"), str) and isinstance(c.get("quote"), str)
                        for c in rec["citations"])):
            out.append(rec)
    return out


def _similar(a: dict, b: dict) -> bool:
    wa, wb = set(terms(a["question"])), set(terms(b["question"]))
    if wa and wb and len(wa & wb) / len(wa | wb) >= SIMILAR:
        return True
    qa = {(c["source"], c["quote"]) for c in a["citations"]}
    return bool(qa & {(c["source"], c["quote"]) for c in b["citations"]})


def _groups(records: list[dict]) -> list[list[dict]]:
    """Connected groups under ``_similar`` (union-find)."""
    parent = list(range(len(records)))
    word_sets = [set(terms(r["question"])) for r in records]
    quote_sets = [{(c["source"], c["quote"]) for c in r["citations"]} for r in records]

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(records)):
        wi, qi = word_sets[i], quote_sets[i]
        for j in range(i + 1, len(records)):
            wj = word_sets[j]
            if (wi and wj and len(wi & wj) / len(wi | wj) >= SIMILAR) or bool(qi & quote_sets[j]):
                parent[find(i)] = find(j)
    by: dict[int, list[dict]] = {}
    for i, r in enumerate(records):
        by.setdefault(find(i), []).append(r)
    return sorted(by.values(), key=lambda g: -len(g))


def mine(kb, directory: str | Path | None = None, min_count: int = 3) -> list[dict]:
    """Draft-rule proposals for each group of logged questions asked at least ``min_count`` times."""
    proposals = []
    for group in _groups(_read(directory)):
        if len(group) < min_count:
            continue
        words = {}
        for r in group:
            for w in dict.fromkeys(terms(r["question"])):
                words[w] = words.get(w, 0) + 1
        common = [w for w, n in sorted(words.items(), key=lambda kv: (-kv[1], kv[0])) if n * 2 >= len(group)][:5]
        slug = "-".join(common) or "question"
        digest = hashlib.sha256("\n".join(sorted(r["question"] for r in group)).encode()).hexdigest()[:8]
        auths = sorted({a for r in group for c in r["citations"] for a in c.get("authorities", [])
                        if a in kb.store.authorities})
        quotes = []
        for r in group:
            for c in r["citations"]:
                if (c["source"], c["quote"]) not in quotes and c["source"] in kb.store.sources:
                    quotes.append((c["source"], c["quote"]))
        proposals.append({
            "id": f"draft.mined.{re.sub(r'[^a-z0-9]+', '_', slug)}.{digest}",
            "version": "0.0.1", "status": "draft", "kind": "calculation",
            "title": f"Proposed from {len(group)} research questions: {group[0]['question'][:100]}",
            "authorities": auths,
            "todo": "Write the rule's inputs, steps and outputs from the quoted authorities; quote each figure from a "
                    "stored source; add a benchmark case with an outside expected value; validate; then move it into "
                    "knowledge/rules/. Until then the engine keeps abstaining on these questions.",
            "questions": [r["question"] for r in group],
            "answers": [r["answer"] for r in group],
            "quotes": [{"source": s, "quote": q} for s, q in quotes],
            "asked": len(group), "first_asked": min(r["time"] for r in group), "last_asked": max(r["time"] for r in group),
        })
    return proposals


def write(proposals: list[dict], directory: str | Path | None = None) -> list[Path]:
    d = home(directory) / "proposals"
    d.mkdir(parents=True, exist_ok=True)
    paths = []
    for p in proposals:
        path = d / f"{p['id']}.json"
        path.write_text(json.dumps(p, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        paths.append(path)
    return paths
