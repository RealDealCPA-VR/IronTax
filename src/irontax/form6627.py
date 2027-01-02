"""Form 6627 Parts II-VI from a Form 720 case's lists.

    {"tax_year": 2025, "return": "720",
     "chemicals": [{"line": 8, "tons": 120.5, "chemical": "Benzene"}],
     "imported_substances": [{"substance": "Cumene", "tons": 50, "chemicals": [{"line": 8, "conversion_factor": 0.65}]},
                             {"substance": "Acetone", "tons": 10, "irs_rate": 20.06},
                             {"substance": "Other", "entry_value": 12000}],
     "odcs": [{"odc": "CFC-12", "pounds": 500}],
     "odc_products": [{"product": "Air conditioner", "odc": "CFC-12", "count": 100, "pounds_each": 2.5},
                      {"product": "Foam", "odc": "CFC-11", "entry_value": 40000}],
     "odc_floor_stocks": [{"odc": "Halon-1301", "pounds": 60}]}

chemicals (Part II, IRS No. 54): line is the chemical's Part II line (1-42), tons the tons sold or used, chemical an
optional label. imported_substances (Part III, IRS No. 17): tons of each substance with the conversion factor of each
taxable chemical used to make it (by its Part II line), or without one the IRS-provided rate per ton for the substance
(stated: from IRS.gov/Form6627 or the instructions' Table of Taxable Imported Chemical Substances), or with neither
the appraised entry value (taxed at 10%). odcs (Part IV, IRS No. 98): pounds of each ozone-depleting chemical sold or used. odc_products (Part
V, IRS No. 19): imported products by the number of products and the ODC weight of each, or by entry value (the 1%
value method). odc_floor_stocks (Part VI, IRS No. 20): pounds of each ODC held on January 1. Part I (petroleum) takes
its barrels as facts (env_crude_received, env_crude_taxed_before, env_crude_used_before, env_imported_barrels).
"""
from __future__ import annotations

from decimal import Decimal

from .engine import Evaluation, Fact
from .money import D

LISTS = ("chemicals", "imported_substances", "odcs", "odc_products", "odc_floor_stocks")
FACT = {"chemicals": "ex_chemical_tax", "imported_substances": "ex_imported_substances_tax", "odcs": "ex_odc_tax", "odc_products": "ex_odc_products_tax",
        "odc_floor_stocks": "ex_odc_floor_tax"}
KEYS = {"chemicals": {"line", "tons", "chemical"}, "odcs": {"odc", "pounds"},
        "imported_substances": {"substance", "tons", "chemicals", "irs_rate", "entry_value"},
        "odc_products": {"product", "odc", "count", "pounds_each", "entry_value"}, "odc_floor_stocks": {"odc", "pounds"}}


def _number(value, what: str) -> Decimal:
    try:
        n = D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None
    if n < 0:
        raise ValueError(f"{what} cannot be negative")
    return n


def _run(registry, year, facts: dict, target: str, where: str):
    r = Evaluation(registry, year, {k: Fact.of(v) for k, v in facts.items()}).run([target], guards=False)
    if r.unresolved or r.abstained:
        detail = "; ".join(map(str, r.abstained.values())) if r.abstained else f"missing {', '.join(sorted(r.missing))}"
        raise ValueError(f"{where}: {detail}")
    return r.values[target]


def _entry(kind: str, i: int, e) -> str:
    if not isinstance(e, dict):
        raise ValueError(f"{kind} {i} must be an object")
    label = e.get("chemical") or e.get("substance") or e.get("product") or e.get("odc")
    where = f"{kind} {i}" + (f" ({label})" if label else "")
    unknown = set(e) - KEYS[kind]
    if unknown:
        raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(KEYS[kind])}")
    return where


def _substance(e: dict, where: str, year: int, registry) -> dict:
    """One Part III substance: a column (f) amount per taxable chemical, or one by IRS rate or entry value."""
    methods = [k for k in ("chemicals", "irs_rate", "entry_value") if k in e]
    if len(methods) != 1:
        raise ValueError(f"{where}: give one of chemicals (each taxable chemical's Part II line and conversion factor), "
                         "irs_rate (the IRS-provided rate per ton) or entry_value (the appraised entry value, taxed at 10%)")
    method = methods[0]
    if method == "entry_value":
        if "tons" in e:
            raise ValueError(f"{where}: the entry value method figures the tax on the value, not the tons")
        facts = {"imps_method": "entry_value", "imps_entry_value": _number(e["entry_value"], f"{where} entry_value")}
        return {"substance": str(e.get("substance", "")), "method": method, "rate_stated": False,
                "tax": _run(registry, year, facts, "imps_tax", where)}
    if "tons" not in e:
        raise ValueError(f"{where} needs tons")
    tons = _number(e["tons"], f"{where} tons")
    if method == "irs_rate":
        facts = {"imps_method": "irs_rate", "imps_tons": tons, "imps_rate": _number(e["irs_rate"], f"{where} irs_rate")}
        return {"substance": str(e.get("substance", "")), "method": method, "rate_stated": True,
                "tax": _run(registry, year, facts, "imps_tax", where)}
    used = e["chemicals"]
    if not isinstance(used, list) or not used:
        raise ValueError(f"{where}: chemicals is a non-empty list of the taxable chemicals used to make the substance")
    table = registry.rules["fed.excise.chemical"].params["chem_table"].by_year.get(year)
    if table is None:
        raise ValueError(f"Form 6627 chemical table is not supported for {year}")
    tax, lines = Decimal(0), []
    for j, c in enumerate(used):
        at = f"{where} chemicals {j}"
        if not isinstance(c, dict) or set(c) - {"line", "conversion_factor"}:
            raise ValueError(f"{at}: an object with line (the chemical's Part II line) and conversion_factor")
        line = c.get("line")
        if isinstance(line, bool) or not isinstance(line, int) or str(line) not in table:
            raise ValueError(f"{at}: line is the taxable chemical's Form 6627 Part II line, 1 to 42")
        if "conversion_factor" not in c:
            raise ValueError(f"{at} needs conversion_factor")
        factor = _number(c["conversion_factor"], f"{at} conversion_factor")
        if factor <= 0:
            raise ValueError(f"{at}: conversion_factor must be greater than zero")
        facts = {"imps_method": "conversion_factor", "imps_tons": tons, "imps_factor": factor,
                 "imps_rate": Decimal(str(table[str(line)]["rate"]))}
        tax += _run(registry, year, facts, "imps_tax", at)
        lines.append(line)
    return {"substance": str(e.get("substance", "")), "method": method, "rate_stated": False, "lines": lines,
            "tax": tax}


