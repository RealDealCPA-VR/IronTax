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
a gain on it is a gain like any other (line 22 to line 29 or 34, column (c), gains includible in income). An event with "ponzi_scheme" (and long_term, no properties) figures Section C for a qualified
investor following Revenue Procedure 2009-20: {"qualified_investor": true, "initial_investment",
"subsequent_investments", "income_reported", "withdrawals", "third_party_recovery" (true or false), "actual_recovery",
"potential_recovery"}; line 51 is an income-producing loss on Section B line 28. Part II nets them: line 31 and 38a go to Form 4797 line 14 (2026: 15), line 39 to
Form 4797 line 3 and lines 32 and 38b to Schedule A as other itemized deductions. A gain on property with
depreciation held more than 1 year goes through Form 4797 Part III: give property_type ("1245" or "1250") and, for
section 1250 property, additional_depreciation (0 for straight-line MACRS real property); the recapture is ordinary
income and the rest of the gain is Form 4684 line 33 (Instructions for Form 4684, Line 33).

A property with a gain may give replacement_cost to postpone the gain (section 1033; Pub. 547): the cost of property
similar or related in service or use bought within the replacement period. Only the gain up to the unspent part of
the reimbursement is reported (a postponed gain is not reported on Form 4684 or Schedule D), and the replacement
property's basis is its cost less the postponed gain. On Section B, section 1245 property reports at least its
recapture, limited to that gain plus replacement_other_fmv (the FMV of replacement property that is not section 1245
property). Replacement property bought from a related person (replacement_from_related_person: true) postpones nothing
when the realized gain on all of the year's involuntary conversions with a gain (these casualties and thefts and the
condemnations in property_sales) is more than $100,000, unless the related person bought it from an unrelated person
within the replacement period (related_acquired_from_unrelated: true) (section 1033(i); Pub. 547). Section 1250
property with depreciation takes the section 1250(d)(4) limit (see irontax.form4797): replacement_other_fmv is then the
part of replacement_cost spent on property that is not section 1250 property, and replacement_stock_fmv the FMV of
stock bought to acquire control of a corporation, part of it.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact
from .money import D

EVENT_KEYS = {"event", "declared_disaster", "long_term", "qualified_disaster", "properties", "ponzi_scheme"}
PONZI_KEYS = {"qualified_investor", "initial_investment", "subsequent_investments", "income_reported", "withdrawals",
              "third_party_recovery", "actual_recovery", "potential_recovery"}
PROPERTY_KEYS = {"description", "basis", "insurance", "fmv_before", "fmv_after", "replacement_cost",
                 "replacement_from_related_person", "related_acquired_from_unrelated"}
BUSINESS_KEYS = PROPERTY_KEYS | {"use", "long_term", "destroyed", "depreciation", "net_investment_income",
                                 "property_type", "additional_depreciation", "replacement_other_fmv",
                                 "replacement_stock_fmv"}
USES = ("personal", "business", "income_producing", "employee")
FIGURED = {"f4684_line13", "f4684_line14", "f4684_qualified_line12"}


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
        raise ValueError(f"{what} is not negative")
    return d


def _prop_label(j: int) -> str:
    return f"Property {chr(65 + j)}" if j < 26 else f"Property {j + 1}"


def _run(registry, year, facts, targets, where):
    r = Evaluation(registry, year, {k: Fact.of(v) for k, v in facts.items()}).run(targets, guards=False)
    if r.unresolved or r.abstained:
        detail = "; ".join(map(str, r.abstained.values())) if r.abstained else f"missing {', '.join(sorted(r.missing))}"
        raise ValueError(f"{where}: {detail}")
    return r.values


def prepare(case: dict, year: int, registry, k1: dict | None = None) -> dict:
    """Lines 2-14 from the case's events; the net gain by holding period when gains exceed losses. With replacement
    property bought from a related person, the section 1033(i) test first adds up the realized gain on every
    involuntary conversion with a gain (these properties before any postponement, and the condemnations in
    property_sales). ``k1`` gives the Schedule K-1 amounts for line 34 (partnership box 11 code B, S corporation box
    10 code B, after the basis limit): business_loss (column (b)(i)), income_loss ((b)(ii)) and gain ((c))."""
    k1 = {k: v for k, v in (k1 or {}).items() if v}
    if not case.get("casualties") and k1:
        return _with_section_b(registry, year, {"facts": {}, "schedule_d": {}, "rows": [], "summary": {},
                                                "authorities": []}, [], case.get("facts") or {}, k1)
    involuntary = Decimal(0)
    if _any_related(case.get("casualties")):
        from . import form4797
        involuntary = (_prepare(_strip(case), year, registry, Decimal(0))["realized_gains"] +
                       form4797.condemned_gains(case.get("property_sales") or [], year))
    return _prepare(case, year, registry, involuntary, k1)


