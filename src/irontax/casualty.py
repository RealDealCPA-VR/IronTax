"""Form 4684 Sections A and B from a list of casualty and theft events.

An individual case may list each event (one Form 4684 through line 12 each):

    {"tax_year": 2025, "facts": {...},
     "casualties": [{"event": "Hurricane damage to home", "declared_disaster": true, "long_term": true,
                     "properties": [{"description": "Home", "basis": 300000, "insurance": 40000,
                                     "fmv_before": 450000, "fmv_after": 380000}]}]}

declared_disaster says whether the loss is attributable to a federally declared disaster (for 2026, a federally
declared or state-declared disaster). Each property gives basis (line 2), insurance (line 3) and, unless insurance is
more than basis, fmv_before and fmv_after (lines 5-6). long_term (more than one year held) is needed when the gains on
line 13 are more than the losses on line 14: the net gain then goes to Schedule D, short-term on line 4 and long-term
on line 11; a personal-use property marked "collectible": true (held more than one year) adds its line 4 gain to
the 28% Rate Gain Worksheet line 3 then (collectibles_gain_other_forms; Instructions for Schedule D). Otherwise
fed.ind.form_4684 figures lines 15-18 for Schedule A. An event with "qualified_disaster": true
(a declared disaster the law makes a qualified disaster; the filer states it) takes the $500 reduction on line 11 when
its line 10 is more than the gains on line 4 of all events, and its line 12 counts toward line 15, the net qualified
disaster loss: no 10% of AGI reduction, on Schedule A line 16, and added to the standard deduction for a filer who
does not itemize (Instructions for Form 4684).

A property used in a trade or business, rental or royalty activity ("use": "business") or held for the production of
income ("use": "income_producing") goes on Section B instead: give its own long_term, destroyed (totally destroyed or
stolen: line 26 is the basis), and for business property net_investment_income (false when held in a nonpassive trade
or business: Form 8960 line 5b). Property used in performing services as an employee ("use": "employee") is shown
but its loss is not deducted or netted (no miscellaneous itemized deductions; Instructions for Form 4684, Section B);
a gain on it is refused. An event with "ponzi_scheme" (and long_term, no properties) figures Section C for a qualified
investor following Revenue Procedure 2009-20: {"qualified_investor": true, "initial_investment",
"subsequent_investments", "income_reported", "withdrawals", "third_party_recovery" (true or false), "actual_recovery",
"potential_recovery"}; line 51 is an income-producing loss on Section B line 28. Part II nets them: line 31 and 38a go to Form 4797 line 14 (2026: 15), line 39 to
Form 4797 line 3 and lines 32 and 38b to Schedule A as other itemized deductions. A gain on property with
depreciation held more than 1 year goes through Form 4797 Part III: give property_type ("1245" or "1250") and, for
section 1250 property, additional_depreciation (0 for straight-line MACRS real property); the recapture is ordinary
income and the rest of the gain is Form 4684 line 33 (Instructions for Form 4684, Line 33).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact

EVENT_KEYS = {"event", "declared_disaster", "long_term", "qualified_disaster", "properties", "ponzi_scheme"}
PONZI_KEYS = {"qualified_investor", "initial_investment", "subsequent_investments", "income_reported", "withdrawals",
              "third_party_recovery", "actual_recovery", "potential_recovery"}
PROPERTY_KEYS = {"description", "basis", "insurance", "fmv_before", "fmv_after"}
BUSINESS_KEYS = PROPERTY_KEYS | {"use", "long_term", "destroyed", "depreciation", "net_investment_income",
                                 "property_type", "additional_depreciation"}
USES = ("personal", "business", "income_producing", "employee")
FIGURED = {"f4684_line13", "f4684_line14", "f4684_qualified_line12"}


def _d(value: Any, what: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError(f"{what} must be a number, not {value!r}")
    try:
        d = Decimal(str(value))
    except Exception:
        raise ValueError(f"{what} must be a number, not {value!r}") from None
    if d < 0:
        raise ValueError(f"{what} is not negative")
    return d


def _run(registry, year, facts, targets, where):
    r = Evaluation(registry, year, {k: Fact.of(v) for k, v in facts.items()}).run(targets, guards=False)
    if r.unresolved or r.abstained:
        raise ValueError(f"{where}: {'; '.join(map(str, r.abstained.values())) if r.abstained else r.missing}")
    return r.values


def prepare(case: dict, year: int, registry) -> dict:
    """Lines 2-14 from the case's events; the net gain by holding period when gains exceed losses."""
    events = case.get("casualties")
    if not isinstance(events, list) or not events:
        raise ValueError("casualties is a list of casualty or theft events of personal-use property")
    given = case.get("facts") or {}
    clash = (FIGURED | {"casualty_theft_losses", "has_business_casualty_or_theft"}) & set(given)
    if clash:
        raise ValueError(f"{sorted(clash)} are figured from the case's casualties; leave them out of the facts")
    rows, business = [], []
    for i, e in enumerate(events):
        if not isinstance(e, dict) or not e.get("event"):
            raise ValueError(f"casualty {i} needs an event (what happened)")
        where = f"casualty {i} ({e['event']})"
        unknown = set(e) - EVENT_KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}")
        if "ponzi_scheme" in e:
            business.append(_section_c(registry, year, e, where))
            continue
        if not isinstance(e.get("qualified_disaster", False), bool):
            raise ValueError(f"{where}: qualified_disaster is true or false")
        if e.get("qualified_disaster") and e.get("declared_disaster") is not True:
            raise ValueError(f"{where}: a qualified disaster loss is attributable to a federally declared disaster; "
                             "give declared_disaster true")
        if not isinstance(e.get("declared_disaster"), bool):
            raise ValueError(f"{where}: declared_disaster is true or false (attributable to a federally declared"
                             f"{' or state-declared' if year >= 2026 else ''} disaster)")
        props = e.get("properties")
        if not isinstance(props, list) or not props:
            raise ValueError(f"{where} needs its properties")
        lines = []
        for j, p in enumerate(props):
            pw = f"{where} property {j}"
            if isinstance(p, dict) and p.get("use", "personal") not in USES:
                raise ValueError(f"{pw}: use is one of {list(USES)}")
            if isinstance(p, dict) and p.get("use", "personal") != "personal":
                business.append(_section_b(registry, year, e, p, pw, j))
                continue
            if not isinstance(p, dict) or set(p) - PROPERTY_KEYS - {"use", "collectible"}:
                raise ValueError(f"{pw}: keys are {sorted(PROPERTY_KEYS | {'use', 'collectible'})} (business keys only "
                                 "with a business use)")
            if not isinstance(p.get("collectible", False), bool):
                raise ValueError(f"{pw}: collectible is true or false")
            if p.get("collectible") and e.get("long_term") is not True:
                raise ValueError(f"{pw}: a collectible held one year or less has no collectibles (28% rate) gain; "
                                 "leave collectible out")
            if "basis" not in p:
                raise ValueError(f"{pw} needs its basis (line 2)")
            facts = {f"cl_{k}": _d(p[k], f"{pw} {k}") for k in ("basis", "insurance", "fmv_before", "fmv_after") if k in p}
            if facts.get("cl_insurance", Decimal(0)) <= facts["cl_basis"] and not {"cl_fmv_before", "cl_fmv_after"} <= set(facts):
                raise ValueError(f"{pw} needs fmv_before and fmv_after (lines 5-6)")
            facts.setdefault("cl_fmv_before", Decimal(0))
            facts.setdefault("cl_fmv_after", Decimal(0))
            v = _run(registry, year, facts, ["cl_line4", "cl_line9"], pw)
            lines.append({"description": str(p.get("description", f"Property {chr(65 + j)}")), **{k[3:]: x for k, x in facts.items()},
                          "line4": v["cl_line4"], "line9": v["cl_line9"], "collectible": bool(p.get("collectible"))})
        if not lines:
            continue
        line10 = sum((x["line9"] for x in lines), Decimal(0))
        rows.append({"event": str(e["event"]), "declared_disaster": e["declared_disaster"], "long_term": e.get("long_term"),
                     "qualified_disaster": bool(e.get("qualified_disaster")), "where": where,
                     "properties": lines, "line4": sum((x["line4"] for x in lines), Decimal(0)), "line10": line10})
    gains_all = sum((r["line4"] for r in rows), Decimal(0))
    for r in rows:   # line 11 compares line 10 with the gains on line 4 of all Forms 4684
        v = _run(registry, year, {"cl_line10": r["line10"], "cl_qualified_disaster": r["qualified_disaster"],
                                  "cl_gains_all": gains_all}, ["cl_line11", "cl_line12"], r.pop("where"))
        r["line11"], r["line12"] = v["cl_line11"], v["cl_line12"]
        r["qualified_disaster"] = r["qualified_disaster"] and r["line10"] > gains_all
    if not rows:
        return _with_section_b(registry, year, {"facts": {}, "schedule_d": {}, "rows": [], "summary": {},
                                                "authorities": []}, business, given)
    line13 = sum((r["line4"] for r in rows), Decimal(0))
    ws1 = sum((r["line12"] for r in rows if not r["declared_disaster"]), Decimal(0))
    ws2 = sum((r["line12"] for r in rows if r["declared_disaster"]), Decimal(0))
    line14 = _run(registry, year, {"cl_ws_line1": ws1, "cl_ws_line2": ws2, "cl_line13": line13}, ["cl_line14"],
                  "Form 4684 Worksheet 1-1")["cl_line14"]
    facts = {"f4684_line13": line13, "f4684_line14": line14,
             "f4684_qualified_line12": sum((r["line12"] for r in rows if r["qualified_disaster"]), Decimal(0))}
    by_term = {}
    if line13 > line14:
        for r in rows:
            if (r["line4"] or r["line12"]) and not isinstance(r["long_term"], bool):
                raise ValueError(f"casualty {r['event']}: the casualty gains are more than the losses, so the net gain goes "
                                 "to Schedule D by holding period: give long_term (held more than one year) true or false")
        for term, line in ((False, "schedule_d_line4"), (True, "schedule_d_line11")):
            net = sum((r["line4"] - r["line12"] for r in rows if r["long_term"] is term), Decimal(0))
            if net:
                by_term[line] = net
        collectibles = sum((x["line4"] for r in rows if r["long_term"] is True for x in r["properties"]
                            if x["collectible"]), Decimal(0))
        if collectibles:   # 28% Rate Gain Worksheet line 3: Form 4684 line 4, only with a net gain
            by_term["collectibles_gain_other_forms"] = collectibles
        if by_term and given.keys() & {"capital_gain_or_loss", "net_long_term_capital_gain"}:
            raise ValueError("a net casualty gain goes on Schedule D: give the Schedule D lines instead of capital_gain_or_loss")
    return _with_section_b(registry, year, {
        "facts": facts, "schedule_d": by_term, "rows": rows,
        "summary": {"line13": line13, "line14": line14, "worksheet_1_1": {"line1": ws1, "line2": ws2}},
        "authorities": [f"f4684-{year}", f"i4684-{year}"] +
                       ([f"i4684-{year}-qualified"] if facts["f4684_qualified_line12"] else []) +
                       ([f"i1040sd-{year}-28-4684"] if by_term.get("collectibles_gain_other_forms") else [])},
        business, given)


