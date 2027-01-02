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
Forms 709 ("qtp_later_years"). On a direct skip (a contribution for a grandchild, say), this year's gift is the
direct skip on Schedule D, its nontaxable portion the annual exclusion; each later year's fifth is reported that
year as a direct skip to the same skip person (Instructions for Form 709, Line B: "in Part 2 of Schedule A for gifts
to skip persons").

A gift outright to a skip person (a grandchild, say) is a direct skip: give "direct_skip": true and its "date"
(YYYY-MM-DD), and the case's "gst_exemption_used" (Schedule D Part 2 line 2, the GST exemption allocated on earlier
returns). Schedule D lists each direct skip (the donor's share, a consenting spouse's after the donor's own) in date
order: its nontaxable portion is the donee's annual exclusion, allocated gift by gift (Part 1); the GST exemption
allocated is the gift's "gst_exemption" when given, none with "gst_election_out": true (section 2632(b)(3)), and
otherwise the unused exemption allocated automatically to make its inclusion ratio zero (section 2632(b)(1)). The
GST tax (fed.gift.gst_direct_skip) goes on Schedule A Part 4 line 10 and Part II line 16.

A direct skip to a trust gives "in_trust": true (the trust is the donee). A future interest, as in a trust that is
itself a skip person, has no annual exclusion and so no nontaxable portion. A present interest in trust gives
"trust_2642c2": true when, during the beneficiary's life, no corpus or income may go to anyone else and the trust's
assets would be in the beneficiary's gross estate if the trust has not ended at the beneficiary's death; only then is
its annual exclusion a nontaxable portion for the GST tax, and otherwise the whole gift is a net transfer (section
2642(c)(2); Instructions for Form 709, Gifts Subject to Both Gift and GST Taxes).

An indirect skip (Schedule A Part 3: a gift to a GST trust, section 2632(c)) gives "indirect_skip": true and its "date".
It owes no GST tax now; the unused GST exemption is allocated to it automatically to make its inclusion ratio zero
(Schedule D Part 2 line 5), in date order with the direct skips, unless "gst_election_out" (elections 1 or 2 in
column (n)) or a stated "gst_exemption" (line 6). The case's "gst_late_allocations" (a Notice of Allocation to
transfers not on this return) also go on line 6. Transfers subject to an ETIP are left to guard fed.gift.guard.other.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby
from typing import Any

from .engine import Evaluation, Fact
from .expr import bracket_tax
from .money import D

TODO = "TODO 13.23"
KINDS = ("individual", "charity", "spouse", "noncitizen_spouse")
GIFT_KEYS = {"donee", "value", "kind", "future_interest", "terminable", "description", "qtp_election", "direct_skip",
             "date", "gst_exemption", "gst_election_out", "in_trust", "trust_2642c2", "indirect_skip"}
FIGURED = {"gift_sch_a_line1", "gift_sch_a_line2", "gift_charitable", "gift_marital_gifts", "gift_marital_exclusions"}


