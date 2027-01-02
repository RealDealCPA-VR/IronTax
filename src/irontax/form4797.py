"""Form 4797 from a list of sales of business property: where each goes (Part I, II or III) and the recapture.

A sale is a dict:

    description         what was sold
    property_type       "1245" (depreciable personal property, amortizable section 197 intangibles), "1250"
                        (depreciable real property) or "nondepreciable" (land and other section 1231 property)
    date_acquired       "YYYY-MM-DD" (or "INHERITED")
    date_sold           "YYYY-MM-DD", in the tax year
    gross_sales_price   column (d) / line 20 (2026: line 22)
    cost                cost or other basis plus expense of sale, column (f) / line 21 (2026: line 23)
    depreciation        depreciation allowed or allowable, including any section 179 deduction and special
                        allowance (default 0)
    macrs_real_property for "1250": true when it is 27.5- or 39-year MACRS real property depreciated straight line
                        with no special allowance, so there is no section 1250 recapture
    additional_depreciation  for other "1250" property (e.g. 15-year land improvements): the depreciation, including
                        any special allowance, over straight-line depreciation (Form 4797 line 26a; 2026: 28a); one of
                        the two is required
    net_investment_income   required: false when the property was held in a trade or business that is not subject
                        to the net investment income tax (nonpassive, not trading in financial instruments), so its
                        gain or loss goes on Form 8960 line 5b; true for passive or investment property
    condemnation        true for property condemned or sold under threat of condemnation (an involuntary conversion
                        other than a casualty or theft); gross_sales_price is then the net condemnation award (the award,
                        amounts paid to a mortgage holder included, less the expenses of getting it; Pub. 544)
    replacement_cost    with condemnation, to elect to postpone the gain (section 1033): the cost of property similar
                        or related in service or use bought within the replacement period. The gain is reported up to
                        the unspent part of the award, and the replacement property's basis is its cost less the
                        postponed gain. Section 1245 recapture is limited to that reported gain plus replacement_other_fmv
                        (the FMV of replacement property that is not depreciable personal property; default 0)

Placement (Instructions for Form 4797): held 1 year or less goes to Part II line 10 (2026: 11). Held more than
1 year: depreciable property sold at a gain goes to Part III, where section 1245 recapture is the smaller of the
gain or the depreciation (line 25b; 2026: 27b) and the rest is section 1231 gain on line 6; MACRS straight-line
real property has no section 1250 recapture (line 26g; 2026: 28g = 0), and the smaller of its depreciation or
gain is unrecaptured section 1250 gain (Schedule D worksheet line 1). Other property held more than 1 year, and
depreciable property sold at a loss, goes to Part I line 2. Other section 1250 property recaptures its additional
depreciation (line 26a-26b: 100% of the smaller of the gain or the depreciation over straight line), and the rest of
the smaller of its depreciation or gain is unrecaptured section 1250 gain. Casualties,
installment sales and like-kind exchanges given here raise ValueError (use installment_sales or like_kind_exchanges).
Replacement property bought from a related person (replacement_from_related_person: true) postpones nothing when the
realized gain on all of the year's involuntary conversions with a gain (condemnations here and casualties and thefts
on Form 4684) is more than $100,000, unless the related person bought it from an unrelated person within the
replacement period (related_acquired_from_unrelated: true) (section 1033(i); Pub. 544). Section 1250 property with
depreciation whose gain is partly postponed takes the section 1250(d)(4) limit: replacement_other_fmv is then the part
of replacement_cost spent on property that is not section 1250 property, and replacement_stock_fmv the FMV of stock
bought to acquire control of a corporation (section 1033(a)(2)(A)), part of it.
"""
from __future__ import annotations
from datetime import date
from decimal import Decimal

from .form8949 import holding_term
from .money import D

TYPES = ("1245", "1250", "nondepreciable")
REPLACEMENT_KEYS = {"replacement_cost", "replacement_other_fmv", "replacement_from_related_person",
                    "related_acquired_from_unrelated", "replacement_stock_fmv"}
SALE_KEYS = {"description", "property_type", "date_acquired", "date_sold", "gross_sales_price", "cost", "depreciation",
             "macrs_real_property", "additional_depreciation", "net_investment_income", "condemnation", "casualty",
             "installment", "like_kind_exchange", "term"} | REPLACEMENT_KEYS
