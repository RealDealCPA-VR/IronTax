"""Authorities: where every rule's legal basis lives.

* A **Source** is an official document IronTax has actually read: its URL, the SHA-256 of the
  original bytes, and a text snapshot stored in ``knowledge/sources/``.
* An **Authority** is a citable provision (statute, regulation, ruling, case, form line...) with
  jurisdiction, effective dates, verbatim excerpts, amendment history and errata.
* ``verified`` means every excerpt was found in the stored snapshot. ``unverified`` means the
  citation is known but its text has not been checked against a stored source; conclusions that
  rely on it cannot be "established".
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .errors import AuthorityError

# type -> (rank, binding). Higher rank controls when authorities conflict.
# "binding" = controls the question for the IRS and/or courts; the rest is interpretive or procedural.
AUTHORITY_TYPES: dict[str, tuple[int, bool]] = {
    "statute": (100, True),
    "treaty": (100, True),
    "supreme_court": (95, True),
    "regulation_final": (90, True),
    "regulation_temporary": (90, True),
    "circuit_court": (85, True),  # binding only within its circuit
    "tax_court": (80, True),  # regular (precedential) opinions
    "revenue_ruling": (70, True),  # binding on the IRS; taxpayers may rely on it
    "revenue_procedure": (70, True),
    "notice": (65, True),
    "regulation_proposed": (40, False),
    "tax_court_memo": (40, False),
    "district_court": (40, False),
    "form": (30, False),  # forms and their instructions are procedural, not substantive authority
    "form_instructions": (30, False),
    "form_draft": (25, False),  # an IRS early-release draft ("not for filing"): replace with the final release
    "publication": (20, False),
    "private_letter_ruling": (10, False),  # no precedential value (IRC §6110(k)(3))
}


def normalize(text: str) -> str:
    """Collapse whitespace so excerpts match snapshots regardless of PDF line layout."""
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class Source:
    id: str
    title: str
    url: str
    retrieved: str
    original_sha256: str
    original_bytes: int
    file: str
    text_sha256: str
    extracted_with: str = ""
    publisher: str = ""
    history: list[dict] = field(default_factory=list)  # earlier snapshots this one replaced


@dataclass
class Authority:
    id: str
    citation: str
    title: str
    type: str
    jurisdiction: str = "US"
    effective_from: str | None = None
    effective_to: str | None = None
    source_id: str | None = None
    locator: str = ""
    excerpts: list[str] = field(default_factory=list)
    verification: str = "unverified"
    url: str = ""
    circuit: str | None = None
    amendments: list[dict] = field(default_factory=list)
    errata: list[dict] = field(default_factory=list)
    notes: str = ""

    @property
    def rank(self) -> int:
        return AUTHORITY_TYPES[self.type][0]

    @property
    def binding(self) -> bool:
        return AUTHORITY_TYPES[self.type][1]

    @property
    def verified(self) -> bool:
        return self.verification == "verified"

    def applies_to_year(self, tax_year: int) -> bool:
        start = date.fromisoformat(self.effective_from) if self.effective_from else date.min
        end = date.fromisoformat(self.effective_to) if self.effective_to else date.max
        return start <= date(tax_year, 12, 31) and end >= date(tax_year, 1, 1)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "citation": self.citation, "title": self.title, "type": self.type,
            "jurisdiction": self.jurisdiction, "binding": self.binding, "rank": self.rank,
            "effective_from": self.effective_from, "effective_to": self.effective_to,
            "source_id": self.source_id, "locator": self.locator, "excerpts": self.excerpts,
            "verification": self.verification, "url": self.url, "circuit": self.circuit,
            "amendments": self.amendments, "errata": self.errata, "notes": self.notes,
        }


class AuthorityStore:
    def __init__(self, sources: dict[str, Source], authorities: dict[str, Authority], source_dir: Path):
        self.sources = sources
        self.authorities = authorities
        self.source_dir = source_dir
        self._text_cache: dict[str, str] = {}

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, knowledge_dir: Path) -> "AuthorityStore":
        source_dir = knowledge_dir / "sources"
        sources: dict[str, Source] = {}
        index = source_dir / "index.json"
        if index.exists():
            for row in json.loads(index.read_text(encoding="utf-8")):
                s = Source(**row)
                if s.id in sources:
                    raise AuthorityError(f"duplicate source id {s.id}")
                sources[s.id] = s
        authorities: dict[str, Authority] = {}
        for path in sorted((knowledge_dir / "authorities").glob("*.json")):
            for row in json.loads(path.read_text(encoding="utf-8")):
                try:
                    a = Authority(**row)
                except TypeError as exc:
                    raise AuthorityError(f"{path.name}: {exc}") from None
                if a.id in authorities:
                    raise AuthorityError(f"duplicate authority id {a.id} in {path.name}")
                authorities[a.id] = a
        return cls(sources, authorities, source_dir)

    def get(self, authority_id: str) -> Authority:
        try:
            return self.authorities[authority_id]
        except KeyError:
            raise AuthorityError(f"unknown authority {authority_id!r}") from None

    def source_text(self, source_id: str) -> str:
        if source_id not in self._text_cache:
            src = self.sources[source_id]
            self._text_cache[source_id] = (self.source_dir / src.file).read_text(encoding="utf-8")
        return self._text_cache[source_id]

    # ------------------------------------------------------------------ verification
    def verify(self) -> list[str]:
        """Return a list of problems; empty means every record checks out against its source."""
        problems: list[str] = []
        for s in self.sources.values():
            path = self.source_dir / s.file
            if not path.exists():
                problems.append(f"source {s.id}: snapshot file {s.file} is missing")
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != s.text_sha256:
                problems.append(f"source {s.id}: snapshot text changed (sha256 {digest[:12]}… != recorded)")
        for a in self.authorities.values():
            where = f"authority {a.id}"
            if a.type not in AUTHORITY_TYPES:
                problems.append(f"{where}: unknown type {a.type!r}")
                continue
            for d in (a.effective_from, a.effective_to):
                if d:
                    try:
                        date.fromisoformat(d)
                    except ValueError:
                        problems.append(f"{where}: bad date {d!r}")
            if a.verification == "verified":
                if not a.source_id or a.source_id not in self.sources:
                    problems.append(f"{where}: verified but source {a.source_id!r} is unknown")
                    continue
                if not a.excerpts:
                    problems.append(f"{where}: verified but has no excerpt")
                text = normalize(self.source_text(a.source_id))
                for ex in a.excerpts:
                    if normalize(ex) not in text:
                        problems.append(f"{where}: excerpt not found in source {a.source_id}: {ex[:70]!r}")
            elif a.verification == "unverified":
                if a.excerpts:
                    problems.append(f"{where}: unverified records must not carry excerpts (nothing to check them against)")
                if not (a.url or a.source_id):
                    problems.append(f"{where}: unverified record needs a url to check it against")
            else:
                problems.append(f"{where}: verification must be 'verified' or 'unverified'")
        return problems

    # ------------------------------------------------------------------ conflicts
    def resolve_conflict(self, ids: list[str], tax_year: int, jurisdiction: str = "US",
                         circuit: str | None = None) -> dict:
        """Pick the controlling authority among ones that speak to the same point.

        Steps: drop authorities not effective for the year, from another jurisdiction, or from
        another circuit; then the highest rank controls; among equal ranks the later one controls.
        """
        considered, excluded = [], []
        for i in ids:
            a = self.get(i)
            if not a.applies_to_year(tax_year):
                excluded.append({"id": i, "reason": f"not effective for tax year {tax_year}"})
            elif a.jurisdiction != jurisdiction:
                excluded.append({"id": i, "reason": f"jurisdiction {a.jurisdiction} != {jurisdiction}"})
            elif a.type == "circuit_court" and a.circuit and circuit and a.circuit != circuit:
                excluded.append({"id": i, "reason": f"circuit {a.circuit} does not bind circuit {circuit}"})
            else:
                considered.append(a)
        considered.sort(key=lambda a: (a.rank, a.effective_from or ""), reverse=True)
        reasoning = []
        if considered:
            top = considered[0]
            reasoning.append(f"{top.citation} controls: rank {top.rank} ({top.type})"
                             + (", binding" if top.binding else ", interpretive only"))
            for other in considered[1:]:
                why = "lower in the hierarchy" if other.rank < top.rank else "earlier in time"
                reasoning.append(f"{other.citation} yields: {why}")
            if not top.binding:
                reasoning.append("no binding authority among those considered: treat the point as unsettled")
        return {
            "controlling": considered[0].id if considered else None,
            "ranking": [a.id for a in considered],
            "excluded": excluded,
            "reasoning": reasoning,
        }