def _d(value: Any, what: str) -> Decimal:
    try:
        return D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def _eval_err(v) -> str:
    return "; ".join(map(str, v.abstained.values())) if v.abstained else f"missing {', '.join(sorted(v.missing))}"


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
            raise ValueError(f"{where} ({g['donee']}): unknown keys {sorted(unknown)}; valid keys: {sorted(GIFT_KEYS)}")
        kind = g.get("kind", "individual")
        if kind not in KINDS:
            raise ValueError(f"{where} ({g['donee']}): kind is one of {', '.join(KINDS)}")
        value = _d(g.get("value"), f"{where} ({g['donee']}) value")
        if value <= 0:
            raise ValueError(f"{where} ({g['donee']}): value must be more than zero")
        for flag in ("future_interest", "terminable", "direct_skip", "gst_election_out", "in_trust", "trust_2642c2",
                     "indirect_skip"):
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
        if g.get("indirect_skip"):   # Schedule A Part 3 (section 2632(c))
            if g.get("direct_skip") or "in_trust" in g or "trust_2642c2" in g or "qtp_election" in g:
                raise ValueError(f"{where} ({g['donee']}): an indirect skip is a gift to a GST trust that is not a "
                                 "direct skip (no direct_skip, in_trust, trust_2642c2 or qtp_election)")
            if kind != "individual":
                raise ValueError(f"{where} ({g['donee']}): an indirect skip is a gift to a trust (kind individual)")
            try:
                row["date"] = date.fromisoformat(str(g.get("date")))
            except ValueError:
                raise ValueError(f"{where} ({g['donee']}): an indirect skip needs its date (YYYY-MM-DD): the GST "
                                 "exemption is allocated in date order") from None
            row["indirect_skip"] = True
            if "gst_exemption" in g:
                if g.get("gst_election_out"):
                    raise ValueError(f"{where} ({g['donee']}): give gst_exemption or gst_election_out, not both")
                row["gst_exemption"] = _d(g["gst_exemption"], f"{where} ({g['donee']}) gst_exemption")
                if row["gst_exemption"] < 0:
                    raise ValueError(f"{where} ({g['donee']}): gst_exemption cannot be negative")
            row["gst_election_out"] = bool(g.get("gst_election_out"))
        elif g.get("direct_skip"):
            if kind != "individual":
                raise ValueError(f"{where} ({g['donee']}): a direct skip is a gift to an individual who is a skip person")
            if row["future_interest"] and not g.get("in_trust"):
                raise ValueError(f"{where} ({g['donee']}): a future interest given as a direct skip is a transfer in "
                                 "trust: give in_trust true (the trust is the donee)")
            if g.get("in_trust"):
                row["in_trust"] = True
                if not row["future_interest"]:
                    if not isinstance(g.get("trust_2642c2"), bool):
                        raise ValueError(f"{where} ({g['donee']}): a present-interest direct skip in trust: give "
                                         "trust_2642c2 true when no corpus or income may go to anyone but the "
                                         "beneficiary during the beneficiary's life and the trust would be in the "
                                         "beneficiary's gross estate (section 2642(c)(2)), else false")
                    row["trust_2642c2"] = g["trust_2642c2"]
            elif "trust_2642c2" in g:
                raise ValueError(f"{where} ({g['donee']}): trust_2642c2 is for a direct skip in trust (give in_trust: true)")
            try:
                row["date"] = date.fromisoformat(str(g.get("date")))
            except ValueError:
                raise ValueError(f"{where} ({g['donee']}): a direct skip needs its date (YYYY-MM-DD): the annual "
                                 "exclusion and the GST exemption are allocated in date order") from None
            row["direct_skip"] = True
            if "gst_exemption" in g:
                if g.get("gst_election_out"):
                    raise ValueError(f"{where} ({g['donee']}): give gst_exemption or gst_election_out, not both")
                row["gst_exemption"] = _d(g["gst_exemption"], f"{where} ({g['donee']}) gst_exemption")
                if row["gst_exemption"] < 0:
                    raise ValueError(f"{where} ({g['donee']}): gst_exemption cannot be negative")
            row["gst_election_out"] = bool(g.get("gst_election_out"))
        elif any(k in g for k in ("gst_exemption", "gst_election_out", "in_trust", "trust_2642c2")):
            raise ValueError(f"{where} ({g['donee']}): gst_exemption, gst_election_out, in_trust and trust_2642c2 are "
                             "for a direct skip (give direct_skip: true) or an indirect skip (indirect_skip)")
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
    exclusion = registry.rules["fed.gift.donee"].params["annual_exclusion"].by_year.get(year)
    if exclusion is None:
        raise ValueError(f"Form 709 is not supported for {year}")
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
            raise ValueError(f"donee {row['donee']}: could not figure the annual exclusion ({_eval_err(v)})")
        rows.append({**row, "exclusion": v.values["gd_exclusion"], "charitable": v.values["gd_charitable"],
                     "taxable": row["total"] - v.values["gd_exclusion"] - v.values["gd_charitable"]})
    facts = {"gift_sch_a_line1": sum((r["total"] for r in rows), Decimal(0)),
             "gift_sch_a_line2": sum((r["exclusion"] for r in rows), Decimal(0)),
             "gift_charitable": sum((r["charitable"] for r in rows), Decimal(0))}
    schedule_d = _schedule_d(case, year, registry, shares, rows)
    if schedule_d:
        facts["gift_gst_tax"] = schedule_d["tax"]
    elif "gst_exemption_used" in case:
        raise ValueError("gst_exemption_used is Schedule D Part 2 line 2, for a return with direct or indirect skips "
                         "or GST allocations")
    return {"facts": facts, "rows": rows, "split": split,
            "not_reported": [{"donee": s["donee"], "value": s["value"]} for s in not_reported],
            **({"qtp_elections": qtp} if qtp else {}),
            **({"schedule_d": schedule_d} if schedule_d else {}),
            "authorities": [f"i709-{year}"] + ([f"i709-{year}-qtp"] if qtp else [])
            + ([f"f709-{year}-schd", f"i709-{year}-gst"] if schedule_d else [])
            + (["irc-2632-b-1", "reg-26.2632-1-b-1"] if schedule_d and schedule_d["automatic"] else [])}


