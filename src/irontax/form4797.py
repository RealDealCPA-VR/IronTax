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
A postponed gain on section 1250 property with depreciation, or replacement property bought from a related person,
is refused (not figured).
"""
from __future__ import annotations
from datetime import date
from decimal import Decimal

from .form8949 import holding_term

TYPES = ("1245", "1250", "nondepreciable")


def _d(v, what: str) -> Decimal:
    try:
        return Decimal(str(v))
    except Exception:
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


def _condemnation(s: dict, what: str, kind: str, price: Decimal, gain: Decimal, dep: Decimal, row: dict):
    """None unless the sale is a condemnation; then the gain postponed under section 1033 (0 when none is), with the
    reported gain, the replacement cost and its basis on the row."""
    condemned = s.get("condemnation", False)
    if not isinstance(condemned, bool):
        raise ValueError(f"{what}: condemnation is true or false")
    extra = {"replacement_cost", "replacement_other_fmv", "replacement_from_related_person"} & set(s)
    if not condemned:
        if extra:
            raise ValueError(f"{what}: {', '.join(sorted(extra))} go with condemnation: true")
        return None
    row["condemnation"] = True
    if "replacement_cost" not in s:
        if extra:
            raise ValueError(f"{what}: give replacement_cost to postpone the gain")
        return Decimal(0)
    if gain <= 0:
        raise ValueError(f"{what}: only a gain can be postponed; leave replacement_cost out (a condemnation loss is "
                         "reported in the year it happened)")
    if s.get("replacement_from_related_person"):
        raise ValueError(f"{what}: replacement property bought from a related person (Pub. 544) is not figured "
                         "(TODO 13.15)")
    cost = _d(s["replacement_cost"], f"{what} replacement_cost")
    other = _d(s.get("replacement_other_fmv", 0), f"{what} replacement_other_fmv")
    if cost < 0 or not 0 <= other <= cost:
        raise ValueError(f"{what}: replacement_cost must be 0 or more and replacement_other_fmv from 0 to it")
    reported = min(gain, max(Decimal(0), price - cost))   # the gain up to the unspent part of the amount realized
    if kind == "1250" and dep and reported < gain:
        raise ValueError(f"{what}: a postponed gain on depreciated section 1250 property (the section 1250(d)(4) limit) "
                         "is not figured (TODO 13.15)")
    row.update(reported_gain=reported, replacement_cost=cost, replacement_other_fmv=other)
    if reported == gain:
        row.update(postponed_gain=Decimal(0), replacement_basis=cost)
        return Decimal(0)
    return gain - reported


def prepare(sales: list[dict], year: int) -> dict:
    """Rows per sale, the Form 4797 totals and the facts for rule fed.ind.form_4797."""
    totals = {"f4797_section_1231": Decimal(0), "f4797_ordinary": Decimal(0),
              "f4797_unrecaptured_1250_property": Decimal(0), "f8960_line5b": Decimal(0)}
    rows = []
    part3 = 2026 <= year  # line numbers moved in the 2026 form
    for n, s in enumerate(sales, 1):
        what = f"sale {n} ({s.get('description', '')})"
        kind = str(s.get("property_type", ""))
        if kind not in TYPES:
            raise ValueError(f"{what}: property_type must be one of {', '.join(TYPES)}")
        if s.get("casualty"):
            raise ValueError(f"{what}: a casualty or theft goes in the case's casualties list (Form 4684 Section B), "
                             "not property_sales")
        for key in ("installment", "like_kind_exchange"):
            if s.get(key):
                raise ValueError(f"{what}: a {key.replace('_', ' ')} is not supported yet (TODO 13.15)")
        try:
            sold = date.fromisoformat(str(s.get("date_sold")))
        except ValueError:
            raise ValueError(f"{what}: date_sold {s.get('date_sold')!r} is not a date (YYYY-MM-DD)") from None
        if sold.year != year:
            raise ValueError(f"{what}: sold in {sold.year}, not {year}")
        term = holding_term(str(s.get("date_acquired")), sold)
        price = _d(s.get("gross_sales_price"), f"{what} gross_sales_price")
        cost = _d(s.get("cost"), f"{what} cost")
        dep = _d(s.get("depreciation", 0), f"{what} depreciation")
        if kind == "nondepreciable" and dep:
            raise ValueError(f"{what}: nondepreciable property has no depreciation")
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
        postponed = _condemnation(s, what, kind, price, gain, dep, row)
        if postponed:   # section 1033: only the gain up to the unspent award is reported (Pub. 544)
            reported = row["reported_gain"]
            if term == "short":
                row.update(part="II, line 11" if part3 else "II, line 10", ordinary=reported)
            else:
                recapture = Decimal(0)
                if kind == "1245":   # limited to the reported gain plus the FMV of other replacement property
                    recapture = min(dep, gain, reported + row["replacement_other_fmv"])
                    reported = max(reported, recapture)
                row.update(part="I, line 2" if kind == "nondepreciable" else "III", recapture=recapture,
                           ordinary=recapture, section_1231=reported - recapture)
            row.update(reported_gain=reported, postponed_gain=gain - reported,
                       replacement_basis=row["replacement_cost"] - (gain - reported))
            totals["f4797_section_1231"] += row["section_1231"]
            totals["f4797_ordinary"] += row["ordinary"]
            if not nii:
                totals["f8960_line5b"] -= reported
            rows.append(row)
            continue
        if term == "short":
            row["part"], row["ordinary"] = ("II, line 11" if part3 else "II, line 10"), gain
        elif kind != "nondepreciable" and gain > 0:
            row["part"] = "III"
            row["recapture"], row["unrecaptured_1250"] = part3_split(kind, gain, dep, additional)
            row["ordinary"] = row["recapture"]
            row["section_1231"] = gain - row["recapture"]
        else:
            row["part"], row["section_1231"] = "I, line 2", gain
        totals["f4797_section_1231"] += row["section_1231"]
        totals["f4797_ordinary"] += row["ordinary"]
        totals["f4797_unrecaptured_1250_property"] += row["unrecaptured_1250"]
        if not nii:
            totals["f8960_line5b"] -= gain
        rows.append(row)
    return {"rows": rows, "facts": totals}
