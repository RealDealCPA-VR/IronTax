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
stated. type_of_use is given, and checked against the instructions' allowable uses, on lines 1a, 2d, 3a, 4a, 4e,
5c, 5e and 6; the other lines name their use. The total is Part III line 4. The minimum claims are checked:
$750 for lines 1-6 with 14b-14d, $200 for lines 7-9, $100 for lines 8-9 and $200 for lines 10-11.

A Form 8849 case ("return": "8849") gives the same list for Schedule 1 (Form 8849), Nontaxable Use of Fuels
(prepare_8849): lines 1-8, each at the rate printed on the line (fed.f8849.schedule_1_claim), line 6 or 7a with type of
use 5 at the instructions' type of use 5 rate, type_of_use checked on lines 1a, 2b, 2d, 3a, 4a, 4e, 4f, 5c-5e, 6 and
7a, and the total refund at least $750 (Claim Requirements; a smaller claim is an annual claim on Form 4136).
"""
from __future__ import annotations

import re
from decimal import Decimal

from .engine import Evaluation, Fact

KEYS = {"line", "gallons", "amount", "type_of_use", "description"}
STATED = re.compile(r"^(2[abc]|4f|5[bd]|9[ce]|11[ab]|14[a-z])$")
STATED_2024 = re.compile(r"^(12[abc]|13[a-h])$")   # 2024 only: the mixture and alternative fuel credits
USES = {"1a": {2, 4, 5, 7, 12}, "2d": {9}, "3a": {2, 6, 7, 8, 12}, "4a": {2, 6, 7, 8, 12}, "4e": {2},
        "5c": {1, 9, 10, 11, 13, 15, 16}, "5e": {9}, **{f"6{c}": {1, 2, 4, 5, 6, 7, 11, 13, 14, 15} for c in "abcdefgh"}}
MINIMUMS = (("lines 1-6 and 14b-14d", ("1", "2", "3", "4", "5", "6", "14b", "14c", "14d"), 750),
            ("lines 7, 8 and 9", ("7", "8", "9"), 200), ("lines 8 and 9", ("8", "9"), 100),
            ("lines 10 and 11", ("10", "11"), 200))
TRIGGER = {"lines 7, 8 and 9": ("7",), "lines 8 and 9": ("8", "9")}


S1_USES = {"1a": {2, 4, 5, 7, 11, 12, 13, 14, 15}, "2b": {2, 9, 10, 11, 13, 14, 15, 16}, "2d": {9},
           "3a": {2, 6, 7, 8, 11, 12, 13, 14, 15}, "4a": {2, 6, 7, 8, 11, 12, 13, 14, 15}, "4e": {2}, "4f": {2},
           "5c": {1, 9, 10, 11, 13, 15, 16}, "5d": {1, 9, 10, 11, 13, 15, 16}, "5e": {9},
           **{f"6{c}": {1, 2, 4, 5, 6, 7, 11, 13, 14, 15} for c in "abcdefgh"},
           "7a": {1, 2, 5, 6, 7, 8, 11, 12, 13, 14, 15}}


def _number(value, what: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError(f"{what} must be a number, not {value!r}")
    try:
        n = Decimal(str(value))
    except Exception:
        raise ValueError(f"{what} must be a number, not {value!r}") from None
    if n < 0:
        raise ValueError(f"{what} cannot be negative")
    return n


def _group(line: str, prefixes) -> bool:
    return any(line == p or (p.isdigit() and re.fullmatch(p + r"[a-z]", line)) for p in prefixes)


def prepare(case: dict, year: int, registry) -> dict:
    """Part III line 4 from the case's fuel_claims, with a row per Schedule C line."""
    entries = case.get("fuel_claims")
    if not isinstance(entries, list) or not entries:
        raise ValueError("fuel_claims is a non-empty list of Schedule C claims (Form 720)")
    if "ex_claims" in (case.get("facts") or {}):
        raise ValueError("ex_claims is figured from the case's fuel_claims; leave it out of the facts")
    figured = registry.rules["fed.excise.schedule_c_claim"].params["sc_rates"].by_year[year]
    rows, seen = [], set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            raise ValueError(f"fuel_claims {i} must be an object")
        line = str(e.get("line", "")).strip().lower()
        where = f"fuel_claims {i} (line {line or '?'})"
        unknown = set(e) - KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}")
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
                raise ValueError(f"{where}: {r.abstained or r.missing}")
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
    """Schedule 1 (Form 8849) total refund from the case's fuel_claims, with a row per line."""
    entries = case.get("fuel_claims")
    if not isinstance(entries, list) or not entries:
        raise ValueError("fuel_claims is a non-empty list of Schedule 1 (Form 8849) claims")
    if "f8849_s1_refund" in (case.get("facts") or {}):
        raise ValueError("f8849_s1_refund is figured from the case's fuel_claims; leave it out of the facts")
    rates = registry.rules["fed.f8849.schedule_1_claim"].params["s1_rates"].by_year[year]
    rows, seen = [], set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            raise ValueError(f"fuel_claims {i} must be an object")
        line = str(e.get("line", "")).strip().lower()
        where = f"fuel_claims {i} (Schedule 1 line {line or '?'})"
        unknown = set(e) - (KEYS - {"amount"})
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)} (Schedule 1 figures every line from gallons)")
        if line not in rates:
            raise ValueError(f"{where}: not a line of Schedule 1 (Form 8849): lines 1a-8b")
        if line in seen:
            raise ValueError(f"{where}: give each Schedule 1 line once (its gallons for the period of claim)")
        seen.add(line)
        use = e.get("type_of_use")
        if line in S1_USES:
            if isinstance(use, bool) or not isinstance(use, int) or use not in S1_USES[line]:
                raise ValueError(f"{where}: type_of_use is the number from the Type of Use Table allowed on this "
                                 f"line: {', '.join(map(str, sorted(S1_USES[line])))}")
        elif use is not None:
            raise ValueError(f"{where}: this line names its use; type_of_use is for lines {', '.join(S1_USES)}")
        if "gallons" not in e:
            raise ValueError(f"{where}: give gallons; the claim is figured at the rate printed on the line")
        gallons = _number(e["gallons"], f"{where} gallons")
        facts = {"s1_line": line, "s1_gallons": gallons, "s1_bus": use == 5 and (line.startswith("6") or line == "7a")}
        r = Evaluation(registry, year, {k: Fact.of(v) for k, v in facts.items()}).run(["s1_rate", "s1_amount"],
                                                                                     guards=False)
        if r.unresolved or r.abstained:
            raise ValueError(f"{where}: {r.abstained or r.missing}")
        rows.append({"line": line, "type_of_use": use, "gallons": gallons, "rate": r.values["s1_rate"],
                     "amount": r.values["s1_amount"], "stated": False, "description": str(e.get("description", ""))})
    total = sum((r["amount"] for r in rows), Decimal(0))
    return {"facts": {"f8849_s1_refund": total}, "rows": rows, "authorities": [f"f8849s1-{year}", f"f8849-{year}"]}