PRIOR_KEYS = {"period", "taxable_gifts", "dsue_restored", "specific_exemption", "late_1976_specific_exemption"}
ESTATE_KEYS = PRIOR_KEYS | {"in_gross_estate", "special_treatment", "special_treatment_tax_paid", "spouse_tax_paid"}


def _period(value: Any, last: int) -> tuple[int, int]:
    """(year, quarter) of a prior period: "pre-1977", "YYYY", or "YYYY-Qn" for 1977-1981 (quarterly returns)."""
    text = str(value)
    if text == "pre-1977":
        return (0, 0)
    m = re.fullmatch(r"(\d{4})(?:-Q([1-4]))?", text)
    if not m:
        raise ValueError(f"prior period {text!r}: give \"pre-1977\", a year (YYYY) or a 1977-1981 quarter (YYYY-Qn)")
    y, q = int(m.group(1)), int(m.group(2) or 0)
    if not 1977 <= y <= last:
        raise ValueError(f"prior period {text!r}: a year after 1976 and not after {last} (gifts before 1977 go in "
                         "\"pre-1977\")")
    if y == 1977 and not q:
        raise ValueError("prior period 1977: give its quarter (1977-Qn); the credit differs for quarters 1-2 and 3-4")
    if q and y > 1981:
        raise ValueError(f"prior period {text!r}: returns were filed by quarter only for 1977-1981")
    return (y, q)


