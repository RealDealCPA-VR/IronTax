"""Multiyear simulation: consecutive returns, each year's case taking the state the year before leaves it.

A multiyear case is {"years": [case, case, ...]}: one case per consecutive tax year, all for the same return. Each
year is resolved and rolled forward (irontax.carryforward); the next year's case then gets the carryovers as facts,
each K-1's carry keys (ending basis and suspended losses), the assets still being depreciated (with their first-year
convention and special allowance rate) and the installment sales still due (with their prior payments).

A later year may add to the state but never silently replace it: stating a carried fact or K-1 key, leaving out a
K-1 or installment sale that carries, or listing a carried asset again (other than to give its disposition) is
refused by name. A carryover the year before could not figure must be stated in the next year's facts.
"""
from __future__ import annotations

import copy
from typing import Any

from . import carryforward
from .knowledge import KnowledgeBase, load_knowledge
from .money import to_jsonable

K1_KEYS = {"partnership_k1s": "partnership", "s_corporation_k1s": "corporation"}
RENTAL_CARRY_KEYS = ("prior_unallowed", "prior_unallowed_qbi", "prior_operating_carryover",
                     "prior_depreciation_carryover", "prior_at_risk")


def _merge(carry: dict, nxt: dict, not_figured: list[dict], prev_year: int) -> tuple[dict, list[str]]:
    """Next year's case with this year's state added; the list says what was carried in."""
    year = int(nxt["tax_year"])
    facts = dict(nxt.get("facts") or {})
    notes = []
    for name, value in carry["facts"].items():
        if name in facts:
            raise ValueError(f"{year}: {name} carries from {prev_year} ({value}); leave it out of the {year} facts")
        facts[name] = value
        notes.append(f"{name} {value}")
    given_rentals = [dict(r) for r in (nxt.get("rentals") or [])]
    rentals_by_desc: dict[Any, list[dict]] = {}
    for r in given_rentals:
        rentals_by_desc.setdefault(r.get("description"), []).append(r)
    for n in not_figured:
        needs = f" (it needs {', '.join(n['needs'])})" if n["needs"] else (f" ({n['reason']})" if n.get("reason") else "")
        if "rental" in n:
            rname = n["rental"]
            rmatch = rentals_by_desc.get(rname, [])
            if len(rmatch) != 1 or n["into"] not in rmatch[0]:
                raise ValueError(f"{year}: {prev_year} could not figure {n['carryover']}{needs}; state {n['into']} "
                                 f"on rental {rname!r} in {year}")
        elif n["into"] not in facts:
            raise ValueError(f"{year}: {prev_year} could not figure {n['carryover']}{needs}; state {n['into']} in the "
                             f"{year} facts")
    out = dict(nxt, facts=facts)
    for key, name_key in K1_KEYS.items():
        carried = carry.get(key, [])
        given = [dict(k1) for k1 in (nxt.get(key) or [])]
        by_name = {}
        for k1 in given:
            by_name.setdefault(k1.get(name_key), []).append(k1)
        for c in carried:
            name = c[name_key]
            match = by_name.get(name, [])
            if len(match) != 1:
                raise ValueError(f"{year}: the {prev_year} K-1 from {name} carries its basis and suspended losses; "
                                 f"give exactly one {year} K-1 with {name_key} {name!r}"
                                 + (" (a disposition of the interest is not supported, TODO 13.16)" if not match else ""))
            k1 = match[0]
            for k, v in c.items():
                if k == name_key:
                    continue
                if k in k1:
                    raise ValueError(f"{year}: K-1 {name}: {k} carries from {prev_year}; leave it out")
                k1[k] = v
            notes.append(f"K-1 {name}: " + ", ".join(k for k in c if k != name_key))
        if given:
            out[key] = given
    for c in carry.get("rentals", []):
        carry_fields = {k: v for k, v in c.items() if k in RENTAL_CARRY_KEYS}
        if not carry_fields:
            continue
        desc = c["description"]
        match = rentals_by_desc.get(desc, [])
        if len(match) != 1:
            raise ValueError(f"{year}: the {prev_year} rental {desc!r} carries {', '.join(carry_fields)}; "
                             f"give exactly one {year} rental with description {desc!r}")
        rental = match[0]
        for k, v in carry_fields.items():
            if k in rental:
                raise ValueError(f"{year}: rental {desc!r}: {k} carries from {prev_year}; leave it out")
            rental[k] = v
        for k, v in c.items():
            if k not in RENTAL_CARRY_KEYS:
                rental.setdefault(k, v)
        notes.append(f"rental {desc}: " + ", ".join(f"{k} {v}" for k, v in carry_fields.items()))
    if given_rentals:
        out["rentals"] = given_rentals
    assets = [dict(a) for a in carry.get("assets", [])]
    keyed = {(a.get("description"), str(a.get("placed_in_service"))): a for a in assets}
    for a in nxt.get("assets") or []:
        key = (a.get("description"), str(a.get("placed_in_service")))
        if key in keyed:
            extra = set(a) - {"description", "placed_in_service", "disposed"}
            if extra or "disposed" not in a:
                raise ValueError(f"{year}: asset {key[0]!r} carries from {prev_year}; list it again only to give its "
                                 f"disposition (description, placed_in_service and disposed), not {sorted(extra) or 'nothing'}")
            keyed[key]["disposed"] = a["disposed"]
        else:
            assets.append(dict(a))
    if assets:
        out["assets"] = assets
        notes += [f"asset {a.get('description', '')}" for a in carry.get("assets", [])]
    sales = [dict(s) for s in carry.get("installment_sales", [])]
    given = {s.get("description"): s for s in nxt.get("installment_sales") or []}
    for s in sales:
        g = given.pop(s.get("description"), None)
        if g is None or set(g) - {"description", "payments"}:
            raise ValueError(f"{year}: installment sale {s.get('description')!r} carries from {prev_year}; give it "
                             f"with only description and payments (principal received in {year}, 0 if none)")
        s["payments"] = g.get("payments", 0)
        notes.append(f"installment sale {s.get('description')} (prior payments {s['prior_payments']})")
    sales += [dict(s) for s in given.values()]
    if sales:
        out["installment_sales"] = sales
    return out, notes


