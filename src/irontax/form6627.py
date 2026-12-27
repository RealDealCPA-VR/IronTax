"""Form 6627 Part II (tax on chemicals other than ozone-depleting chemicals) from a Form 720 case's chemicals.

    {"tax_year": 2025, "return": "720",
     "chemicals": [{"line": 8, "tons": 120.5, "chemical": "Benzene"}, {"line": 2, "tons": 40}]}

line is the chemical's Part II line (1-42); tons the tons sold or used in the quarter; chemical an optional label.
fed.excise.chemical figures each line's tax (column (c)); their total is line 43, Form 720 IRS No. 54. Part I
(petroleum) takes its barrels as facts (env_crude_received, env_crude_taxed_before, env_crude_used_before,
env_imported_barrels).
"""
from __future__ import annotations

from decimal import Decimal

from .engine import Evaluation, Fact

KEYS = {"line", "tons", "chemical"}


def prepare(case: dict, year: int, registry) -> dict:
    """Form 6627 line 43 (Form 720 IRS No. 54) from the case's chemicals, with a row per entry."""
    chemicals = case.get("chemicals")
    if not isinstance(chemicals, list) or not chemicals:
        raise ValueError("chemicals is a list of the Form 6627 Part II chemicals sold or used in the quarter")
    if "ex_chemical_tax" in (case.get("facts") or {}):
        raise ValueError("ex_chemical_tax is figured from the case's chemicals; leave it out of the facts")
    rows = []
    for i, c in enumerate(chemicals):
        if not isinstance(c, dict):
            raise ValueError(f"chemical {i} must be an object")
        where = f"chemical {i}" + (f" ({c['chemical']})" if c.get("chemical") else "")
        unknown = set(c) - KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}")
        line = c.get("line")
        if isinstance(line, bool) or not isinstance(line, int) or not 1 <= line <= 42:
            raise ValueError(f"{where}: line is the chemical's Form 6627 Part II line, 1 to 42")
        try:
            tons = Decimal(str(c["tons"]))
        except KeyError:
            raise ValueError(f"{where} needs tons") from None
        except Exception:
            raise ValueError(f"{where}: tons must be a number, not {c['tons']!r}") from None
        if tons < 0:
            raise ValueError(f"{where}: tons cannot be negative")
        r = Evaluation(registry, year, {"chem_line": Fact.of(str(line)), "chem_tons": Fact.of(tons)}
                       ).run(["chem_tax"], guards=False)
        if r.unresolved or r.abstained:
            raise ValueError(f"{where}: {'; '.join(map(str, r.abstained.values())) if r.abstained else r.missing}")
        rows.append({"line": line, "chemical": str(c.get("chemical", "")), "tons": tons, "tax": r.values["chem_tax"]})
    return {"facts": {"ex_chemical_tax": sum((r["tax"] for r in rows), Decimal(0))}, "rows": rows,
            "authorities": [f"f6627-{year}"]}