def _credit_worksheet(periods: Any, name: str, keys: set, last: int, rates: list, table: list) -> list[dict]:
    """Columns (rows) A-N of the credit worksheet shared by Form 709 Schedule B column (c) and Form 706 line 7: each
    period's taxable gifts (B) cumulated (C, D), the tax on them at current rates (E, F, G), the applicable credit on
    the period's exclusion and DSUE (H-K, less 20% of a specific exemption allowed for gifts made after September 8,
    1976), the credit used before (L), available (M) and allowable (N)."""
    if not isinstance(periods, list) or not periods:
        raise ValueError(f"{name} is a list of prior periods")
    rows, seen, late = [], set(), Decimal(0)
    for p in periods:
        if not isinstance(p, dict) or "period" not in p or "taxable_gifts" not in p:
            raise ValueError(f"each of the {name} gives its period and taxable_gifts")
        unknown = set(p) - keys
        if unknown:
            raise ValueError(f"prior period {p['period']}: unknown keys {sorted(unknown)}; valid keys: {sorted(keys)}")
        key = _period(p["period"], last)
        if key in seen:
            raise ValueError(f"prior period {p['period']} is given twice")
        seen.add(key)
        row = {"key": key, "period": str(p["period"])}
        for k in sorted(keys - {"period", "specific_exemption", "late_1976_specific_exemption"}):
            row[k] = _d(p.get(k, 0), f"prior period {p['period']} {k}")
            if row[k] < 0:
                raise ValueError(f"prior period {p['period']}: {k} cannot be negative")
        if row["dsue_restored"] and key[0] < 2011:
            raise ValueError(f"prior period {p['period']}: a DSUE amount arises only from a decedent dying after 2010")
        if key == (0, 0):
            spec = _d(p.get("specific_exemption", 0), "pre-1977 specific_exemption")
            late = _d(p.get("late_1976_specific_exemption", 0), "pre-1977 late_1976_specific_exemption")
            if not 0 <= late <= spec:
                raise ValueError("late_1976_specific_exemption is the part of the pre-1977 specific_exemption allowed "
                                 "for gifts made after September 8, 1976")
            if spec > 30000:
                raise ValueError(f"a total specific exemption over $30,000 (Schedule B line 2) is not figured ({TODO})")
            extra = [k for k in keys - PRIOR_KEYS if row.get(k)]
            if extra:
                raise ValueError(f"the pre-1977 row gives only its taxable gifts and specific exemption ({extra[0]} "
                                 "is for gifts after 1976)")
        elif {"specific_exemption", "late_1976_specific_exemption"} & set(p):
            raise ValueError(f"prior period {p['period']}: the specific exemption is for gifts before 1977 "
                             "(the \"pre-1977\" row)")
        row["B"], row["H"] = row.pop("taxable_gifts"), row.pop("dsue_restored")
        rows.append(row)
    rows.sort(key=lambda r: r["key"])

    def tax(amount: Decimal) -> Decimal:
        return bracket_tax(amount, rates).quantize(Decimal("0.01"), ROUND_HALF_UP)

    prior_d = prior_f = used = Decimal(0)
    for r in rows:
        r["C"], r["E"] = prior_d, prior_f
        r["D"] = r["B"] + r["C"]
        r["F"] = tax(r["D"])
        prior_d, prior_f = r["D"], r["F"]
        if r["key"] == (0, 0):
            continue
        y, q = r["key"]
        entry = next(t for t in table if t["first"] <= y <= t["last"] and (not t.get("quarters") or q in t["quarters"]))
        r["G"] = r["F"] - r["E"]
        r["I"] = Decimal(entry["exclusion"])
        r["J"] = r["H"] + r["I"]
        credit = Decimal(entry["credit"]) if not r["H"] else tax(r["J"])
        r["K"] = max(Decimal(0), credit - late * Decimal("0.2"))
        r["L"] = used
        r["M"] = max(Decimal(0), r["K"] - r["L"])
        r["N"] = min(r["G"], r["M"])
        used = r["L"] + r["N"]
    return rows


