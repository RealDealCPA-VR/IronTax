"""Form 709 Schedule A from a list of gifts.

A Form 709 case ("return": "709") may give the donor's gifts instead of the Schedule A Part 4 lines:

    {"tax_year": 2025, "return": "709", "split_gifts": true,
     "gifts": [{"donee": "Daughter", "value": 50000},
               {"donee": "Trust for grandson", "value": 30000, "future_interest": true},
               {"donee": "Food bank", "value": 10000, "kind": "charity"},
               {"donee": "Spouse", "value": 100000, "kind": "spouse"}],
     "spouse_gifts": [{"donee": "Son", "value": 40000}]}

A gift's kind is "individual" (the default; also a trust), "charity", "spouse" (a U.S. citizen spouse) or
"noncitizen_spouse". With gift splitting ("split_gifts": true, the spouse consenting), half of every gift either
spouse made to a third party is the donor's, so "spouse_gifts" lists the consenting spouse's gifts to third parties.
Gifts outright to a U.S. citizen spouse are not entered on Schedule A (the marital deduction takes them all).
The donor's share is then totaled by donee and fed.gift.donee figures each donee's annual exclusion (present
interests only) and charitable deduction; the totals are Schedule A Part 4 lines 1, 2 and 7.

A contribution to a qualified tuition program (529 plan) of more than the annual exclusion may carry
"qtp_election": the amount elected under section 529(c)(2)(B) (Schedule A line B), at most five times the annual
exclusion. As the Instructions for Form 709 direct, gift splitting comes first: the election applies to the donor's
share, and each spouse decides on their own share. This year's gift is the share less the amount elected plus
one-fifth of it. The row reports the fifth to enter as a gift to the same donee on each of the next four years'
Forms 709 ("qtp_later_years").
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact

TODO = "TODO 13.23"
KINDS = ("individual", "charity", "spouse", "noncitizen_spouse")
GIFT_KEYS = {"donee", "value", "kind", "future_interest", "terminable", "description", "qtp_election"}
FIGURED = {"gift_sch_a_line1", "gift_sch_a_line2", "gift_charitable", "gift_marital_gifts", "gift_marital_exclusions"}


def _d(value: Any, what: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError(f"{what} must be a number, not {value!r}")
    try:
        return Decimal(str(value))
    except Exception:
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def _gifts(rows: Any, whose: str) -> list[dict]:
    if not isinstance(rows, list):
        raise ValueError(f"{whose} is a list of gifts")
    out = []
    for i, g in enumerate(rows):
        where = f"{whose} {i}"
        if not isinstance(g, dict) or not g.get("donee"):
            raise ValueError(f"{where} needs a donee")
        unknown = set(g) - GIFT_KEYS
        if unknown:
            raise ValueError(f"{where} ({g['donee']}): unknown keys {sorted(unknown)}")
        kind = g.get("kind", "individual")
        if kind not in KINDS:
            raise ValueError(f"{where} ({g['donee']}): kind is one of {', '.join(KINDS)}")
        value = _d(g.get("value"), f"{where} ({g['donee']}) value")
        if value <= 0:
            raise ValueError(f"{where} ({g['donee']}): value must be more than zero")
        for flag in ("future_interest", "terminable"):
            if flag in g and not isinstance(g[flag], bool):
                raise ValueError(f"{where} ({g['donee']}): {flag} is true or false")
        if g.get("terminable"):
            raise ValueError(f"{where} ({g['donee']}): a terminable interest (a life estate with power of "
                             f"appointment or QTIP) is not figured ({TODO})")
        if kind == "spouse" and g.get("future_interest"):
            raise ValueError(f"{where} ({g['donee']}): a gift of a future interest to a spouse is reported on "
                             f"Schedule A with a marital deduction, which is not figured ({TODO})")
        row = {"donee": str(g["donee"]), "value": value, "kind": kind, "future_interest": bool(g.get("future_interest"))}
        if "qtp_election" in g:
            elected = _d(g["qtp_election"], f"{where} ({g['donee']}) qtp_election")
            if elected <= 0:
                raise ValueError(f"{where} ({g['donee']}): qtp_election must be more than zero")
            if kind != "individual" or row["future_interest"]:
                raise ValueError(f"{where} ({g['donee']}): qtp_election is for a contribution to a qualified tuition "
                                 "program for an individual (a present interest)")
            row["qtp_election"] = elected
        out.append(row)
    return out


def prepare(case: dict, year: int, registry) -> dict:
    """Schedule A Part 4 facts from the case's gifts, with a row per donee."""
    split = case.get("split_gifts", False)
    if not isinstance(split, bool):
        raise ValueError("split_gifts is true or false")
    own = _gifts(case.get("gifts") or [], "gifts")
    spouse = _gifts(case.get("spouse_gifts") or [], "spouse_gifts")
    if spouse and not split:
        raise ValueError("spouse_gifts are the consenting spouse's gifts to split: give \"split_gifts\": true")
    if any(g["kind"] in ("spouse", "noncitizen_spouse") for g in spouse):
        raise ValueError("spouse_gifts are gifts to third parties; a gift between the spouses is not split")
    clash = FIGURED & set(case.get("facts") or {})
    if clash:
        raise ValueError(f"{sorted(clash)} are figured from the case's gifts; leave them out of the facts")
    if split and any(g["kind"] == "noncitizen_spouse" for g in own):
        raise ValueError("gift splitting needs a spouse who is a U.S. citizen or resident; a gift to a spouse who is "
                         f"not a U.S. citizen is not split ({TODO})")
    shares = []   # the donor's share of each gift
    exclusion = registry.rules["fed.gift.donee"].params["annual_exclusion"].by_year[year]
    qtp = []
    for g, whose in [(g, "donor") for g in own] + [(g, "spouse") for g in spouse]:
        half = split and g["kind"] not in ("spouse", "noncitizen_spouse")
        share = (g["value"] / 2) if half else g["value"]
        if "qtp_election" in g:   # Schedule A line B: gift splitting first, then the election on the donor's share
            elected = g["qtp_election"]
            if share <= exclusion:
                raise ValueError(f"QTP contribution for {g['donee']}: the election is for a contribution of more than "
                                 f"the annual exclusion ({exclusion}); the donor's share is {share}")
            if elected > min(share, 5 * exclusion):
                raise ValueError(f"QTP contribution for {g['donee']}: the election covers at most "
                                 f"{min(share, 5 * exclusion)} (the donor's share, up to five times the annual "
                                 "exclusion)")
            fifth = elected / 5
            qtp.append({"donee": g["donee"], "share": share, "elected": elected, "this_year": share - elected + fifth,
                        "qtp_later_years": fifth})
            share = share - elected + fifth
        shares.append({**g, "made_by": whose, "share": share})
    not_reported = [s for s in shares if s["kind"] == "spouse"]
    donees: dict[tuple[str, str], dict] = {}
    for s in shares:
        if s["kind"] == "spouse":
            continue
        key = (s["donee"], s["kind"])
        row = donees.setdefault(key, {"donee": s["donee"], "kind": s["kind"], "total": Decimal(0),
                                      "present": Decimal(0)})
        row["total"] += s["share"]
        if not s["future_interest"]:
            row["present"] += s["share"]
    names = [d for d, _ in donees]
    if len(names) != len(set(names)):
        dup = sorted({d for d in names if names.count(d) > 1})
        raise ValueError(f"donee {dup[0]!r} is given two kinds; give each donee one kind")
    rows = []
    for row in donees.values():
        v = Evaluation(registry, year, {"gd_present": Fact.of(row["present"]), "gd_total": Fact.of(row["total"]),
                                        "gd_kind": Fact.of(row["kind"])}).run(["gd_exclusion", "gd_charitable"],
                                                                              guards=False)
        if v.unresolved or v.abstained:
            raise ValueError(f"donee {row['donee']}: could not figure the annual exclusion ({v.missing or v.abstained})")
        rows.append({**row, "exclusion": v.values["gd_exclusion"], "charitable": v.values["gd_charitable"],
                     "taxable": row["total"] - v.values["gd_exclusion"] - v.values["gd_charitable"]})
    facts = {"gift_sch_a_line1": sum((r["total"] for r in rows), Decimal(0)),
             "gift_sch_a_line2": sum((r["exclusion"] for r in rows), Decimal(0)),
             "gift_charitable": sum((r["charitable"] for r in rows), Decimal(0))}
    return {"facts": facts, "rows": rows, "split": split,
            "not_reported": [{"donee": s["donee"], "value": s["value"]} for s in not_reported],
            **({"qtp_elections": qtp} if qtp else {}),
            "authorities": [f"i709-{year}"] + ([f"i709-{year}-qtp"] if qtp else [])}