RELATED_GAIN_LIMIT = Decimal(100000)   # section 1033(i)(2)(C)


def _d(v, what: str) -> Decimal:
    try:
        return D(v)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what}: {v!r} is not an amount (must be finite)") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what}: {v!r} is not an amount") from None


def part3_split(kind: str, gain: Decimal, dep: Decimal, additional: Decimal = Decimal(0)) -> tuple:
    """Part III for a gain on depreciated property held more than 1 year: (the ordinary recapture, the unrecaptured
    section 1250 gain). Section 1245: the smaller of the gain or the depreciation (line 25b; 2026: 27b); section 1250:
    the smaller of the gain or the additional depreciation (line 26b; 2026: 28b), and the rest of the depreciation in
    the gain is unrecaptured section 1250 gain."""
    if kind == "1245":
        return min(gain, dep), Decimal(0)
    recapture = min(gain, additional)
    return recapture, min(gain, dep) - recapture


def section_1033(gain: Decimal, realized: Decimal, replacement_cost: Decimal, kind: str = "nondepreciable",
                 dep: Decimal = Decimal(0), other_fmv: Decimal = Decimal(0)) -> Decimal:
    """The gain still reported when the gain on an involuntary conversion is postponed (section 1033; Pub. 544,
    Pub. 547): the gain up to the unspent part of the amount realized. Section 1245 property reports at least its
    recapture, limited to that gain plus the FMV of replacement property that is not section 1245 property
    (section 1245(b)(4))."""
    reported = min(gain, max(Decimal(0), realized - replacement_cost))
    if kind == "1245" and dep:
        reported = max(reported, min(dep, gain, reported + other_fmv))
    return reported


def section_1250_d4(gain: Decimal, reported: Decimal, dep: Decimal, additional: Decimal, cost_1250: Decimal,
                    stock_fmv: Decimal) -> tuple:
    """Section 1250(d)(4) for section 1250 property with depreciation whose gain is partly postponed under section
    1033(a)(2): (the gain recognized, the section 1250 recapture, the unrecaptured section 1250 gain, the additional
    depreciation carried to the section 1250 property acquired). The recapture subsection (a) would take into account
    (the gain up to the additional depreciation) is limited to the greater of the gain recognized plus the FMV of stock
    bought ((A)(i), (B)) or that recapture less the cost of the section 1250 property bought ((A)(ii), (C)); recapture
    over the gain otherwise recognized is recognized too. The unrecaptured section 1250 gain is the same limit with all
    the depreciation as additional depreciation (section 1(h)(6)), less the recapture, up to the gain recognized less
    the recapture. What the limit leaves out carries over as additional depreciation ((E))."""
    def limited(amount: Decimal) -> Decimal:
        return min(amount, max(reported + stock_fmv, amount - cost_1250))
    recapture = limited(min(gain, additional))
    recognized = max(reported, recapture)
    unrecaptured = max(Decimal(0), min(limited(min(gain, dep)), recognized) - recapture)
    return recognized, recapture, unrecaptured, min(gain, additional) - recapture


def replacement_stock(s: dict, what: str, kind: str, other: Decimal) -> Decimal:
    """replacement_stock_fmv: only for section 1250 property, from 0 to replacement_other_fmv."""
    if "replacement_stock_fmv" not in s:
        return Decimal(0)
    if kind != "1250":
        raise ValueError(f"{what}: replacement_stock_fmv is for section 1250 property (section 1250(d)(4)(B))")
    stock = _d(s["replacement_stock_fmv"], f"{what} replacement_stock_fmv")
    if not 0 <= stock <= other:
        raise ValueError(f"{what}: replacement_stock_fmv must be from 0 to replacement_other_fmv (stock is not "
                         "section 1250 property)")
    return stock


def related_person_bars(s: dict, what: str, involuntary: Decimal) -> bool:
    """Section 1033(i) for an individual: replacement property bought from a related person postpones nothing when the
    year's realized gain on all involuntarily converted property with a gain is more than $100,000, unless the related
    person bought it from an unrelated person within the replacement period."""
    related = s.get("replacement_from_related_person", False)
    bought = s.get("related_acquired_from_unrelated", False)
    for key, x in (("replacement_from_related_person", related), ("related_acquired_from_unrelated", bought)):
        if not isinstance(x, bool):
            raise ValueError(f"{what}: {key} is true or false")
    if bought and not related:
        raise ValueError(f"{what}: related_acquired_from_unrelated goes with replacement_from_related_person: true")
    return related and not bought and involuntary > RELATED_GAIN_LIMIT