def schedule_b(case: dict, year: int, registry) -> dict:
    """Schedule B line 3 and line 1 column (c) from the case's "prior_periods", by the Worksheet for Schedule B,
    Column (c) (Credit Allowable for Prior Periods) in the Instructions for Form 709.

    Each period gives its "period", its "taxable_gifts" (column (e), the amount finally determined) and, after 2010,
    its "dsue_restored" (worksheet column H: DSUE used and restored exclusion; default 0). All pre-1977 gifts are one
    "pre-1977" row, with its "specific_exemption" (column (d)) and the part of it allowed for gifts made after
    September 8, 1976 ("late_1976_specific_exemption"), 20% of which comes off each row's column K. When the prior
    gifts total $500,000 or less the instructions want the credit actually applied: state the facts instead."""
    clash = {"gift_prior_taxable_gifts", "gift_prior_credit"} & set(case.get("facts") or {})
    if clash:
        raise ValueError(f"{sorted(clash)} are figured from prior_periods; leave them out of the facts")
    rule = registry.rules["fed.gift.form_709"]
    rates = rule.params["gift_rate_schedule"].by_year.get(year)
    table = rule.params["prior_exclusion_table"].by_year.get(year)
    if rates is None or table is None:
        raise ValueError(f"Form 709 Schedule B is not supported for {year}")
    rows = _credit_worksheet(case["prior_periods"], "prior_periods", PRIOR_KEYS, year - 1, rates, table)
    total = sum((r["B"] for r in rows), Decimal(0))
    if total <= 500000:
        raise ValueError("prior gifts totaling $500,000 or less: the instructions want the applicable credit actually "
                         "applied in each prior period; state gift_prior_taxable_gifts and gift_prior_credit in the facts")
    credit_used = sum((r["N"] for r in rows if "N" in r), Decimal(0))
    return {"facts": {"gift_prior_taxable_gifts": total, "gift_prior_credit": credit_used},
            "rows": [{k: v for k, v in r.items() if k != "key"} for r in rows],
            "authorities": [f"i709-{year}"]}


def _taxable_gift_amount(tax: Decimal, rates: list) -> Decimal:
    """The Taxable Gift Amount Table: the taxable amount whose Table A tax is ``tax`` (column C plus the excess over
    column A divided by column D)."""
    found = (Decimal(0), Decimal(0), Decimal(str(rates[0]["rate"])))
    for row in rates:
        at = bracket_tax(Decimal(row["over"]), rates)
        if at <= tax:
            found = (Decimal(row["over"]), at, Decimal(str(row["rate"])))
    over, at, rate = found
    return (over + (tax - at) / rate).quantize(Decimal("0.01"), ROUND_HALF_UP)


def estate_worksheets(case: dict, year: int, registry) -> dict:
    """Form 706 Part II lines 4 and 7 from the case's "lifetime_gifts", by Worksheet TG, the Line 4 Worksheet and the
    Line 7 Worksheet in the Instructions for Form 706.

    Each period gives what the Form 709 worksheet takes (period, taxable_gifts, dsue_restored; the pre-1977 row with
    its specific exemption) and, from Worksheet TG, the taxable gifts included in the gross estate ("in_gross_estate",
    column c), those that qualify for the special treatment of split gifts ("special_treatment", column d), the gift
    tax the decedent paid on those ("special_treatment_tax_paid", column e) and the gift tax the decedent's spouse paid
    on gifts in column c ("spouse_tax_paid", column f). Part A row (o) is each period's tax payable at date-of-death
    rates (row (g) less row (n)); row (q) is the cumulative taxable gifts that row (p) (row (f) less row (o)) is the
    tax on, by the Taxable Gift Amount Table (Table A read backward), and row (r), the gifts on which tax was paid or
    payable, totals to Part B line 6 (Part VI Section C line 2)."""
    clash = ({"estate_adjusted_taxable_gifts", "estate_gift_tax_payable", "estate_gifts_tax_paid_value"}
             & set(case.get("facts") or {}))
    if clash:
        raise ValueError(f"{sorted(clash)} are figured from lifetime_gifts; leave them out of the facts")
    rule = registry.rules["fed.estate.form_706"]
    rates = rule.params["estate_rate_schedule"].by_year.get(year)
    table = rule.params["prior_exclusion_table"].by_year.get(year)
    if rates is None or table is None:
        raise ValueError(f"Form 706 worksheets are not supported for {year}")
    rows = _credit_worksheet(case["lifetime_gifts"], "lifetime_gifts", ESTATE_KEYS, year, rates, table)
    after = [r for r in rows if r["key"] != (0, 0)]
    for r in after:
        if r["in_gross_estate"] + r["special_treatment"] > r["B"]:
            raise ValueError(f"prior period {r['period']}: in_gross_estate and special_treatment are parts of its "
                             "taxable_gifts")
        r["O"] = r["G"] - r["N"]
        r["P"] = r["F"] - r["O"]
        r["Q"] = _taxable_gift_amount(r["P"], rates)
        r["R"] = r["D"] - r["Q"] if r["O"] > 0 else Decimal(0)
    total = lambda k: sum((r[k] for r in after), Decimal(0))
    line4 = {"line1": total("B"), "line2": total("in_gross_estate"), "line3": total("special_treatment")}
    line4["line4"] = line4["line2"] + line4["line3"]
    line4["line5"] = line4["line1"] - line4["line4"]
    part_b = {"line1": total("O"), "line2": total("special_treatment_tax_paid")}
    part_b["line3"] = part_b["line1"] - part_b["line2"]
    part_b["line4"] = total("spouse_tax_paid")
    part_b["line5"] = part_b["line3"] + part_b["line4"]
    part_b["line6"] = total("R")
    return {"facts": {"estate_adjusted_taxable_gifts": line4["line5"], "estate_gift_tax_payable": part_b["line5"],
                      "estate_gifts_tax_paid_value": part_b["line6"]},
            "rows": [{k: v for k, v in r.items() if k != "key"} for r in rows], "line4": line4, "part_b": part_b,
            "authorities": [f"i706-{year}"]}