def _properties(events):
    for e in events if isinstance(events, list) else []:
        if isinstance(e, dict) and isinstance(e.get("properties"), list):
            yield from (p for p in e["properties"] if isinstance(p, dict))


def _any_related(events) -> bool:
    return any(p.get("replacement_from_related_person") for p in _properties(events))


def _strip(case: dict) -> dict:
    """The case with the replacement answers taken out of every property: the gains before any postponement."""
    from .form4797 import REPLACEMENT_KEYS
    def bare(e):
        if not (isinstance(e, dict) and isinstance(e.get("properties"), list)):
            return e
        return {**e, "properties": [{k: v for k, v in p.items() if k not in REPLACEMENT_KEYS} if isinstance(p, dict)
                                    else p for p in e["properties"]]}
    return {**case, "casualties": [bare(e) for e in case["casualties"]]}


def _prepare(case: dict, year: int, registry, involuntary: Decimal, k1: dict | None = None) -> dict:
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
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(EVENT_KEYS)}")
        if "ponzi_scheme" in e:
            business.append(_section_c(registry, year, e, where))
            continue
        props = e.get("properties")
        if not isinstance(props, list) or not props:
            raise ValueError(f"{where} needs its properties")
        if not isinstance(e.get("qualified_disaster", False), bool):
            raise ValueError(f"{where}: qualified_disaster is true or false")
        if "declared_disaster" in e and not isinstance(e["declared_disaster"], bool):
            raise ValueError(f"{where}: declared_disaster is true or false (attributable to a federally declared"
                             f"{' or state-declared' if year >= 2026 else ''} disaster)")
        if e.get("qualified_disaster") and e.get("declared_disaster") is not True:
            raise ValueError(f"{where}: a qualified disaster loss is attributable to a federally declared disaster; "
                             "give declared_disaster true")
        has_personal = any(isinstance(p, dict) and p.get("use", "personal") == "personal" for p in props)
        if has_personal and not isinstance(e.get("declared_disaster"), bool):
            raise ValueError(f"{where}: declared_disaster is true or false (attributable to a federally declared"
                             f"{' or state-declared' if year >= 2026 else ''} disaster)")
        lines = []
        for j, p in enumerate(props):
            pw = f"{where} property {j}"
            if isinstance(p, dict) and p.get("use", "personal") not in USES:
                raise ValueError(f"{pw}: use is one of {list(USES)}")
            if isinstance(p, dict) and p.get("use", "personal") != "personal":
                business.append(_section_b(registry, year, e, p, pw, j, involuntary))
                continue
            if not isinstance(p, dict) or set(p) - PROPERTY_KEYS - {"use", "collectible"}:
                raise ValueError(f"{pw}: keys are {sorted(PROPERTY_KEYS | {'use', 'collectible'})} (business keys only "
                                 "with a business use)")
            if not isinstance(p.get("collectible", False), bool):
                raise ValueError(f"{pw}: collectible is true or false")
            if p.get("collectible"):
                if e.get("long_term") is None:
                    raise ValueError(f"{pw}: collectible requires long_term: true on the event (held more than one year)")
                if e.get("long_term") is not True:
                    raise ValueError(f"{pw}: a collectible held one year or less has no collectibles (28% rate) gain; "
                                     "leave collectible out")
            if "basis" not in p:
                raise ValueError(f"{pw} needs its basis (line 2)")
            facts = {f"cl_{k}": _d(p[k], f"{pw} {k}") for k in ("basis", "insurance", "fmv_before", "fmv_after") if k in p}
            if facts.get("cl_insurance", Decimal(0)) <= facts["cl_basis"]:
                if not {"cl_fmv_before", "cl_fmv_after"} <= set(facts):
                    raise ValueError(f"{pw} needs fmv_before and fmv_after (lines 5-6)")
                if facts["cl_fmv_after"] > facts["cl_fmv_before"]:
                    raise ValueError(f"{pw}: fmv_after ({facts['cl_fmv_after']}) exceeds fmv_before "
                                     f"({facts['cl_fmv_before']}); check whether the values were swapped or omit FMV "
                                     "if there was no casualty loss")
            facts.setdefault("cl_fmv_before", Decimal(0))
            facts.setdefault("cl_fmv_after", Decimal(0))
            v = _run(registry, year, facts, ["cl_line4", "cl_line9"], pw)
            line4, postponed = _postpone(p, pw, v["cl_line4"], facts.get("cl_insurance", Decimal(0)),
                                         involuntary=involuntary)
            lines.append({"description": str(p.get("description", _prop_label(j))), **{k[3:]: x for k, x in facts.items()},
                          "line4": line4, "line9": v["cl_line9"], "collectible": bool(p.get("collectible")), **postponed})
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
                                                "authorities": []}, business, given, k1)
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
        business, given, k1)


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


