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
# A state's own authority types, ranked like their federal counterparts. Each rank rests on how the issuing body
# describes its pronouncements; the records that quote those descriptions are in knowledge/authorities/<state>.json.
STATE_TYPES: dict[str, dict[str, tuple[int, bool]]] = {
    "US-CA": {
        "ca_statute": (100, True),  # Revenue and Taxation Code
        "ca_regulation": (90, True),  # California Code of Regulations, title 18
        "ota_precedential": (80, True),  # an Office of Tax Appeals opinion designated precedential (18 CCR 30502)
        "boe_precedential": (80, True),  # a Board of Equalization precedential opinion before 2018 (18 CCR 30504)
        "ftb_legal_ruling": (70, True),  # "equivalent to an IRS Revenue Ruling" (FTB, Legal Rulings)
        "ftb_notice": (65, True),  # "equivalent to an IRS Revenue Procedure" or "Notice or Announcement" (FTB)
        "ota_nonprecedential": (40, False),  # "not precedential in any other appeal before OTA" (18 CCR 30502(b))
        "ftb_form": (30, False),
        "ftb_form_instructions": (30, False),
        "ftb_publication": (20, False),
    },
}
STATE_OF_TYPE = {t: state for state, types in STATE_TYPES.items() for t in types}
for _types in STATE_TYPES.values():
    AUTHORITY_TYPES.update(_types)
CASE_TYPES = {"supreme_court", "circuit_court", "tax_court", "tax_court_memo", "district_court",
              "ota_precedential", "boe_precedential", "ota_nonprecedential"}
