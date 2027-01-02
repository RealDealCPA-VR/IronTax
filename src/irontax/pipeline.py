"""Case resolution pipeline: ten stages from facts to a classified, evidence-backed work product.

 1 facts        normalize; optionally a language model proposes facts from free text (marked as
                assumptions to confirm, never as documents)
 2 issues       deterministic triggers from supplied facts (+ optional model suggestions, validated
                against the catalog)
 3 authority    every authority behind the governing rules, with verification status
 4 rules        the governing rules for the tax year (validated? effective?)
 5 facts check  missing facts and conflicting facts
 6 calculate    the engine, with a full trace
 7 alternatives each available election re-run and compared (client decisions, not advice)
 8 challenge    independent recomputation + invariants + coverage guards (+ optional model critic
                that can only raise questions)
 9 validate     authorities exist, are verified and effective; rules validated and effective
10 work product classified conclusions, escalations, firm-policy actions
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
import difflib
import re
from typing import Any

from . import __version__, form4562, form5452, form4797, form6252, form8824, form8863, form8949, schedule_k1, schedule_k1s
from .compliance import (LABELS, Conclusion, apply_policies, classify, record_client_decisions, worst)
from .positions import AUTHORITIES as POSITION_AUTHORITIES, assess as assess_positions
from .engine import Evaluation, Fact, Result, coerce
from .issues import alternatives_for, find_conflicts, spot_issues
from .knowledge import KnowledgeBase, load_knowledge
from .money import D, to_jsonable

CHALLENGE_TABLE_TOLERANCE = Decimal(6)  # half of a $50 Tax Table row at 22%, plus rounding

_US_STATE_CODES = frozenset({
    "al", "ak", "az", "ar", "ca", "co", "ct", "de", "dc", "fl", "ga", "hi", "id", "il", "in",
    "ia", "ks", "ky", "la", "me", "md", "ma", "mi", "mn", "ms", "mo", "mt", "ne", "nv", "nh",
    "nj", "nm", "ny", "nc", "nd", "oh", "ok", "or", "pa", "ri", "sc", "sd", "tn", "tx", "ut",
    "vt", "va", "wa", "wv", "wi", "wy", "pr", "vi", "gu", "as", "mp",
})
_STATE_FACT_KEYS = frozenset({
    "state", "resident_state", "state_of_residence", "tax_state", "filing_state", "states", "jurisdiction",
})
_STATE_PREFIX_RE = re.compile(r"^([a-z]{2})_(resident|nonresident|part_year|state_tax|withholding|income|tax)$")

_FULL_STATE_NAMES = (
    "Northern Mariana Islands", "District of Columbia", "American Samoa", "North Carolina",
    "South Carolina", "North Dakota", "South Dakota", "West Virginia", "New Hampshire",
    "Massachusetts", "Virgin Islands", "Rhode Island", "Pennsylvania", "Connecticut",
    "Mississippi", "Puerto Rico", "California", "New Jersey", "New Mexico", "Washington",
    "Louisiana", "Minnesota", "Tennessee", "Wisconsin", "Arkansas", "Colorado", "Delaware",
    "Illinois", "Kentucky", "Maryland", "Michigan", "Missouri", "Nebraska", "New York",
    "Oklahoma", "Virginia", "Alabama", "Arizona", "Florida", "Georgia", "Indiana",
    "Montana", "Vermont", "Wyoming", "Alaska", "Hawaii", "Kansas", "Nevada", "Oregon",
    "Idaho", "Maine", "Texas", "Iowa", "Ohio", "Utah", "Guam",
)
_FULL_STATE_ALT = "|".join(re.escape(s).replace(r"\ ", r"\s+") for s in _FULL_STATE_NAMES)
_POSTAL_ALT = "|".join(sorted(c.upper() for c in _US_STATE_CODES))

_FEDERAL_STATE_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"Schedule\s+A|SALT|Schedule\s+S|other\s+state\s+tax\s+credit|credit\s+reduction|FUTA|"
    r"section\s+933|excluded\s+Puerto\s+Rico|state\s+and\s+local\s+tax(?:es)?\s+deduction|"
    r"(?:paid|deduct(?:ed|ing|ion)?)\b[^.;\n]{0,50}\b(?:state\s+(?:and\s+local\s+)?)?(?:income|property|real\s+estate|sales|state)\s+tax(?:es)?"
    r")\b",
    re.IGNORECASE,
)
_FEDERAL_SCOPE_RE = re.compile(r"\b(?:federal|Form\s+1040|1040|IRS)\b", re.IGNORECASE)

# Tier 1: explicit state/local tax or state form requests -> hard fail-closed unsupported.
_TIER1_STATE_TAX_RE = re.compile(
    r"\b(?P<state>" + _FULL_STATE_ALT + r")\s+"
    r"(?:(?:state|local|personal|corporate|individual)\s+)?"
    r"(?:(?:income|franchise|corporate|personal|capital\s+gains|estate|inheritance|state|resident|nonresident|part-year)\s+tax(?:es)?|"
    r"(?:income\s+)?tax\s+return|(?:resident|nonresident|part-year|state|franchise)\s+return|"
    r"withholding\s+return|form\s+[A-Z0-9][A-Z0-9-]*)\b",
    re.IGNORECASE,
)
_TIER1_STATE_FORM_RE = re.compile(
    r"\b(?:"
    r"(?:Form\s+)?(?:IT-201|IT-203|IT-204|IT-205|NJ-1040|IL-1040|PA-40|OR-40|MI-1040|CT-1040|D-400|D-40|DR\s*0104|1-NR/PY)|"
    r"MA\s+Form\s+1|"
    r"(?:Form|FTB)\s+540(?:NR|-NR|\s+2EZ|\s+EZ)?|"
    r"540(?:NR|-NR)"
    r")\b",
    re.IGNORECASE,
)
_TIER1_POSTAL_TAX_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?P<state>(?-i:" + _POSTAL_ALT + r"))\s+"
    r"(?i:(?:(?:state|local)\s+)?(?:income|state|franchise|capital\s+gains|estate|inheritance)\s+tax(?:es)?|"
    r"(?:income\s+)?tax\s+return|(?:resident|nonresident|part-year|state)\s+return)\b"
)
_TIER1_LOCAL_TAX_RE = re.compile(
    r"\b(?P<city>New\s+York\s+City|NYC|Yonkers|Philadelphia|Detroit|San\s+Francisco|Seattle|Portland|Multnomah|"
    r"Columbus|Cleveland|Cincinnati|Kansas\s+City|St\.?\s+Louis)\s+"
    r"(?:(?:city|local|municipal)\s+)?(?:income|wage|earnings|city|local)\s+tax(?:es)?\b",
    re.IGNORECASE,
)
# Tier 2: residency-only phrasing -> unsupported unless caller explicitly scoped to federal.
_TIER2_RESIDENCY_RE = re.compile(
    r"(?i:\b(?:resident\s+of|residing\s+in|living\s+in|lived\s+in|moved\s+to|moved\s+from|domiciled\s+in|state\s+of|filing\s+in))\s+"
    r"(?:(?P<postal>(?-i:" + _POSTAL_ALT + r"))(?![A-Za-z0-9])|(?P<name>(?i:" + _FULL_STATE_ALT + r"))\b)"
)


def _is_default_zero_assumption(a: dict) -> bool:
    if a.get("origin") != "default":
        return False
    v = a.get("value")
    if v is False or v is None or v == "":
        return True
    if v is True:
        return False
    return v == 0


def _summarize_assumptions(assumptions: list[dict]) -> dict:
    default_zero_count = 0
    active_defaults: list[dict] = []
    election_defaults: list[dict] = []
    caller_assumptions: list[dict] = []
    for a in assumptions:
        origin = a.get("origin")
        if origin == "caller":
            caller_assumptions.append(a)
        elif origin == "election_default":
            election_defaults.append(a)
        elif _is_default_zero_assumption(a):
            default_zero_count += 1
        else:
            active_defaults.append(a)
    return {
        "total": len(assumptions),
        "default_zero_count": default_zero_count,
        "active_defaults": to_jsonable(active_defaults),
        "election_defaults": to_jsonable(election_defaults),
        "caller_assumptions": to_jsonable(caller_assumptions),
    }


def _format_unknown_facts(unknown_facts: list[str], suggestions: dict[str, list[str]]) -> str:
    parts = []
    for u in unknown_facts:
        sugg = suggestions.get(u)
        if sugg:
            parts.append(f"{u} (did you mean: {', '.join(sugg)}?)")
        else:
            parts.append(u)
    return ", ".join(parts)


@dataclass
class WorkProduct:
    meta: dict
    facts: dict
    issues: list[dict]
    authorities: list[dict]
    rules: list[dict]
    missing_facts: list[dict]
    conflicts: list[dict]
    calculation: dict
    alternatives: list[dict]
    challenges: list[dict]
    validation: list[dict]
    conclusions: list[Conclusion]
    classification: str
    escalations: list[dict]
    policy_actions: list[dict]
    client_decisions: list[dict]
    unsupported: list[dict]
    reviewer_questions: list[str] = field(default_factory=list)
    stages: list[dict] = field(default_factory=list)
    inference: dict = field(default_factory=dict)
    form_8949: dict = field(default_factory=dict)
    form_8863: list = field(default_factory=list)
    schedule_k1: dict = field(default_factory=dict)
    schedule_e: dict = field(default_factory=dict)
    form_5452: dict = field(default_factory=dict)
    positions: list = field(default_factory=list)
    schedule_c_line3: list = field(default_factory=list)
    owner_k1s: list = field(default_factory=list)
    gift_schedule: dict = field(default_factory=dict)
    unrelated_trades: list = field(default_factory=list)
    form_8621: list = field(default_factory=list)
    form_8992: dict = field(default_factory=dict)
    form_2290: list = field(default_factory=list)
    form_720_claims: list = field(default_factory=list)
    form_4684: dict = field(default_factory=dict)
    assumptions_summary: dict = field(default_factory=dict)
    missing_fact_specs: list[dict] = field(default_factory=list)
    unknown_fact_suggestions: dict[str, list[str]] = field(default_factory=dict)
    facts_raw: dict[str, Fact] = field(default_factory=dict, repr=False)
    _eval: Any = field(default=None, repr=False, compare=False)

    @property
    def releasable(self) -> bool:
        return (bool(self.conclusions)
                and self.classification not in ("uncertain", "unsupported")
                and not any(p["action"] == "block" for p in self.policy_actions))

    def to_dict(self, compact: bool = False, include_trace: bool | None = None,
                include_excerpts: bool | None = None) -> dict:
        want_trace = (not compact) if include_trace is None else bool(include_trace)
        want_excerpts = (not compact) if include_excerpts is None else bool(include_excerpts)

        if compact:
            zero_notes = {
                a["note"] for a in self.calculation.get("assumptions", [])
                if _is_default_zero_assumption(a)
            }
            conclusions_out = []
            for c in self.conclusions:
                cd = c.to_dict()
                cd["conditions_count"] = len(c.conditions)
                cd["conditions"] = [x for x in c.conditions if x not in zero_notes]
                cd["authorities_count"] = len(c.authorities)
                cd.pop("authorities", None)
                conclusions_out.append(cd)
            validation_out: Any = {
                "passed_count": sum(1 for v in self.validation if v.get("ok")),
                "failed": [v for v in self.validation if not v.get("ok")],
            }
            facts_out = {k: v for k, v in self.facts.items() if k != "assumed"}
            rules_out = [
                {k: r[k] for k in ("id", "version", "title", "status", "kind", "years", "covers_year") if k in r}
                for r in self.rules
            ]
            calc_out = {k: v for k, v in self.calculation.items() if k not in ("trace", "assumptions", "authorities")}
            if want_trace and "trace" in self.calculation:
                calc_out["trace"] = self.calculation["trace"]
        else:
            conclusions_out = [c.to_dict() for c in self.conclusions]
            validation_out = self.validation
            facts_out = self.facts
            rules_out = self.rules
            if want_trace:
                calc_out = self.calculation
            else:
                calc_out = {k: v for k, v in self.calculation.items() if k != "trace"}

        if want_excerpts:
            auths_out = self.authorities
        else:
            auths_out = [
                {k: a[k] for k in ("id", "citation", "title", "type", "binding", "verification") if k in a}
                for a in self.authorities
            ]

        return {
            "meta": self.meta, "classification": self.classification,
            "classification_label": LABELS[self.classification], "releasable": self.releasable,
            "conclusions": conclusions_out,
            "escalations": self.escalations, "policy_actions": self.policy_actions,
            "missing_facts": self.missing_facts,
            "missing_fact_specs": self.missing_fact_specs,
            "conflicts": self.conflicts,
            "unsupported": self.unsupported, "issues": self.issues,
            "alternatives": to_jsonable(self.alternatives), "challenges": to_jsonable(self.challenges),
            "validation": validation_out, "authorities": auths_out, "rules": rules_out,
            "facts": facts_out,
            "assumptions_summary": self.assumptions_summary,
            **({"unknown_fact_suggestions": self.unknown_fact_suggestions} if self.unknown_fact_suggestions else {}),
            "client_decisions": self.client_decisions,
            "reviewer_questions": self.reviewer_questions, "calculation": calc_out,
            "stages": self.stages, "inference": self.inference,
            **({"positions": self.positions} if self.positions else {}),
            **({"form_8949": to_jsonable(self.form_8949)} if self.form_8949 else {}),
            **({"form_8863": to_jsonable(self.form_8863)} if self.form_8863 else {}),
            **({"schedule_k1": to_jsonable(self.schedule_k1)} if self.schedule_k1 else {}),
            **({"schedule_e": to_jsonable(self.schedule_e)} if self.schedule_e else {}),
            **({"form_5452": to_jsonable(self.form_5452)} if self.form_5452 else {}),
            **({"schedule_c_line3": to_jsonable(self.schedule_c_line3)} if self.schedule_c_line3 else {}),
            **({"owner_k1s": to_jsonable(self.owner_k1s)} if self.owner_k1s else {}),
            **({"gift_schedule": to_jsonable(self.gift_schedule)} if self.gift_schedule else {}),
            **({"unrelated_trades": to_jsonable(self.unrelated_trades)} if self.unrelated_trades else {}),
            **({"form_8621": to_jsonable(self.form_8621)} if self.form_8621 else {}),
            **({"form_8992": to_jsonable(self.form_8992)} if self.form_8992 else {}),
            **({"form_720_claims": to_jsonable(self.form_720_claims)} if self.form_720_claims else {}),
            **({"form_2290": to_jsonable(self.form_2290)} if self.form_2290 else {}),
            **({"form_4684": to_jsonable(self.form_4684)} if self.form_4684 else {}),
        }

    def to_markdown(self, compact: bool = False) -> str:
        return render_markdown(self, compact=compact)


# The returns IronTax prepares (a case's "return", default "1040") and the prefix of their rules' ids: an issue
# catalog file names its return, and the guards of the other returns do not run.
RETURNS = {"1040": "fed.ind.", "1120": "fed.corp.", "1041": "fed.fid.", "1065": "fed.pship.", "1120S": "fed.scorp.",
           "941": "fed.f941.", "944": "fed.f944.", "940": "fed.f940.", "945": "fed.f945.", "943": "fed.f943.", "941X": "fed.f941x.", "944X": "fed.f944x.", "943X": "fed.f943x.", "CT1X": "fed.ct1x.", "CT1": "fed.ct1.", "709": "fed.gift.", "706": "fed.estate.",
           "990T": "fed.eo.", "2290": "fed.hvut.", "720": "fed.excise.", "8849": "fed.f8849."}

RETURN_SUMMARY_LINES = {
    "1040": ("refund", "amount_owed", "total_tax"),
    "1120": ("corp_overpayment", "corp_amount_owed", "corp_line31"),
    "1041": ("fid_overpayment", "fid_amount_owed", "fid_line24"),
    "1065": ("pship_line32", "pship_line31", "pship_line28"),
    "1120S": ("scorp_line27", "scorp_line26", "scorp_line23c"),
    "941": ("f941_line15", "f941_line14", "f941_line12"),
    "944": ("f944_line12a", "f944_line11", "f944_line9"),
    "940": ("f940_line15a", "f940_line14", "f940_line12"),
    "945": ("f945_line6a", "f945_line5", "f945_line3"),
    "943": ("f943_line16a", "f943_line15", "f943_line13"),
    "941X": ("f941x_credit", "f941x_amount_owed", "f941x_line27"),
    "943X": ("f943x_credit", "f943x_amount_owed", "f943x_line25"),
    "CT1X": ("ct1x_credit", "ct1x_amount_owed", "ct1x_line26"),
    "944X": ("f944x_credit", "f944x_amount_owed", "f944x_line27"),
    "CT1": ("ct1_line18a", "ct1_line17", "ct1_line15"),
    "709": ("gift_line20a", "gift_line19", "gift_line17"),
    "706": ("estate_overpayment", "estate_balance_due", "estate_total_transfer_taxes"),
    "990T": ("eo_p3_line10", "eo_p3_line9", "eo_p3_line4"),
    "2290": (None, "hvut_line6", "hvut_line4"),
    "720": ("ex_line11a", "ex_line10", "ex_line3"),
    "8849": ("f8849_line1a", None, None),
}


def _skip_guards(return_type: str) -> tuple[str, ...]:
    """Guard rule prefixes belonging to other return types (ca.ind.* applies only to Form 1040)."""
    skip = [p for r, p in RETURNS.items() if r != return_type]
    if return_type != "1040":
        skip.append("ca.ind.")
    return tuple(skip)


def _ca_active(jurisdiction: str, return_type: str, year: int, facts: dict[str, Fact], reg) -> bool:
    if return_type != "1040" or year not in (2024, 2025):
        return False
    if jurisdiction == "US-CA":
        return True
    for ca_key in ("ca_resident", "ca_part_year_or_nonresident"):
        if ca_key in facts:
            try:
                if coerce(reg.inputs.get(ca_key), facts[ca_key].value, ca_key):
                    return True
            except Exception:
                pass
    return False


def _check_jurisdiction(jurisdiction: str, return_type: str, year: int,
                        facts: dict[str, Fact], unknown_facts: list[str], reg,
                        *, question: str = "", text: str = "",
                        explicit_jurisdiction: bool = False,
                        notes_out: list[str] | None = None) -> list[str]:
    """Fail-closed check for unsupported jurisdictions, state facts, and free-text state/local requests."""
    issues: list[str] = []
    if jurisdiction == "US":
        pass
    elif jurisdiction == "US-CA":
        if return_type != "1040":
            issues.append(f"Jurisdiction {jurisdiction!r} is only supported for individual returns (Form 1040 / "
                          f"California Form 540, 2024-2025), not Form {return_type}.")
        elif year not in (2024, 2025):
            issues.append(f"Jurisdiction {jurisdiction!r} individual returns (California Form 540/540NR) are only "
                          f"supported for tax years 2024-2025, not {year}.")
    else:
        issues.append(f"Jurisdiction {jurisdiction!r} is not supported by IronTax (supported: 'US' federal and "
                      "'US-CA' individual 2024-2025); a preparer must evaluate state, local, or foreign obligations.")
    if return_type != "1040":
        for ca_key in ("ca_resident", "ca_part_year_or_nonresident"):
            if ca_key in facts and coerce(reg.inputs.get(ca_key), facts[ca_key].value, ca_key):
                issues.append(f"{ca_key} was supplied on Form {return_type}, but California state rules are only "
                              "implemented for Form 1040 individual returns (2024-2025).")
    for name in unknown_facts:
        low = name.lower()
        if low in _STATE_FACT_KEYS:
            val = facts[name].value
            issues.append(f"State/jurisdiction fact {name}={val!r} is not supported; IronTax only models federal "
                          "returns ('US') and California individual returns (2024-2025 via ca_resident / "
                          "ca_part_year_or_nonresident).")
        else:
            m = _STATE_PREFIX_RE.match(low)
            if m and m.group(1) in _US_STATE_CODES:
                issues.append(f"State fact {name!r} ({m.group(1).upper()}) is not supported by IronTax; a preparer "
                              "must evaluate that state's return.")

    # Free-text two-tier state/local tax detection (zero-false-positive on federal context / SALT / Schedule A).
    free_text = "\n".join(x for x in (question, text) if isinstance(x, str) and x.strip())
    if free_text:
        ca_ok = _ca_active(jurisdiction, return_type, year, facts, reg)
        federal_scoped = explicit_jurisdiction or bool(_FEDERAL_SCOPE_RE.search(free_text))
        seen_t1: set[str] = set()
        seen_t2: set[str] = set()
        for clause in re.split(r"[.!?\n;]+", free_text):
            clause = clause.strip()
            if not clause or _FEDERAL_STATE_CONTEXT_RE.search(clause):
                continue
            # Tier 1a: full state/territory name + tax/return/form noun
            for m in _TIER1_STATE_TAX_RE.finditer(clause):
                st = m.group("state")
                if ca_ok and st.lower() == "california":
                    continue
                key = st.lower()
                if key not in seen_t1:
                    seen_t1.add(key)
                    issues.append(
                        f"Request mentions {st} state/local tax ({m.group(0)!r}), which is not supported in this run; "
                        "IronTax only models federal returns ('US') and California individual returns (2024-2025 via "
                        "ca_resident / ca_part_year_or_nonresident)."
                    )
            # Tier 1b: unambiguous state form IDs
            for m in _TIER1_STATE_FORM_RE.finditer(clause):
                form_txt = m.group(0)
                if ca_ok and "540" in form_txt:
                    continue
                key = form_txt.lower()
                if key not in seen_t1:
                    seen_t1.add(key)
                    issues.append(
                        f"Request mentions state tax form {form_txt!r}, which is not supported in this run; "
                        "a preparer must evaluate the state return."
                    )
            # Tier 1c: case-sensitive uppercase 2-letter postal code + tax/return noun
            for m in _TIER1_POSTAL_TAX_RE.finditer(clause):
                st = m.group("state")
                if ca_ok and st == "CA":
                    continue
                key = st.lower()
                if key not in seen_t1:
                    seen_t1.add(key)
                    issues.append(
                        f"Request mentions {st} state tax ({m.group(0)!r}), which is not supported in this run; "
                        "IronTax only models federal returns ('US') and California individual returns (2024-2025)."
                    )
            # Tier 1d: major local income taxes
            for m in _TIER1_LOCAL_TAX_RE.finditer(clause):
                city = m.group("city")
                key = city.lower()
                if key not in seen_t1:
                    seen_t1.add(key)
                    issues.append(
                        f"Request mentions local tax ({m.group(0)!r}), which IronTax does not model; "
                        "a preparer must evaluate municipal/local tax obligations."
                    )
            # Tier 2: residency-only phrasing
            for m in _TIER2_RESIDENCY_RE.finditer(clause):
                st = m.group("postal") or m.group("name") or ""
                if ca_ok and st.lower() in ("ca", "california"):
                    continue
                key = st.lower()
                if key in seen_t1 or key in seen_t2:
                    continue
                seen_t2.add(key)
                if not federal_scoped:
                    issues.append(
                        f"Request mentions residency/filing in {st} ({m.group(0)!r}) without scoping to federal tax; "
                        "IronTax does not model that state's return (specify 'jurisdiction': 'US' or 'federal' for "
                        "federal-only analysis)."
                    )
                elif notes_out is not None:
                    notes_out.append(
                        f"Case text mentions {st} ({m.group(0)!r}); this work product covers federal tax only "
                        "and does not evaluate state or local tax obligations."
                    )
    return issues


def resolve(case: dict, kb: KnowledgeBase | None = None, assistant: Any = None) -> WorkProduct:
    if not isinstance(case, dict):
        raise ValueError(f"case must be a mapping, got {type(case).__name__}")
    if "tax_year" not in case:
        raise ValueError("case must include 'tax_year'")
    raw_year = case["tax_year"]
    if isinstance(raw_year, bool) or not isinstance(raw_year, (int, str)):
        raise ValueError(f"tax_year must be an integer, got {raw_year!r}")
    try:
        year = int(raw_year)
    except (TypeError, ValueError):
        raise ValueError(f"tax_year must be an integer, got {raw_year!r}") from None
    raw_facts = case.get("facts")
    if raw_facts is None:
        raw_facts = {}
    elif not isinstance(raw_facts, dict):
        raise ValueError(f"facts must be a mapping, got {type(raw_facts).__name__}")
    raw_juris = case.get("jurisdiction", "US")
    if not isinstance(raw_juris, str):
        raise ValueError(f"jurisdiction must be a string, got {type(raw_juris).__name__}")
    jurisdiction = raw_juris.strip()
    explicit_jurisdiction = "jurisdiction" in case and bool(jurisdiction)

    kb = kb or load_knowledge()
    reg = kb.registry
    stages: list[dict] = []
    return_type = str(case.get("return", "1040"))
    if return_type not in RETURNS:
        raise ValueError(f"return {return_type!r} is not supported: give one of {', '.join(RETURNS)}")
    if return_type != "1040":
        for key in ("transactions", "students", "assets", "property_sales", "installment_sales", "like_kind_exchanges",
                    "partnership_k1s", "s_corporation_k1s", "estate_trust_k1s", "pfics", "cfcs", "casualties", "rentals",
                    "form_8814_children"):
            if case.get(key):
                raise ValueError(f"{key} is for an individual return (Form 1040), not Form {return_type}")
    if case.get("owners"):
        raise ValueError("a case with owners is a flow-through simulation: run it with `irontax simulate` "
                         "(irontax.flowthrough.simulate)")
    if case.get("beneficiaries") is not None:
        raise ValueError("a case with beneficiaries is a fiduciary simulation: run it with `irontax simulate` "
                         "(irontax.flowthrough.simulate)")
    if return_type != "1120" and case.get("distributions"):
        raise ValueError('distributions are for a corporation return: give the case "return": "1120"')
    if return_type != "1120" and case.get("debt_financed_stock"):
        raise ValueError('debt_financed_stock is for a corporation return: give the case "return": "1120"')
    if return_type != "709" and (case.get("gifts") or case.get("spouse_gifts") or case.get("split_gifts")):
        raise ValueError('gifts are for a gift tax return: give the case "return": "709"')
    if case.get("employees") is not None:
        # A payroll case (an employer's or a household employer's employees by quarter) is run by irontax.payroll,
        # which figures the employment tax returns and, for a household, Schedule H on the employer's Form 1040.
        raise ValueError("employees are for a payroll case: run `irontax payroll CASE` (irontax.payroll.figure)")
    if "eo_nol_coordinated" in raw_facts:
        coord_fact = Fact.of(raw_facts["eo_nol_coordinated"])
        if coerce(reg.inputs.get("eo_nol_coordinated"), coord_fact.value, "eo_nol_coordinated"):
            raise ValueError("eo_nol_coordinated is set when the case's unrelated_trades are figured; leave it out of the facts")
    if return_type != "990T" and case.get("unrelated_trades"):
        raise ValueError('unrelated_trades are for an exempt organization business income tax return: give the case "return": "990T"')
    if return_type != "2290" and (case.get("vehicles") or case.get("weight_increases") or case.get("credits")):
        raise ValueError('vehicles are for a heavy highway vehicle use tax return: give the case "return": "2290"')
    if return_type != "720" and case.get("automobiles"):
        raise ValueError('automobiles are for the gas guzzler tax on a quarterly excise tax return: give the case "return": "720"')
    if return_type != "8849" and (case.get("form_8849_schedule") is not None
                                  or case.get("filed_electronically") is not None):
        raise ValueError('form_8849_schedule and filed_electronically are for a claim for refund of excise taxes: give '
                         'the case "return": "8849"')
    if return_type not in ("720", "8849") and case.get("fuel_claims"):
        raise ValueError('fuel_claims are Schedule C claims on a quarterly excise tax return ("return": "720") or '
                         'Schedule 1 claims on a claim for refund of excise taxes ("return": "8849")')
    if return_type != "720" and any(case.get(k) for k in ("chemicals", "imported_substances", "odcs", "odc_products",
                                                           "odc_floor_stocks")):
        raise ValueError('chemicals and ODCs are for the environmental taxes on a quarterly excise tax return: give the case "return": "720"')

    # 1 ── facts
    facts = {k: Fact.of(v) for k, v in raw_facts.items()}
    model_facts: dict[str, Any] = {}
    if case.get("text") and assistant is not None:
        try:
            extracted = assistant.extract_facts(
                case["text"], reg.inputs, return_type=return_type,
                jurisdiction=jurisdiction, question=case.get("question", ""),
            )
        except TypeError:
            try:
                extracted = assistant.extract_facts(case["text"], reg.inputs, return_type=return_type)
            except TypeError:
                extracted = assistant.extract_facts(case["text"], reg.inputs)
        for name, value in extracted.items():
            if name not in facts:
                facts[name] = Fact(value, "assumption", "proposed by a language model from the case text; confirm")
                model_facts[name] = value
    # Form 8814 for each child the case lists (line C); the facts they replace can't also be stated.
    if case.get("form_8814_children") is not None:
        from . import form8814
        stated = [n for n in form8814.STATED if n in facts]
        if stated:
            raise ValueError(f"form_8814_children replaces {', '.join(stated)}: give the children or the facts, not both")
        ca_flag = coerce(reg.inputs.get("ca_resident"), facts["ca_resident"].value, "ca_resident") if "ca_resident" in facts else False
        children = form8814.prepare(case["form_8814_children"], year, reg, california=ca_flag)
        for name, value in children["facts"].items():
            facts[name] = Fact(value, "computed", f"Form 8814 for each of {children['children']} children")
    # Form 8949 from the case's sales, totaled into the Schedule D lines; a line also stated directly is a conflict.
    prepared, sale_conflicts = {}, []
    # S corporation K-1s first: Form 7203 sends distributions over stock basis and gains on loan repayments to
    # Form 8949.
    s_corps = schedule_k1s.prepare(case["s_corporation_k1s"], year) if case.get("s_corporation_k1s") else {}
    # Partnership distributions in excess of basis (worksheet line 11b) are gains on Form 8949 too.
    sales = list(case.get("transactions") or []) + (s_corps.get("sales") or []) + \
        (schedule_k1.excess_distribution_sales(case["partnership_k1s"], year) if case.get("partnership_k1s") else [])
    if sales:
        prepared = form8949.prepare(sales, year)
        for name, value in prepared["facts"].items():
            if name in facts:
                sale_conflicts.append({"id": "transactions-and-schedule-d-lines", "facts": [name],
                                       "message": f"{name} was stated and also figured from the case's sales; "
                                                  "IronTax kept the stated amount. Give one or the other."})
            else:
                facts[name] = Fact(value, "computed", f"Form 8949 from {len(prepared['rows'])} sales")
    # Form 8863 Part III from the case's students, totaled into Part I line 1 and Part II line 10.
    students = form8863.prepare(case["students"], year) if case.get("students") else {}
    for name, value in (students.get("facts") or {}).items():
        if name in facts:
            sale_conflicts.append({"id": "students-and-form-8863-lines", "facts": [name],
                                   "message": f"{name} was stated and also figured from the case's students; "
                                              "IronTax kept the stated amount. Give one or the other."})
        else:
            facts[name] = Fact(value, "computed", f"Form 8863 Part III from {len(students['rows'])} students")
    # Form 4562 from the case's assets; with the business's profit before depreciation, Schedule C net profit too.
    depreciation = _prepare_form_4562(case, year, kb, facts, sale_conflicts)
    partners = _prepare_k1s(case, year, facts, sale_conflicts, s_corps, kb)
    beneficiary = _prepare_estate_trust_k1s(case, year, facts, partners, sale_conflicts)
    rentals = _prepare_rentals(case, year, facts, sale_conflicts)
    if "qbi_multiple_businesses" not in facts and _own_businesses(facts) > 1:
        # Schedule C and Schedule F are two trades or businesses unless aggregated (state false for that).
        facts["qbi_multiple_businesses"] = Fact(True, "computed", "Schedule C and Schedule F: two trades or businesses")
    casualties = {}
    k1_line34 = {k: (partners or {}).get("facts", {}).get(f"f4684_k1_{k}", Decimal(0))
                 for k in ("business_loss", "income_loss", "gain")}   # K-1 box 11 (S corporation box 10) code B
    if case.get("casualties") or any(k1_line34.values()):
        from . import casualty
        casualties = casualty.prepare(case, year, reg, k1_line34)
        ref = " and ".join(x for x in (
            f"Form 4684 from {len(case['casualties'])} casualty or theft events" if case.get("casualties") else "",
            "Schedule K-1 involuntary conversions (Form 4684 line 34)" if any(k1_line34.values()) else "") if x)
        for name, value in casualties["facts"].items():
            facts[name] = Fact(value, "computed", ref)
        for name, value in casualties["schedule_d"].items():
            stated = facts[name].value if name in facts else 0
            facts[name] = Fact(D(stated) + value, "computed", f"{ref} (net casualty gain) plus the stated amount")
        if casualties.get("other_itemized_deductions"):
            stated = facts["other_itemized_deductions"].value if "other_itemized_deductions" in facts else 0
            facts["other_itemized_deductions"] = Fact(D(stated) + casualties["other_itemized_deductions"], "computed",
                                                      "Form 4684 lines 32 and 38b (income-producing property) plus the stated amount")
    business_sales = _prepare_form_4797(case, year, kb, facts, sale_conflicts,
                                        disposed=(depreciation or {}).get("sales", []),
                                        k1=(partners or {}).get("facts"), casualty=casualties.get("form_4797"),
                                        involuntary=casualties.get("realized_gains", Decimal(0)))
    interest_453a = ((business_sales or {}).get("installments") or {}).get("section_453a_interest")
    if interest_453a:
        stated = facts["other_taxes"].value if "other_taxes" in facts else 0
        facts["other_taxes"] = Fact(D(stated) + interest_453a, "computed",
                                    "Interest on the deferred tax of installment obligations (section 453A, Schedule 2 line 15) "
                                    "plus the stated amount")
    farm = _passive_farm(year, kb, facts)
    if partners.get("passive") or rentals.get("passive") or (beneficiary or {}).get("passive") or farm:
        _form_8582(partners, rentals, year, kb, facts, sale_conflicts, farm)
    if rentals and not rentals.get("passive"):   # royalties only: no Form 8582
        from . import rentals as rental_module
        rental_module.finish(rentals, [])
    if rentals.get("rental_qbi"):
        _computed(facts, sale_conflicts, "rental_qbi", rentals["rental_qbi"],
                  "Schedule E Part I rentals that are a trade or business, as included in taxable income",
                  "rentals-and-return-lines")
    if rentals.get("rental_qbi_prior_allowed"):
        stated = facts["qbi_loss_carryforward"].value if "qbi_loss_carryforward" in facts else 0
        facts["qbi_loss_carryforward"] = Fact(
            D(stated) + rentals["rental_qbi_prior_allowed"], "computed",
            "The QBI part of the rentals' prior unallowed losses allowed this year (QBI Loss Tracking Worksheet; a loss "
            "from a separate trade or business, Form 8995 line 3) plus the stated carryforward")
    # Build Form 8995-A columns after Form 8582 and rental_module.finish() so rental_qbi and passive-limited K-1 QBI
    # are already finalized.
    _qbi_columns(case, facts, partners, beneficiary)
    distributions = _form_5452(case, year, kb, facts) if case.get("distributions") else {}
    line3 = _schedule_c_line3(case, facts) if case.get("debt_financed_stock") else []
    gift_schedule = {}
    if case.get("gifts") or case.get("spouse_gifts"):
        from . import gifts
        gift_schedule = gifts.prepare(case, year, reg)
        for name, value in gift_schedule["facts"].items():
            facts[name] = Fact(value, "computed", f"Form 709 Schedule A from {len(gift_schedule['rows'])} donees")
    if case.get("prior_periods") is not None:
        from . import gifts
        if case.get("return") != "709":
            raise ValueError("prior_periods is Form 709 Schedule B (give \"return\": \"709\")")
        prior = gifts.schedule_b(case, year, reg)
        for name, value in prior["facts"].items():
            facts[name] = Fact(value, "computed", f"Form 709 Schedule B from {len(prior['rows'])} prior periods "
                               "(Worksheet for Schedule B, Column (c))")
        gift_schedule = ({**gift_schedule, "schedule_b": prior} if gift_schedule
                         else {"schedule_b": prior, "authorities": prior["authorities"]})
    if case.get("lifetime_gifts") is not None:
        from . import gifts
        if case.get("return") != "706":
            raise ValueError("lifetime_gifts is the Form 706 Line 4 and Line 7 Worksheets (give \"return\": \"706\")")
        worksheets = gifts.estate_worksheets(case, year, reg)
        for name, value in worksheets["facts"].items():
            facts[name] = Fact(value, "computed", f"Form 706 Line 4 and Line 7 Worksheets from "
                               f"{len(worksheets['rows'])} gift periods")
        gift_schedule = {"estate_worksheets": worksheets, "authorities": worksheets["authorities"]}
    if case.get("schedule_r1") is not None:
        from . import gifts
        if case.get("return") != "706":
            raise ValueError("schedule_r1 is Form 706 Schedule R-1 (give \"return\": \"706\")")
        r1 = gifts.schedule_r1(case, year, reg)
        for name, value in r1["facts"].items():
            facts[name] = Fact(value, "computed", f"Schedule R-1 (Form 706) for {len(r1['rows'])} trusts")
        gift_schedule = {**gift_schedule, "schedule_r1": r1,
                         "authorities": gift_schedule.get("authorities", []) + r1["authorities"]}
    trades = {}
    if case.get("unrelated_trades"):
        from . import ubit
        trades = ubit.prepare(case, year, reg)
        for name, value in trades["facts"].items():
            facts[name] = Fact(value, "computed", f"Form 990-T from {len(trades['rows'])} Schedules A")
    pfics = {}
    if case.get("pfics"):
        from . import pfic
        pfics = pfic.prepare(case, year, reg)
        for name, value in pfics["facts"].items():
            facts[name] = Fact(value, "computed", f"Form 8621 for {len(pfics['rows'])} PFICs")
    vehicles = {}
    if case.get("vehicles") or case.get("weight_increases") or case.get("credits"):
        from . import hvut
        vehicles = hvut.prepare(case, year, reg)
        for name, value in vehicles["facts"].items():
            facts[name] = Fact(value, "computed", f"Form 2290 page 2 from {len(vehicles['rows'])} vehicles"
                               if name == "hvut_line2" else
                               f"Form 2290 line 3 worksheet for {len(vehicles['increases'])} weight increases"
                               if name == "hvut_line3" else
                               f"Form 2290 line 5 worksheet for {len(vehicles['credits'])} vehicles")
    autos = {}
    if case.get("automobiles"):
        from . import form6197
        autos = form6197.prepare(case, year, reg)
        for name, value in autos["facts"].items():
            facts[name] = Fact(value, "computed", f"Form 6197 line 13 from {len(autos['rows'])} model types")
    chemicals = {}
    if any(case.get(k) is not None for k in ("chemicals", "imported_substances", "odcs", "odc_products",
                                             "odc_floor_stocks")):
        from . import form6627
        chemicals = form6627.prepare(case, year, reg)
        for name, value in chemicals["facts"].items():
            facts[name] = Fact(value, "computed", "Form 6627 from the case's " + ", ".join(chemicals["rows"])
                               + (chemicals["note"] if name == "ex_imported_substances_tax" else ""))
    fuel_claims = {}
    if case.get("fuel_claims") is not None:
        from . import excise_claims
        if case.get("return") == "8849":
            fuel_claims = excise_claims.prepare_8849(case, year, reg)
            for name, value in fuel_claims["facts"].items():
                facts[name] = Fact(value, "computed",
                                   f"Schedule {fuel_claims['schedule']} (Form 8849) from {len(fuel_claims['rows'])} claims")
        else:
            fuel_claims = excise_claims.prepare(case, year, reg)
            facts["ex_claims"] = Fact(fuel_claims["facts"]["ex_claims"], "computed",
                                      f"Form 720 Schedule C from {len(fuel_claims['rows'])} claims")
    cfcs = {}
    if case.get("cfcs"):
        from . import cfc
        cfcs = cfc.prepare(case, year, reg)
        for name, value in cfcs["facts"].items():
            if name == "owns_cfc_or_pfic" and name in facts:
                continue
            if name in facts:   # S corporation K-1 box 10 codes E and F, added to the CFCs' amounts
                facts[name] = Fact(value + D(facts[name].value), "computed",
                                   f"Forms 5471 and 8992 for {len(cfcs['rows'])} CFCs plus {facts[name].value} from "
                                   f"Schedule K-1 (Form 1120-S)")
                continue
            facts[name] = Fact(value, "computed", f"Forms 5471 and 8992 for {len(cfcs['rows'])} CFCs")
    _nol_first_pass(year, kb, facts)
    stages.append({"stage": "facts", "detail": f"{len(facts)} facts ({len(model_facts)} model-proposed)"
                   + (f"; Form 8949 from {len(prepared['rows'])} sales" if prepared else "")
                   + (f"; Form 8863 Part III for {len(students['rows'])} students" if students else "")
                   + (f"; Form 4562 from {len(depreciation['rows'])} assets" if depreciation else "")
                   + (f"; Form 4797 from {len(business_sales['rows'])} sales" if business_sales.get("rows") else "")
                   + (f"; Form 6252 from {len(business_sales['installments']['rows'])} installment sales"
                      if business_sales.get("installments") else "")
                   + (f"; Form 8824 from {len(business_sales['exchanges']['rows'])} like-kind exchanges"
                      if business_sales.get("exchanges") else "")
                   + (f"; Schedule K-1 (Form 1065) from {len(partners['rows'])} partnerships" if partners.get("rows") else "")
                   + (f"; Schedule K-1 (Form 1120-S) from {len(partners['s_corporations'])} S corporations"
                      if partners.get("s_corporations") else "")
                   + (f"; Schedule K-1 (Form 1041) from {len(beneficiary['rows'])} estates or trusts" if beneficiary else "")
                   + (f"; Form 5452 from {len(distributions['rows'])} distributions" if distributions else "")
                   + (f"; Form 709 Schedule A for {len(gift_schedule['rows'])} donees"
                      if gift_schedule.get("rows") is not None else "")
                   + (f"; Form 709 Schedule B from {len(gift_schedule['schedule_b']['rows'])} prior periods"
                      if gift_schedule.get("schedule_b") else "")
                   + (f"; {len(trades['rows'])} Schedules A (Form 990-T)" if trades else "")})

    # 2 ── issues
    issues = spot_issues(kb.issues, reg, facts, year, return_type)
    if assistant is not None and (case.get("question") or case.get("text")):
        known = {i.id: i for i in kb.issues.issues}
        for iid in assistant.discover_issues(case.get("question", "") + "\n" + case.get("text", ""),
                                             [(i.id, i.title) for i in kb.issues.issues]):
            if iid in known and known[iid] not in issues and known[iid].covers(year) \
                    and known[iid].return_type == return_type:
                issues.append(known[iid])
    targets = _unique(t for i in issues for t in i.targets)
    stages.append({"stage": "issues", "detail": f"{len(issues)} issues, {len(targets)} conclusions to reach"})

    # 5 ── conflicts (needed by classification), 6 ── calculate
    position_rows, position_counts = assess_positions(case.get("positions"))
    conflicts = find_conflicts(kb.issues, reg, facts, return_type) + sale_conflicts
    full = Evaluation(reg, year, facts, track_deps=True)
    result = full.run(targets, skip_guards=_skip_guards(return_type))
    stages.append({"stage": "calculate", "detail": f"{len(result.trace)} traced steps, "
                   f"{len(result.missing)} missing facts, {len(result.abstained)} abstentions"})

    # 3/4 ── authority and governing rules
    rule_rows = [{**reg.rules[r].summary(), "covers_year": reg.rules[r].covers(year)} for r in result.rules_applied]
    # A guard that could not be decided (a fact it needs is missing, or a value it reads abstained) is treated
    # like one that fired: the provision cannot be ruled out, so it is never silently dropped.
    guards = result.guards_fired + result.guards_undetermined
    auth_ids = _unique(result.authorities + [a for g in guards for a in g["authorities"]]
                       + [a for e in result.exceptions_applied for a in e["authority"]]
                       + (POSITION_AUTHORITIES if position_rows else [])
                       + prepared.get("authorities", []) + gift_schedule.get("authorities", [])
                       + trades.get("authorities", []) + pfics.get("authorities", []) + cfcs.get("authorities", [])
                       + vehicles.get("authorities", []) + autos.get("authorities", []) + chemicals.get("authorities", []) + casualties.get("authorities", []) + fuel_claims.get("authorities", [])
                       + ([f"i8865-{year}"] if any(r.get("form") == "8865" for r in (partners or {}).get("rows", [])) else [])
                       + ([f"i1041sk1-{year}"] if beneficiary else []))
    authorities = [kb.store.get(a).to_dict() for a in auth_ids if a in kb.store.authorities]
    draft_authorities = [a["id"] for a in authorities if a.get("type") == "form_draft"]
    stages.append({"stage": "authority", "detail": f"{len(authorities)} authorities, "
                   f"{sum(1 for a in authorities if a['verification'] == 'verified')} verified"})

    # 7 ── alternatives (elections)
    alternatives = _alternatives(kb, year, facts, issues, result, return_type)
    stages.append({"stage": "alternatives", "detail": f"{len(alternatives)} election alternatives evaluated"})

    # 8 ── challenge
    challenges = _challenges(kb, year, facts, result, full=full)
    reviewer_questions: list[str] = []
    if assistant is not None:
        reviewer_questions = assistant.challenge(_summary_for_model(case, result, issues))
    stages.append({"stage": "challenge", "detail": f"{sum(1 for c in challenges if not c['ok'])} of "
                   f"{len(challenges)} checks failed; {len(result.guards_fired)} unsupported provisions may apply, "
                   f"{len(result.guards_undetermined)} cannot be ruled out"})

    # 9 ── validation
    unknown_fact_suggestions: dict[str, list[str]] = {}
    if result.unknown_facts:
        known_inputs = sorted(reg.inputs)
        for unk in result.unknown_facts:
            close = difflib.get_close_matches(unk, known_inputs, n=3, cutoff=0.6)
            if close:
                unknown_fact_suggestions[unk] = close

    validation = _validate(kb, year, result, auth_ids, unknown_fact_suggestions=unknown_fact_suggestions)
    invalidated_authorities = [v for v in validation if not v["ok"] and v["check"].endswith(" subsequent history")]
    jurisdiction_notes: list[str] = []
    jurisdiction_errors = _check_jurisdiction(
        jurisdiction, return_type, year, facts, result.unknown_facts, reg,
        question=case.get("question", ""), text=case.get("text", ""),
        explicit_jurisdiction=explicit_jurisdiction, notes_out=jurisdiction_notes,
    )
    for err in jurisdiction_errors:
        validation.append({"check": "supported jurisdiction", "ok": False, "detail": err})
    stages.append({"stage": "validate", "detail": f"{sum(1 for v in validation if not v['ok'])} problems"})

    # 10 ── conclusions and work product (dependency-DAG attribution from Stage 6, zero re-evaluation)
    conclusions = []
    failed = [c for c in challenges if not c["ok"]]
    store_auths = kb.store.authorities
    unverified_set = {a for a in auth_ids if (rec := store_auths.get(a)) is None or not rec.verified}
    rules_map = reg.rules
    for t in targets:
        attr = full.attribution(t)
        touched = attr["touched"]
        unverified = [a for a in attr["trace_authorities"]
                      if a in unverified_set or (rec := store_auths.get(a)) is None or not rec.verified]
        level, reasons, conditions = classify(
            abstained=attr["abstained"], missing=attr["unresolved"],
            failed_challenges=[c["detail"] for c in failed if set(c["affects"]) & touched],
            guards=[g for g in guards if set(g["affects"]) & touched],
            conflicts=[c for c in conflicts if set(c["facts"]) & touched],
            unvalidated_rules=[x for x in attr["rules_applied"] if rules_map[x].status != "validated"],
            assumptions=attr["assumptions"], unverified_authorities=unverified,
            overridden_outputs=attr["overridden_outputs"])
        conclusions.append(Conclusion(t, attr["value"], level, reasons, conditions, attr["authorities"], attr["rules_applied"]))
    overall = worst(c.classification for c in conclusions) if conclusions else "uncertain"
    if guards or result.unknown_facts or result.overridden_outputs or invalidated_authorities:
        overall = worst([overall, "uncertain"])
    if jurisdiction_errors:
        overall = "unsupported"

    missing = [{"name": n, "description": reg.inputs[n].description if n in reg.inputs else "",
                "needed_for": sorted(t for t, names in result.unresolved.items() if n in names)}
               for n in result.missing]
    for g in result.guards_undetermined:
        for n in g["missing"]:
            row = next((m for m in missing if m["name"] == n), None)
            if row is None:
                row = {"name": n, "description": reg.inputs[n].description if n in reg.inputs else "", "needed_for": []}
                missing.append(row)
            row["needed_for"] = sorted(set(row["needed_for"]) | {f"ruling out {g['provision']}"})
    missing_fact_specs = []
    for m in missing:
        spec = reg.inputs.get(m["name"])
        spec_row: dict[str, Any] = {
            "name": m["name"],
            "type": spec.type if spec is not None else "unknown",
            "description": m["description"],
            "needed_for": m["needed_for"],
        }
        if spec is not None:
            if spec.values:
                spec_row["values"] = list(spec.values)
            if spec.election:
                spec_row["election"] = True
        missing_fact_specs.append(spec_row)
    unsupported = ([{"kind": "provision may apply", **g} for g in result.guards_fired]
                   + [{"kind": "provision cannot be ruled out", **g} for g in result.guards_undetermined]
                   + [{"kind": "abstained", "name": k, "reason": v} for k, v in result.abstained.items()]
                   + [{"kind": "unsupported jurisdiction", "jurisdiction": jurisdiction, "reason": e}
                      for e in jurisdiction_errors])
    counts = {c: sum(1 for x in conclusions if x.classification == c) for c in LABELS}
    summary = {f"{c}_count": n for c, n in counts.items()}
    if overall == "unsupported" and summary["unsupported_count"] == 0:
        summary["unsupported_count"] = 1
    elif overall == "uncertain" and summary["uncertain_count"] == 0:
        summary["uncertain_count"] = 1
    summary.update({"model_facts": len(model_facts)})
    summary.update(position_counts)
    # The firm policies name the Form 1040 amounts; another return gives its own lines under those names.
    names = RETURN_SUMMARY_LINES.get(return_type, ())
    for k, name in zip(("refund", "amount_owed", "total_tax"), names):
        if name is None:
            summary[k] = Decimal(0)
        elif name in result.values:
            summary[k] = result.values[name]
        elif return_type in ("1065", "1120S") and name not in result.unresolved and name not in result.abstained:
            summary[k] = Decimal(0)
        else:
            summary[k] = None
    policy_actions = apply_policies(kb.policies, summary)
    escalations = _escalations(missing, result, failed, conflicts, conclusions, authorities, policy_actions,
                               jurisdiction_errors=jurisdiction_errors,
                               jurisdiction_notes=jurisdiction_notes,
                               invalidated_authorities=invalidated_authorities,
                               unknown_fact_suggestions=unknown_fact_suggestions)
    escalations += (partners or {}).get("flags", [])
    niit = next((t.result for t in reversed(result.trace) if t.step == "niit"), None)
    for r in (partners or {}).get("s_corporations", []):
        if r.get("line_5c_not_figured") and niit:
            escalations.append({"level": "review", "kind": "Form 8960 line 5c",
                                "action": f"{r['corporation']}: the {r['line_5c_not_figured']} gain on distributions "
                                          "over stock basis is counted entirely as net investment income. You "
                                          "materially participate in the corporation's trade or business, so the "
                                          "Form 8960 line 5c adjustment (Regulations section 1.1411-7) may exclude "
                                          "part of it; IronTax does not figure that adjustment."})
    used = next((t.result for t in reversed(result.trace) if t.step == "uses_itemized"), None)
    for chk in (rentals or {}).get("deduction_checks", []):
        if used is not None and bool(used) != chk["itemizes"]:   # Pub. 527 Worksheet 5-1 lines 2a-2b and 4b-4c
            escalations.append({"level": "review", "kind": "Pub. 527 Worksheet 5-1",
                                "action": f"{chk['description']}: the worksheet was figured as if the return "
                                          f"{'itemizes' if chk['itemizes'] else 'takes the standard deduction'}, but "
                                          f"the return {'itemizes' if used else 'takes the standard deduction'}: "
                                          "restate itemizes_deductions (and the excess interest and taxes)."})

    assumptions_summary = _summarize_assumptions(result.assumptions)
    return WorkProduct(
        meta={"irontax_version": __version__, "knowledge_sha256": kb.fingerprint(), "tax_year": year,
              "jurisdiction": jurisdiction, "question": case.get("question", ""),
              "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "case_id": case.get("id", ""), "return": return_type,
              "draft_authorities": draft_authorities},
        facts={"provided": {k: v.to_dict() for k, v in facts.items() if k not in model_facts},
               "model_proposed": to_jsonable(model_facts), "unknown": result.unknown_facts,
               "assumed": to_jsonable(result.assumptions)},
        issues=[{"id": i.id, "title": i.title} for i in issues]
               + [{"id": g["rule"], "title": g["provision"], "status": "not implemented; may apply"} for g in result.guards_fired]
               + [{"id": g["rule"], "title": g["provision"], "status": "not implemented; cannot be ruled out"}
                  for g in result.guards_undetermined],
        authorities=authorities, rules=rule_rows, missing_facts=missing, conflicts=conflicts,
        calculation=result.to_dict(), alternatives=alternatives, challenges=challenges, validation=validation,
        conclusions=conclusions, classification=overall, escalations=escalations, policy_actions=policy_actions,
        client_decisions=record_client_decisions(case.get("client_decisions")), unsupported=unsupported,
        positions=position_rows,
        reviewer_questions=reviewer_questions, stages=stages,
        inference=assistant.stats() if assistant is not None else {"calls": 0, "cached": 0, "model": None},
        form_8949={"boxes": prepared["boxes"], "rows": prepared["rows"]} if prepared else {},
        form_8863=students.get("rows", []),
        schedule_k1=_k1_carryforwards(partners),
        schedule_e={k: rentals[k] for k in ("rows", "totals", "form_8582", "not_reported") if rentals.get(k)},
        form_5452=distributions,
        schedule_c_line3=line3,
        gift_schedule=gift_schedule,
        unrelated_trades=trades.get("rows", []),
        form_8621=pfics.get("rows", []),
        form_8992={"cfcs": cfcs["rows"], **cfcs["form_8992"]} if cfcs else {},
        form_2290=vehicles.get("rows", []),
        form_720_claims=fuel_claims.get("rows", []),
        form_4684={"events": casualties["rows"], **casualties["summary"], "schedule_d": casualties["schedule_d"],
                   **({"section_b": casualties["section_b"]} if casualties.get("section_b") else {})} if casualties else {},
        assumptions_summary=assumptions_summary,
        missing_fact_specs=missing_fact_specs,
        unknown_fact_suggestions=unknown_fact_suggestions,
        facts_raw={k: v for k, v in facts.items() if k not in model_facts},
        _eval=full)


# ---------------------------------------------------------------------------- stages
def _alternatives(kb, year, facts, issues, base: Result, return_type: str = "1040") -> list[dict]:
    out = []
    if return_type == "1040":
        keys = ["total_tax", "refund", "amount_owed"]
    else:
        keys = [k for k in RETURN_SUMMARY_LINES.get(return_type, ()) if k]
    for issue in issues:
        for alt in alternatives_for(issue, kb.registry, facts):
            for value in alt["values"]:
                if alt["input"] in facts and facts[alt["input"]].value == value:
                    continue
                alt_facts = {**facts, alt["input"]: Fact(value, "user", "alternative election")}
                if ("nol_taxable_income_without_nol" in alt_facts
                        and alt_facts["nol_taxable_income_without_nol"].source == "computed"):
                    alt_facts.pop("nol_taxable_income_without_nol")
                    _nol_first_pass(year, kb, alt_facts)
                r = Evaluation(kb.registry, year, alt_facts, trace=False).run(_unique(issue.targets + keys), guards=False)
                row = {"issue": issue.id, "election": alt["input"], "value": value,
                       "values": {k: r.values.get(k) for k in _unique(issue.targets + keys)},
                       "note": "an election available to the client; shown for an informed decision, not as a recommendation"}
                if "total_tax" in r.values and "total_tax" in base.values:
                    row["total_tax_change"] = r.values["total_tax"] - base.values["total_tax"]
                out.append(row)
    return out


OTHER_RATE_METHODS = ("Form 8615", "Foreign Earned Income Tax Worksheet")


def _challenges(kb, year, facts, result: Result, *, full: Evaluation | None = None) -> list[dict]:
    v = dict(result.values)
    out = []
    if "regular_tax" in v and "taxable_income" in v:
        # Strip caller-overridden producer outputs so overrides cannot bypass independent checks.
        clean_facts = {k: f for k, f in facts.items() if k not in kb.registry.producers}
        chk_ev = Evaluation(kb.registry, year, clean_facts, trace=False)
        # Seed from Stage 6 caches ONLY when no producer outputs were overridden (clean_facts == facts).
        if full is not None and not result.overridden_outputs and len(clean_facts) == len(facts):
            chk_ev._values = dict(full._values)
            chk_ev._failed = dict(full._failed)
            chk_ev._steps = dict(full._steps)
            chk_ev._step_failed = dict(full._step_failed)
            chk_ev._applies = dict(full._applies)
        chk = chk_ev.run(
            ["regular_tax_check", "check_method", "tax_on_taxable_income", "uses_tax_table", "tax_method",
             "tax_before_credits"], guards=False)
        for k in ("tax_on_taxable_income", "uses_tax_table", "tax_method", "tax_before_credits"):
            if k in chk.values:
                v[k] = chk.values[k]
        # Form 8615 and the Foreign Earned Income Tax Worksheet figure line 16 at another rate on purpose: the
        # independent IRC 1(h) check of the tax on taxable income does not apply to them
        if "regular_tax_check" in chk.values and v.get("tax_method") not in OTHER_RATE_METHODS:
            other = chk.values["regular_tax_check"]
            diff = abs(v["regular_tax"] - other)
            exact = not v.get("uses_tax_table", v["taxable_income"] < 100000)
            ok = diff == 0 if exact else diff <= CHALLENGE_TABLE_TOLERANCE
            out.append({"id": "regular-tax-independent", "ok": ok, "affects": ["regular_tax"],
                        "detail": f"regular tax {v['regular_tax']} vs {chk.values['check_method']} {other} "
                                  f"(difference {diff}, {'must match exactly' if exact else f'Tax Table tolerance {CHALLENGE_TABLE_TOLERANCE}'})"})
    invariants = [
        ("total-tax-nonnegative", ["total_tax"], lambda: v["total_tax"] >= 0, "total tax is not negative"),
        ("refund-or-balance", ["refund", "amount_owed"], lambda: not (v["refund"] > 0 and v["amount_owed"] > 0),
         "a return cannot show both a refund and a balance due"),
        ("credit-limited-by-tax", ["ctc_odc_nonrefundable"], lambda: v["ctc_odc_nonrefundable"] <= v["tax_before_credits"],
         "nonrefundable child credits do not exceed the tax on Form 1040 line 18"),
        ("preferential-not-above-ordinary", ["regular_tax"],
         lambda: v["regular_tax"] <= v["tax_on_taxable_income"] if v.get("tax_method") not in OTHER_RATE_METHODS else True,
         "line 16 does not exceed the tax on all taxable income as ordinary income"),
        ("taxable-within-agi", ["taxable_income"], lambda: v["taxable_income"] <= max(v["agi"], 0),
         "taxable income does not exceed AGI"),
        ("se-tax-nonnegative", ["se_tax"], lambda: v["se_tax"] >= 0, "self-employment tax is not negative"),
    ]
    for cid, affects, test, text in invariants:
        try:
            ok = bool(test())
        except KeyError:
            continue  # not computed in this case
        out.append({"id": cid, "ok": ok, "affects": affects, "detail": text if ok else f"violated: {text}"})
    return out


def _validate(kb, year, result: Result, auth_ids: list[str], *,
              unknown_fact_suggestions: dict[str, list[str]] | None = None) -> list[dict]:
    out = []
    for a in auth_ids:
        if a not in kb.store.authorities:
            out.append({"check": f"authority {a} exists", "ok": False, "detail": "cited but not in the store"})
            continue
        rec = kb.store.get(a)
        out.append({"check": f"{rec.citation} verified against source", "ok": rec.verified,
                    "detail": rec.locator if rec.verified else f"unverified; check {rec.url}"})
        if not rec.applies_to_year(year):
            out.append({"check": f"{rec.citation} effective for {year}", "ok": False, "detail": "not effective"})
        if rec.subsequent_history:
            gone, _notes = kb.store._history(rec, None)
            if gone:
                out.append({"check": f"{rec.citation} subsequent history", "ok": False, "detail": gone})
    for r in result.rules_applied:
        rule = kb.registry.rules[r]
        out.append({"check": f"rule {r} v{rule.version} validated and effective for {year}",
                    "ok": rule.status == "validated" and rule.covers(year), "detail": rule.status})
    if result.unknown_facts:
        detail = _format_unknown_facts(result.unknown_facts, unknown_fact_suggestions or {})
        out.append({"check": "all supplied facts recognized", "ok": False,
                    "detail": "unrecognized (ignored): " + detail})
    return out


def _escalations(missing, result, failed, conflicts, conclusions, authorities, policy_actions,
                 *, jurisdiction_errors: list[str] | None = None,
                 jurisdiction_notes: list[str] | None = None,
                 invalidated_authorities: list[dict] | None = None,
                 unknown_fact_suggestions: dict[str, list[str]] | None = None) -> list[dict]:
    out = []
    for err in jurisdiction_errors or ():
        out.append({"level": "required", "kind": "unsupported jurisdiction", "action": err})
    for note in jurisdiction_notes or ():
        out.append({"level": "recommended", "kind": "jurisdiction scope", "action": note})
    for inv in invalidated_authorities or ():
        out.append({"level": "required", "kind": "invalidated authority",
                    "action": f"{inv['check']}: {inv['detail']}"})
    if not conclusions:
        out.append({"level": "required", "kind": "no conclusions",
                    "action": "No tax conclusions were triggered for this return; verify the supplied facts and return type."})
    for m in missing:
        out.append({"level": "required", "kind": "missing fact", "action": f"Obtain {m['name']}: {m['description']}"})
    for g in result.guards_fired:
        todo_tag = f" (IronTax TODO {g['todo']})" if g.get("todo") else ""
        out.append({"level": "required", "kind": "unsupported provision",
                    "action": f"A preparer must evaluate {g['provision']}{todo_tag}: {g['message']}"})
    for g in result.guards_undetermined:
        why = ("facts needed to decide are missing: " + ", ".join(g["missing"])) if g["missing"] else g.get("reason", "")
        todo_tag = f" (IronTax TODO {g['todo']})" if g.get("todo") else ""
        out.append({"level": "required", "kind": "unsupported provision",
                    "action": f"IronTax cannot rule out {g['provision']} ({why}); a preparer must evaluate it"
                              f"{todo_tag}: {g['message']}"})
    for k, why in result.abstained.items():
        out.append({"level": "required", "kind": "abstention", "action": f"{k}: {why}"})
    for c in failed:
        out.append({"level": "required", "kind": "failed challenge", "action": f"Do not rely on the result: {c['detail']}"})
    for c in conflicts:
        out.append({"level": "required", "kind": "conflicting facts", "action": c["message"]})
    for o in result.overridden_outputs:
        out.append({"level": "required", "kind": "overridden rule output",
                    "action": f"Rule output {o['name']} was overridden by a caller fact ({o['rule']} was not computed); "
                              "verify independently before release."})
    if result.unknown_facts:
        detail = _format_unknown_facts(result.unknown_facts, unknown_fact_suggestions or {})
        out.append({"level": "required", "kind": "unrecognized fact",
                    "action": "Unrecognized facts were ignored and must be mapped to supported inputs or evaluated by "
                              "a preparer: " + detail})
    conds = _unique(x for c in conclusions for x in c.conditions)
    if conds:
        out.append({"level": "recommended", "kind": "confirm conditions",
                    "action": f"Confirm {len(conds)} stated conditions with the client (listed under each conclusion)."})
    drafts = [a["citation"] for a in authorities if a.get("type") == "form_draft"]
    if drafts:
        preview = ", ".join(drafts[:5]) + (f" (+{len(drafts) - 5} more)" if len(drafts) > 5 else "")
        out.append({"level": "recommended", "kind": "draft authority",
                    "action": f"Relies on {len(drafts)} IRS early-release draft authority record(s) (not for filing; "
                              f"confirm against the final IRS release): {preview}"})
    unv = [a["citation"] for a in authorities if a["verification"] != "verified"]
    if unv:
        out.append({"level": "recommended", "kind": "verify authority",
                    "action": "Verify against the official text: " + ", ".join(unv)})
    for p in policy_actions:
        out.append({"level": "required" if p["action"] == "block" else "review", "kind": f"policy {p['policy']}",
                    "action": p["reason"]})
    return out


def _summary_for_model(case, result: Result, issues) -> str:
    vals = ", ".join(f"{k}={to_jsonable(v)}" for k, v in result.values.items())
    return (f"Question: {case.get('question', '')}\nIssues considered: {', '.join(i.title for i in issues)}\n"
            f"Results: {vals}\nMissing facts: {', '.join(result.missing) or 'none'}")


def _prepare_form_4562(case: dict, year: int, kb: KnowledgeBase, facts: dict, conflicts: list) -> dict:
    """Add the Form 4562 facts from case["assets"]; case["depreciation"] may give profit_before_depreciation
    (Schedule C gross profit less every expense but depreciation and amortization) and elect_40_percent."""
    if not case.get("assets"):
        return {}
    opts = case.get("depreciation") or {}
    status = facts["filing_status"].value if "filing_status" in facts else None
    prepared = form4562.prepare(case["assets"], year, kb.registry, filing_status=status,
                                elect_40_percent=bool(opts.get("elect_40_percent")))
    found = dict(prepared["facts"])
    if opts.get("profit_before_depreciation") is not None:
        profit = D(opts["profit_before_depreciation"])
        found["f4562_business_income"] = profit - prepared["facts"]["f4562_other_depreciation"] - prepared["amortization"]
    for name, value in found.items():
        if name in facts:
            conflicts.append({"id": "assets-and-form-4562-lines", "facts": [name],
                              "message": f"{name} was stated and also figured from the case's assets; "
                                         "IronTax kept the stated amount. Give one or the other."})
        else:
            facts[name] = Fact(value, "computed", f"Form 4562 from {len(prepared['rows'])} assets")
    for term, name in (("short", "schedule_d_short_term_transactions"), ("long", "schedule_d_long_term_transactions")):
        gain = sum((p["gain"] for p in prepared.get("personal", []) if p["term"] == term and p["gain"] > 0), Decimal(0))
        if gain:   # the personal part of a partly personal asset sold at a gain (Form 8949 box C or F)
            stated = facts[name].value if name in facts else 0
            facts[name] = Fact(D(stated) + gain, "computed",
                               "the personal-use part of assets sold (Pub. 544) plus any stated or figured amount")
    if opts.get("profit_before_depreciation") is not None:
        r = Evaluation(kb.registry, year, facts, trace=False).run(["form_4562_line22"], guards=False)
        if "form_4562_line22" in r.values:
            net = profit - r.values["form_4562_line22"] - prepared["amortization"]
            if "schedule_c_net_profit" in facts:
                conflicts.append({"id": "assets-and-schedule-c", "facts": ["schedule_c_net_profit"],
                                  "message": "schedule_c_net_profit was stated and also figured from the profit before "
                                             "depreciation and the case's assets; IronTax kept the stated amount."})
            else:
                facts["schedule_c_net_profit"] = Fact(net, "computed", "profit before depreciation less Form 4562 "
                                                      "line 22 and the Part VI amortization")
    return prepared


def _own_businesses(facts: dict) -> int:
    """The trades or businesses on the return's own schedules: Schedule C and Schedule F, each counted when its net
    profit or loss is stated and not zero (for the QBI deduction's one-business or Form 8995-A question)."""
    return sum(1 for name in ("schedule_c_net_profit", "schedule_f_net_profit") if name in facts and facts[name].value)


def _qbi_columns(case: dict, facts: dict, partners: dict | None, beneficiary: dict | None) -> None:
    """Form 8995-A columns from the case's Schedules K-1 when there are several trades or businesses: one column for
    each K-1's section 199A information (its QBI, W-2 wages, UBIA and SSTB status) and, for the return's own Schedule C
    or F business, a column that takes the rest of the QBI and the single-business facts (qbi_own_column). Left to the
    user when the columns are stated, when the return has both Schedule C and Schedule F or rental QBI, or when a partnership K-1
    with QBI has self-employment earnings (box 14): the deductible part of SE tax then reduces that partnership's QBI,
    and how to divide it among the columns is not given."""
    entries = list((partners or {}).get("qbi") or []) + list((beneficiary or {}).get("qbi") or [])
    own = _own_businesses(facts)
    if not entries or len(entries) + own < 2 or own > 1:
        return
    if "qbi_multiple_businesses" in facts and facts["qbi_multiple_businesses"].value is False:
        return
    if any(n in ("qbi_business_count", "qbi_own_column") or (n.startswith("qbi_b") and n[5:6].isdigit()) for n in facts):
        return
    if any(k.get("qbi") and any(k.get(b) for b in ("box14a", "box14b", "box14c")) for k in case.get("partnership_k1s") or []):
        return
    if "rental_qbi" in facts and facts["rental_qbi"].value:
        return   # rental real estate enterprises are trades or businesses of their own (columns the user gives)
    ref = f"Form 8995-A columns from {len(entries)} Schedules K-1 (section 199A information)"
    count = len(entries) + own
    facts["qbi_business_count"] = Fact(count, "computed", ref + (" and the return's own business" if own else ""))
    for i, q in enumerate(entries[:8], 1):
        facts[f"qbi_b{i}_income"] = Fact(D(q.get("amount", 0)), "computed", ref)
        for key in ("w2_wages", "ubia"):
            if key in q:
                facts[f"qbi_b{i}_{key}"] = Fact(D(q[key]), "computed", ref)
        if "sstb" in q:
            facts[f"qbi_b{i}_sstb"] = Fact(q["sstb"], "computed", ref)
    if own and count <= 8:
        facts["qbi_own_column"] = Fact(count, "computed", "the return's own Schedule C or F business: the rest of the QBI, "
                                                          "with qbi_w2_wages, qbi_ubia and qbi_is_sstb")


def _computed(facts: dict, conflicts: list, name: str, value, ref: str, cid: str) -> None:
    if name in facts:
        conflicts.append({"id": cid, "facts": [name], "message": f"{name} was stated and also figured from the case; "
                                                                  "IronTax kept the stated amount. Give one or the other."})
    else:
        facts[name] = Fact(value, "computed", ref)


# K-1 amounts that are added to a stated line (which must leave them out), and those that conflict with one.
_K1_ADDED = ("f4255_8933_recapture", "taxable_interest", "tax_exempt_interest", "ordinary_dividends", "qualified_dividends", "schedule_d_line5",
             "schedule_d_line12", "collectibles_gain_reported", "unrecaptured_1250_k1",
             "eic_ws1_royalty_rental_income", "charity_cash_50pct_org", "charity_other_non_50pct_org",
             "charity_noncash_50pct_org", "charity_cg_property_50pct_org_fmv", "charity_cg_property_non_50pct_org",
             "charity_qcc_farmer_100pct", "charity_qcc_other", "f4952_line1",
             "f4952_k1_line4a", "f4952_k1_line5", "f6781_k1_line1", "other_income", "section_951a_inclusion",
             "section_951_inclusion", "gambling_winnings", "gambling_losses", "amt_other_adjustments",
             "gbc_current_nonpassive", "gbc_specified_current", "f8582cr_line4a_other", "f8582cr_line4a_specified",
             "f8582cr_line1a_other", "f8582cr_line1a_specified", "f8582cr_line3a_other", "f8582cr_line3a_specified",
             "f8582cr_line2a_other", "f8582cr_line2a_specified",
             "federal_withholding", "other_refundable_credits",
             "ez_passthrough", "other_taxes",
             "other_adjustments", "other_itemized_deductions", "f7206_premiums", "ira_contributions_you",
             "se_gross_farm_income", "se_gross_nonfarm_income")
_K1_COMPUTED = ("k1_nonpassive_income", "k1_educational_assistance", "k1_royalties", "k1_business_losses", "k1_se_earnings",
                "k1_se_farm_earnings", "k1_gambling_business_winnings", "k1_gambling_business_losses", "k1_qbi",
                "f8960_line4_k1", "f8582_line1a", "f8582_line1b", "f8582_line1c", "f8582_line2a", "f8582_line2b",
                "f8582_line2c", "f8912_k1_credits", "f8912_k1_qzab",
                *(f"f8912_creb{n}_{x}" for n in (1, 2, 3) for x in ("credit", "taxable_income")))   # Form 8912 line 2


def _prepare_estate_trust_k1s(case: dict, year: int, facts: dict, partners: dict | None = None,
                              conflicts: list | None = None) -> dict:
    """Schedule K-1 (Form 1041) from case["estate_trust_k1s"]: each box's amount is added to its line, which the stated
    amount must leave out (Instructions for Schedule K-1 (Form 1041), boxes 1-4c, 10 and 13 code B). Box 5 goes on
    Schedule E line 33 column (f); boxes 6-8 go on column (d), with Form 8582, or (f)."""
    if not case.get("estate_trust_k1s"):
        return {}
    from . import schedule_k1_1041
    prepared = schedule_k1_1041.prepare(case["estate_trust_k1s"], year)
    ref = f"Schedule K-1 (Form 1041) from {len(prepared['rows'])} estates or trusts"
    if prepared["facts"]["est_payment_q4"] and "estimated_payments" not in facts:
        # Box 13 code A is the only estimated tax: Form 2210's first three installments are zero.
        for name in ("est_payment_q1", "est_payment_q2", "est_payment_q3"):
            if name not in facts:
                facts[name] = Fact(Decimal(0), "computed", f"no estimated tax payments stated; the {ref} box 13 code "
                                                           "A payment is treated as made on January 15 (fourth installment)")
    if (prepared["facts"]["estate_trust_income"] or prepared["passive"]) and "eic_worksheet1_items" not in facts:
        # Box 5 can include royalties (Pub. 596 Worksheet 1 line 8): the worksheet is asked, not assumed away.
        facts["eic_worksheet1_items"] = Fact(True, "computed", f"{ref}: box 5 portfolio income, which can include royalties")
    if prepared["amt_gains_refigured"]:   # box 12 codes B-F: Form 6251 Part III with refigured capital gains
        if "amt_gains_refigured" not in facts:
            facts["amt_gains_refigured"] = Fact(True, "computed", f"{ref}: box 12 codes B-F")
        elif facts["amt_gains_refigured"].value is False:
            raise ValueError("amt_gains_refigured is false but a Schedule K-1 (Form 1041) shows box 12 codes B-F, the "
                             "capital gain parts of the AMT adjustment (Instructions for Form 6251, lines 13-15)")
    qbi = prepared["qbi"]
    if qbi:   # box 14 code I: one more trade or business for each K-1 that gives QBI
        businesses = len(qbi) + len((partners or {}).get("qbi") or []) + (
            _own_businesses(facts))
        if businesses > 1:
            if "qbi_multiple_businesses" not in facts:
                facts["qbi_multiple_businesses"] = Fact(True, "computed", f"{ref}: {businesses} trades or businesses")
        else:
            for key, name in (("w2_wages", "qbi_w2_wages"), ("ubia", "qbi_ubia"), ("sstb", "qbi_is_sstb")):
                if key in qbi[0]:
                    value = qbi[0][key] if key == "sstb" else D(qbi[0][key])
                    _computed(facts, conflicts if conflicts is not None else [], name, value,
                              f"{ref}: box 14 code I, section 199A information", "estate-trust-k1s-and-return-lines")
    for name, value in prepared["facts"].items():
        if value:
            if name in facts:
                stated = facts[name].value
                facts[name] = Fact(D(stated) + value, "computed", f"stated {stated} plus {value} from the {ref}")
            else:
                facts[name] = Fact(value, "computed", ref)
    return prepared


def _prepare_k1s(case: dict, year: int, facts: dict, conflicts: list, s_corps: dict | None = None,
                 kb: KnowledgeBase | None = None) -> dict:
    """Schedule K-1 (Form 1065) from case["partnership_k1s"] and Schedule K-1 (Form 1120-S) from
    case["s_corporation_k1s"] (already through Form 7203 in ``s_corps``): each K-1's basis limit, then its amounts as
    facts. A K-1 amount for a Form 1040 or Schedule D line is added to the stated line, which must leave it out; the
    Form 4797 line 2 and Form 8960 line 5b amounts go on to Form 4797."""
    if not case.get("partnership_k1s") and not s_corps:
        return {}
    prepared = schedule_k1.prepare(case.get("partnership_k1s") or [], year,
                                   s_corps["totals"] if s_corps else None)
    prepared["s_corporations"] = (s_corps or {}).get("rows", [])
    prepared["flags"] = (s_corps or {}).get("flags", [])
    ref = " and ".join(x for x in (
        f"Schedule K-1 (Form 1065) from {len(prepared['rows'])} partnerships" if prepared["rows"] else "",
        f"Schedule K-1 (Form 1120-S) from {len(prepared['s_corporations'])} S corporations"
        if prepared["s_corporations"] else "") if x)
    found = prepared["facts"]
    for name in _K1_ADDED:
        if found[name]:
            if name in facts:
                stated = facts[name].value
                facts[name] = Fact(D(stated) + found[name], "computed",
                                   f"stated {stated} plus {found[name]} from the {ref}")
            else:
                facts[name] = Fact(found[name], "computed", ref)
    for name in _K1_COMPUTED:
        if found[name]:
            _computed(facts, conflicts, name, found[name], ref, "partnership-k1s-and-return-lines")
    if prepared.get("qbi_prior_allowed"):   # K-1 losses suspended by basis, allowed this year: Form 8995 line 3
        _add_qbi_loss_carryforward(facts, prepared["qbi_prior_allowed"], "The QBI part of the K-1s' losses "
                                   "suspended by basis and allowed this year (QBI Loss Tracking Worksheet; Form 8995 "
                                   "line 3)")
    if found["section_951a_inclusion"] or found["section_951_inclusion"]:
        # S corporation box 10 codes E and F: CFC stock held through the corporation (Form 8960 line 6).
        if "owns_cfc_or_pfic" not in facts:
            facts["owns_cfc_or_pfic"] = Fact(True, "computed", f"{ref}: section 951 or 951A(a) inclusions")
        elif facts["owns_cfc_or_pfic"].value is False:
            raise ValueError("owns_cfc_or_pfic is false but an S corporation K-1 reports section 951 or 951A(a) "
                             "inclusions (box 10 codes E and F)")
    if found["eic_ws1_royalty_rental_income"] or prepared["passive"]:
        if "eic_worksheet1_items" not in facts:
            facts["eic_worksheet1_items"] = Fact(True, "computed", f"{ref}: royalties or passive activities")
    # Partnership box 14 code B and S corporation box 17 code AN: gross farming or fishing income, Schedule E line 42
    # (the Form 2210-F test).
    if prepared["gross_farming"] and "farmer_or_fisherman_2210f" not in facts:
        raise ValueError(f"the K-1s report {prepared['gross_farming']} of gross farming or fishing income "
                         "(partnership box 14 code B, S corporation box 17 code AN; Schedule E line 42): state "
                         "farmer_or_fisherman_2210f (whether at least "
                         "two-thirds of your gross income is from farming or fishing)")
    # Partnership box 20 code AN with farm_income_averaging: section 1301 farm income averaging, Schedule J.
    if prepared.get("farm_income_averaging"):
        if "schedule_j_elected" not in facts:
            facts["schedule_j_elected"] = Fact(True, "computed", f"{ref}: box 20 code AN with farm income averaging")
        elif facts["schedule_j_elected"].value is False:
            raise ValueError("schedule_j_elected is false but a Schedule K-1 (Form 1065) gives box 20 code AN with "
                             "farm_income_averaging true (section 1301, Schedule J)")
    # Partnership box 12 and S corporation box 11: the section 179 deduction, on Form 4562 line 6.
    if prepared["section_179"]:
        if year > 2025:
            raise ValueError("a section 179 deduction from a K-1 (partnership box 12, S corporation box 11) goes on "
                             "Form 4562, which is "
                             "figured for 2024 and 2025 only (the 2026 Instructions for Form 4562 are not stored; "
                             "TODO 13.16)")
        if "f4562_line8" in facts or "f4562_line10" in facts or "f4562_line2" in facts:
            raise ValueError("a section 179 deduction from a K-1 (partnership box 12, S corporation box 11) alongside "
                             "your own section 179 "
                             "property or carryover is not supported: Form 4562 line 12 would be divided among them "
                             "(TODO 13.16)")
        facts["f4562_line8"] = Fact(prepared["section_179"], "computed", f"{ref}: the section 179 deduction, Form 4562 line 6")
        r = Evaluation(kb.registry, year, facts, trace=False).run(["form_4562_line12"], guards=False) if kb else None
        if r is not None and "form_4562_line12" in r.values and r.values["form_4562_line12"] < prepared["section_179"]:
            raise ValueError(f"Form 4562 line 12 allows {r.values['form_4562_line12']} of the {prepared['section_179']} "
                             f"section 179 deduction from the K-1s (partnership box 12, S corporation box 11): the "
                             f"carryover of the rest "
                             f"(line 13) is not supported (TODO 13.16)")
    qbi = prepared["qbi"]
    if qbi:
        businesses = len(qbi) + _own_businesses(facts)
        if businesses > 1:
            if "qbi_multiple_businesses" not in facts:
                facts["qbi_multiple_businesses"] = Fact(True, "computed", f"{ref}: {businesses} trades or businesses")
        else:
            for key, name in (("w2_wages", "qbi_w2_wages"), ("ubia", "qbi_ubia"), ("sstb", "qbi_is_sstb")):
                if key in qbi[0]:
                    value = qbi[0][key] if key == "sstb" else D(qbi[0][key])
                    _computed(facts, conflicts, name, value, f"{ref}: section 199A information", "partnership-k1s-and-return-lines")
    return prepared


def _k1_carryforwards(partners: dict) -> dict:
    """What next year's return needs from the K-1s: each partner's ending basis and the losses carried forward
    (basis, at risk, passive), with Form 8582's lines."""
    if not partners:
        return {}
    out = {"partnerships": [{"partnership": r["partnership"], **({"form": "8865"} if r.get("form") == "8865" else {}),
                             "ending_basis": r["ending_basis"],
                             "suspended_by_basis": {k: v for k, v in r["suspended"].items() if v},
                             "at_risk_carryforward": r["at_risk_carryforward"],
                             **({"qbi_tracking_next": r["qbi_passive"]["tracking_next"]}
                                if (r.get("qbi_passive") or {}).get("tracking_next") else {}),
                             **({r["qbi_basis"]["key"]: r["qbi_basis"]["tracking_next"]}
                                if (r.get("qbi_basis") or {}).get("tracking_next") else {}),
                             **{k: v for k, v in ((r.get("qbi_basis") or {}).get("more") or {}).items() if v}}
                            for r in partners["rows"]]}
    if partners.get("s_corporations"):
        out["s_corporations"] = [{"corporation": r["corporation"], "ending_stock_basis": r["ending_stock_basis"],
                                  "ending_debt_basis": r["ending_debt_basis"],
                                  "ending_loan_balance": r["form_7203"]["line18"] - r["form_7203"]["line19"],
                                  "ending_loans": r["ending_loans"],
                                  "suspended_by_basis": r["suspended"],
                                  "at_risk_carryforward": r["at_risk_carryforward"],
                                  **({"qbi_tracking_next": r["qbi_passive"]["tracking_next"]}
                                     if (r.get("qbi_passive") or {}).get("tracking_next") else {}),
                                  **({r["qbi_basis"]["key"]: r["qbi_basis"]["tracking_next"]}
                                     if (r.get("qbi_basis") or {}).get("tracking_next") else {}),
                                  **{k: v for k, v in ((r.get("qbi_basis") or {}).get("more") or {}).items() if v}}
                                 for r in partners["s_corporations"]]
    if partners.get("form_8582"):
        f = partners["form_8582"]
        out["form_8582"] = {**{k: f[k] for k in ("line3", "line9", "line10", "line11")},
                            "activities": [{k: a[k] for k in ("partnership", "class", "part", "income", "loss", "prior",
                                                              "allowed", "unallowed")} for a in f["activities"]]}
    return out


def _prepare_rentals(case: dict, year: int, facts: dict, conflicts: list) -> dict:
    """Schedule E Part I from case["rentals"] (irontax.rentals): the royalties as facts, and the rental real estate
    as passive activities whose Form 8582 lines are added to the K-1s'."""
    if not case.get("rentals"):
        return {}
    from . import rentals
    prepared = rentals.prepare(case["rentals"], year)
    ref = f"Schedule E Part I from {len(prepared['rows'])} properties"
    for name, value in prepared["facts"].items():
        if not value:
            continue
        if name in facts and (name.startswith("f8582_") or name.startswith("eic_ws1_")):
            stated = facts[name].value
            facts[name] = Fact(D(stated) + value, "computed", f"{stated} plus {value} from the {ref}")
        else:
            _computed(facts, conflicts, name, value, ref, "rentals-and-return-lines")
    if (prepared["passive"] or prepared["facts"]["eic_ws1_royalty_rental_income"]) and "eic_worksheet1_items" not in facts:
        facts["eic_worksheet1_items"] = Fact(True, "computed", f"{ref}: rental real estate or royalties")
    return prepared


def _passive_farm(year: int, kb: KnowledgeBase, facts: dict) -> list:
    """A Schedule F farm without material participation (line E "No") is a passive activity (Instructions for
    Schedule F, line E and line 34): its line 34 after the at-risk rules (rule fed.ind.schedule_f, farm_at_risk_line34)
    and its prior-year unallowed loss go on Form 8582 line 2 (Worksheet 2). A former passive farm (material
    participation this year, with a prior-year unallowed loss) puts only the prior loss and its net income up to that
    loss on Form 8582, not a current-year loss (Instructions for Form 8582, Former Passive Activities). Returns its
    activity, or [] with no passive farm or a missing fact (the main evaluation then asks for it)."""
    mp = facts.get("schedule_f_material_participation")
    net = D(facts["schedule_f_net_profit"].value) if "schedule_f_net_profit" in facts else Decimal(0)
    prior = D(facts["schedule_f_prior_unallowed"].value) if "schedule_f_prior_unallowed" in facts else Decimal(0)
    if prior < 0:
        raise ValueError("schedule_f_prior_unallowed is a loss carried forward: give it as a positive amount")
    mp_val = coerce(kb.registry.inputs.get("schedule_f_material_participation"), mp.value, "schedule_f_material_participation") if mp is not None else None
    if mp_val is None or (mp_val is not False and not prior) or (not net and not prior):
        return []
    former = mp_val is not False
    for name in ("schedule_f_passive_line34", "schedule_f_passive_unallowed"):
        if name in facts:
            raise ValueError(f"{name} is figured from Form 8582: give schedule_f_net_profit and schedule_f_prior_unallowed")
    v = Evaluation(kb.registry, year, facts, trace=False).run(["farm_at_risk_line34"], guards=False).values
    if "farm_at_risk_line34" not in v:
        return []
    amount = D(v["farm_at_risk_line34"])
    income = min(max(Decimal(0), amount), prior) if former else max(Decimal(0), amount)
    act = {"partnership": None, "property": None, "farm": True, "class": "trade_or_business", "part": "V",
           "income": income, "loss": Decimal(0) if former else max(Decimal(0), -amount), "prior": prior,
           "former_passive": former}
    for line, value in (("2a", act["income"]), ("2b", act["loss"]), ("2c", act["prior"])):
        name = f"f8582_line{line}"
        stated = D(facts[name].value) if name in facts else Decimal(0)
        facts[name] = Fact(stated + value, "computed", f"Form 8582 line {line} with the Schedule F farm without "
                                                       "material participation")
    return [act]


def _form_8582(partners: dict, rentals: dict, year: int, kb: KnowledgeBase, facts: dict, conflicts: list,
               farm: list | None = None) -> None:
    """Form 8582 for the passive activities of the K-1s, the rental real estate held directly and a Schedule F farm
    without material participation: rule fed.ind.form_8582 gives lines 3 and 9-11 (line 6 needs the return's other
    income, so this runs after Form 4797); the allowed and unallowed loss by activity follow (Schedule E line 22 for
    each rental, Schedule F line 34 for the farm), and the passive income and allowed losses go to Pub. 596 Worksheet
    1 lines 11-12 (without the farm, whose line 34 is earned income through Schedule SE: "don't take into account
    ... any income (or loss) included in your earned income")."""
    farm = farm or []
    names = ["f8582_line3", "f8582_line9", "f8582_line10", "f8582_line11"]
    v = Evaluation(kb.registry, year, facts, trace=False).run(names, guards=False).values
    if not all(n in v for n in names):
        return  # a fact Form 8582 needs is missing: the main evaluation asks for it
    activities = schedule_k1.allocate_8582((partners.get("passive") or []) + (rentals.get("passive") or []) + farm,
                                           v["f8582_line3"], v["f8582_line9"])
    lines = {"line3": v["f8582_line3"], "line9": v["f8582_line9"], "line10": v["f8582_line10"],
             "line11": v["f8582_line11"]}
    farm_row = next((a for a in activities if a.get("farm")), None)
    farm_income = farm_allowed = Decimal(0)
    if farm_row:
        farm_income, farm_allowed = farm_row["income"], farm_row["allowed"]
        ref = "Form 8582 for the Schedule F farm without material participation"
        facts["schedule_f_passive_line34"] = Fact(farm_income - farm_allowed, "computed",
                                                  f"{ref}: its income on Form 8582 less the loss allowed (the Form 8582 part of "
                                                  "Schedule F line 34)")
        facts["schedule_f_passive_unallowed"] = Fact(farm_row["unallowed"], "computed", f"{ref}: the unallowed loss")
    if partners.get("passive"):
        partners["form_8582"] = {**lines, "activities": [a for a in activities
                                                         if a.get("property") is None and not a.get("farm")]}
        if partners.get("qbi_passive"):
            _k1_qbi_after_8582(partners, activities, year, facts)
    if rentals.get("passive"):
        from . import rentals as rental_module
        rental_module.finish(rentals, [a for a in activities if a.get("property") is not None])
        rentals["form_8582"] = lines
        _computed(facts, conflicts, "rental_passive_reported", rentals["rental_passive_reported"],
                  "Schedule E lines 21-22 for the rental real estate after Form 8582", "rentals-and-return-lines")
    ref = "Form 8582 for the passive activities"
    for name, value in (("eic_ws1_passive_income", v["f8582_line10"] - farm_income),
                        ("eic_ws1_passive_losses", v["f8582_line11"] - farm_allowed)):
        if name in facts:
            stated = facts[name].value
            facts[name] = Fact(D(stated) + value, "computed", f"stated {stated} plus {value} from the {ref}")
        else:
            facts[name] = Fact(value, "computed", f"{ref}: line {'10' if name.endswith('income') else '11'}")


def _k1_qbi_after_8582(partners: dict, activities: list, year: int, facts: dict) -> None:
    """The QBI of K-1s whose passive losses Form 8582 limits (Regulations section 1.199A-3(b)(1)(iv)): the prior
    losses allowed first (first-in, first-out), so this year's QBI loss counts in proportion to the part of this year's
    loss allowed (Example 1), and the prior losses' QBI part, from the QBI Loss Tracking Worksheet, is a loss from a
    separate trade or business on Form 8995 line 3. The rows still suspended roll forward."""
    from .rentals import fifo_qbi
    entries = list(partners.get("qbi") or [])
    delta = prior_qbi = Decimal(0)
    for p in partners["qbi_passive"]:
        acts = [a for a in activities if a.get("k1") == p["k1"]]
        # Earlier losses that basis or the at-risk rules free this year are current-year losses on Form 8582 (box 1,
        # the ordinary activity) but keep their year for the QBI: used before this year's loss.
        carried = p.get("carried", Decimal(0))
        prior_allowed = sum((min(a["prior"] + (carried if a["class"] == "ordinary" else 0), a["allowed"])
                             for a in acts), Decimal(0))
        current_allowed = sum((a["allowed"] for a in acts), Decimal(0)) - prior_allowed
        included = p["amount"] if not p["loss"] else \
            (p["amount"] * current_allowed / p["loss"]).quantize(Decimal("0.01"), ROUND_HALF_UP)
        qbi, nxt = fifo_qbi(p["tracking"], prior_allowed)
        if p["loss"] - current_allowed > 0:
            nxt.append({"year": year, "amount": p["loss"] - current_allowed, "qbi": included - p["amount"]})
        p.update(included=included, prior_qbi_allowed=qbi, tracking_next=nxt)
        delta += included - p["amount"]
        prior_qbi += qbi
        p["entry"]["amount"] = included
        n = next((i for i, e in enumerate(entries, 1) if e is p["entry"]), None)
        col = facts.get(f"qbi_b{n}_income") if n else None
        if col is not None and col.source == "computed" and str(col.ref).startswith("Form 8995-A columns"):
            facts[f"qbi_b{n}_income"] = Fact(included, "computed", col.ref)
    ref = "the QBI of K-1s whose passive losses Form 8582 limits (Regulations section 1.199A-3(b)(1)(iv))"
    if delta and "k1_qbi" in facts and facts["k1_qbi"].source == "computed":
        facts["k1_qbi"] = Fact(D(facts["k1_qbi"].value) + delta, "computed",
                               f"{facts['k1_qbi'].ref}, with {ref}")
    if prior_qbi:
        _add_qbi_loss_carryforward(facts, prior_qbi, "The QBI part of the K-1s' prior passive losses allowed this year "
                                   "(QBI Loss Tracking Worksheet; Form 8995 line 3)")


def _add_qbi_loss_carryforward(facts: dict, amount: Decimal, ref: str) -> None:
    """Adds a prior loss's QBI part to Form 8995 line 3 (qbi_loss_carryforward, a positive loss)."""
    if "qbi_loss_carryforward" in facts:
        old = facts["qbi_loss_carryforward"]
        facts["qbi_loss_carryforward"] = Fact(D(old.value) + amount, "computed", f"{old.ref}; {ref}"
                                              if old.source == "computed" else f"stated {old.value} plus {ref}")
    else:
        facts["qbi_loss_carryforward"] = Fact(amount, "computed", ref)


def _nol_first_pass(year: int, kb: KnowledgeBase, facts: dict) -> None:
    """With an NOL carryover, figure taxable income without the NOL and QBI deductions (§172(a)(2)(B)(ii)(I)) in a
    first pass, so rule fed.ind.nol_deduction can apply the 80% limit and rule fed.ind.nol_carryover can absorb a
    pre-2018 NOL. Runs after every other fact-building pass."""
    if "nol_taxable_income_without_nol" in facts:
        return
    if all(D(facts[n].value) <= 0 for n in ("nol_carryover", "nol_carryover_pre2018") if n in facts):
        return
    trial = {**facts, "nol_deduction": Fact(Decimal(0), "computed", "first pass without the NOL deduction")}
    v = Evaluation(kb.registry, year, trial, allow_overrides=True, trace=False).run(
        ["taxable_income_before_floor", "qbi_deduction_line"], guards=False).values
    if "taxable_income_before_floor" not in v or "qbi_deduction_line" not in v:
        return   # the work product names what is missing
    value = D(v["taxable_income_before_floor"]) + D(v["qbi_deduction_line"])
    facts["nol_taxable_income_without_nol"] = Fact(value, "computed", "IRC §172(a)(2)(B)(ii)(I): taxable income "
                                                   "figured without the NOL and QBI deductions (first pass)")


def _schedule_c_line3(case: dict, facts: dict) -> list:
    """Form 1120 Schedule C line 3 from case["debt_financed_stock"] (irontax.debt_financed): columns (a) and (c) by
    ownership class become facts of rule fed.corp.dividends; the rows are the statement for line 3."""
    from . import debt_financed
    for cls in ("less_than_20", "20_or_more"):
        for name in (f"corp_div_debt_financed_{cls}", f"corp_debt_financed_deduction_{cls}"):
            if name in facts:
                raise ValueError(f"state the debt_financed_stock list or {name}, not both")
    out = debt_financed.prepare(case["debt_financed_stock"])
    for name, value in out["facts"].items():
        facts[name] = Fact(value, "computed", f"Schedule C line 3 from {len(out['rows'])} debt-financed stocks "
                                              "(sections 245(a) and 246A)")
    return out["rows"]


def _form_5452(case: dict, year: int, kb: KnowledgeBase, facts: dict) -> dict:
    """A Form 1120 case's distributions list, split by Pub. 542 into current and accumulated earnings and profits;
    the year's total and the part from accumulated earnings and profits become facts of rule fed.corp.distributions.
    Current year earnings and profits come from rule fed.corp.earnings_and_profits (or a stated corp_current_ep)."""
    for name in ("corp_distributions_total", "corp_dividends_from_accumulated"):
        if name in facts:
            raise ValueError(f"state the distributions list or {name}, not both")
    v = Evaluation(kb.registry, year, facts, trace=False).run(["corp_current_ep", "corp_accumulated_ep_begin"], guards=False).values
    known = v.get("corp_current_ep", 0)   # checked below; the list is validated either way
    out = form5452.allocate(case["distributions"], known, v.get("corp_accumulated_ep_begin", 0), year)
    ref = f"Form 5452 from {len(out['rows'])} distributions (Pub. 542)"
    facts["corp_distributions_total"] = Fact(out["total"], "computed", f"{ref}: total distributions")
    if "corp_current_ep" not in v:
        return {}  # a fact the worksheet needs is missing: the main evaluation asks for it
    facts["corp_dividends_from_accumulated"] = Fact(out["from_accumulated"], "computed",
                                                    f"{ref}: from accumulated earnings and profits, in date order")
    return out


def _prepare_form_4797(case: dict, year: int, kb: KnowledgeBase, facts: dict, conflicts: list,
                       disposed: list | None = None, k1: dict | None = None, casualty: dict | None = None,
                       involuntary: Decimal = Decimal(0)) -> dict:
    """Forms 4797, 6252 and 8824 from case["property_sales"], ["installment_sales"] and ["like_kind_exchanges"]: the
    section 1231 netting runs in
    rule fed.ind.form_4797, and its results become the Schedule D lines 4 and 11, Schedule 1 line 4, unrecaptured
    section 1250 gain and Form 8960 line 5b facts."""
    sales = list(case.get("property_sales") or []) + list(disposed or [])   # disposed: Form 4562 assets sold
    installments = case.get("installment_sales") or []
    exchanges = case.get("like_kind_exchanges") or []
    k1 = {name: (k1 or {}).get(name, Decimal(0)) for name in ("f4797_section_1231", "f4797_ordinary", "f8960_line5b")}
    casualty = {k: v for k, v in (casualty or {}).items() if v}
    if not sales and not installments and not exchanges and not any(k1.values()) and not casualty:
        return {}
    prepared = form4797.prepare(sales, year, involuntary)   # involuntary: Form 4684 realized gains (section 1033(i))
    totals = dict(prepared["facts"])
    parts = [f"Form 4797 from {len(prepared['rows'])} sales"] if sales else []
    if any(k1.values()):  # K-1 box 10 on Form 4797 line 2; an open-account loan repayment gain on line 10
        for name, value in k1.items():
            totals[name] = totals.get(name, Decimal(0)) + value
        parts.append("Schedule K-1 amounts")
    if casualty:  # Form 4684 Section B lines 31, 38a and 39 on Form 4797 lines 14 (2026: 15) and 3
        for name, value in casualty.items():
            totals[name] = totals.get(name, Decimal(0)) + value
        parts.append("Form 4684 Section B")
    if exchanges:
        prepared["exchanges"] = form8824.prepare(exchanges, year)
        for name, value in prepared["exchanges"]["facts"].items():
            totals[name] = totals.get(name, Decimal(0)) + value
        parts.append(f"Form 8824 from {len(exchanges)} like-kind exchanges")
        # An exchange with an installment note reports its recognized gain on Form 6252 (section 453(f)(6)).
        installments = list(installments) + prepared["exchanges"]["installment_sales"]
    if installments:
        prepared["installments"] = form6252.prepare(installments, year)
        interest = Decimal(0)
        for row in prepared["installments"]["rows"]:
            if "section_453a" in row:   # Pub. 537: interest on the deferred tax, priced by rule
                a = row["section_453a"]
                v = Evaluation(kb.registry, year, {"s453a_gain_ordinary": Fact.of(a["gain_ordinary"]),
                                                   "s453a_gain_capital": Fact.of(a["gain_capital"]),
                                                   "s453a_gain_unrecaptured_1250": Fact.of(a["gain_unrecaptured_1250"]),
                                                   "s453a_applicable_pct": Fact.of(a["applicable_pct"])},
                               trace=False).run(["s453a_deferred_tax", "s453a_interest"], guards=False).values
                a["deferred_tax"], a["interest"] = v["s453a_deferred_tax"], v["s453a_interest"]
                interest += v["s453a_interest"]
        prepared["installments"]["section_453a_interest"] = interest
        for name, value in prepared["installments"]["facts"].items():
            totals[name] = totals.get(name, Decimal(0)) + value
        parts.append(f"Form 6252 from {len(installments)} installment sales")
    ref = " and ".join(parts)
    for name, value in totals.items():
        if value or name.startswith("f4797_"):
            _computed(facts, conflicts, name, value, ref, "property-sales-and-form-4797-lines")
    outs = {"forms_schedule_d_line11": "schedule_d_line11", "forms_schedule_d_line4": "schedule_d_line4",
            "form_4797_ordinary_gain": "form_4797_other_gains", "form_4797_unrecaptured_1250": "unrecaptured_1250_form_4797"}
    r = Evaluation(kb.registry, year, facts, trace=False).run(list(outs) + ["form_4797_capital_gain"], guards=False)
    v = r.values
    for out, fact in outs.items():
        if out in v and (v[out] or fact in facts):
            _computed(facts, conflicts, fact, v[out], f"{ref} (rule fed.ind.form_4797)", "property-sales-and-return-lines")
    gain = v.get("form_4797_capital_gain") if facts.get("f4797_lookback") and facts["f4797_lookback"].value else \
        max(Decimal(0), totals["f4797_section_1231"])
    if gain:  # EIC Worksheet 1 counts a Form 4797 gain
        _computed(facts, conflicts, "eic_ws1_form_4797_gain", gain, f"{ref}: Form 4797 line 7 (2026: line 8) or line 9 gain",
                  "property-sales-and-eic")
        if "eic_worksheet1_items" not in facts:
            facts["eic_worksheet1_items"] = Fact(True, "computed", f"{ref}: a Form 4797 gain")
    prepared["facts"] = totals
    return prepared


def _unique(items) -> list:
    return list(dict.fromkeys(items))


# ---------------------------------------------------------------------------- markdown
def _fmt(v: Any) -> str:
    if isinstance(v, Decimal):
        return f"${v:,.2f}" if v != v.to_integral_value() else f"${int(v):,}"
    return str(v)


def _format_alternative_summary(a: dict, return_type: str) -> str:
    vals = a.get("values") or {}
    if return_type == "1040" or "total_tax" in vals:
        change = a.get("total_tax_change")
        return (f"total tax {_fmt(vals.get('total_tax'))}"
                + (f" (change {_fmt(change)})" if change is not None else ""))
    summary_keys = [k for k in RETURN_SUMMARY_LINES.get(return_type, ()) if k and k in vals and vals[k] is not None]
    if summary_keys:
        parts = [f"{k} {_fmt(vals[k])}" for k in summary_keys]
    else:
        parts = [f"{k} {_fmt(v)}" for k, v in vals.items() if v is not None]
    return ", ".join(parts) if parts else "no summary lines resolved"


def render_markdown(wp: WorkProduct, compact: bool = False) -> str:
    m = wp.meta
    ret = m.get("return", "1040")
    form = f" (Form {ret})" if ret != "1040" else ""
    lines = [f"# IronTax work product — tax year {m['tax_year']}{form}", ""]
    if m.get("question"):
        lines += [f"**Question:** {m['question']}", ""]
    lines += [f"**Overall:** {LABELS[wp.classification]}  ",
              f"**Releasable to client:** {'yes' if wp.releasable else 'no (blocked by firm policy)'}  ",
              f"IronTax {m['irontax_version']} · generated {m['generated_at']}", ""]
    drafts = m.get("draft_authorities") or []
    if drafts:
        preview = ", ".join(drafts[:5]) + (f" (+{len(drafts) - 5} more)" if len(drafts) > 5 else "")
        lines += [f"> **Warning — draft IRS authorities:** This work product relies on {len(drafts)} "
                  f"early-release draft authority record(s) (not for filing; confirm against the final IRS release): "
                  f"{preview}.", ""]
    lines += ["## Conclusions", "", "| Item | Result | Classification |", "|---|---|---|"]
    for c in wp.conclusions:
        lines.append(f"| {c.name} | {_fmt(c.value) if c.value is not None else '—'} | {LABELS[c.classification]} |")
    lines.append("")
    for c in wp.conclusions:
        if c.reasons:
            lines.append(f"- **{c.name}**: " + "; ".join(c.reasons))
    if wp.missing_facts:
        lines += ["", "## Missing facts", ""]
        spec_by_name = {s["name"]: s for s in wp.missing_fact_specs}
        for mf in wp.missing_facts:
            sp = spec_by_name.get(mf["name"], {})
            t_tag = f" ({sp['type']})" if sp.get("type") else ""
            needed = f" [needed for: {', '.join(mf['needed_for'])}]" if mf.get("needed_for") else ""
            lines.append(f"- `{mf['name']}`{t_tag}: {mf['description']}{needed}")
    if wp.conflicts:
        lines += ["", "## Conflicts", ""]
        for c in wp.conflicts:
            lines.append(f"- **{c['id']}** ({', '.join(c.get('facts', []))}): {c['message']}")
    unknown_facts = wp.facts.get("unknown") or []
    if unknown_facts:
        lines += ["", "## Unrecognized facts", ""]
        for u in unknown_facts:
            sugg = wp.unknown_fact_suggestions.get(u)
            hint = f" (did you mean: {', '.join(sugg)}?)" if sugg else ""
            lines.append(f"- `{u}`{hint}")
    if wp.escalations:
        lines += ["", "## Escalations", ""]
        lines += [f"- [{e['level']}] {e['kind']}: {e['action']}" for e in wp.escalations]
    if wp.unsupported:
        lines += ["", "## Not supported by IronTax in this case", ""]
        for u in wp.unsupported:
            lines.append(f"- {u.get('provision') or u.get('name') or u.get('jurisdiction')}: {u.get('message') or u.get('reason')}")
    conds = _unique(x for c in wp.conclusions for x in c.conditions)
    if conds:
        zero_notes = {
            a["note"] for a in wp.calculation.get("assumptions", [])
            if _is_default_zero_assumption(a)
        }
        active_conds = [x for x in conds if x not in zero_notes]
        zero_conds = [x for x in conds if x in zero_notes]
        lines += ["", "## Conditions (assumed unless the client says otherwise)", ""]
        lines += [f"- {x}" for x in active_conds]
        if zero_conds:
            if compact:
                lines.append(f"- {len(zero_conds)} default-zero/false conditions assumed (omitted in compact mode).")
            else:
                lines += [f"<details><summary>{len(zero_conds)} default-zero/false conditions assumed</summary>", ""]
                lines += [f"- {x}" for x in zero_conds]
                lines += ["", "</details>"]
    if wp.alternatives:
        lines += ["", "## Alternatives (client elections)", ""]
        for a in wp.alternatives:
            lines.append(f"- {a['election']} = {a['value']}: {_format_alternative_summary(a, ret)}")
    if wp.form_8949:
        lines += ["", "## Form 8949 (totals by check box)", "",
                  "| Box | Part | Schedule D line | Sales | Proceeds | Cost | Adjustments | Gain or (loss) |",
                  "|---|---|---|---|---|---|---|---|"]
        for b in wp.form_8949["boxes"]:
            lines.append(f"| {b['box']} | {b['part']} | {b['schedule_d_line']} | {b['count']} | {_fmt(b['proceeds'])} | "
                         f"{_fmt(b['cost'])} | {_fmt(b['adjustment'])} | {_fmt(b['gain_or_loss'])} |")
    if wp.form_8863:
        lines += ["", "## Form 8863 Part III (by student)", "",
                  "| Student | Credit | Expenses | Line 30 | Line 31 | Note |", "|---|---|---|---|---|---|"]
        for r in wp.form_8863:
            lines.append(f"| {r['name']} | {r['credit'] or '-'} | {_fmt(r['expenses'])} | {_fmt(r['line30'])} | "
                         f"{_fmt(r['line31'])} | {r['note']} |")
    if wp.owner_k1s:
        who = ("beneficiaries", "Beneficiary", "Share of DNI") if wp.meta.get("return") == "1041" else ("owners", "Owner", "Share")
        lines += ["", f"## Schedule K-1s to the {who[0]}", "", f"| {who[1]} | {who[2]} | Schedule K-1 boxes |", "|---|---|---|"]
        for o in wp.owner_k1s:
            boxes = ", ".join(f"{k} {_fmt(v)}" for k, v in o["k1"].items() if k.startswith("box"))
            lines.append(f"| {o['name']} | {o['share']}% | {boxes} |")
    if wp.unrelated_trades:
        lines += ["", "## Schedules A (Form 990-T): unrelated trades or businesses", "",
                  "| Trade or business | Line 13 (C) | Line 15 | Line 16 | Pre-2018 NOL allocated | NOL (line 17) | Line 18 |",
                  "|---|---|---|---|---|---|---|"]
        for r in wp.unrelated_trades:
            lines.append(f"| {r['activity']}{' (' + r['code'] + ')' if r['code'] else ''} | {_fmt(r['ut_line13c'])} | "
                         f"{_fmt(r['deductions'])} | {_fmt(r['ut_line16'])} | {_fmt(r.get('pre2018_allocated', 0))} | "
                         f"{_fmt(r['ut_line17'])} | {_fmt(r['ut_line18'])} |")
        for r in wp.unrelated_trades:
            a = r.get("schedule_a")
            if not a:
                continue
            lines += ["", f"{r['activity']}: Part I line 1c {_fmt(a['eosa_line1c'])}, cost of goods sold (Part III line 8) "
                      f"{_fmt(a['eosa_line2'])}, gross profit {_fmt(a['eosa_line3'])}, rents (Part IV) "
                      f"{_fmt(a['rent_income'])}, debt-financed income (Part V) {_fmt(a['dfp_income'])} less "
                      f"{_fmt(a['dfp_deductions'])}; line 13 {_fmt(a['eosa_line13a'])} / {_fmt(a['eosa_line13b'])}; excess exempt expenses (Part VIII) "
                      f"{_fmt(a['eosa_p8_line7'])}, excess readership costs (Part IX) {_fmt(a['eosa_p2_line13'])}; "
                      f"Part II line 15 {_fmt(a['eosa_p2_line15'])}."]
            if a["periodicals"]:
                lines += ["", "| Periodical | Advertising income | Direct costs | Gain (loss) | Readership costs | "
                          "Circulation income | Excess readership costs | Allowed (line 8) |", "|---|---|---|---|---|---|---|---|"]
                for p in a["periodicals"]:
                    lines.append(f"| {p['name']} | {_fmt(p['per_ad_income'])} | {_fmt(p['per_direct_costs'])} | "
                                 f"{_fmt(p['per_line4'])} | {_fmt(p['per_readership_costs'])} | "
                                 f"{_fmt(p['per_circulation_income'])} | {_fmt(p['per_line7'])} | {_fmt(p['per_line8'])} |")
            if a["debt_financed"]:
                lines += ["", "| Debt-financed property | Gross income | Deductions (3c) | Average debt | Average basis | "
                          "Percentage | Income (line 7) | Deductions (line 9) |", "|---|---|---|---|---|---|---|---|"]
                for p in a["debt_financed"]:
                    lines.append(f"| {p['property']} | {_fmt(p['dfp_gross_income'])} | {_fmt(p['dfp_line3c'])} | "
                                 f"{_fmt(p['dfp_debt'])} | {_fmt(p['dfp_basis'])} | {p['dfp_line6']:.2%} | "
                                 f"{_fmt(p['dfp_line7'])} | {_fmt(p['dfp_line9'])} |")
    if wp.form_8621:
        lines += ["", "## Forms 8621: passive foreign investment companies", "",
                  "| PFIC | Election | Ordinary income or (loss) | QEF net capital gain (line 7c) |", "|---|---|---|---|"]
        for r in wp.form_8621:
            kind = "QEF (A)" if r["kind"] == "qef" else "Mark-to-market (C)" + (", disposed" if r["disposed"] else "")
            lines.append(f"| {r['name']} | {kind} | {_fmt(r['pf_ordinary'])} | {_fmt(r['pf_line7c'])} |")
    if wp.form_4684:
        f = wp.form_4684
        lines += ["", "## Form 4684: casualties and thefts"]
        if f["events"]:
            lines += ["", "### Section A: personal-use property", "", "| Event | Declared disaster | Property | Line 4 gain | Line 9 loss |", "|---|---|---|---|---|"]
        for e in f["events"]:
            for p in e["properties"]:
                lines.append(f"| {e['event']} | {'yes' if e['declared_disaster'] else 'no'} | {p['description']} | {_fmt(p['line4'])} | {_fmt(p['line9'])} |")
            lines.append(f"| {e['event']}: line 12 after the $100 reduction | | | | {_fmt(e['line12'])} |")
        if f["events"]:
            lines.append(f"\nLine 13 (gains) {_fmt(f['line13'])}; line 14 (losses, Worksheet 1-1) {_fmt(f['line14'])}.")
        if f.get("section_b"):
            b = f["section_b"]
            lines += ["", "### Section B: business and income-producing property", "", "| Event | Property | Use | Held | Line 22 gain | Line 27 loss |", "|---|---|---|---|---|---|"]
            for p in b["properties"]:
                lines.append(f"| {p['event']} | {p['description']} | {p['use'].replace('_', ' ')} | {'over 1 year' if p['long_term'] else '1 year or less'} | {_fmt(p['line22'])} | {_fmt(p['line27'])} |")
            if b.get("k1_line34"):
                k = b["k1_line34"]
                lines.append(f"\nLine 34 from Schedule K-1 (code B): (b)(i) {_fmt(k.get('business_loss', 0))}, "
                             f"(b)(ii) {_fmt(k.get('income_loss', 0))}, (c) {_fmt(k.get('gain', 0))}.")
            lines.append(f"\nLine 31 {_fmt(b['line31'])}; line 32 {_fmt(b['line32'])}; line 38a {_fmt(b['line38a'])}; line 38b {_fmt(b['line38b'])}; line 39 {_fmt(b['line39'])}.")
    if wp.form_2290:
        lines += ["", "## Form 2290 Schedule 1: vehicles", "", "| VIN | Taxable gross weight | Category | First used | Tax |", "|---|---|---|---|---|"]
        for r in wp.form_2290:
            lines.append(f"| {r['vin']} | {r['weight']:,} | {r['category']}{' (logging)' if r['logging'] else ''} | {r['first_used']} | {_fmt(r['tax'])} |")
    if wp.form_8992:
        f = wp.form_8992
        lines += ["", "## Forms 5471 and 8992: controlled foreign corporations", "",
                  "| CFC | Tested income | Tested loss | QBAI | Tested interest income | Tested interest expense | Schedule I (line 8n) |",
                  "|---|---|---|---|---|---|---|"]
        for r in f["cfcs"]:
            lines.append(f"| {r['name']} | {_fmt(r['tested_income'])} | {_fmt(r['tested_loss'])} | {_fmt(r['qbai'])} | "
                         f"{_fmt(r['tested_interest_income'])} | {_fmt(r['tested_interest_expense'])} | {_fmt(r['subpart_f'])} |")
        lines += ["", f"Form 8992: net CFC tested income {_fmt(f['f8992_line3'])}, deemed tangible income return "
                  f"{_fmt(f['f8992_dtir'])}, specified interest expense {_fmt(f['f8992_line3c'])}, net DTIR {_fmt(f['f8992_line4'])}; "
                  f"Schedule 1 line 8o {_fmt(f['f8992_inclusion'])}."]
    if wp.gift_schedule and wp.gift_schedule.get("rows") is not None:
        g = wp.gift_schedule
        lines += ["", "## Form 709 Schedule A: gifts by donee" + (" (gift splitting: the donor's half)" if g["split"] else ""), "",
                  "| Donee | Kind | Gifts | Present interests | Annual exclusion | Charitable deduction | Taxable |",
                  "|---|---|---|---|---|---|---|"]
        for r in g["rows"]:
            lines.append(f"| {r['donee']} | {r['kind']} | {_fmt(r['total'])} | {_fmt(r['present'])} | "
                         f"{_fmt(r['exclusion'])} | {_fmt(r['charitable'])} | {_fmt(r['taxable'])} |")
        for r in g["not_reported"]:
            lines.append(f"| {r['donee']} | U.S. citizen spouse (not on Schedule A: marital deduction) | {_fmt(r['value'])} | | | | 0 |")
        if g.get("qtp_elections"):
            lines += ["", "Schedule A line B: section 529(c)(2)(B) election (gift splitting applied first). Attach the "
                      "explanation: each beneficiary's total contribution, the amount elected and the beneficiary's "
                      "name.", "", "| Beneficiary | Donor's share contributed | Elected | Gift this year | "
                      "Gift on each of the next 4 years' Forms 709 |", "|---|---|---|---|---|"]
            for q in g["qtp_elections"]:
                lines.append(f"| {q['donee']} | {_fmt(q['share'])} | {_fmt(q['elected'])} | {_fmt(q['this_year'])} | "
                             f"{_fmt(q['qtp_later_years'])} |")
        if g.get("schedule_d"):
            d, p2 = g["schedule_d"], g["schedule_d"]["part2"]
            lines += ["", "## Form 709 Schedule D: generation-skipping transfer tax on direct skips", "",
                      "| Item | Donee | Date | Made by | Value | Nontaxable portion | Net transfer | GST exemption "
                      "allocated | Column (d) | Inclusion ratio | Applicable rate | GST tax |",
                      "|---|---|---|---|---|---|---|---|---|---|---|---|"]
            for i in d["items"]:
                lines.append(f"| {i['item']} | {i['donee']} | {i['date']} | {i['made_by']} | {_fmt(i['value'])} | "
                             f"{_fmt(i['nontaxable'])} | {_fmt(i['net_transfer'])} | {_fmt(i['exemption'])}"
                             f"{' (election out)' if i['election_out'] else ''} | {i['col_d']} | "
                             f"{i['inclusion_ratio']} | {i['applicable_rate']} | {_fmt(i['tax'])} |")
            if d.get("indirect_skips"):
                lines += ["", "Schedule A Part 3: indirect skips (section 2632(c); no GST tax now)", "",
                          "| Donee | Date | Made by | Value | GST exemption allocated | Allocation |",
                          "|---|---|---|---|---|---|"]
                for i in d["indirect_skips"]:
                    lines.append(f"| {i['donee']} | {i['date']} | {i['made_by']} | {_fmt(i['value'])} | "
                                 f"{_fmt(i['exemption'])} | {i['allocation']} |")
            lines += ["", "Part 2: " + "; ".join(f"line {n} {_fmt(p2[f'line{n}'])}" for n in range(1, 9))
                      + f". Total GST tax {_fmt(d['tax'])} (Schedule A Part 4 line 10 and Part II line 16)."]
    if wp.gift_schedule and wp.gift_schedule.get("schedule_b"):
        b = wp.gift_schedule["schedule_b"]
        lines += ["", "## Form 709 Schedule B: Worksheet for Schedule B, Column (c) (credit allowable for prior periods)",
                  "", "| A Period | B Taxable gifts | C Prior | D Cumulative | E Tax on C | F Tax on D | G | H DSUE and "
                  "restored | I Basic exclusion | J | K Credit on J | L Used before | M Available | N Allowable |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in b["rows"]:
            lines.append("| " + " | ".join([r["period"]] + [_fmt(r[c]) if c in r else "" for c in "BCDEFGHIJKLMN"])
                         + " |")
        lines += ["", f"Schedule B line 1 column (c) {_fmt(b['facts']['gift_prior_credit'])}; line 3 "
                      f"{_fmt(b['facts']['gift_prior_taxable_gifts'])}."]
    if wp.gift_schedule and wp.gift_schedule.get("estate_worksheets"):
        w = wp.gift_schedule["estate_worksheets"]
        lines += ["", "## Form 706 Line 7 Worksheet, Part A (tax at date-of-death rates on gifts after 1976)", "",
                  "| (a) Period | (b) Taxable gifts | (c) Prior | (d) Cumulative | (e) Tax on (c) | (f) Tax on (d) | (g) | "
                  "(h) DSUE and restored | (i) Basic exclusion | (j) | (k) Credit on (j) | (l) Used before | "
                  "(m) Available | (n) Allowable | (o) Tax payable | (p) | (q) Taxable gift amount | (r) Gifts taxed |",
                  "|" + "---|" * 18]
        for r in w["rows"]:
            lines.append("| " + " | ".join([r["period"]] + [_fmt(r[c]) if c in r else "" for c in "BCDEFGHIJKLMNOPQR"])
                         + " |")
        l4, pb = w["line4"], w["part_b"]
        lines += ["", "Line 4 Worksheet: " + "; ".join(f"line {n} {_fmt(l4[f'line{n}'])}" for n in range(1, 6))
                  + " (Part II line 4). Line 7 Worksheet Part B: "
                  + "; ".join(f"line {n} {_fmt(pb[f'line{n}'])}" for n in range(1, 7))
                  + " (line 5 to Part II line 7; line 6 to Part VI Section C line 2)."]
    if wp.gift_schedule and wp.gift_schedule.get("schedule_r1"):
        lines += ["", "## Schedule R-1 (Form 706): GST tax on direct skips from trusts (paid by each trustee)", "",
                  "| Trust | Estate tax value | Charges borne | Tentative maximum direct skip | GST exemption allocated | "
                  "Line 8 | GST tax due from fiduciary |", "|---|---|---|---|---|---|---|"]
        for r in wp.gift_schedule["schedule_r1"]["rows"]:
            lines.append(f"| {r['trust']} | {_fmt(r['value'])} | {_fmt(r['charges'])} | {_fmt(r['line6'])} | "
                         f"{_fmt(r['exemption'])} | {_fmt(r['line8'])} | {_fmt(r['tax'])} |")
    if wp.form_720_claims:
        lines += ["", f"## Schedule {wp.form_720_claims[0].get('schedule', 1)} (Form 8849): claims (line 1a)"
                  if wp.meta.get("return") == "8849" else
                  "## Form 720 Schedule C: claims (Part III line 4)", "",
                  "| Line | Type of use | Gallons | Rate | Amount of claim |", "|---|---|---|---|---|"]
        for r in wp.form_720_claims:
            lines.append(f"| {r['line']}{' ' + r['description'] if r['description'] else ''} | "
                         f"{'Bus (5)' if r['type_of_use'] == 5 and (r['line'].startswith('6') or (wp.meta.get('return') == '8849' and r['line'] == '7a')) else r['type_of_use'] or ''} | "
                         f"{'' if r['stated'] else f'{r["gallons"]:,}'} | {'stated' if r['stated'] else r['rate']} | "
                         f"{_fmt(r['amount'])} |")
    if wp.schedule_c_line3:
        lines += ["", "## Schedule C line 3: debt-financed stock (sections 245(a) and 246A)", "",
                  "| Stock | Ownership | Dividends | Base (U.S.-source for foreign) | Rate | Average indebtedness | "
                  "Reduction (capped at interest) | Column (c) |", "|---|---|---|---|---|---|---|---|"]
        for r in wp.schedule_c_line3:
            owned = "20% or more" if r["class"] == "20_or_more" else "less than 20%"
            lines.append(f"| {r['description'] or '-'}{' (foreign)' if r['foreign'] else ''} | {owned} | {_fmt(r['amount'])} | "
                         f"{_fmt(r['base'])} | {r['rate'] * 100:.0f}% | {r['average_indebtedness_pct'] * 100:.2f}% | "
                         f"{_fmt(r['reduction'])} | {_fmt(r['deduction'])} |")
    if wp.form_5452:
        lines += ["", "## Form 5452: distributions and earnings and profits", "",
                  "| Date | Amount | From current E&P | From accumulated E&P | Dividend | Nondividend |",
                  "|---|---|---|---|---|---|"]
        for r in wp.form_5452["rows"]:
            lines.append(f"| {r['date']} | {_fmt(r['amount'])} | {_fmt(r['from_current'])} | "
                         f"{_fmt(r['from_accumulated'])} | {_fmt(r['dividend'])} | {_fmt(r['nondividend'])} |")
    if wp.schedule_k1:
        lines += ["", "## Schedule K-1s (carried to next year)"]
        if wp.schedule_k1["partnerships"]:
            lines += ["", "| Partnership | Ending basis | Suspended by basis | At-risk carryforward |", "|---|---|---|---|"]
        for r in wp.schedule_k1["partnerships"]:
            held = ", ".join(f"{k} {_fmt(v)}" for k, v in r["suspended_by_basis"].items()) or "-"
            lines.append(f"| {r['partnership']}{' (Form 8865)' if r.get('form') == '8865' else ''} | {_fmt(r['ending_basis'])} | "
                         f"{held} | {_fmt(r['at_risk_carryforward'])} |")
        if wp.schedule_k1.get("s_corporations"):
            lines += ["", "| S corporation | Ending stock basis | Ending debt basis | Suspended by basis (Form 7203 "
                          "column (e)) | At-risk carryforward |", "|---|---|---|---|---|"]
            for r in wp.schedule_k1["s_corporations"]:
                held = ", ".join(f"{k} {_fmt(v)}" for k, v in r["suspended_by_basis"].items()) or "-"
                lines.append(f"| {r['corporation']} | {_fmt(r['ending_stock_basis'])} | {_fmt(r['ending_debt_basis'])} "
                             f"| {held} | {_fmt(r.get('at_risk_carryforward', 0))} |")
        f = wp.schedule_k1.get("form_8582")
        if f:
            lines += ["", f"Form 8582: line 3 {_fmt(f['line3'])}, line 9 {_fmt(f['line9'])}, line 10 {_fmt(f['line10'])}, "
                          f"line 11 {_fmt(f['line11'])}.", "",
                      "| Activity | Part | Income | Loss | Prior unallowed | Allowed | Unallowed (carried forward) |",
                      "|---|---|---|---|---|---|---|"]
            for x in f["activities"]:
                lines.append(f"| {x['partnership']} ({x['class']}) | {x['part']} | {_fmt(x['income'])} | {_fmt(x['loss'])} | "
                             f"{_fmt(x['prior'])} | {_fmt(x['allowed'])} | {_fmt(x['unallowed'])} |")
    if wp.schedule_e.get("totals"):
        t = wp.schedule_e["totals"]
        lines += ["", "## Schedule E Part I", "", "| Property | Type | Line 3 rents | Line 4 royalties | Line 20 expenses | "
                  "Line 21 | Line 22 (Form 8582) | Unallowed (carried forward) |", "|---|---|---|---|---|---|---|---|"]
        for r in wp.schedule_e["rows"]:
            lines.append(f"| {r['description']} | {r['type']} | {_fmt(r['line3'])} | {_fmt(r['line4'])} | {_fmt(r['line20'])} | "
                         f"{_fmt(r['line21'])} | {_fmt(r['line22']) if 'line22' in r else '-'} | "
                         f"{_fmt(r['unallowed']) if 'unallowed' in r else '-'} |")
        for r in wp.schedule_e["rows"]:
            ws = r.get("worksheet_5_1")
            if ws:
                lines += ["", f"Pub. 527 Worksheet 5-1, {r['description']}: line F {ws['line_f']}; line 2e "
                              f"{_fmt(ws['line2e'])}, line 3 {_fmt(ws['line3'])}, line 4f {_fmt(ws['line4f'])}, line 6e "
                              f"{_fmt(ws['line6e'])}; carried to next year: operating expenses (line 7a) "
                              f"{_fmt(ws['line7a'])}, depreciation (line 7b) {_fmt(ws['line7b'])}."]
        lines += ["", f"Lines 23a {_fmt(t['line23a'])}, 23b {_fmt(t['line23b'])}, 23c {_fmt(t['line23c'])}, 23d "
                      f"{_fmt(t['line23d'])}, 23e {_fmt(t['line23e'])}; line 24 {_fmt(t['line24'])}, line 25 "
                      f"{_fmt(t['line25'])}, line 26 {_fmt(t['line26'])}"
                      + (f"; line 43 {_fmt(t['line43'])}." if "line43" in t else ".")]
    for r in wp.schedule_e.get("not_reported", []):
        lines += ["", f"Not on Schedule E: {r['description']} ({r['fair_rental_days']} days rented, "
                      f"{r['personal_use_days']} of personal use): {r['reason']}."]
    lines += ["", "## Independent challenge", ""]
    lines += [f"- {'PASS' if c['ok'] else 'FAIL'} {c['id']}: {c['detail']}" for c in wp.challenges] or ["- none applicable"]
    trace = wp.calculation.get("trace", [])
    if compact:
        lines += ["", "## Calculation trace", "", f"_{len(trace)} trace steps omitted in compact mode._"]
    else:
        lines += ["", "## Calculation trace", "", "| Rule | Line | Step | Expression | Result |", "|---|---|---|---|---|"]
        for s in trace:
            lines.append(f"| {s['rule']} | {s['line']} | {s['step']} | `{s['expr']}` | {s['result']} |")
    lines += ["", "## Authorities", ""]
    for a in wp.authorities:
        lines.append(f"- {a['citation']} — {a['title']} ({a['type']}, "
                     f"{'binding' if a['binding'] else 'interpretive'}, {a['verification']})")
    if wp.positions:
        lines += ["", "## Tax return positions (Circular 230 section 10.34, section 6694(a)(2), Form 8275)", "",
                  "| Position | Authority | Disclosed | Findings |", "|---|---|---|---|"]
        lines += [f"| {p['description']} | {p['authority'].replace('_', ' ')} | {p['form'] or 'no'} | "
                  f"{'; '.join(p['findings']) or 'meets the standards'} |" for p in wp.positions]
    if wp.client_decisions:
        lines += ["", "## Client decisions (documentation only)", ""]
        lines += [f"- {d['decision']} — disclosed: {', '.join(d['disclosed']) or 'nothing recorded'}" for d in wp.client_decisions]
    if wp.reviewer_questions:
        lines += ["", "## Questions raised for the reviewer (model critic)", ""] + [f"- {q}" for q in wp.reviewer_questions]
    return "\n".join(lines) + "\n"