def _postpone(p: dict, pw: str, gain: Decimal, realized: Decimal, kind: str = "nondepreciable",
              dep: Decimal = Decimal(0), involuntary: Decimal = Decimal(0)) -> tuple:
    """(the gain to report, the postponement facts) for a property; without replacement_cost the whole gain, {}."""
    if "replacement_cost" not in p:
        extra = {"replacement_other_fmv", "replacement_from_related_person", "related_acquired_from_unrelated",
                 "replacement_stock_fmv"} & set(p)
        if extra:
            raise ValueError(f"{pw}: {', '.join(sorted(extra))} go with replacement_cost")
        return gain, {}
    if gain <= 0:
        raise ValueError(f"{pw}: only a gain can be postponed; leave replacement_cost out")
    from .form4797 import section_1033, related_person_bars, replacement_stock
    cost = _d(p["replacement_cost"], f"{pw} replacement_cost")
    other = _d(p.get("replacement_other_fmv", 0), f"{pw} replacement_other_fmv")
    if cost < 0 or not 0 <= other <= cost:
        raise ValueError(f"{pw}: replacement_cost must be 0 or more and replacement_other_fmv from 0 to it")
    stock = replacement_stock(p, pw, kind, other)
    if related_person_bars(p, pw, involuntary):   # section 1033(i): the whole gain is reported
        return gain, {"realized_gain": gain, "replacement_cost": cost, "postponed_gain": Decimal(0),
                      "replacement_basis": cost, "related_person_rule": True}
    reported = section_1033(gain, realized, cost, kind, dep, other)
    return reported, {"realized_gain": gain, "replacement_cost": cost, "postponed_gain": gain - reported,
                      "replacement_basis": cost - (gain - reported),
                      **({"_cost_1250": cost - other, "_stock": stock} if kind == "1250" and dep and reported < gain else {})}


def _section_b(registry, year, e, p, pw, j, involuntary=Decimal(0)) -> dict:
    """Section B Part I lines 20-27 for one business or income-producing property."""
    unknown_b = set(p) - BUSINESS_KEYS
    if unknown_b:
        raise ValueError(f"{pw}: unknown keys {sorted(unknown_b)}; valid keys: {sorted(BUSINESS_KEYS)}")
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
    if not gain and "cb_fmv_before" in facts and "cb_fmv_after" in facts and facts["cb_fmv_after"] > facts["cb_fmv_before"]:
        raise ValueError(f"{pw}: fmv_after ({facts['cb_fmv_after']}) exceeds fmv_before ({facts['cb_fmv_before']}); "
                         "check whether the values were swapped or omit FMV if there was no casualty loss")
    dep = _d(p.get("depreciation", 0), f"{pw} depreciation")
    facts["cb_destroyed"] = destroyed
    v = _run(registry, year, facts, ["cb_line22", "cb_line27"], pw)
    kind = p.get("property_type")
    if "replacement_cost" in p and dep > 0 and kind not in ("1245", "1250"):
        raise ValueError(f"{pw}: to postpone a gain on depreciated property give property_type 1245 or 1250")
    line22, postponed = _postpone(p, pw, v["cb_line22"], facts.get("cb_insurance", Decimal(0)), kind or "", dep,
                                  involuntary)
    row = {"event": str(e["event"]), "description": str(p.get("description", _prop_label(j))),
           "use": p["use"], "long_term": term, "net_investment_income": nii,
           **{k[3:]: x for k, x in facts.items()}, "line22": line22, "line27": v["cb_line27"], **postponed}
    if p["use"] == "employee" and v["cb_line22"] <= 0:
        row["deductible"] = False   # a loss is not deducted or applied in the netting process to offset gains
        return row
    from . import form4797
    d4 = None
    if "_cost_1250" in row:   # section 1250(d)(4); held 1 year or less: all depreciation is additional depreciation
        cost_1250, stock = row.pop("_cost_1250"), row.pop("_stock")
        line22, recapture, unrecaptured, carried = form4797.section_1250_d4(
            row["realized_gain"], line22, dep, _additional(p, pw, dep) if term else dep, cost_1250, stock)
        row.update(line22=line22, postponed_gain=row["realized_gain"] - line22,
                   replacement_basis=row["replacement_cost"] - (row["realized_gain"] - line22),
                   additional_depreciation_carried=carried, section_1250_d4=True)
        d4 = (recapture, unrecaptured)
    if line22 > 0 and dep > 0 and term:   # Form 4797 Part III, then line 33 instead of line 34
        if kind not in ("1245", "1250"):
            raise ValueError(f"{pw}: a gain on depreciated property goes through Form 4797 Part III: give "
                             "property_type 1245 or 1250")
        additional = _additional(p, pw, dep) if kind == "1250" else Decimal(0)
        recapture, unrecaptured = d4 or form4797.part3_split(kind, line22, dep, additional)
        row.update(depreciation=dep, property_type=kind, recapture=recapture, unrecaptured_1250=unrecaptured,
                   line33=line22 - recapture)
    return row


