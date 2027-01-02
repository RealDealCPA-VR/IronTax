"""Form 720 Schedule C claims from a Form 720 case's fuel_claims list.

    {"tax_year": 2025, "return": "720",
     "fuel_claims": [{"line": "3a", "gallons": 4000, "type_of_use": 2},
                     {"line": "6a", "gallons": 7391, "type_of_use": 5},
                     {"line": "14a", "amount": 120}]}

Each entry is one Schedule C line. On lines 1-10 the claim is the gallons times the rate printed on the line
(fed.excise.schedule_c_claim); lines 6a and 6c take gasoline gallon equivalents and line 6g diesel gallon
equivalents, as on Part I. Line 6 with type of use 5 (certain intercity and local buses) takes the instructions'
type of use 5 rate. The lines whose printed rate is marked "See instructions to ensure correct rate" (2a-2c, 4f,
5b, 5d, 9c, 9e, 11a and 11b) and the other claims on line 14 (and lines 12-13 in 2024) take their "amount" as
stated. type_of_use is given, and checked against the instructions' allowable uses, on lines 1a, 2b, 2d, 3a, 4a, 4e,
4f, 5c, 5d, 5e and 6; the other lines name their use. The total is Part III line 4. The minimum claims are checked:
$750 for lines 1-6 with 14b-14d, $200 for lines 7-9, $100 for lines 8-9 and $200 for lines 10-11.

A Form 8849 case ("return": "8849") gives the same list for Schedule 1 (Form 8849), Nontaxable Use of Fuels
(prepare_8849): lines 1-8, each at the rate printed on the line (fed.f8849.schedule_1_claim), line 6 or 7a with type of
use 5 at the instructions' type of use 5 rate, type_of_use checked on lines 1a, 2b, 2d, 3a, 4a, 4e, 4f, 5c-5e, 6 and
7a, and the total refund at least $750 (Claim Requirements; a smaller claim is an annual claim on Form 4136).
With "form_8849_schedule": 2 the list is Schedule 2, Sales by Registered Ultimate Vendors (lines 1a-5b; type_of_use on
lines 3d-3f; at least $200 for lines 1-3 with a diesel claim, $100 for lines 2-3 with a kerosene claim and $200 for
lines 4-5), and with 8 it is Schedule 8, Registered Credit Card Issuers (lines 1, 2, 3a-5b; at least $200 in all).
With 3 it is Schedule 3, Certain Fuel Mixtures and the Alternative Fuel Credit (lines 2a-2c and 3a-3i, for 2024: the
credits expired after 2024), at least $200 unless the case says "filed_electronically": true. With 5 it is Schedule 5,
Section 4081(e) and 6435 Claims: each entry one payment of a second tax or one removal of dyed fuel, as
{"line": 1-10, "gallons": n, "date": "YYYY-MM-DD"} (line 6 with "tax_paid" instead of gallons), figured at the Form 720
rate for the line's fuel and added by line for Part I. With 6 it is Schedule 6, Other Claims: each entry
{"crn": n, "amount": stated refund} for a tax in the instructions' Tax and CRN chart or on Forms 2290 (365), 730
(368) or 11-C (367), or {"crn": 310, "gallons": n} for diesel-water fuel emulsion blending ($.046 a gallon, at least
$750).
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .engine import Evaluation, Fact
from .money import D

KEYS = {"line", "gallons", "amount", "type_of_use", "description"}
S5_KEYS = {"line", "gallons", "date", "tax_paid", "description"}
S6_KEYS = {"crn", "amount", "gallons", "description"}
STATED = re.compile(r"^(2[abc]|4f|5[bd]|9[ce]|11[ab]|14[a-k])$")
STATED_2024 = re.compile(r"^(12[abc]|13[a-h])$")   # 2024 only: the mixture and alternative fuel credits
USES = {"1a": {2, 4, 5, 7, 12}, "2b": {9, 10, 16}, "2d": {9}, "3a": {2, 6, 7, 8, 12}, "4a": {2, 6, 7, 8, 12},
        "4e": {2}, "4f": {2}, "5c": {1, 9, 10, 11, 13, 15, 16}, "5d": {1, 9, 10, 11, 13, 15, 16}, "5e": {9},
        **{f"6{c}": {1, 2, 4, 5, 6, 7, 11, 13, 14, 15} for c in "abcdefgh"}}
MINIMUMS = (("lines 1-6 and 14b-14d", ("1", "2", "3", "4", "5", "6", "14b", "14c", "14d"), 750),
            ("lines 7, 8 and 9", ("7", "8", "9"), 200), ("lines 8 and 9", ("8", "9"), 100),
            ("lines 10 and 11", ("10", "11"), 200))
TRIGGER = {"lines 7, 8 and 9": ("7",), "lines 8 and 9": ("8", "9")}


S1_USES = {"1a": {2, 4, 5, 7, 11, 12, 13, 14, 15}, "2b": {2, 9, 10, 11, 13, 14, 15, 16}, "2d": {9},
           "3a": {2, 6, 7, 8, 11, 12, 13, 14, 15}, "4a": {2, 6, 7, 8, 11, 12, 13, 14, 15}, "4e": {2}, "4f": {2},
           "5c": {1, 9, 10, 11, 13, 15, 16}, "5d": {1, 9, 10, 11, 13, 15, 16}, "5e": {9},
           **{f"6{c}": {1, 2, 4, 5, 6, 7, 11, 13, 14, 15} for c in "abcdefgh"},
           "7a": {1, 2, 5, 6, 7, 8, 11, 12, 13, 14, 15}}
S2_USES = {"3d": {1, 9, 10, 11, 13, 14, 15, 16}, "3e": {1, 9, 10, 11, 13, 14, 15, 16}, "3f": {9}}
# Schedule 2: a claim for a fuel must meet its minimum with the lines the instructions let it combine.
S2_MINIMUMS = ((("1",), ("1", "2", "3"), 200, "lines 1, 2 and 3"), (("2", "3"), ("2", "3"), 100, "lines 2 and 3"),
               (("4", "5"), ("4", "5"), 200, "lines 4a, 4b, 5a and 5b"))
SCHEDULES = {1: ("fed.f8849.schedule_1_claim", "s1", S1_USES), 2: ("fed.f8849.schedule_2_claim", "s2", S2_USES),
             3: ("fed.f8849.schedule_3_claim", "s3", {}), 5: ("fed.f8849.schedule_5_claim", "s5", {}),
             6: ("fed.f8849.schedule_6_claim", "s6", {}), 8: ("fed.f8849.schedule_8_claim", "s8", {})}
# Lines a schedule prints without a rate that applies: the rule refuses them by name.
NO_RATE = {3: ("2d", "3d")}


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


def _eval_err(r) -> str:
    return "; ".join(map(str, r.abstained.values())) if r.abstained else f"missing {', '.join(sorted(r.missing))}"


def _group(line: str, prefixes) -> bool:
    return any(line == p or (p.isdigit() and re.fullmatch(p + r"[a-z]", line)) for p in prefixes)


def prepare(case: dict, year: int, registry) -> dict:
    """Part III line 4 from the case's fuel_claims, with a row per Schedule C line."""
    entries = case.get("fuel_claims")
    if not isinstance(entries, list) or not entries:
        raise ValueError("fuel_claims is a non-empty list of Schedule C claims (Form 720)")
    if "ex_claims" in (case.get("facts") or {}):
        raise ValueError("ex_claims is figured from the case's fuel_claims; leave it out of the facts")
    figured = registry.rules["fed.excise.schedule_c_claim"].params["sc_rates"].by_year.get(year)
    if figured is None:
        raise ValueError(f"Form 720 Schedule C is not supported for {year}")
    rows, seen = [], set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            raise ValueError(f"fuel_claims {i} must be an object")
        line = str(e.get("line", "")).strip().lower()
        where = f"fuel_claims {i} (line {line or '?'})"
        unknown = set(e) - KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(KEYS)}")
        if line in seen:
            raise ValueError(f"{where}: give each Schedule C line once (its gallons for the period of claim)")
        seen.add(line)
        use = e.get("type_of_use")
        if line in USES:
            if isinstance(use, bool) or not isinstance(use, int) or use not in USES[line]:
                raise ValueError(f"{where}: type_of_use is the number from the Type of Use Table allowed on this "
                                 f"line: {', '.join(map(str, sorted(USES[line])))}")
        elif use is not None:
            raise ValueError(f"{where}: this line names its use; type_of_use is for lines {', '.join(USES)}")
        if line in figured:
            if "amount" in e or "gallons" not in e:
                raise ValueError(f"{where}: give gallons; the claim is figured at the rate printed on the line")
            gallons = _number(e["gallons"], f"{where} gallons")
            facts = {"sc_line": line, "sc_gallons": gallons, "sc_bus": use == 5 and line.startswith("6")}
            r = Evaluation(registry, year, {k: Fact.of(v) for k, v in facts.items()}).run(["sc_rate", "sc_amount"],
                                                                                         guards=False)
            if r.unresolved or r.abstained:
                raise ValueError(f"{where}: {_eval_err(r)}")
            rows.append({"line": line, "type_of_use": use, "gallons": gallons, "rate": r.values["sc_rate"],
                         "amount": r.values["sc_amount"], "stated": False, "description": str(e.get("description", ""))})
        elif STATED.match(line) or (year == 2024 and STATED_2024.match(line)):
            if "gallons" in e or "amount" not in e:
                raise ValueError(f"{where}: give the amount of the claim; the rate on this line is not figured "
                                 "(marked to see the instructions for the correct rate, or an other claim)")
            rows.append({"line": line, "type_of_use": use, "gallons": None, "rate": None,
                         "amount": _number(e["amount"], f"{where} amount"), "stated": True,
                         "description": str(e.get("description", ""))})
        else:
            raise ValueError(f"{where}: not a Schedule C line of the {year} Form 720"
                             + (" (lines 12 and 13 are reserved after 2024)" if re.match(r"^1[23]", line) else ""))
    for name, prefixes, least in MINIMUMS:
        total = sum((r["amount"] for r in rows if _group(r["line"], prefixes)), Decimal(0))
        trigger = TRIGGER.get(name, prefixes)
        if any(_group(r["line"], trigger) and r["amount"] > 0 for r in rows) and total < least:
            raise ValueError(f"Schedule C {name}: the claims total {total}, less than the ${least} a claim on Form 720 "
                             "must be (Instructions for Form 720, claim requirements; see Annual Claims there)")
    total = sum((r["amount"] for r in rows), Decimal(0))
    return {"facts": {"ex_claims": total}, "rows": rows, "authorities": [f"f720-{year}-schc", f"i720-{year}-schc"]}