# memorandum and district court opinions, and nonprecedential OTA opinions, are not precedent
PRECEDENTIAL = {"supreme_court", "circuit_court", "tax_court", "ota_precedential", "boe_precedential"}
# subsequent history: how a later decision treated a case (or a regulation)
NEGATIVE = {"reversed", "vacated", "overruled", "held_invalid"}
POSITIVE = {"affirmed", "upheld"}
CIRCUITS = {"DC", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "Federal"}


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
    court: str = ""
    decided: str | None = None
    docket: str = ""
    subsequent_history: list[dict] = field(default_factory=list)  # {"relation", "by", "excerpt", "scope"}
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

    @property
    def is_case(self) -> bool:
        return self.type in CASE_TYPES

    @property
    def precedential(self) -> bool | None:
        """For a case: whether it is precedent (a Tax Court memorandum or a district court opinion is not)."""
        return self.type in PRECEDENTIAL if self.is_case else None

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
            "court": self.court, "decided": self.decided, "docket": self.docket, "precedential": self.precedential,
            "subsequent_history": self.subsequent_history, "amendments": self.amendments, "errata": self.errata, "notes": self.notes,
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
            if a.type in STATE_OF_TYPE and a.jurisdiction != STATE_OF_TYPE[a.type]:
                problems.append(f"{where}: a {a.type} record belongs to jurisdiction {STATE_OF_TYPE[a.type]}, not "
                                f"{a.jurisdiction}")
            if a.is_case and not (a.court and a.decided):
                problems.append(f"{where}: a case record needs its court and decision date")
            if a.type == "circuit_court" and a.circuit not in CIRCUITS:
                problems.append(f"{where}: circuit must be one of {', '.join(sorted(CIRCUITS))}")
            for h in a.subsequent_history:
                problems += self._check_history(a, h)
            for d in (a.effective_from, a.effective_to, a.decided):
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

    def _check_history(self, a: Authority, h: dict) -> list[str]:
        where = f"authority {a.id} subsequent_history"
        unknown = set(h) - {"relation", "by", "excerpt", "scope"}
        if unknown:
            return [f"{where}: unknown keys {sorted(unknown)}"]
        if h.get("relation") not in NEGATIVE | POSITIVE:
            return [f"{where}: relation must be one of {', '.join(sorted(NEGATIVE | POSITIVE))}"]
        b = self.authorities.get(h.get("by"))
        if b is None or not b.is_case or not b.verified or b.source_id not in self.sources:
            return [f"{where}: 'by' must name a verified case record, not {h.get('by')!r}"]
        out = []
        if not h.get("excerpt"):
            out.append(f"{where}: quote the words of {b.id} that {h['relation'].replace('_', ' ')} it")
        elif normalize(h["excerpt"]) not in normalize(self.source_text(b.source_id)):
            out.append(f"{where}: excerpt not found in source {b.source_id}: {h['excerpt'][:70]!r}")
        if a.decided and b.decided and b.decided < a.decided:
            out.append(f"{where}: {b.id} was decided before {a.id}")
        return out

    # ------------------------------------------------------------------ conflicts
    def _history(self, a: Authority, circuit: str | None) -> tuple[str | None, list[str]]:
        """(why a later decision takes ``a`` out for this circuit, or None; notes on the rest of its history).

        A Supreme Court decision binds everywhere and a circuit court only within its circuit. A Tax Court
        decision that overrules a case or holds a regulation invalid binds the Tax Court, except where the
        taxpayer's own circuit decided the other way: the Tax Court follows that circuit (the Golsen rule)."""
        from .courts import circuit_name
        hist = sorted(((h, self.get(h["by"])) for h in a.subsequent_history), key=lambda x: x[1].decided or "")
        own = [b for h, b in hist if h["relation"] in POSITIVE and b.type == "circuit_court" and circuit
               and b.circuit == circuit]
        notes = []
        for h, b in hist:
            what = h["relation"].replace("_", " ") + (f" ({h['scope']})" if h.get("scope") else "")
            if h["relation"] in POSITIVE:
                notes.append(f"{a.citation}: {what} by {b.citation}")
            elif b.type == "supreme_court":
                return f"{what} by {b.citation}", notes
            elif b.type == "circuit_court":
                if circuit and b.circuit == circuit:
                    return f"{what} by {b.citation}, which binds the {circuit_name(circuit)}", notes
                notes.append(f"{a.citation}: {what} by {b.citation}, which binds only the {circuit_name(b.circuit)}")
            elif b.type == "tax_court":
                if own:
                    notes.append(f"{a.citation}: {what} by {b.citation}, but in the {circuit_name(circuit)} the Tax "
                                 f"Court follows {own[0].citation} (Golsen rule)")
                else:
                    return f"{what} by {b.citation}", notes
            elif b.type in ("ota_precedential", "boe_precedential") and b.jurisdiction == a.jurisdiction:
                return f"{what} by {b.citation}", notes
            else:
                notes.append(f"{a.citation}: {what} by {b.citation}, which is not precedent")
        return None, notes

    def resolve_conflict(self, ids: list[str], tax_year: int, jurisdiction: str = "US",
                         circuit: str | None = None, place: str | None = None) -> dict:
        """Pick the controlling authority among ones that speak to the same point.

        Steps: drop authorities not effective for the year or from another jurisdiction; drop a circuit
        court decision outside the taxpayer's circuit (``circuit``, or the circuit of ``place``, the
        taxpayer's legal residence or principal place of business: IRC 7482(b)(1), 28 U.S.C. 41), or
        every one when the circuit is not known; drop what a later binding decision reversed, vacated,
        overruled or held invalid (``_history``); then the highest rank controls; among equal ranks the
        later one controls.
        """
        from .courts import circuit_for, circuit_name
        reasoning, notes = [], []
        if place and not circuit:
            circuit = circuit_for(place, self)
            reasoning.append(f"{place} is in the {circuit_name(circuit)} (28 U.S.C. 41): a Tax Court decision is "
                             f"appealable there (IRC 7482(b)(1))")
        considered, excluded = [], []
        for i in ids:
            a = self.get(i)
            if not a.applies_to_year(tax_year):
                excluded.append({"id": i, "reason": f"not effective for tax year {tax_year}"})
            elif a.jurisdiction != jurisdiction:
                excluded.append({"id": i, "reason": f"jurisdiction {a.jurisdiction} != {jurisdiction}"})
            elif a.type == "circuit_court" and a.circuit and circuit and a.circuit != circuit:
                excluded.append({"id": i, "reason": f"the {circuit_name(a.circuit)} does not bind the "
                                                    f"{circuit_name(circuit)}"})
            elif a.type == "circuit_court" and a.circuit and not circuit:
                excluded.append({"id": i, "reason": f"binds only within the {circuit_name(a.circuit)}; the "
                                                    f"taxpayer's circuit is not known"})
            else:
                gone, why = self._history(a, circuit)
                notes += why
                if gone:
                    excluded.append({"id": i, "reason": gone})
                else:
                    considered.append(a)
        considered.sort(key=lambda a: (a.rank, a.decided or a.effective_from or ""), reverse=True)
        if considered:
            top = considered[0]
            reasoning.append(f"{top.citation} controls: rank {top.rank} ({top.type})"
                             + (", binding" if top.binding else ", interpretive only"))
            for other in considered[1:]:
                why = "lower in the hierarchy" if other.rank < top.rank else "earlier in time"
                reasoning.append(f"{other.citation} yields: {why}")
            if not top.binding:
                reasoning.append("no binding authority among those considered: treat the point as unsettled")
            own = [a for a in considered if a.type == "circuit_court"]
            if own and any(a.type in ("tax_court", "tax_court_memo") for a in considered):
                reasoning.append(f"the Tax Court follows {own[0].citation}, squarely in point in the "
                                 f"{circuit_name(circuit)} where appeal lies (Golsen rule)")
        if not circuit and any(e["reason"].endswith("circuit is not known") for e in excluded):
            reasoning.append("circuit court decisions were set aside: give the taxpayer's circuit or state, "
                             "since the answer can differ by circuit")
        return {
            "controlling": considered[0].id if considered else None,
            "ranking": [a.id for a in considered],
            "excluded": excluded,
            "reasoning": reasoning,
            "circuit": circuit,
            "notes": notes,
        }
