"""Form 2290 from a list of heavy highway vehicles.

A Form 2290 case ("return": "2290") for the period beginning July 1 of its tax year may list each vehicle:

    {"tax_year": 2025, "return": "2290",
     "vehicles": [{"vin": "1XKAD49X0AJ000001", "weight": 80000},
                  {"vin": "1XKAD49X0AJ000002", "weight": 62500, "first_used": "October"},
                  {"vin": "1XKAD49X0AJ000003", "weight": 70000, "logging": true},
                  {"vin": "1XKAD49X0AJ000004", "weight": 66000, "suspended": true, "expected_miles": 4000}]}

weight is the taxable gross weight in pounds; first_used the month the vehicle was first used on public highways in
the period (default July); logging, suspended and agricultural are true or false, and a suspended vehicle needs
expected_miles. fed.hvut.vehicle figures each vehicle's tax (column (4)); their total is Part I line 2.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact

KEYS = {"vin", "weight", "first_used", "logging", "suspended", "agricultural", "expected_miles"}
CATEGORIES = "BCDEFGHIJKLMNOPQRSTU"


def _number(value: Any, what: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError(f"{what} must be a number, not {value!r}")
    try:
        return Decimal(str(value))
    except Exception:
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def category(weight: Decimal) -> str:
    """The Tax Computation category for a taxable gross weight (the rule checks it against the form's weights)."""
    if weight <= 55000:
        return "A"
    if weight > 75000:
        return "V"
    return CATEGORIES[int((weight - 55001) // 1000)]


def prepare(case: dict, year: int, registry) -> dict:
    """Part I line 2 from the case's vehicles, with a row per vehicle."""
    vehicles = case.get("vehicles")
    if not isinstance(vehicles, list) or not vehicles:
        raise ValueError("vehicles is a list of the taxable highway motor vehicles reported on Form 2290")
    if "hvut_line2" in (case.get("facts") or {}):
        raise ValueError("hvut_line2 is figured from the case's vehicles; leave it out of the facts")
    rows = []
    for i, v in enumerate(vehicles):
        if not isinstance(v, dict) or not v.get("vin"):
            raise ValueError(f"vehicle {i} needs its vin")
        where = f"vehicle {i} ({v['vin']})"
        unknown = set(v) - KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}")
        if "weight" not in v:
            raise ValueError(f"{where} needs its taxable gross weight (weight, in pounds)")
        weight = _number(v["weight"], f"{where} weight")
        if weight < 55000:
            raise ValueError(f"{where}: a vehicle under 55,000 pounds taxable gross weight is not reported on Form 2290")
        flags = {k: v.get(k, False) for k in ("logging", "suspended", "agricultural")}
        for k, x in flags.items():
            if not isinstance(x, bool):
                raise ValueError(f"{where}: {k} is true or false")
        if flags["suspended"] and "expected_miles" not in v:
            raise ValueError(f"{where}: a suspended vehicle needs expected_miles (expected use on public highways)")
        cat = "W" if flags["suspended"] else category(weight)
        facts = {"hv_weight": Fact.of(weight), "hv_category": Fact.of(cat), "hv_first_used": Fact.of(v.get("first_used", "July")),
                 "hv_logging": Fact.of(flags["logging"]), "hv_suspended": Fact.of(flags["suspended"]),
                 "hv_agricultural": Fact.of(flags["agricultural"])}
        if "expected_miles" in v:
            facts["hv_expected_miles"] = Fact.of(_number(v["expected_miles"], f"{where} expected_miles"))
        r = Evaluation(registry, year, facts).run(["hv_tax"], guards=False)
        if r.unresolved or r.abstained:
            raise ValueError(f"{where}: {'; '.join(map(str, r.abstained.values())) if r.abstained else r.missing}")
        rows.append({"vin": str(v["vin"]), "weight": weight, "category": cat, "first_used": v.get("first_used", "July"),
                     "logging": flags["logging"], "tax": r.values["hv_tax"]})
    return {"facts": {"hvut_line2": sum((r["tax"] for r in rows), Decimal(0))}, "rows": rows,
            "authorities": [f"f2290-{year}", f"i2290-{year}"]}