def prepare_8849(case: dict, year: int, registry) -> dict:
    """A Form 8849 schedule's total refund from the case's fuel_claims, with a row per line."""
    n = case.get("form_8849_schedule", 1)
    if isinstance(n, bool) or n not in SCHEDULES:
        raise ValueError("form_8849_schedule is 1 (nontaxable use of fuels), 2 (sales by registered ultimate vendors), "
                         "3 (certain fuel mixtures and the alternative fuel credit), 5 (section 4081(e) and 6435 "
                         "claims), 6 (other claims) or 8 (registered credit card issuers)")
    electronic = case.get("filed_electronically", False)
    if not isinstance(electronic, bool) or (electronic and n != 3):
        raise ValueError("filed_electronically (true or false) is for Schedule 3 (Form 8849), whose $200 minimum does "
                         "not apply to a claim filed electronically")
    rule, p, uses = SCHEDULES[n]
    entries = case.get("fuel_claims")
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"fuel_claims is a non-empty list of Schedule {n} (Form 8849) claims")
    if any(f"f8849_s{k}_refund" in (case.get("facts") or {}) for k in SCHEDULES):
        raise ValueError(f"f8849_s{n}_refund is figured from the case's fuel_claims; leave the schedule refunds out of "
                         "the facts")
    if n == 5:
        return _schedule_5(entries, year, registry)
    if n == 6:
        return _schedule_6(entries, year, registry)
    rates = registry.rules[rule].params[f"{p}_rates"].by_year.get(year)
    if rates is None:
        raise ValueError(f"Form 8849 Schedule {n} is not supported for {year}")
    rows, seen = [], set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            raise ValueError(f"fuel_claims {i} must be an object")
        line = str(e.get("line", "")).strip().lower()
        where = f"fuel_claims {i} (Schedule {n} line {line or '?'})"
        unknown = set(e) - (KEYS - {"amount"})
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(KEYS - {'amount'})} "
                             f"(Schedule {n} figures every line from gallons)")
        if line not in rates and line not in NO_RATE.get(n, ()):
            raise ValueError(f"{where}: not a line of Schedule {n} (Form 8849): lines {', '.join(rates)}")
        if line in seen:
            raise ValueError(f"{where}: give each Schedule {n} line once (its gallons for the period of claim)")
        seen.add(line)
        use = e.get("type_of_use")
        if line in uses:
            if isinstance(use, bool) or not isinstance(use, int) or use not in uses[line]:
                raise ValueError(f"{where}: type_of_use is the number from the Type of Use Table allowed on this "
                                 f"line: {', '.join(map(str, sorted(uses[line])))}")
        elif use is not None:
            raise ValueError(f"{where}: this line names its use"
                             + (f"; type_of_use is for lines {', '.join(uses)}" if uses else ""))
        if "gallons" not in e:
            raise ValueError(f"{where}: give gallons; the claim is figured at the rate printed on the line")
        gallons = _number(e["gallons"], f"{where} gallons")
        facts = {f"{p}_line": line, f"{p}_gallons": gallons}
        if n == 1:
            facts["s1_bus"] = use == 5 and (line.startswith("6") or line == "7a")
        r = Evaluation(registry, year, {k: Fact.of(v) for k, v in facts.items()}).run([f"{p}_rate", f"{p}_amount"],
                                                                                     guards=False)
        if r.unresolved or r.abstained:
            raise ValueError(f"{where}: {_eval_err(r)}")
        rows.append({"line": line, "type_of_use": use, "gallons": gallons, "rate": r.values[f"{p}_rate"],
                     "amount": r.values[f"{p}_amount"], "stated": False, "description": str(e.get("description", "")),
                     "schedule": n})
    if n == 2:
        for fuel, combined, least, name in S2_MINIMUMS:
            total = sum((r["amount"] for r in rows if r["line"][0] in combined), Decimal(0))
            if any(r["line"][0] in fuel and r["amount"] > 0 for r in rows) and total < least:
                raise ValueError(f"Schedule 2 (Form 8849) {name}: the claims total {total}, less than the ${least} the "
                                 "claim must be (Claim requirements; see Annual Claims in the Form 8849 instructions)")
    total = sum((r["amount"] for r in rows), Decimal(0))
    if n == 3 and not electronic and total < 200:
        raise ValueError(f"Schedule 3 (Form 8849) lines 2 and 3: the claims total {total}, less than the $200 the claim "
                         "must be unless it is filed electronically (Claim requirements; see Annual Claims in the Form "
                         "8849 instructions)")
    return {"facts": {f"f8849_s{n}_refund": total}, "rows": rows, "schedule": n,
            "authorities": [f"f8849s{n}-{year}", f"f8849-{year}"]}