def _section_c(registry, year, e, where) -> dict:
    """Section C lines 40-51; line 51 joins Section B as an income-producing theft loss (line 28)."""
    z = e["ponzi_scheme"]
    if set(e) - {"event", "long_term", "ponzi_scheme"}:
        raise ValueError(f"{where}: a Ponzi-type scheme event takes only event, long_term and ponzi_scheme")
    if not isinstance(z, dict) or set(z) - PONZI_KEYS:
        raise ValueError(f"{where}: ponzi_scheme keys are {sorted(PONZI_KEYS)}")
    if z.get("qualified_investor") is not True:
        raise ValueError(f"{where}: Section C is for a qualified investor following Revenue Procedure 2009-20; "
                         "otherwise list the theft as a property under Section B")
    if not isinstance(z.get("third_party_recovery"), bool):
        raise ValueError(f"{where}: give third_party_recovery true or false (line 46: 75% or 95%)")
    if not isinstance(e.get("long_term"), bool):
        raise ValueError(f"{where}: give long_term (held more than one year) true or false: Section B lines 29 and 34")
    facts = {f"pz_{k}": _d(z.get(k, 0), f"{where} {k}") for k in PONZI_KEYS - {"qualified_investor", "third_party_recovery"}}
    facts["pz_third_party_recovery"] = z["third_party_recovery"]
    names = ["f4684_line43", "f4684_line45", "f4684_line47", "f4684_line50", "f4684_line51"]
    v = _run(registry, year, facts, names, f"{where} Section C")
    return {"event": str(e["event"]), "description": "Ponzi-type investment scheme (Section C)", "use": "income_producing",
            "long_term": e["long_term"], "net_investment_income": True, "line22": Decimal(0),
            "line27": v["f4684_line51"], "section_c": {n[6:]: v[n] for n in names}}