R1_KEYS = {"trust", "value", "charges", "exemption", "bears_tax"}


def schedule_r1(case: dict, year: int, registry) -> dict:
    """Each trust's Schedule R-1 (Form 706) from the case's "schedule_r1": the trust's name, the estate tax "value" of
    the property interests subject to the direct skip, the "charges" borne by them and the GST "exemption" allocated.
    The trustee pays the tax (rule fed.estate.schedule_r1); the exemption goes to Schedule R Part I line 6 and the
    direct skips still taxed to the section 2632(e) check. Property that will not bear the GST tax ("bears_tax":
    false) is refused: the instructions say to "multiply line 9 by 40%", which does not say how line 9 is figured."""
    trusts = case["schedule_r1"]
    if not isinstance(trusts, list) or not trusts:
        raise ValueError("schedule_r1 is a list of trusts, one Schedule R-1 each")
    clash = {"estate_sr_r1_allocated", "estate_sr_r1_taxed"} & set(case.get("facts") or {})
    if clash:
        raise ValueError(f"{sorted(clash)} are figured from schedule_r1; leave them out of the facts")
    rows = []
    for t in trusts:
        if not isinstance(t, dict) or "trust" not in t or "value" not in t:
            raise ValueError("each Schedule R-1 gives its trust and value")
        unknown = set(t) - R1_KEYS
        if unknown:
            raise ValueError(f"Schedule R-1 for {t['trust']}: unknown keys {sorted(unknown)}; valid keys: {sorted(R1_KEYS)}")
        if not isinstance(t.get("bears_tax", True), bool):
            raise ValueError(f"Schedule R-1 for {t['trust']}: bears_tax is true or false")
        if not t.get("bears_tax", True):
            raise ValueError(f"Schedule R-1 for {t['trust']}: property that will not bear the GST tax is not figured "
                             f"(the instructions say to multiply line 9 by 40%) ({TODO})")
        facts = {f"sr1_{k}": Fact.of(_d(t.get(k, 0), f"Schedule R-1 for {t['trust']} {k}"))
                 for k in ("value", "charges", "exemption")}
        if any(f.value < 0 for f in facts.values()):
            raise ValueError(f"Schedule R-1 for {t['trust']}: amounts cannot be negative")
        v = Evaluation(registry, year, facts).run(["sr1_line6", "sr1_line8", "sr1_line9"], guards=False)
        if v.unresolved or v.abstained:
            raise ValueError(f"Schedule R-1 for {t['trust']}: {_eval_err(v)}")
        rows.append({"trust": str(t["trust"]), "value": facts["sr1_value"].value, "charges": facts["sr1_charges"].value,
                     "line6": v.values["sr1_line6"], "exemption": facts["sr1_exemption"].value,
                     "line8": v.values["sr1_line8"], "tax": v.values["sr1_line9"]})
    return {"facts": {"estate_sr_r1_allocated": sum((r["exemption"] for r in rows), Decimal(0)),
                      "estate_sr_r1_taxed": sum((r["line8"] for r in rows), Decimal(0))},
            "rows": rows, "authorities": [f"f706sr1-{year}"]}