def simulate_years(case: dict, kb: KnowledgeBase | None = None) -> dict[str, Any]:
    """Run each year in order. Returns {"years": [{"tax_year", "case", "carried_in", "carried_out", "finished",
    "not_figured", "review", "work_product"}]}."""
    kb = kb or load_knowledge()
    years = case.get("years")
    if not isinstance(years, list) or len(years) < 2:
        raise ValueError("a multiyear case gives years: a list of at least two consecutive year cases")
    return_type = str(years[0].get("return", "1040"))
    out, carry, not_figured, prev = [], None, [], None
    for yc in years:
        yc = copy.deepcopy(yc)
        if str(yc.get("return", "1040")) != return_type:
            raise ValueError("every year of a multiyear case must be the same return")
        year = int(yc["tax_year"])
        if prev is not None and year != prev + 1:
            raise ValueError(f"the years must be consecutive: {year} follows {prev}")
        notes: list[str] = []
        if carry is not None:
            yc, notes = _merge(carry, yc, not_figured, prev)
        r = carryforward.roll_forward(yc, kb)
        out.append({"tax_year": year, "case": yc, "carried_in": notes, "carried_out": r["carried"],
                    "finished": r["finished"], "not_figured": r["not_figured"], "review": r["review"],
                    "work_product": r["work_product"]})
        carry, not_figured, prev = r["next_year"], r["not_figured"], year
    return {"years": out}


def to_dict(result: dict) -> dict:
    return {"years": [{**to_jsonable({k: v for k, v in y.items() if k != "work_product"}),
                       "work_product": y["work_product"].to_dict()} for y in result["years"]]}


def render_markdown(result: dict) -> str:
    parts = []
    for y in result["years"]:
        head = f"# {y['tax_year']}\n\n"
        if y["carried_in"]:
            head += "**Carried in from the year before:** " + "; ".join(y["carried_in"]) + "\n\n"
        parts.append(head + y["work_product"].to_markdown())
    return "\n\n---\n\n".join(parts)