def _section_b(registry, year, e, p, pw, j) -> dict:
    """Section B Part I lines 20-27 for one business or income-producing property."""
    if set(p) - BUSINESS_KEYS:
        raise ValueError(f"{pw}: unknown keys {sorted(set(p) - BUSINESS_KEYS)}")
    if "basis" not in p:
        raise ValueError(f"{pw} needs its basis (line 20)")
    term = p.get("long_term", e.get("long_term"))
    if not isinstance(term, bool):
        raise ValueError(f"{pw}: give long_term (held more than one year) true or false: Section B lines 29 and 34")
    nii = True if p["use"] in ("income_producing", "employee") else p.get("net_investment_income")
    if not isinstance(nii, bool):
        raise ValueError(f"{pw}: give net_investment_income true (passive) or false (held in a nonpassive trade or "
                         "business; Form 8960 line 5b)")
    destroyed = p.get("destroyed", False)
    if not isinstance(destroyed, bool):
        raise ValueError(f"{pw}: destroyed is true or false")
    facts = {f"cb_{k}": _d(p[k], f"{pw} {k}") for k in ("basis", "insurance", "fmv_before", "fmv_after") if k in p}
    gain = facts.get("cb_insurance", Decimal(0)) > facts["cb_basis"]
    if not gain and not destroyed and not {"cb_fmv_before", "cb_fmv_after"} <= set(facts):
        raise ValueError(f"{pw} needs fmv_before and fmv_after (lines 23-24), or destroyed true")
    dep = _d(p.get("depreciation", 0), f"{pw} depreciation")
    facts["cb_destroyed"] = destroyed
    v = _run(registry, year, facts, ["cb_line22", "cb_line27"], pw)
    row = {"event": str(e["event"]), "description": str(p.get("description", f"Property {chr(65 + j)}")),
           "use": p["use"], "long_term": term, "net_investment_income": nii,
           **{k[3:]: x for k, x in facts.items()}, "line22": v["cb_line22"], "line27": v["cb_line27"]}
    if p["use"] == "employee":
        if v["cb_line22"] > 0:
            raise ValueError(f"{pw}: a casualty gain on property used as an employee is not figured (TODO 13.15)")
        row["deductible"] = False   # not deducted or applied in the netting process to offset gains
        return row
    if v["cb_line22"] > 0 and dep > 0 and term:   # Form 4797 Part III, then line 33 instead of line 34
        from . import form4797
        kind = p.get("property_type")
        if kind not in ("1245", "1250"):
            raise ValueError(f"{pw}: a gain on depreciated property goes through Form 4797 Part III: give "
                             "property_type 1245 or 1250")
        additional = Decimal(0)
        if kind == "1250":
            if "additional_depreciation" not in p:
                raise ValueError(f"{pw}: give additional_depreciation (the depreciation over straight line; 0 for "
                                 "straight-line MACRS real property)")
            additional = _d(p["additional_depreciation"], f"{pw} additional_depreciation")
            if additional > dep:
                raise ValueError(f"{pw}: additional_depreciation is more than the depreciation")
        recapture, unrecaptured = form4797.part3_split(kind, v["cb_line22"], dep, additional)
        row.update(depreciation=dep, property_type=kind, recapture=recapture, unrecaptured_1250=unrecaptured,
                   line33=v["cb_line22"] - recapture)
    return row