S5_FUELS = {"1": "Gasoline", "2": "Aviation gasoline", "3": "Diesel fuel", "4": "Kerosene", "5": "Diesel-water fuel emulsion",
            "6": "Dyed diesel fuel, dyed kerosene, and other exempt removals", "7": "Kerosene for use in aviation",
            "8": "Kerosene for use in commercial aviation (other than foreign trade)", "9": "Dyed diesel fuel (section 6435)",
            "10": "Dyed kerosene (section 6435)"}


def _schedule_5(entries: list, year: int, registry) -> dict:
    """Schedule 5: a row per second tax paid (section 4081(e), lines 1-8) or dyed fuel removal (section 6435, 9-10)."""
    rows, kinds = [], set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            raise ValueError(f"fuel_claims {i} must be an object")
        line = str(e.get("line", "")).strip()
        where = f"fuel_claims {i} (Schedule 5 line {line or '?'})"
        unknown = set(e) - S5_KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(S5_KEYS)}")
        if line not in S5_FUELS:
            raise ValueError(f"{where}: line is the Schedule 5 Part I line of the fuel, 1 to 10")
        kinds.add("section 6435" if line in ("9", "10") else "section 4081(e)")
        try:
            when = date.fromisoformat(str(e.get("date", "")))
        except ValueError:
            raise ValueError(f"{where}: date is the date the second tax liability was incurred (section 4081(e)) or the "
                             "dyed fuel was removed (section 6435), as YYYY-MM-DD") from None
        if when.year != year:
            raise ValueError(f"{where}: the date {when} is not in the case's tax year {year}")
        if line in ("9", "10") and when < date(2025, 12, 31):
            raise ValueError(f"{where}: lines 9 and 10 are for section 6435 claims effective December 31, 2025, and later")
        if line == "6":
            if "tax_paid" not in e or "gallons" in e:
                raise ValueError(f"{where}: line 6 covers several fuels; give tax_paid, the second tax paid (column (f))")
            facts = {"s5_line": "6", "s5_tax_paid": _number(e["tax_paid"], f"{where} tax_paid")}
        else:
            if "gallons" not in e or "tax_paid" in e:
                raise ValueError(f"{where}: give gallons; the tax paid is figured at the Form 720 rate for the fuel")
            facts = {"s5_line": line, "s5_gallons": _number(e["gallons"], f"{where} gallons")}
        r = Evaluation(registry, year, {k: Fact.of(v) for k, v in facts.items()}).run(["s5_rate", "s5_amount"],
                                                                                     guards=False)
        if r.unresolved or r.abstained:
            raise ValueError(f"{where}: {_eval_err(r)}")
        rows.append({"line": line, "type_of_use": None, "gallons": facts.get("s5_gallons"), "rate": r.values["s5_rate"],
                     "amount": r.values["s5_amount"], "stated": line == "6", "schedule": 5, "date": when.isoformat(),
                     "description": str(e.get("description", "")) or S5_FUELS[line]})
    if len(kinds) > 1:
        raise ValueError("Schedule 5 (Form 8849): check only one type of claim per schedule; file section 4081(e) claims "
                         "(lines 1-8) and section 6435 claims (lines 9-10) on separate Forms 8849")
    total = sum((r["amount"] for r in rows), Decimal(0))
    return {"facts": {"f8849_s5_refund": total}, "rows": rows, "schedule": 5,
            "authorities": [f"f8849s5-{year}", f"i8849s5-{year}", f"f8849-{year}"]}


