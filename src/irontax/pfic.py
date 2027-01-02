"""Form 8621 Parts III and IV from a list of passive foreign investment companies.

An individual case may list each PFIC for which the shareholder has a qualified electing fund election (Election A)
or a mark-to-market election (Election C), one Form 8621 each:

    {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 90000},
     "pfics": [{"name": "Fund A", "kind": "qef", "ordinary_earnings": 3000, "net_capital_gain": 1200},
               {"name": "Fund B", "kind": "mtm", "fmv": 52000, "basis": 47000},
               {"name": "Fund C", "kind": "mtm", "fmv": 18000, "basis": 21000, "unreversed_inclusions": 2000}]}

QEF keys: ordinary_earnings (line 6a), net_capital_gain (line 7a) and the section 951 or 1293(g) parts
excluded_ordinary (line 6b) and excluded_capital_gain (line 7b). Mark-to-market keys: fmv and basis at the end of the
year (lines 10a-10b) or, with "disposed": true, on the date of disposition (lines 13a-13b), and unreversed_inclusions
(line 11 or 14a). fed.ind.form_8621 figures each fund; the ordinary amounts (lines 6c, 10c, 12, 13c and 14b) go to
Schedule 1 line 8z and the QEF net capital gains (line 7c) to Part II of Schedule D. A section 1291 fund (Part V
excess distributions and dispositions) is not figured: state its Form 8621 line 16e tax (form_8621_line16e_tax).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact
from .money import D

KEYS = {"qef": {"ordinary_earnings": "pf_line6a", "excluded_ordinary": "pf_line6b",
                "net_capital_gain": "pf_line7a", "excluded_capital_gain": "pf_line7b"},
        "mtm": {"fmv": "pf_fmv", "basis": "pf_basis", "unreversed_inclusions": "pf_unreversed"}}
REQUIRED = {"qef": ("ordinary_earnings", "net_capital_gain"), "mtm": ("fmv", "basis")}
FIGURED = {"pfic_ordinary_income", "pfic_qef_capital_gain"}
OUT = ["pf_line6c", "pf_line7c", "pf_mtm_gain", "pf_mtm_loss_allowed", "pf_ordinary"]


def _d(value: Any, what: str) -> Decimal:
    try:
        return D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def prepare(case: dict, year: int, registry) -> dict:
    """The Schedule 1 and Schedule D amounts from the case's PFICs, with a row per fund."""
    funds = case.get("pfics")
    if not isinstance(funds, list) or not funds:
        raise ValueError("pfics is a list of the shareholder's passive foreign investment companies")
    given = set(case.get("facts") or {})
    clash = FIGURED & given
    if clash:
        raise ValueError(f"{sorted(clash)} are figured from the case's pfics; leave them out of the facts")
    if (case.get("facts") or {}).get("owns_cfc_or_pfic") is False:
        raise ValueError("owns_cfc_or_pfic is false but the case lists PFICs")
    rows = []
    for i, f in enumerate(funds):
        if not isinstance(f, dict) or not f.get("name"):
            raise ValueError(f"PFIC {i} needs a name")
        where = f"PFIC {i} ({f['name']})"
        kind = f.get("kind")
        if kind not in KEYS:
            raise ValueError(f"{where}: kind is 'qef' (Election A) or 'mtm' (Election C); for a section 1291 fund "
                             "state its Form 8621 line 16e tax as form_8621_line16e_tax")
        allowed = set(KEYS[kind]) | {"name", "kind"} | ({"disposed"} if kind == "mtm" else set())
        unknown = set(f) - allowed
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)} for kind {kind!r}; valid keys: {sorted(allowed)}")
        missing = [k for k in REQUIRED[kind] if k not in f]
        if missing:
            raise ValueError(f"{where} needs {missing}")
        amounts = {k: _d(f[k], f"{where} {k}") for k in KEYS[kind] if k in f}
        if kind == "qef":
            for k in ("ordinary_earnings", "net_capital_gain", "excluded_ordinary", "excluded_capital_gain"):
                if amounts.get(k, Decimal(0)) < 0:
                    raise ValueError(f"{where}: {k} cannot be negative (IRC 1293(a)(1))")
            if amounts.get("excluded_ordinary", Decimal(0)) > amounts["ordinary_earnings"]:
                raise ValueError(f"{where}: excluded_ordinary cannot exceed ordinary_earnings")
            if amounts.get("excluded_capital_gain", Decimal(0)) > amounts["net_capital_gain"]:
                raise ValueError(f"{where}: excluded_capital_gain cannot exceed net_capital_gain")
        if kind == "mtm":
            for k in ("fmv", "basis", "unreversed_inclusions"):
                if amounts.get(k, Decimal(0)) < 0:
                    raise ValueError(f"{where}: {k} is not negative")
        disposed = f.get("disposed", False)
        if not isinstance(disposed, bool):
            raise ValueError(f"{where}: disposed is true or false")
        facts = {"pf_kind": Fact.of(kind), "pf_disposed": Fact.of(disposed),
                 **{KEYS[kind][k]: Fact.of(v) for k, v in amounts.items()}}
        if kind == "qef":
            facts.update({"pf_fmv": Fact.of(Decimal(0)), "pf_basis": Fact.of(Decimal(0))})
        else:
            facts.update({"pf_line6a": Fact.of(Decimal(0)), "pf_line7a": Fact.of(Decimal(0))})
        v = Evaluation(registry, year, facts).run(OUT, guards=False)
        if v.unresolved or v.abstained:
            detail = ("; ".join(map(str, v.abstained.values())) if v.abstained
                      else f"missing {', '.join(sorted(v.missing))}")
            raise ValueError(f"{where}: {detail}")
        rows.append({"name": str(f["name"]), "kind": kind, "disposed": disposed, **amounts,
                     **{k: v.values[k] for k in OUT}})
    figured = {"pfic_ordinary_income": sum((r["pf_ordinary"] for r in rows), Decimal(0)),
               "owns_cfc_or_pfic": True}
    gain = sum((r["pf_line7c"] for r in rows), Decimal(0))
    if gain:
        if given & {"capital_gain_or_loss", "net_long_term_capital_gain"}:
            raise ValueError("a QEF's net capital gain goes in Part II of Schedule D: give the Schedule D lines "
                             "(schedule_d_long_term_transactions and the others) instead of capital_gain_or_loss")
        figured["pfic_qef_capital_gain"] = gain
    return {"facts": figured, "rows": rows, "authorities": [f"f8621-{year}", f"i8621-{year}"]}