def _with_section_b(registry, year, out: dict, business: list, given: dict) -> dict:
    """Section B Part II, and the Form 4797, Schedule A and Form 8960 amounts it feeds."""
    out["form_4797"], out["section_b"] = {}, {}
    out["employee_property"] = [b for b in business if b["use"] == "employee"]
    business = [b for b in business if b["use"] != "employee"]
    if out["employee_property"]:
        out["authorities"] = _unique_list(out["authorities"] + [f"i4684-{year}-employee"])
    if not business:
        return out
    def total(term, use, col):
        return sum((b[col] for b in business if b["long_term"] is term and (use is None or b["use"] == use)), Decimal(0))
    facts = {"cb_st_business_loss": total(False, "business", "line27"), "cb_st_income_loss": total(False, "income_producing", "line27"),
             "cb_st_gain": total(False, None, "line22"), "cb_lt_business_loss": total(True, "business", "line27"),
             "cb_lt_income_loss": total(True, "income_producing", "line27"),
             "cb_lt_gain": sum((b.get("line33", b["line22"]) for b in business if b["long_term"]), Decimal(0))}
    names = ["f4684_line31", "f4684_line32", "f4684_line38a", "f4684_line38b", "f4684_line39"]
    v = _run(registry, year, facts, names, "Form 4684 Section B Part II")
    out["section_b"] = {"properties": business, **{n[6:]: v[n] for n in names}}
    out["form_4797"] = {"f4797_ordinary": v["f4684_line31"] + v["f4684_line38a"] +
                                          sum((b.get("recapture", Decimal(0)) for b in business), Decimal(0)),
                        "f4797_unrecaptured_1250_property": sum((b.get("unrecaptured_1250", Decimal(0)) for b in business),
                                                                Decimal(0)),
                        "f4797_section_1231": v["f4684_line39"],
                        "f8960_line5b": -sum((b["line22"] - b["line27"] for b in business if not b["net_investment_income"]), Decimal(0))}
    other = v["f4684_line32"] + v["f4684_line38b"]
    if other:
        out["other_itemized_deductions"] = other
    out["authorities"] = _unique_list(out["authorities"] + [f"f4684b-{year}"] +
                                      ([f"f4684c-{year}", f"i4684-{year}-ponzi"] if any("section_c" in b for b in business) else []))
    return out


def _unique_list(items: list) -> list:
    return list(dict.fromkeys(items))
