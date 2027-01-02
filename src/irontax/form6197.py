"""Form 6197 (gas guzzler tax) from the automobiles a Form 720 case lists.

    {"tax_year": 2025, "return": "720",
     "automobiles": [{"model": "A", "mpg": 20, "sold": 6}, {"model": "B", "mpg": 19.7, "sold": 8}]}

mpg is the model type's fuel economy rating; sold the number of automobiles of that model type sold, used or leased
by the manufacturer or importer in the quarter. fed.excise.gas_guzzler figures each model's line and tax (Part II);
their total is line 13, entered on Form 720 for IRS No. 40.
"""
from __future__ import annotations

from decimal import ROUND_CEILING, Decimal

from .engine import Evaluation, Fact
from .money import D

KEYS = {"model", "mpg", "sold"}


def _number(value, what: str) -> Decimal:
    try:
        return D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def line(mpg: Decimal) -> str:
    """The Part I line for a fuel economy rating (the rule checks it against the form's ranges)."""
    if mpg >= Decimal("22.5"):
        return "1"
    if mpg < Decimal("12.5"):
        return "12"
    return str(1 + int((Decimal("22.5") - mpg).to_integral_value(rounding=ROUND_CEILING)))


def prepare(case: dict, year: int, registry) -> dict:
    """Form 6197 line 13 (Form 720 IRS No. 40) from the case's automobiles, with a row per model type."""
    autos = case.get("automobiles")
    if not isinstance(autos, list) or not autos:
        raise ValueError("automobiles is a list of the model types sold, used or leased in the quarter (Form 6197)")
    if "ex_gas_guzzler_tax" in (case.get("facts") or {}):
        raise ValueError("ex_gas_guzzler_tax is figured from the case's automobiles; leave it out of the facts")
    rows = []
    for i, a in enumerate(autos):
        if not isinstance(a, dict):
            raise ValueError(f"automobile {i} must be an object")
        where = f"automobile {i}" + (f" ({a['model']})" if a.get("model") else "")
        unknown = set(a) - KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(KEYS)}")
        for k in ("mpg", "sold"):
            if k not in a:
                raise ValueError(f"{where} needs {k}")
        mpg, sold = _number(a["mpg"], f"{where} mpg"), _number(a["sold"], f"{where} sold")
        if mpg <= 0:
            raise ValueError(f"{where}: mpg is the model type's fuel economy rating, more than zero")
        if sold < 0 or sold != sold.to_integral_value():
            raise ValueError(f"{where}: sold is a whole number of automobiles")
        n = line(mpg)
        r = Evaluation(registry, year, {"gg_mpg": Fact.of(mpg), "gg_line": Fact.of(n), "gg_cars": Fact.of(sold)}
                       ).run(["gg_tax"], guards=False)
        if r.unresolved or r.abstained:
            detail = "; ".join(map(str, r.abstained.values())) if r.abstained else f"missing {', '.join(sorted(r.missing))}"
            raise ValueError(f"{where}: {detail}")
        rows.append({"model": str(a.get("model", "")), "mpg": mpg, "line": n, "sold": sold, "tax": r.values["gg_tax"]})
    return {"facts": {"ex_gas_guzzler_tax": sum((r["tax"] for r in rows), Decimal(0))}, "rows": rows,
            "authorities": [f"f6197-{year}"]}
