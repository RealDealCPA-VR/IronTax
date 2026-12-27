"""Form 6252 (installment sale income) from a list of installment sales, for this year's payments.

An installment sale is a dict (Form 6252 line numbers in brackets):

    description           what was sold [1]
    property_type         "capital" (a capital asset, e.g. land held for investment), "nondepreciable" (land and
                          other section 1231 property used in a trade or business), "1245" or "1250"
    date_acquired         "YYYY-MM-DD" [2a]
    date_sold             "YYYY-MM-DD", this year or earlier [2b]
    related_party         required: true if sold to a related party [3] (Part III and the related-party rules
                          for depreciable property are not supported, so true is refused)
    net_investment_income required for "nondepreciable", "1245" and "1250": false when the property was held in a
                          nonpassive trade or business (Form 8960 line 5b)
    selling_price         including mortgages and other debts the buyer assumed, without interest [5]
    debt_assumed          mortgages and other debts the buyer assumed or took the property subject to [6] (0)
    cost                  cost or other basis [8]
    depreciation          allowed or allowable, including section 179 [9] (0)
    expenses              commissions and other expenses of sale [11] (0)
    excluded_home_gain    for a main home, the gain excluded under section 121 [15] (0)
    payments              principal received this year, without interest [21] (0)
    prior_payments        principal received in prior years, including the year-of-sale excess of debt over basis
                          (line 20 of the year of sale) [23] (0; must be 0 in the year of sale)
    macrs_real_property   for "1250": true for 27.5- or 39-year straight-line MACRS real property (required)
    pledged               required when selling_price is over $150,000: true if the installment obligation secures a
                          debt (the pledge rule, refused)
    section_453a_interest required when selling_price is over $150,000: true if interest on the deferred tax is due
                          (refused); false is checked against this year's sales (more than $5 million outstanding)

Rules (Form 6252 instructions; Pub. 537): the section 1245 recapture (Form 4797 Part III) is ordinary income in the
year of sale, goes on line 12 and Form 4797 line 13, and is added to the basis; line 19 is the year-of-sale gross
profit percentage, rounded here to 4 decimals; line 24 is line 22 times line 19; line 26 goes to Form 4797 line 4
(section 1231 property held more than 1 year), Form 4797 line 10 (held 1 year or less) or Schedule D lines 4 and 11
(capital assets). For section 1250 property the unrecaptured section 1250 gain is reported first: the smaller of
line 26 or the unrecaptured gain not yet reported (Instructions for Schedule D, Unrecaptured Section 1250 Gain
Worksheet line 4). A loss, a sale to a related party, a reduced selling price, line 25 recapture (sections 1252,
1254, 1255) and the section 453A interest on deferred tax are refused by name.
"""
from __future__ import annotations
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .form8949 import holding_term

TYPES = ("capital", "nondepreciable", "1245", "1250")
ZERO = Decimal(0)
PLEDGE_AND_453A_PRICE = Decimal(150000)   # "a sales price of over $150,000" (Form 6252 instructions, quoted in i6252-Y)
OUTSTANDING_453A = Decimal(5000000)       # "more than $5 million" (same)


def _d(v, what: str) -> Decimal:
    try:
        return Decimal(str(v))
    except Exception:
        raise ValueError(f"{what}: {v!r} is not an amount") from None


