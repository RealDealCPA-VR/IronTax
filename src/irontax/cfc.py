"""Form 8992 and Form 5471 Schedule I from a list of controlled foreign corporations.

An individual case may list each CFC of which the taxpayer is a U.S. shareholder (one Form 5471 each):

    {"tax_year": 2025, "facts": {"filing_status": "single", "wages": 150000},
     "cfcs": [{"name": "Alpha Ltd", "tested_income": 60000, "qbai": 200000, "tested_interest_expense": 5000,
               "subpart_f": 8000},
              {"name": "Beta GmbH", "tested_loss": 10000}]}

Schedule A (Form 8992) keys, each the shareholder's pro rata share: tested_income (column (e)) or tested_loss
(column (f), a positive amount), and for 2024-2025 qbai (column (g), a tested income CFC only),
tested_interest_income (column (i)) and tested_interest_expense (column (j), from Schedule I-1 line 9d).
subpart_f is the total of Form 5471 Schedule I lines 1a-1h, 2 and 4 (subpart F income, earnings invested in U.S.
property and factoring income), already figured on the Form 5471 worksheets. fed.ind.form_8992 figures GILTI
(2024-2025) or net CFC tested income (2026) for Schedule 1 line 8o; the Schedule I amounts go to line 8n.
Not figured, refused by name: the section 962 election and a member of a U.S. consolidated group (Schedule B).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact
from .money import D

SCHEDULE_A = {"tested_income": "cfc_tested_income", "tested_loss": "cfc_tested_loss", "qbai": "cfc_qbai",
              "tested_interest_income": "cfc_interest_income", "tested_interest_expense": "cfc_interest_expense"}
ONLY_2022_FORM = {"qbai", "tested_interest_income", "tested_interest_expense"}
KEYS = set(SCHEDULE_A) | {"name", "subpart_f", "section_962", "consolidated_group"}
FIGURED = {"section_951_inclusion", "section_951a_inclusion"}
OUT = ["f8992_line3", "f8992_dtir", "f8992_line3c", "f8992_line4", "f8992_inclusion"]
TODO = "TODO 13.25"


def _d(value: Any, what: str) -> Decimal:
    try:
        d = D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None
    if d < 0:
        if what.endswith(" tested_income"):
            raise ValueError(f"{what} is not negative (give a tested loss as tested_loss)")
        raise ValueError(f"{what} is not negative")
    return d


def prepare(case: dict, year: int, registry) -> dict:
    """Schedule 1 lines 8n and 8o from the case's CFCs, with a row per CFC and Form 8992's lines."""
    cfcs = case.get("cfcs")
    if not isinstance(cfcs, list) or not cfcs:
        raise ValueError("cfcs is a list of the controlled foreign corporations of which the taxpayer is a U.S. shareholder")
    given = case.get("facts") or {}
    clash = FIGURED & set(given)
    if clash:
        raise ValueError(f"{sorted(clash)} are figured from the case's cfcs; leave them out of the facts")
    if given.get("owns_cfc_or_pfic") is False:
        raise ValueError("owns_cfc_or_pfic is false but the case lists CFCs")
    rows = []
    for i, c in enumerate(cfcs):
        if not isinstance(c, dict) or not c.get("name"):
            raise ValueError(f"CFC {i} needs a name")
        where = f"CFC {i} ({c['name']})"
        unknown = set(c) - KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(KEYS)}")
        if c.get("section_962"):
            raise ValueError(f"{where}: the section 962 election (tax at corporate rates) is not figured ({TODO})")
        if c.get("consolidated_group"):
            raise ValueError(f"{where}: a member of a U.S. consolidated group (Schedule B (Form 8992)) is not figured "
                             f"({TODO})")
        a = {k: _d(c[k], f"{where} {k}") for k in list(SCHEDULE_A) + ["subpart_f"] if k in c}
        if a.get("tested_income") and a.get("tested_loss"):
            raise ValueError(f"{where}: a CFC has tested income or a tested loss, not both")
        if year >= 2026 and ONLY_2022_FORM & set(a):
            raise ValueError(f"{where}: {sorted(ONLY_2022_FORM & set(a))} are not on the December 2026 Form 8992 "
                             "(no deemed tangible income return from 2026)")
        if a.get("qbai") and not a.get("tested_income"):
            raise ValueError(f"{where}: QBAI is entered only for a tested income CFC (Schedule A column (g))")
        rows.append({"name": str(c["name"]), **{k: a.get(k, Decimal(0)) for k in list(SCHEDULE_A) + ["subpart_f"]}})
    totals = {k: sum((r[k] for r in rows), Decimal(0)) for k in SCHEDULE_A}
    v = Evaluation(registry, year, {SCHEDULE_A[k]: Fact.of(x) for k, x in totals.items()}).run(OUT, guards=False)
    if v.unresolved or v.abstained:
        detail = "; ".join(map(str, v.abstained.values())) if v.abstained else f"missing {', '.join(sorted(v.missing))}"
        raise ValueError(f"Form 8992: {detail}")
    form_8992 = {k: v.values[k] for k in OUT}
    facts = {"section_951a_inclusion": form_8992["f8992_inclusion"],
             "section_951_inclusion": sum((r["subpart_f"] for r in rows), Decimal(0)),
             "owns_cfc_or_pfic": True}
    return {"facts": facts, "rows": rows, "form_8992": {**{f"total_{k}": x for k, x in totals.items()}, **form_8992},
            "authorities": [f"f8992-{year}", f"i8992-{year}", f"i5471-{year}"]}