def _schedule_6(entries: list, year: int, registry) -> dict:
    """Schedule 6: a stated refund for each CRN, or CRN 310 figured from gallons."""
    params = registry.rules["fed.f8849.schedule_6_claim"].params
    taxes = params["s6_taxes"].by_year.get(year)
    emulsion_rate = params["s6_emulsion_rate"].by_year.get(year)
    if taxes is None or emulsion_rate is None:
        raise ValueError(f"Form 8849 Schedule 6 is not supported for {year}")
    rows = []
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            raise ValueError(f"fuel_claims {i} must be an object")
        crn = str(e.get("crn", "")).strip()
        where = f"fuel_claims {i} (Schedule 6 CRN {crn or '?'})"
        unknown = set(e) - S6_KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(S6_KEYS)}")
        if crn not in taxes:
            raise ValueError(f"{where}: crn is a CRN the Schedule 6 instructions list: {', '.join(sorted(taxes))}")
        if crn == "310":
            if "gallons" not in e or "amount" in e:
                raise ValueError(f"{where}: give gallons of undyed diesel fuel used to make the emulsion; the claim is "
                                 "figured at $.046 a gallon")
            facts = {"s6_crn": crn, "s6_gallons": _number(e["gallons"], f"{where} gallons")}
        else:
            if "amount" not in e or "gallons" in e:
                raise ValueError(f"{where}: give amount, the refund claimed as you figured it (attach how you figured "
                                 "it, as the instructions ask)")
            facts = {"s6_crn": crn, "s6_amount": _number(e["amount"], f"{where} amount")}
        r = Evaluation(registry, year, {k: Fact.of(v) for k, v in facts.items()}).run(["s6_refund"], guards=False)
        if r.unresolved or r.abstained:
            raise ValueError(f"{where}: {_eval_err(r)}")
        rows.append({"line": crn, "type_of_use": None, "gallons": facts.get("s6_gallons"),
                     "rate": emulsion_rate if crn == "310" else None, "amount": r.values["s6_refund"],
                     "stated": crn != "310", "schedule": 6, "description": str(e.get("description", "")) or taxes[crn]})
    emulsion = sum((r["amount"] for r in rows if r["line"] == "310"), Decimal(0))
    if any(r["line"] == "310" for r in rows) and emulsion < 750:
        raise ValueError(f"Schedule 6 (Form 8849) CRN 310: the diesel-water fuel emulsion claim is {emulsion}, less than "
                         "the $750 it must be (combining it with a Schedule 1 claim is not figured; see Annual Claims in "
                         "the Form 8849 instructions)")
    total = sum((r["amount"] for r in rows), Decimal(0))
    return {"facts": {"f8849_s6_refund": total}, "rows": rows, "schedule": 6,
            "authorities": [f"f8849s6-{year}", f"i8849s6-{year}", f"f8849-{year}"]}