def prepare(sales: list[dict], year: int) -> dict:
    """Lines per sale, and the totals for Form 4797, Schedule D, the section 1250 worksheet and Form 8960."""
    totals = {"f4797_section_1231": ZERO, "f4797_ordinary": ZERO, "f6252_schedule_d_short": ZERO,
              "f6252_schedule_d_long": ZERO, "f6252_unrecaptured_1250": ZERO, "f8960_line5b": ZERO}
    rows, arising = [], ZERO
    for n, s in enumerate(sales, 1):
        what = f"installment sale {n} ({s.get('description', '')})"
        kind = str(s.get("property_type", ""))
        if kind not in TYPES:
            raise ValueError(f"{what}: property_type must be one of {', '.join(TYPES)}")
        if s.get("related_party") is not False:
            raise ValueError(f"{what}: give related_party false; a sale to a related party (Form 6252 Part III and the "
                             "related-party rules for depreciable property) is not supported (TODO 13.15)")
        for key in ("reduced_selling_price", "contingent_payments", "line_25_recapture"):
            if s.get(key):
                raise ValueError(f"{what}: {key.replace('_', ' ')} is not supported (TODO 13.15)")
        try:
            sold = date.fromisoformat(str(s.get("date_sold")))
        except ValueError:
            raise ValueError(f"{what}: date_sold {s.get('date_sold')!r} is not a date (YYYY-MM-DD)") from None
        if sold.year > year:
            raise ValueError(f"{what}: sold in {sold.year}, after {year}")
        term = holding_term(str(s.get("date_acquired")), sold)
        amt = {k: _d(s.get(k, 0), f"{what} {k}") for k in ("debt_assumed", "depreciation", "expenses",
                                                           "excluded_home_gain", "payments", "prior_payments")}
        price, cost = _d(s.get("selling_price"), f"{what} selling_price"), _d(s.get("cost"), f"{what} cost")
        dep = amt["depreciation"]
        if kind in ("capital", "nondepreciable") and dep:
            raise ValueError(f"{what}: {kind} property has no depreciation")
        if amt["excluded_home_gain"] and kind != "capital":
            raise ValueError(f"{what}: a main home exclusion needs property_type capital")
        if kind == "1250" and not s.get("macrs_real_property"):
            raise ValueError(f"{what}: section 1250 recapture of accelerated depreciation or a special allowance is "
                             "not supported; give macrs_real_property true for 27.5- or 39-year straight-line MACRS")
        if sold.year == year and amt["prior_payments"]:
            raise ValueError(f"{what}: prior_payments must be 0 in the year of sale")
        if price > PLEDGE_AND_453A_PRICE:   # Form 6252 instructions: Pledge Rule; Interest on Deferred Tax
            for key in ("pledged", "section_453a_interest"):
                if not isinstance(s.get(key), bool):
                    raise ValueError(f"{what}: the selling price is over $150,000, so give {key} true or false")
                if s[key]:
                    raise ValueError(f"{what}: {key.replace('_', ' ')} is not supported (TODO 13.15)")
        nii = s.get("net_investment_income")
        if kind != "capital" and not isinstance(nii, bool):
            raise ValueError(f"{what}: give net_investment_income true (passive or investment property) or false "
                             "(held in a nonpassive trade or business; Form 8960 line 5b)")
        total_gain = price - (cost + amt["expenses"] - dep)                      # Form 4797 line 24 (2026: 26)
        recapture = min(total_gain, dep) if kind == "1245" and total_gain > 0 else ZERO   # Form 4797 line 25b / 31
        line = {5: price, 6: amt["debt_assumed"], 8: cost, 9: dep, 11: amt["expenses"], 12: recapture}
        line[7] = price - line[6]
        line[10] = cost - dep
        line[13] = line[10] + line[11] + line[12]
        line[14] = price - line[13]
        if line[14] <= 0:
            raise ValueError(f"{what}: line 14 is zero or less; the installment method is only for a gain, so report "
                             "the sale on Form 4797 or Form 8949 instead")
        line[15] = amt["excluded_home_gain"]
        line[16] = line[14] - line[15]
        line[17] = max(ZERO, line[6] - line[13])
        line[18] = line[7] + line[17]
        line[19] = (line[16] / line[18]).quantize(Decimal("0.0001"), ROUND_HALF_UP)
        line[20] = line[17] if sold.year == year else ZERO
        line[21] = amt["payments"]
        line[22] = line[20] + line[21]
        line[23] = amt["prior_payments"]
        if line[22] + line[23] > line[18]:
            raise ValueError(f"{what}: payments to date exceed the contract price (line 18)")
        line[24] = max(ZERO, line[22] * line[19])
        line[25] = ZERO
        line[26] = line[24] - line[25]
        row = {"description": s.get("description", ""), "property_type": kind, "term": term, "lines": line,
               "year_of_sale": sold.year == year, "unrecaptured_1250": ZERO}
        if sold.year == year:
            totals["f4797_ordinary"] += recapture                              # Form 4797 line 13
        if kind == "capital":
            row["to"] = "Schedule D line 4" if term == "short" else "Schedule D line 11"
            totals["f6252_schedule_d_short" if term == "short" else "f6252_schedule_d_long"] += line[26]
        elif term == "short":
            row["to"] = "Form 4797 line 10"
            totals["f4797_ordinary"] += line[26]
        else:
            row["to"] = "Form 4797 line 4"
            totals["f4797_section_1231"] += line[26]
            if kind == "1250":   # Unrecaptured Section 1250 Gain Worksheet line 4: reported first
                unrecaptured = min(dep, total_gain) - recapture
                reported = max(ZERO, line[23] * line[19])
                row["unrecaptured_1250"] = max(ZERO, min(line[26], unrecaptured - reported))
                totals["f6252_unrecaptured_1250"] += row["unrecaptured_1250"]
        if kind != "capital" and not nii:
            totals["f8960_line5b"] -= line[26] + (recapture if sold.year == year else ZERO)
        rows.append(row)
        if sold.year == year and price > PLEDGE_AND_453A_PRICE:
            arising += line[18] - line[22]
    if arising > OUTSTANDING_453A:
        raise ValueError(f"installment obligations over $150,000 arising in {year} and outstanding at its close total "
                         f"{arising}, more than $5 million: interest on the deferred tax (section 453A) is due and is "
                         "not supported (TODO 13.15)")
    return {"rows": rows, "facts": totals}


def next_year(sales: list[dict], prepared: dict) -> tuple[list[dict], list[dict]]:
    """The installment sales with principal still due, for next year: prior_payments becomes this year's lines 22 plus
    23 and payments is left for next year's case to give. Returns (carried, finished)."""
    carried, finished = [], []
    for s, row in zip(sales, prepared["rows"]):
        line = row["lines"]
        paid = line[22] + line[23]
        if paid >= line[18]:
            finished.append({"description": s.get("description", ""), "reason": "contract price received"})
            continue
        nxt = {k: v for k, v in s.items() if k != "payments"}
        nxt["prior_payments"] = paid
        carried.append(nxt)
    return carried, finished
