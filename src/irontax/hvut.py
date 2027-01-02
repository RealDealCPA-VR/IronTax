"""Form 2290 from a list of heavy highway vehicles.

A Form 2290 case ("return": "2290") for the period beginning July 1 of its tax year may list each vehicle:

    {"tax_year": 2025, "return": "2290",
     "vehicles": [{"vin": "1XKAD49X0AJ000001", "weight": 80000},
                  {"vin": "1XKAD49X0AJ000002", "weight": 62500, "first_used": "October"},
                  {"vin": "1XKAD49X0AJ000003", "weight": 70000, "logging": true},
                  {"vin": "1XKAD49X0AJ000004", "weight": 66000, "suspended": true, "expected_miles": 4000}]}

weight is the taxable gross weight in pounds; first_used the month the vehicle was first used on public highways in
the period (default July); logging, suspended and agricultural are true or false, and a suspended vehicle needs
expected_miles. A used vehicle bought from a seller who paid the tax for the period, first used in the month of sale,
has "private_used": true and first_used the month after the sale. fed.hvut.vehicle figures each vehicle's tax
(column (4)); their total is Part I line 2.

A vehicle whose taxable gross weight increased into a new category during the period goes in "weight_increases":
[{"vin": ..., "month": "November", "from_weight": 60000, "to_weight": 70000, "logging": false}]. fed.hvut.weight_increase
figures the line 3 worksheet for each; their total is Part I line 3 (with no vehicles listed, line 2 is zero).

Line 5 credits go in "credits": [{"vin": ..., "reason": "sold", "tax_paid": 550, "weight": 80000,
"first_used": "July", "month": "October"}] for a vehicle sold, destroyed or stolen before June 1 (month is the month of
sale, destruction or theft), or [{"vin": ..., "reason": "low_mileage", "tax_paid": 550, "weight": 80000, "miles": 4200}]
for one used under the mileage limit in the prior period (agricultural and logging are true or false).
fed.hvut.credit figures each; their total is Part I line 5.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact
from .money import D

KEYS = {"vin", "weight", "first_used", "logging", "suspended", "agricultural", "expected_miles", "private_used"}
INCREASE_KEYS = {"vin", "month", "from_weight", "to_weight", "logging"}
CREDIT_KEYS = {"vin", "reason", "tax_paid", "weight", "first_used", "month", "miles", "logging", "agricultural"}
PERIOD = ["July", "August", "September", "October", "November", "December", "January", "February", "March", "April",
          "May", "June"]
CATEGORIES = "BCDEFGHIJKLMNOPQRSTU"


def _number(value: Any, what: str) -> Decimal:
    try:
        return D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def _eval_err(r) -> str:
    return "; ".join(map(str, r.abstained.values())) if r.abstained else f"missing {', '.join(sorted(r.missing))}"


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
    increases = case.get("weight_increases")
    credits = case.get("credits")
    if credits is not None:
        if not isinstance(credits, list) or not credits:
            raise ValueError("credits is a list of the vehicles a Form 2290 line 5 credit is claimed for")
        if "hvut_line5" in (case.get("facts") or {}):
            raise ValueError("hvut_line5 is figured from the case's credits; leave it out of the facts")
    if increases is not None:
        if not isinstance(increases, list) or not increases:
            raise ValueError("weight_increases is a list of the vehicles whose taxable gross weight increased")
        if "hvut_line3" in (case.get("facts") or {}):
            raise ValueError("hvut_line3 is figured from the case's weight_increases; leave it out of the facts")
    if vehicles is None and (increases or credits):
        vehicles = []
    elif not isinstance(vehicles, list) or not vehicles:
        raise ValueError("vehicles is a list of the taxable highway motor vehicles reported on Form 2290")
    if vehicles and "hvut_line2" in (case.get("facts") or {}):
        raise ValueError("hvut_line2 is figured from the case's vehicles; leave it out of the facts")
    rows = []
    for i, v in enumerate(vehicles):
        if not isinstance(v, dict) or not v.get("vin"):
            raise ValueError(f"vehicle {i} needs its vin")
        where = f"vehicle {i} ({v['vin']})"
        unknown = set(v) - KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(KEYS)}")
        if "weight" not in v:
            raise ValueError(f"{where} needs its taxable gross weight (weight, in pounds)")
        weight = _number(v["weight"], f"{where} weight")
        if weight < 55000:
            raise ValueError(f"{where}: a vehicle under 55,000 pounds taxable gross weight is not reported on Form 2290")
        flags = {k: v.get(k, False) for k in ("logging", "suspended", "agricultural", "private_used")}
        for k, x in flags.items():
            if not isinstance(x, bool):
                raise ValueError(f"{where}: {k} is true or false")
        if flags["suspended"] and "expected_miles" not in v:
            raise ValueError(f"{where}: a suspended vehicle needs expected_miles (expected use on public highways)")
        cat = "W" if flags["suspended"] else category(weight)
        facts = {"hv_weight": Fact.of(weight), "hv_category": Fact.of(cat), "hv_first_used": Fact.of(v.get("first_used", "July")),
                 "hv_logging": Fact.of(flags["logging"]), "hv_suspended": Fact.of(flags["suspended"]),
                 "hv_agricultural": Fact.of(flags["agricultural"]), "hv_private_used": Fact.of(flags["private_used"])}
        if "expected_miles" in v:
            expected_miles = _number(v["expected_miles"], f"{where} expected_miles")
            if expected_miles < 0:
                raise ValueError(f"{where}: expected_miles cannot be negative")
            facts["hv_expected_miles"] = Fact.of(expected_miles)
        r = Evaluation(registry, year, facts).run(["hv_tax"], guards=False)
        if r.unresolved or r.abstained:
            raise ValueError(f"{where}: {_eval_err(r)}")
        rows.append({"vin": str(v["vin"]), "weight": weight, "category": cat, "first_used": v.get("first_used", "July"),
                     "logging": flags["logging"], "tax": r.values["hv_tax"]})
    facts = {"hvut_line2": sum((r["tax"] for r in rows), Decimal(0))} if rows or "hvut_line2" not in (case.get("facts") or {}) else {}
    increased = []
    for i, w in enumerate(increases or []):
        if not isinstance(w, dict) or not w.get("vin"):
            raise ValueError(f"weight increase {i} needs its vin")
        where = f"weight increase {i} ({w['vin']})"
        unknown = set(w) - INCREASE_KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(INCREASE_KEYS)}")
        for k in ("month", "from_weight", "to_weight"):
            if k not in w:
                raise ValueError(f"{where} needs {k}")
        logging = w.get("logging", False)
        if not isinstance(logging, bool):
            raise ValueError(f"{where}: logging is true or false")
        from_w = _number(w["from_weight"], f"{where} from_weight")
        to_w = _number(w["to_weight"], f"{where} to_weight")
        if from_w < 55000 or to_w < 55000:
            raise ValueError(f"{where}: a vehicle under 55,000 pounds taxable gross weight is not reported on Form 2290")
        old, new = category(from_w), category(to_w)
        r = Evaluation(registry, year, {"hvw_month": Fact.of(w["month"]), "hvw_old_category": Fact.of(old),
                                        "hvw_new_category": Fact.of(new), "hvw_logging": Fact.of(logging)}
                       ).run(["hvw_additional_tax"], guards=False)
        if r.unresolved or r.abstained:
            raise ValueError(f"{where}: {_eval_err(r)}")
        increased.append({"vin": str(w["vin"]), "month": w["month"], "from": old, "to": new,
                          "tax": r.values["hvw_additional_tax"]})
    if increased:
        facts["hvut_line3"] = sum((r["tax"] for r in increased), Decimal(0))
    credited = [_credit(i, c, year, registry) for i, c in enumerate(credits or [])]
    if credited:
        facts["hvut_line5"] = sum((r["credit"] for r in credited), Decimal(0))
    return {"facts": facts, "rows": rows, "increases": increased, "credits": credited,
            "authorities": [f"f2290-{year}", f"i2290-{year}"]}


def _credit(i: int, c, year: int, registry) -> dict:
    """One line 5 credit (fed.hvut.credit)."""
    if not isinstance(c, dict) or not c.get("vin"):
        raise ValueError(f"credit {i} needs its vin")
    where = f"credit {i} ({c['vin']})"
    unknown = set(c) - CREDIT_KEYS
    if unknown:
        raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(CREDIT_KEYS)}")
    reason = c.get("reason")
    if reason not in ("sold", "destroyed", "stolen", "low_mileage"):
        raise ValueError(f"{where}: reason is sold, destroyed, stolen or low_mileage")
    for k in ("tax_paid", "weight") + (("miles",) if reason == "low_mileage" else ("month",)):
        if k not in c:
            raise ValueError(f"{where} needs {k}")
    flags = {k: c.get(k, False) for k in ("logging", "agricultural")}
    for k, x in flags.items():
        if not isinstance(x, bool):
            raise ValueError(f"{where}: {k} is true or false")
    weight = _number(c["weight"], f"{where} weight")
    if weight < 55000:
        raise ValueError(f"{where}: a vehicle under 55,000 pounds taxable gross weight is not reported on Form 2290")
    tax_paid = _number(c["tax_paid"], f"{where} tax_paid")
    if tax_paid < 0:
        raise ValueError(f"{where}: tax_paid cannot be negative")
    facts = {"hvc_reason": Fact.of(reason), "hvc_tax_paid": Fact.of(tax_paid),
             "hvc_category": Fact.of(category(weight)),
             "hvc_logging": Fact.of(flags["logging"]), "hvc_agricultural": Fact.of(flags["agricultural"])}
    if reason == "low_mileage":
        bad = {"month", "first_used"} & set(c)
        if bad:
            raise ValueError(f"{where}: {sorted(bad)} are for sold, destroyed or stolen credits, not low_mileage")
        miles = _number(c["miles"], f"{where} miles")
        if miles < 0:
            raise ValueError(f"{where}: miles cannot be negative")
        facts["hvc_miles"] = Fact.of(miles)
    else:
        if "miles" in c:
            raise ValueError(f"{where}: miles is for low_mileage credits, not {reason}")
        first, month = c.get("first_used", "July"), c["month"]
        if first not in PERIOD or month not in PERIOD:
            raise ValueError(f"{where}: first_used and month are months of the period (July to June)")
        if month == "June":
            raise ValueError(f"{where}: the credit is for a vehicle sold, destroyed or stolen before June 1")
        months = PERIOD.index(month) - PERIOD.index(first) + 1
        if months < 1:
            raise ValueError(f"{where}: month ({month}) comes before first_used ({first}) in the period")
        facts["hvc_months_used"] = Fact.of(str(months))
    r = Evaluation(registry, year, facts).run(["hvc_credit"], guards=False)
    if r.unresolved or r.abstained:
        raise ValueError(f"{where}: {_eval_err(r)}")
    return {"vin": str(c["vin"]), "reason": reason, "credit": r.values["hvc_credit"]}