def prepare(case: dict, year: int, registry) -> dict:
    """Form 720 IRS Nos. 54, 98, 19 and 20 from the case's Form 6627 lists, with a row per entry."""
    facts, rows = {}, {}
    for kind in LISTS:
        entries = case.get(kind)
        if entries is None:
            continue
        if not isinstance(entries, list) or not entries:
            raise ValueError(f"{kind} is a non-empty list (Form 6627)")
        if FACT[kind] in (case.get("facts") or {}):
            raise ValueError(f"{FACT[kind]} is figured from the case's {kind}; leave it out of the facts")
        rows[kind] = []
        for i, e in enumerate(entries):
            where = _entry(kind, i, e)
            if kind == "chemicals":
                line = e.get("line")
                if isinstance(line, bool) or not isinstance(line, int) or not 1 <= line <= 42:
                    raise ValueError(f"{where}: line is the chemical's Form 6627 Part II line, 1 to 42")
                if "tons" not in e:
                    raise ValueError(f"{where} needs tons")
                tons = _number(e["tons"], f"{where} tons")
                tax = _run(registry, year, {"chem_line": str(line), "chem_tons": tons}, "chem_tax", where)
                rows[kind].append({"line": line, "chemical": str(e.get("chemical", "")), "tons": tons, "tax": tax})
                continue
            if kind == "imported_substances":
                rows[kind].append(_substance(e, where, year, registry))
                continue
            if "odc" not in e:
                raise ValueError(f"{where} needs odc (the ozone-depleting chemical, e.g. CFC-12)")
            if kind == "odc_products":
                value = "entry_value" in e
                if value == ("count" in e or "pounds_each" in e):
                    raise ValueError(f"{where}: give count and pounds_each (the ODC weight of each product), or "
                                     f"entry_value for the value method")
                if not value and not ("count" in e and "pounds_each" in e):
                    raise ValueError(f"{where} needs count and pounds_each")
                f = {"odcp_name": e["odc"], "odcp_value_method": value}
                f.update({"odcp_entry_value": _number(e["entry_value"], f"{where} entry_value")} if value else
                         {"odcp_count": _number(e["count"], f"{where} count"),
                          "odcp_weight": _number(e["pounds_each"], f"{where} pounds_each")})
                tax = _run(registry, year, f, "odcp_tax", where)
                rows[kind].append({"product": str(e.get("product", "")), "odc": e["odc"], "tax": tax})
                continue
            if "pounds" not in e:
                raise ValueError(f"{where} needs pounds")
            pounds = _number(e["pounds"], f"{where} pounds")
            prefix = "odc" if kind == "odcs" else "odcf"
            tax = _run(registry, year, {f"{prefix}_name": e["odc"], f"{prefix}_pounds": pounds}, f"{prefix}_tax", where)
            rows[kind].append({"odc": e["odc"], "pounds": pounds, "tax": tax})
        total = sum((r["tax"] for r in rows[kind]), Decimal(0))
        if kind == "odc_floor_stocks":
            by = {"odcf_halon_pounds": Decimal(0), "odcf_mc_pounds": Decimal(0), "odcf_other_pounds": Decimal(0)}
            for r in rows[kind]:
                key = ("odcf_halon_pounds" if r["odc"].startswith("Halon") else
                       "odcf_mc_pounds" if r["odc"] == "Methyl chloroform" else "odcf_other_pounds")
                by[key] += r["pounds"]
            total = _run(registry, year, {"odcf_tax_total": total, **by}, "odcf_line4", "odc_floor_stocks")
        facts[FACT[kind]] = total
    if not facts:
        raise ValueError(f"a Form 6627 case lists at least one of {', '.join(LISTS)}")
    stated = [r["substance"] or f"imported_substances {i}" for i, r in enumerate(rows.get("imported_substances", []))
              if r["rate_stated"]]
    note = f" (IRS-provided rate per ton as stated for {', '.join(stated)})" if stated else ""
    return {"facts": facts, "rows": rows, "note": note,
            "authorities": [f"f6627-{year}"] + ([f"i6627-{year}"] if set(rows) - {"chemicals"} else [])}