def condemned_gains(sales: list, year: int) -> Decimal:
    """The realized gain (before any postponement) on the condemnations among the sales that have a gain."""
    stripped = [{k: v for k, v in s.items() if k not in REPLACEMENT_KEYS} if isinstance(s, dict) else s for s in sales]
    return sum((r["gain"] for r in prepare(stripped, year)["rows"] if r.get("condemnation") and r["gain"] > 0),
               Decimal(0))


def _condemnation(s: dict, what: str, kind: str, price: Decimal, gain: Decimal, dep: Decimal, row: dict,
                  involuntary: Decimal = Decimal(0), additional: Decimal = Decimal(0), term: str = "long") -> None:
    """For a condemnation, mark the row and, with replacement_cost, put the gain reported and postponed under
    section 1033 and the replacement property's basis on it."""
    condemned = s.get("condemnation", False)
    if not isinstance(condemned, bool):
        raise ValueError(f"{what}: condemnation is true or false")
    extra = REPLACEMENT_KEYS & set(s)
    if not condemned:
        if extra:
            raise ValueError(f"{what}: {', '.join(sorted(extra))} go with condemnation: true")
        return
    row["condemnation"] = True
    if "replacement_cost" not in s:
        if extra:
            raise ValueError(f"{what}: give replacement_cost to postpone the gain")
        return
    if gain <= 0:
        raise ValueError(f"{what}: only a gain can be postponed; leave replacement_cost out (a condemnation loss is "
                         "reported in the year it happened)")
    cost = _d(s["replacement_cost"], f"{what} replacement_cost")
    other = _d(s.get("replacement_other_fmv", 0), f"{what} replacement_other_fmv")
    if cost < 0 or not 0 <= other <= cost:
        raise ValueError(f"{what}: replacement_cost must be 0 or more and replacement_other_fmv from 0 to it")
    stock = replacement_stock(s, what, kind, other)
    if related_person_bars(s, what, involuntary):   # section 1033(i): the whole gain is reported
        row.update(reported_gain=gain, replacement_cost=cost, replacement_other_fmv=other, postponed_gain=Decimal(0),
                   replacement_basis=cost, related_person_rule=True)
        return
    reported = section_1033(gain, price, cost, kind, dep, other)
    if kind == "1250" and dep and reported < gain:   # section 1250(d)(4); held 1 year or less: all depreciation
        reported, recapture, unrecaptured, carried = section_1250_d4(
            gain, reported, dep, dep if term == "short" else additional, cost - other, stock)
        row.update(_d4=(recapture, unrecaptured), additional_depreciation_carried=carried)
    row.update(reported_gain=reported, replacement_cost=cost, replacement_other_fmv=other,
               postponed_gain=gain - reported, replacement_basis=cost - (gain - reported))