def _additional(p: dict, pw: str, dep: Decimal) -> Decimal:
    """additional_depreciation of section 1250 property: the depreciation over straight line, up to the depreciation."""
    if "additional_depreciation" not in p:
        raise ValueError(f"{pw}: give additional_depreciation (the depreciation over straight line; 0 for "
                         "straight-line MACRS real property)")
    additional = _d(p["additional_depreciation"], f"{pw} additional_depreciation")
    if additional > dep:
        raise ValueError(f"{pw}: additional_depreciation is more than the depreciation")
    return additional


def _with_section_b(registry, year, out: dict, business: list, given: dict, k1: dict | None = None) -> dict:
    """Section B Part II (with the Schedule K-1 amounts for line 34), and the Form 4797, Schedule A and Form 8960
    amounts it feeds."""
    k1 = k1 or {}
    out["form_4797"], out["section_b"] = {}, {}
    properties = [x for r in out["rows"] for x in r["properties"]]
    out["realized_gains"] = sum((g for g in [x.get("realized_gain", x["line4"]) for x in properties] +
                                 [b.get("realized_gain", b.get("line22", Decimal(0))) for b in business] if g > 0),
                                Decimal(0))
    if any("postponed_gain" in x for x in properties + business):
        out["authorities"] = _unique_list(out["authorities"] + [f"i4684-{year}-postpone"] +
                                          ([f"p547-{year}-postpone"] if year <= 2025 else []))
    if any(x.get("related_person_rule") for x in properties + business):
        out["authorities"] = _unique_list(out["authorities"] + ["irc-1033-i"])
    if any(x.get("section_1250_d4") for x in business):
        out["authorities"] = _unique_list(out["authorities"] + ["irc-1250-d-4"])
    out["employee_property"] = [b for b in business if b.get("deductible") is False]
    business = [b for b in business if b.get("deductible") is not False]   # a gain on employee property is netted
    if out["employee_property"]:
        out["authorities"] = _unique_list(out["authorities"] + [f"i4684-{year}-employee"])
    if not business and not k1:
        return out
    def total(term, use, col):
        return sum((b[col] for b in business if b["long_term"] is term and (use is None or b["use"] == use)), Decimal(0))
    facts = {"cb_st_business_loss": total(False, "business", "line27"), "cb_st_income_loss": total(False, "income_producing", "line27"),
             "cb_st_gain": total(False, None, "line22"), "cb_lt_business_loss": total(True, "business", "line27"),
             "cb_lt_income_loss": total(True, "income_producing", "line27"),
             "cb_lt_gain": sum((b.get("line33", b["line22"]) for b in business if b["long_term"]), Decimal(0))}
    # Line 34: the K-1 statement amounts, columns (b)(i), (b)(ii) and (c).
    facts["cb_lt_business_loss"] += k1.get("business_loss", Decimal(0))
    facts["cb_lt_income_loss"] += k1.get("income_loss", Decimal(0))
    facts["cb_lt_gain"] += k1.get("gain", Decimal(0))
    names = ["f4684_line31", "f4684_line32", "f4684_line38a", "f4684_line38b", "f4684_line39"]
    v = _run(registry, year, facts, names, "Form 4684 Section B Part II")
    out["section_b"] = {"properties": business, **({"k1_line34": k1} if k1 else {}), **{n[6:]: v[n] for n in names}}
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