def _schedule_d(case: dict, year: int, registry, shares: list[dict], rows: list[dict]) -> dict | None:
    """Schedule D Parts 1-3 for the direct skips (IRC 2632(b); Instructions for Form 709, Schedule D)."""
    skips = sorted((s for s in shares if s.get("direct_skip")), key=lambda s: (s["date"], s["made_by"] != "donor"))
    indirect = [s for s in shares if s.get("indirect_skip")]
    late = _d(case.get("gst_late_allocations", 0), "gst_late_allocations")
    if late < 0:
        raise ValueError("gst_late_allocations cannot be negative")
    if not skips and not indirect and not late:
        return None
    if "gift_gst_tax" in (case.get("facts") or {}):
        raise ValueError("gift_gst_tax is figured from the direct skips in the case's gifts; leave it out of the facts")
    mixed = {s["donee"] for s in shares if not s.get("direct_skip")} & {s["donee"] for s in skips}
    if mixed:
        raise ValueError(f"donee {sorted(mixed)[0]!r} has gifts that are direct skips and gifts that are not; a gift "
                         "outright to a skip person is a direct skip (give direct_skip on each)")
    if any(s["date"].year != year for s in skips + indirect):
        raise ValueError(f"a direct or indirect skip's date is in {year}, the year of the return")
    if "gst_exemption_used" not in case:
        raise ValueError("a return with direct skips, indirect skips or GST allocations needs gst_exemption_used: the "
                         "GST exemption allocated on earlier returns (Schedule D Part 2 line 2; 0 if none)")
    line1 = registry.rules["fed.gift.gst_direct_skip"].params["gst_exemption"].by_year.get(year)
    if line1 is None:
        raise ValueError(f"Form 709 Schedule D (GST) is not supported for {year}")
    line2 = _d(case["gst_exemption_used"], "gst_exemption_used")
    if line2 < 0 or line2 > line1:
        raise ValueError(f"gst_exemption_used is between 0 and the {year} GST exemption ({line1})")
    line3 = line1 - line2
    left = {r["donee"]: r["exclusion"] for r in rows}   # the donee's exclusion, allocated gift by gift in date order
    unused, items, automatic = line3, [], False
    line5 = line6 = Decimal(0)
    parts3 = []
    events = sorted(skips + indirect, key=lambda s: (s["date"], s["made_by"] != "donor", bool(s.get("indirect_skip"))))
    n = 0
    for day, day_iter in groupby(events, key=lambda s: s["date"]):
        day_events = list(day_iter)
        day_prepared = []
        for s in day_events:
            if s.get("indirect_skip"):
                day_prepared.append((s, Decimal(0), s["share"]))
            else:
                if s.get("in_trust") and not s.get("trust_2642c2"):   # section 2642(c)(2): not a nontaxable gift
                    nontaxable = Decimal(0)
                else:
                    nontaxable = min(s["share"], left[s["donee"]])
                    left[s["donee"]] -= nontaxable
                day_prepared.append((s, nontaxable, s["share"] - nontaxable))
        stated_total = Decimal(0)
        for s, _, net in day_prepared:
            if "gst_exemption" in s:
                kind_label = "indirect skip" if s.get("indirect_skip") else "direct skip"
                cap_label = "transfer" if s.get("indirect_skip") else "net transfer"
                if s["gst_exemption"] > net:
                    raise ValueError(f"{kind_label} to {s['donee']} on {s['date']}: gst_exemption ({s['gst_exemption']}) "
                                     f"is more than the {cap_label} ({net})")
                stated_total += s["gst_exemption"]
        if stated_total > unused:
            raise ValueError(f"the GST exemption allocated is more than the exemption available ({line3}, Schedule D "
                             "Part 2 line 3)")
        unused_for_auto = unused - stated_total
        auto_needing = [(s, net) for s, _, net in day_prepared
                        if "gst_exemption" not in s and not s["gst_election_out"] and net > 0]
        auto_total = sum((net for _, net in auto_needing), Decimal(0))
        if len(auto_needing) >= 2 and 0 < unused_for_auto < auto_total:
            names = ", ".join(s["donee"] for s, _ in auto_needing)
            raise ValueError(f"same-date GST transfers on {day.isoformat()} ({names}): {len(auto_needing)} transfers "
                             f"rely on automatic GST exemption allocation totaling {auto_total}, exceeding the "
                             f"{unused_for_auto} unused exemption available; Treasury Regulation 26.2632-1(b) does not "
                             "prescribe a same-day tie-breaker for lifetime transfers, so give explicit gst_exemption "
                             "(or gst_election_out: true) on each same-date transfer")
        for s, nontaxable, net in day_prepared:
            if s.get("indirect_skip"):   # Schedule A Part 3: no GST tax now; the exemption allocated to it
                if "gst_exemption" in s:
                    allocated, how = s["gst_exemption"], "stated"
                    line6 += allocated
                elif s["gst_election_out"]:
                    allocated, how = Decimal(0), "election out"
                else:   # IRC 2632(c)(1): to the extent necessary to make the inclusion ratio zero
                    allocated, how, automatic = min(net, unused_for_auto), "automatic", True
                    unused_for_auto -= allocated
                    line5 += allocated
                unused -= allocated
                parts3.append({"donee": s["donee"], "date": s["date"].isoformat(), "made_by": s["made_by"],
                               "value": s["share"], "exemption": allocated, "allocation": how})
                continue
            n += 1
            if "gst_exemption" in s:
                allocated = s["gst_exemption"]
            elif s["gst_election_out"]:
                allocated = Decimal(0)
            else:   # IRC 2632(b)(1): to the extent necessary to make the inclusion ratio zero, or all that is left
                allocated, automatic = min(net, unused_for_auto), True
                unused_for_auto -= allocated
            unused -= allocated
            v = Evaluation(registry, year, {"gst_net_transfer": Fact.of(net), "gst_exemption_allocated": Fact.of(allocated)}
                           ).run(["gst_col_d", "gst_inclusion_ratio", "gst_applicable_rate", "gst_tax"], guards=False)
            if v.unresolved or v.abstained:
                raise ValueError(f"direct skip to {s['donee']}: could not figure the GST tax ({_eval_err(v)})")
            items.append({"item": n, "donee": s["donee"], "date": s["date"].isoformat(),
                          "made_by": s["made_by"], "value": s["share"], "nontaxable": nontaxable, "net_transfer": net,
                          "exemption": allocated, "col_d": v.values["gst_col_d"],
                          "inclusion_ratio": v.values["gst_inclusion_ratio"],
                          "applicable_rate": v.values["gst_applicable_rate"], "tax": v.values["gst_tax"],
                          "election_out": s["gst_election_out"]})
    line4 = sum((i["exemption"] for i in items), Decimal(0))
    line6 += late
    line7 = line4 + line5 + line6
    if line7 > line3:
        raise ValueError(f"the GST exemption allocated on this return ({line7}) is more than the exemption available "
                         f"({line3}, Schedule D Part 2 line 3)")
    return {"items": items, "indirect_skips": parts3, "automatic": automatic,
            "tax": sum((i["tax"] for i in items), Decimal(0)),
            "part2": {"line1": line1, "line2": line2, "line3": line3, "line4": line4, "line5": line5,
                      "line6": line6, "line7": line7, "line8": line3 - line7}}