def prepare(sales: list[dict], year: int, other_involuntary_gain: Decimal = Decimal(0)) -> dict:
    """Rows per sale, the Form 4797 totals and the facts for rule fed.ind.form_4797. other_involuntary_gain is the
    realized gain on the year's casualties and thefts with a gain (Form 4684), for the section 1033(i) test."""
    if not isinstance(sales, list):
        raise ValueError("property_sales must be a list of sales")
    involuntary = Decimal(0)
    if any(isinstance(s, dict) and s.get("replacement_from_related_person") for s in sales):
        involuntary = other_involuntary_gain + condemned_gains(sales, year)
    totals = {"f4797_section_1231": Decimal(0), "f4797_ordinary": Decimal(0),
              "f4797_unrecaptured_1250_property": Decimal(0), "f8960_line5b": Decimal(0)}
    rows = []
    part3 = 2026 <= year  # line numbers moved in the 2026 form
    for n, s in enumerate(sales, 1):
        if not isinstance(s, dict):
            raise ValueError(f"sale {n}: must be an object")
        what = f"sale {n} ({s.get('description', '')})"
        unknown = set(s) - SALE_KEYS
        if unknown:
            raise ValueError(f"{what}: unknown keys {sorted(unknown)}; valid keys: {sorted(SALE_KEYS)}")
        kind = str(s.get("property_type", ""))
        if kind not in TYPES:
            raise ValueError(f"{what}: property_type must be one of {', '.join(TYPES)}")
        for flag in ("casualty", "installment", "like_kind_exchange", "macrs_real_property"):
            if flag in s and not isinstance(s[flag], bool):
                raise ValueError(f"{what}: {flag} must be true or false")
        if s.get("casualty"):
            raise ValueError(f"{what}: a casualty or theft goes in the case's casualties list (Form 4684 Section B), "
                             "not property_sales")
        for key in ("installment", "like_kind_exchange"):
            if s.get(key):
                raise ValueError(f"{what}: a {key.replace('_', ' ')} goes in the case's "
                                 f"{'installment_sales' if key == 'installment' else 'like_kind_exchanges'} list, "
                                 "not property_sales")
        try:
            sold = date.fromisoformat(str(s.get("date_sold")))
        except ValueError:
            raise ValueError(f"{what}: date_sold {s.get('date_sold')!r} is not a date (YYYY-MM-DD)") from None
        if sold.year != year:
            raise ValueError(f"{what}: sold in {sold.year}, not {year}")
        try:
            term = holding_term(str(s.get("date_acquired")), sold, s.get("term"))
        except ValueError as e:
            raise ValueError(f"{what}: {e}") from None
        price = _d(s.get("gross_sales_price"), f"{what} gross_sales_price")
        cost = _d(s.get("cost"), f"{what} cost")
        dep = _d(s.get("depreciation", 0), f"{what} depreciation")
        if price < 0 or cost < 0 or dep < 0:
            raise ValueError(f"{what}: gross_sales_price, cost and depreciation cannot be negative")
        if kind == "nondepreciable" and dep:
            raise ValueError(f"{what}: nondepreciable property has no depreciation")
        if "additional_depreciation" in s:
            if kind != "1250":
                raise ValueError(f"{what}: additional_depreciation is only for section 1250 property")
            if s.get("macrs_real_property"):
                raise ValueError(f"{what}: straight-line MACRS real property (macrs_real_property: true) has no "
                                 "additional_depreciation; leave it out or set macrs_real_property false")
        additional = Decimal(0)
        if kind == "1250" and not s.get("macrs_real_property"):
            if "additional_depreciation" not in s:
                raise ValueError(f"{what}: give macrs_real_property true (27.5- or 39-year straight-line MACRS real "
                                 "property) or additional_depreciation (Form 4797 line 26a; 2026: 28a)")
            additional = _d(s["additional_depreciation"], f"{what} additional_depreciation")
            if not 0 <= additional <= dep:
                raise ValueError(f"{what}: additional_depreciation must be from 0 to the depreciation")
        nii = s.get("net_investment_income")
        if not isinstance(nii, bool):
            raise ValueError(f"{what}: give net_investment_income true (passive or investment property) or false "
                             "(held in a nonpassive trade or business; Form 8960 line 5b)")
        gain = price - (cost - dep)
        row = {"description": s.get("description", ""), "property_type": kind, "term": term, "gain": gain,
               "recapture": Decimal(0), "section_1231": Decimal(0), "ordinary": Decimal(0),
               "unrecaptured_1250": Decimal(0)}
        _condemnation(s, what, kind, price, gain, dep, row, involuntary, additional, term)
        taxable = row.get("reported_gain", gain)   # less any gain postponed under section 1033
        if term == "short":
            row["part"], row["ordinary"] = ("II, line 11" if part3 else "II, line 10"), taxable
        elif kind != "nondepreciable" and taxable > 0:
            row["part"] = "III"
            row["recapture"], row["unrecaptured_1250"] = row.pop("_d4", None) or part3_split(kind, taxable, dep,
                                                                                               additional)
            row["ordinary"] = row["recapture"]
            row["section_1231"] = taxable - row["recapture"]
        else:
            row["part"], row["section_1231"] = "I, line 2", taxable
        totals["f4797_section_1231"] += row["section_1231"]
        totals["f4797_ordinary"] += row["ordinary"]
        totals["f4797_unrecaptured_1250_property"] += row["unrecaptured_1250"]
        if not nii:
            totals["f8960_line5b"] -= taxable
        row.pop("_d4", None)
        rows.append(row)
    return {"rows": rows, "facts": totals}
