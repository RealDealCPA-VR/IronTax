"""Form 6252 (installment sale income) from a list of installment sales, for this year's payments.

An installment sale is a dict (Form 6252 line numbers in brackets):

    description           what was sold [1]
    property_type         "capital" (a capital asset, e.g. land held for investment), "nondepreciable" (land and
                          other section 1231 property used in a trade or business), "1245" or "1250"
    date_acquired         "YYYY-MM-DD" [2a]
    date_sold             "YYYY-MM-DD", this year or earlier [2b]
    related_party         required: true if sold to a related party (section 453(f)(1): spouse, child, grandchild,
                          parent, sibling, or a related corporation, S corporation, partnership, estate or trust) [3]
    buyer_can_depreciate  required when related_party: true when the property is depreciable in the buyer's hands and
                          the buyer is a related person under section 453(g)(3). The installment method is then not
                          available (refused: report the sale on Form 4797 or Form 8949) unless no_tax_avoidance
    no_tax_avoidance      true when you can show the IRS that tax avoidance was not a principal purpose (453(g)(2))
    second_disposition    required when related_party, from the year of sale through 2 years after it, unless the
                          final payment came this year [28]: false when the related party did not resell or dispose
                          of the property this year, else {"amount_realized": the cumulative amount the related party
                          realized (or the FMV) [30], "exception": "a"-"e" when a line 29 box applies}
    net_investment_income required for "nondepreciable", "1245" and "1250": false when the property was held in a
                          nonpassive trade or business (Form 8960 line 5b)
    selling_price         including mortgages and other debts the buyer assumed, without interest [5]
    debt_assumed          mortgages and other debts the buyer assumed or took the property subject to [6] (0)
    cost                  cost or other basis [8]
    depreciation          allowed or allowable, including section 179 [9] (0)
    expenses              commissions and other expenses of sale [11] (0)
    excluded_home_gain    for a main home, the gain excluded under section 121 [15] (0)
    home_office_within_dwelling for a "capital" main home: true when part of it was used for business or rental
                          within the dwelling unit (a home office, a rented spare bedroom; Pub. 523, Property Used
                          Partly for Business or Rental) and depreciation was claimed. The gain is not allocated, but
                          the gain equal to the depreciation after May 6, 1997 can't be excluded: excluded_home_gain is
                          at most line 14 less the depreciation, and the depreciation is unrecaptured section 1250 gain
                          reported first from each payment (Instructions for Schedule D, Unrecaptured Section 1250 Gain
                          Worksheet line 12, Installment sales). Straight-line depreciation only (macrs_real_property
                          true). A separate part used for business or rental (a duplex's other unit, a farm) is a sale
                          of its own: give it as another installment sale
    contingent_payments   for a contingent payment sale (the selling price can't be determined by the end of the year
                          of sale): {"stated_maximum": true when the agreement fixes the most you can receive, given
                          as selling_price, "adequate_stated_interest": true when interest at or above the test rate
                          is payable in addition to the price, "maximum_reduced": true once the maximum has been
                          reduced}. The stated maximum is then the selling price (Temporary Regulations section
                          15a.453-1(c)(2)(i)); with other interest it is refused by name. Line 4 is "No". After the year
                          of sale a reduced maximum adds "reduced_maximum" (the maximum as reduced, without interest) and
                          "prior_income" (the gain reported in earlier years): the gross profit ratio is recomputed for
                          this year's payments, (reduced maximum - line 13 - prior_income) / (reduced maximum - payments
                          of earlier years), a percentage to 5 decimal places as in the regulation's examples
                          (Example (2) of (c)(2)(iii) then comes out to the dollar); next_year adds this year's gain to prior_income. Capital or
                          nondepreciable property without debt assumed, a home exclusion, a like-kind exchange, the
                          pledge rule, section 453A interest or line 25 recapture; a maximum reduced below the basis not
                          yet recovered (a loss) is refused by name. Without a stated maximum: {"stated_maximum": false, "fixed_period_years": the most years
                          in which payments may be received, or null when the agreement fixes none, "basis_recovered":
                          the basis recovered in earlier years (0 in the year of sale; next_year carries it)}, and no
                          selling_price. The basis (with selling expenses) is recovered in equal annual increments over
                          the fixed period, an unrecovered part carried to the next year (15a.453-1(c)(3)(i)), or with
                          no fixed period over 15 years from the sale, an unrecovered part reallocated in level amounts
                          over the rest of the 15 years and carried on after them ((c)(4)). The gain is the payment less
                          the basis recovered, on line 24 with a schedule showing it (Form 6252 instructions, line 5).
                          Capital or nondepreciable property only, without debt assumed, a home exclusion, a like-kind
                          exchange, the pledge rule, section 453A interest or line 25 recapture; an allocation that
                          follows a varying arithmetic component, a loss in the final payment year and payments after
                          the fixed period are refused by name.
    like_kind_fmv         for a like-kind exchange with an installment note (filled in from Form 8824): the FMV of the
                          like-kind property received, in the selling price but taken out of the contract price and
                          not a payment (section 453(f)(6); Pub. 537, Like-Kind Exchange) (0)
    like_kind_deferred_gain the gain the exchange postpones (Form 8824 line 24), taken out of the gross profit (0)
    payments              principal received this year, without interest [21] (0)
    prior_payments        principal received in prior years, including the year-of-sale excess of debt over basis
                          (line 20 of the year of sale) [23] (0; must be 0 in the year of sale)
    macrs_real_property   for "1250": true for 27.5- or 39-year straight-line MACRS real property (required)
    pledged               required when selling_price is over $150,000: true if the installment obligation secures a
                          debt this year (the pledge rule; not for personal-use or farm property or timeshares)
    pledge_proceeds       when pledged: the net proceeds of the secured debt, treated as a payment on line 21, up to
                          the contract price less the payments received before the debt was obtained
    payments_before_pledge when pledged: the part of payments received this year before the debt was obtained (0)
    section_453a_interest required when selling_price is over $150,000: true if interest on the deferred tax is due.
                          In the year of sale it must agree with this year's sales: obligations arising this year
                          from sales over $150,000 and outstanding at its close total more than $5 million
    section_453a_exception "farm" or "personal_use" when the interest rules don't apply (the sale is left out of the
                          $5 million total and owes no interest)
    section_453a_percentage after the year of sale, with section_453a_interest: the applicable percentage figured in
                          the year of sale (next_year carries it)
    line_25_recapture     ordinary income recapture on section 1252, 1254 or 1255 property not yet reported (Form 4797
                          line 27c, 28b or 29b in the year of sale), or what remains of it later (next_year carries it);
                          also recapture remaining on section 1245 or 1250 property sold before June 7, 1984 [25] (0)
    reduced_selling_price after the year of sale, when the buyer and seller later reduced the price (2024 and 2025):
                          {"selling_price": the reduced price [Worksheet B line 1], "year": the year of the reduction,
                          "prior_income": installment sale income reported before that year [line 7],
                          "future_installments": the principal still due when the price was reduced [line 9]}

Rules (Form 6252 instructions; Pub. 537): the section 1245 recapture (Form 4797 Part III) is ordinary income in the
year of sale, goes on line 12 and Form 4797 line 13, and is added to the basis; line 19 is the year-of-sale gross
profit percentage, rounded here to 4 decimals; line 24 is line 22 times line 19; line 26 goes to Form 4797 line 4
(section 1231 property held more than 1 year), Form 4797 line 10 (held 1 year or less) or Schedule D lines 4 and 11
(capital assets). For section 1250 property the unrecaptured section 1250 gain is reported first: the smaller of
line 26 or the unrecaptured gain not yet reported (Instructions for Schedule D, Unrecaptured Section 1250 Gain
Worksheet line 4). A loss is refused by name; a contingent payment sale only with a stated maximum selling price.
Line 25 is the section 1252, 1254 or 1255 recapture not yet reported, at most line 24; it goes to Form 4797 line 15
and the excess waits for later years (with a related party, section 1250 property, a reduced price or section 453A
interest it is refused). A selling price reduced after the year of sale (Pub. 537, Selling Price Reduced)
replaces line 19 with Worksheet B's new gross profit percentage, (reduced price - line 13 - income reported before
the reduction) / the installments still due, kept to 10 decimal places (line 19 is "rounded to at least 4
digits") so the Pub. 537 example comes out to the dollar; the contract price falls by the reduction. With a related
party, section 1250 property, a home exclusion, the pledge rule or section 453A interest it is refused. Pledge rule: the net proceeds of a debt secured by the obligation are a payment
(line 21) up to the contract price less earlier payments; later payments on the obligation that the proceeds
already counted are left out of payments (they are on line 23). Interest on deferred tax (section 453A, Pub. 537):
the applicable percentage is (aggregate - $5 million) / aggregate for the obligations arising this year from sales
over $150,000, and the unrecognized gain at the close of the year (contract price less payments to date, times
line 19) is priced by rule fed.ind.section_453a_interest; for section 1250 property the unrecaptured section 1250 gain
not yet reported is priced at 25% (IRC 453A(c)(3) with 1(h)(1)(E)), the rest at 20%. Part III (a second disposition by a
related party): line 32 is the smaller of the amount realized or the year-of-sale contract price, line 33 lines 22
plus 23, line 34 the excess, line 35 line 34 times line 19; line 36 is zero (the recapture was income in the year of
sale) and line 37 goes where line 26 goes. Next year line 34 is a payment of a prior year (line 23).
"""
from __future__ import annotations
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .form8949 import holding_term
from .money import D

TYPES = ("capital", "nondepreciable", "1245", "1250")
SALE_KEYS = {"description", "property_type", "date_acquired", "date_sold", "related_party", "buyer_can_depreciate",
             "no_tax_avoidance", "second_disposition", "net_investment_income", "selling_price", "debt_assumed",
             "cost", "depreciation", "expenses", "excluded_home_gain", "home_office_within_dwelling",
             "contingent_payments", "like_kind_fmv", "like_kind_deferred_gain", "payments", "prior_payments",
             "macrs_real_property", "pledged", "pledge_proceeds", "payments_before_pledge", "section_453a_interest",
             "section_453a_exception", "section_453a_percentage", "line_25_recapture", "reduced_selling_price", "term"}
ZERO = Decimal(0)
PLEDGE_AND_453A_PRICE = Decimal(150000)   # "a sales price of over $150,000" (Form 6252 instructions, quoted in i6252-Y)
OUTSTANDING_453A = Decimal(5000000)       # "more than $5 million" (same)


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


def prepare(sales: list[dict], year: int) -> dict:
    """Lines per sale, and the totals for Form 4797, Schedule D, the section 1250 worksheet and Form 8960."""
    if not isinstance(sales, list):
        raise ValueError("installment_sales must be a list of installment sales")
    totals = {"f4797_section_1231": ZERO, "f4797_ordinary": ZERO, "f6252_schedule_d_short": ZERO,
              "f6252_schedule_d_long": ZERO, "f6252_unrecaptured_1250": ZERO, "f8960_line5b": ZERO,
              "unrecaptured_1250_other": ZERO}
    rows, arising = [], ZERO
    for n, s in enumerate(sales, 1):
        if not isinstance(s, dict):
            raise ValueError(f"installment sale {n}: must be an object")
        what = f"installment sale {n} ({s.get('description', '')})"
        unknown = set(s) - SALE_KEYS
        if unknown:
            raise ValueError(f"{what}: unknown keys {sorted(unknown)}; valid keys: {sorted(SALE_KEYS)}")
        kind = str(s.get("property_type", ""))
        if kind not in TYPES:
            raise ValueError(f"{what}: property_type must be one of {', '.join(TYPES)}")
        for flag in ("no_tax_avoidance", "macrs_real_property", "pledged", "section_453a_interest"):
            if flag in s and not isinstance(s[flag], bool):
                raise ValueError(f"{what}: {flag} must be true or false")
        related = s.get("related_party")
        if not isinstance(related, bool):
            raise ValueError(f"{what}: give related_party true or false (a sale to a related party, line 3)")
        if related:
            if not isinstance(s.get("buyer_can_depreciate"), bool):
                raise ValueError(f"{what}: a sale to a related party: give buyer_can_depreciate true or false (property "
                                 "depreciable by a related person under section 453(g)(3))")
            if s["buyer_can_depreciate"] and s.get("no_tax_avoidance") is not True:
                raise ValueError(f"{what}: a sale of depreciable property to a related person can't use the installment "
                                 "method: all payments to be received are considered received in the year of sale. "
                                 "Report it as a sale (property_sales or transactions), or give no_tax_avoidance true")
        contingent = s.get("contingent_payments")
        no_maximum = isinstance(contingent, dict) and contingent.get("stated_maximum") is False
        if no_maximum:   # Temporary Regulations section 15a.453-1(c)(3) and (4)
            if set(contingent) != {"stated_maximum", "fixed_period_years", "basis_recovered"}:
                raise ValueError(f"{what}: a contingent payment sale without a stated maximum selling price: "
                                 "contingent_payments is {stated_maximum: false, fixed_period_years (null when the "
                                 "agreement fixes no period), basis_recovered (in earlier years)}")
            if related or s.get("reduced_selling_price") is not None:
                raise ValueError(f"{what}: a contingent payment sale to a related party or with a reduced selling "
                                 "price is not supported (TODO 13.30)")
        elif contingent:   # Temporary Regulations section 15a.453-1(c)
            keys = {"stated_maximum", "adequate_stated_interest", "maximum_reduced"}
            if isinstance(contingent, dict) and contingent.get("maximum_reduced") is True:
                keys |= {"reduced_maximum", "prior_income"}
            if not isinstance(contingent, dict) or set(contingent) != keys:
                raise ValueError(f"{what}: contingent_payments is {{stated_maximum, adequate_stated_interest, "
                                 "maximum_reduced}, each true or false, with reduced_maximum and prior_income when "
                                 "maximum_reduced is true")
            if contingent["stated_maximum"] is not True:
                raise ValueError(f"{what}: contingent_payments stated_maximum is true or false")
            if contingent["maximum_reduced"] not in (True, False):
                raise ValueError(f"{what}: contingent_payments maximum_reduced is true or false")
            if contingent["adequate_stated_interest"] is not True:
                raise ValueError(f"{what}: a contingent payment sale whose interest is not stated at or above the "
                                 "test rate in addition to the price (the price-interest recomputation rule of "
                                 "15a.453-1(c)(2)(ii), which needs the section 483 interest components) is not "
                                 "supported (TODO 13.30)")
            if contingent["maximum_reduced"] and (str(s.get("property_type")) not in ("capital", "nondepreciable")
                                                  or any(s.get(k) for k in ("debt_assumed", "depreciation",
                                                                            "excluded_home_gain", "like_kind_fmv",
                                                                            "like_kind_deferred_gain", "pledged",
                                                                            "section_453a_interest",
                                                                            "line_25_recapture"))):
                raise ValueError(f"{what}: a reduced stated maximum is figured for capital or nondepreciable property "
                                 "without debt assumed, a home exclusion, a like-kind exchange, the pledge rule, "
                                 "section 453A interest or line 25 recapture (TODO 13.30)")
            if related or s.get("reduced_selling_price") is not None:
                raise ValueError(f"{what}: a contingent payment sale to a related party or with a reduced selling "
                                 "price is not supported (TODO 13.30)")
        try:
            sold = date.fromisoformat(str(s.get("date_sold")))
        except ValueError:
            raise ValueError(f"{what}: date_sold {s.get('date_sold')!r} is not a date (YYYY-MM-DD)") from None
        if sold.year > year:
            raise ValueError(f"{what}: sold in {sold.year}, after {year}")
        try:
            term = holding_term(str(s.get("date_acquired")), sold, s.get("term"))
        except ValueError as e:
            raise ValueError(f"{what}: {e}") from None
        amt = {k: _d(s.get(k, 0), f"{what} {k}") for k in ("debt_assumed", "depreciation", "expenses",
                                                           "excluded_home_gain", "payments", "prior_payments",
                                                           "like_kind_fmv", "like_kind_deferred_gain")}
        for k, val in amt.items():
            if val < 0:
                raise ValueError(f"{what}: {k} cannot be negative")
        if no_maximum:
            row = _no_maximum(s, what, year, sold, kind, term, amt)
            nii = s.get("net_investment_income")
            if kind != "capital" and not isinstance(nii, bool):
                raise ValueError(f"{what}: give net_investment_income true (passive or investment property) or false "
                                 "(held in a nonpassive trade or business; Form 8960 line 5b)")
            _place(totals, row, kind, term, row["lines"][26], ZERO, ZERO, ZERO, nii, ZERO, year=year)
            rows.append(row)
            continue
        price, cost = _d(s.get("selling_price"), f"{what} selling_price"), _d(s.get("cost"), f"{what} cost")
        if price < 0 or cost < 0:
            raise ValueError(f"{what}: selling_price and cost cannot be negative")
        dep = amt["depreciation"]
        home_office = s.get("home_office_within_dwelling")
        if home_office not in (None, True, False):
            raise ValueError(f"{what}: home_office_within_dwelling is true or false")
        if home_office and (kind != "capital" or not amt["excluded_home_gain"] and not dep):
            raise ValueError(f"{what}: home_office_within_dwelling is for a main home (property_type capital) with "
                             "depreciation or an excluded gain")
        if home_office and dep and not s.get("macrs_real_property"):
            raise ValueError(f"{what}: depreciation of a home office other than straight-line (section 1250 ordinary "
                             "income recapture) is not supported; give macrs_real_property true for 39- or 27.5-year "
                             "straight-line MACRS (TODO 13.30)")
        if kind in ("capital", "nondepreciable") and dep and not home_office:
            raise ValueError(f"{what}: {kind} property has no depreciation (a main home with a business or rental part "
                             "within the dwelling unit: give home_office_within_dwelling true; a separate part is a "
                             "sale of its own)")
        if amt["like_kind_fmv"] or amt["like_kind_deferred_gain"]:   # section 453(f)(6)
            if kind not in ("capital", "nondepreciable") or amt["debt_assumed"] or amt["excluded_home_gain"] \
                    or s.get("reduced_selling_price") is not None or s.get("line_25_recapture"):
                raise ValueError(f"{what}: a like-kind exchange with an installment note is figured for capital or "
                                 "nondepreciable property without debt assumed, a home exclusion, a reduced price or "
                                 "line 25 recapture (TODO 13.30)")
            if not ZERO < amt["like_kind_fmv"] < price or amt["like_kind_deferred_gain"] < 0:
                raise ValueError(f"{what}: like_kind_fmv must be more than 0 and less than selling_price, and "
                                 "like_kind_deferred_gain not below zero")
        if amt["excluded_home_gain"] and kind != "capital":
            raise ValueError(f"{what}: a main home exclusion needs property_type capital")
        if kind == "1250" and not s.get("macrs_real_property"):
            raise ValueError(f"{what}: section 1250 recapture of accelerated depreciation or a special allowance is "
                             "not supported; give macrs_real_property true for 27.5- or 39-year straight-line MACRS")
        if sold.year == year and amt["prior_payments"]:
            raise ValueError(f"{what}: prior_payments must be 0 in the year of sale")
        reduced = s.get("reduced_selling_price")
        if reduced is not None:   # Pub. 537, Selling Price Reduced (Worksheet B)
            if not isinstance(reduced, dict) or set(reduced) != {"selling_price", "year", "prior_income",
                                                                 "future_installments"}:
                raise ValueError(f"{what}: a reduced selling price is {{selling_price, year, prior_income, "
                                 "future_installments}} (Pub. 537 Worksheet B lines 1, 7 and 9, and the year of the "
                                 "reduction)")
            if year not in (2024, 2025):
                raise ValueError(f"{what}: a reduced selling price is figured for 2024 and 2025; Publication 537 for "
                                 f"{year} is not stored (TODO 13.30)")
            if isinstance(reduced["year"], bool) or not isinstance(reduced["year"], int) or not sold.year < reduced["year"] <= year:
                raise ValueError(f"{what}: the reduced selling price year must be after the year of sale and not after "
                                 f"{year} (a price reduced in the year of sale is the selling_price)")
            if related or kind == "1250" or s.get("excluded_home_gain") or s.get("pledged") \
                    or s.get("section_453a_interest"):
                raise ValueError(f"{what}: a reduced selling price with a related party, section 1250 property, a home "
                                 "exclusion, the pledge rule or section 453A interest is not supported (TODO 13.30)")
        recapture_25 = _d(s.get("line_25_recapture", 0), f"{what} line_25_recapture")
        if recapture_25 < 0:
            raise ValueError(f"{what}: line_25_recapture is not below zero")
        if recapture_25 and (related or kind == "1250" or reduced is not None or s.get("section_453a_interest")):
            raise ValueError(f"{what}: line 25 recapture with a related party, section 1250 property, a reduced "
                             "selling price or section 453A interest is not supported (TODO 13.30)")
        exception = s.get("section_453a_exception")
        if exception not in (None, "farm", "personal_use"):
            raise ValueError(f"{what}: section_453a_exception is farm or personal_use")
        if price > PLEDGE_AND_453A_PRICE:   # Form 6252 instructions: Pledge Rule; Interest on Deferred Tax
            for key in ("pledged", "section_453a_interest"):
                if not isinstance(s.get(key), bool):
                    raise ValueError(f"{what}: the selling price is over $150,000, so give {key} true or false")
            if s["section_453a_interest"] and exception:
                raise ValueError(f"{what}: the interest rules don't apply to {exception.replace('_', '-')} property")
        elif s.get("pledged") or s.get("section_453a_interest"):
            raise ValueError(f"{what}: the pledge rule and the interest on deferred tax apply only to a selling price "
                             "over $150,000")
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
        if home_office and line[15] > line[14] - min(dep, line[14]):
            raise ValueError(f"{what}: the gain equal to the depreciation after May 6, 1997 can't be excluded (Pub. 523): "
                             f"excluded_home_gain is at most line 14 less the depreciation, {line[14] - min(dep, line[14])}")
        line[16] = line[14] - line[15] - amt["like_kind_deferred_gain"]   # Pub. 537: "The gross profit is reduced"
        if line[16] <= 0:
            raise ValueError(f"{what}: the gross profit is zero or less after the gain the exchange postpones")
        line[17] = max(ZERO, line[6] - line[13])
        line[18] = line[7] + line[17] - amt["like_kind_fmv"]   # "The contract price is reduced by the FMV"
        if line[18] <= 0 or line[16] > line[18]:
            raise ValueError(f"{what}: contract price (line 18: {line[18]}) must be positive and at least gross profit "
                             f"(line 16: {line[16]})")
        line[19] = (line[16] / line[18]).quantize(Decimal("0.0001"), ROUND_HALF_UP)
        contract = line[18]
        worksheet_b = None
        if reduced is not None:
            wb = {1: _d(reduced["selling_price"], f"{what} reduced selling_price"), 5: line[13],
                  7: _d(reduced["prior_income"], f"{what} reduced prior_income"),
                  9: _d(reduced["future_installments"], f"{what} reduced future_installments")}
            if wb[7] < 0:
                raise ValueError(f"{what}: reduced_selling_price prior_income cannot be negative")
            if not 0 < wb[1] < price:
                raise ValueError(f"{what}: the reduced selling price must be more than 0 and less than selling_price")
            contract = line[18] - (price - wb[1])
            if reduced["year"] == year and wb[9] != contract - amt["prior_payments"]:
                raise ValueError(f"{what}: future_installments should be the reduced contract price less the payments "
                                 f"before {year}: {contract - amt['prior_payments']}")
            wb[6] = wb[1] - wb[5]
            wb[8] = wb[6] - wb[7]
            if wb[9] <= 0 or wb[8] < 0:
                raise ValueError(f"{what}: Worksheet B line 8 is below zero or line 9 is not more than zero; a loss is "
                                 "not figured")
            wb[10] = (wb[8] / wb[9]).quantize(Decimal("0.0000000001"), ROUND_HALF_UP)
            line[19] = wb[10]
            worksheet_b = wb
        reduced_max = None
        if contingent and not no_maximum and contingent["maximum_reduced"]:   # 15a.453-1(c)(2)(i)
            if sold.year >= year:
                raise ValueError(f"{what}: a maximum reduced by the end of the year of sale is the selling_price; "
                                 "reduced_maximum is for a later year")
            reduced_max = _d(contingent["reduced_maximum"], f"{what} reduced_maximum")
            prior_income = _d(contingent["prior_income"], f"{what} prior_income")
            if not 0 < reduced_max < price or prior_income < 0:
                raise ValueError(f"{what}: reduced_maximum must be more than 0 and less than selling_price (the "
                                 "maximum as first stated), and prior_income not below zero")
            adjusted_price = reduced_max - amt["prior_payments"]
            adjusted_profit = reduced_max - line[13] - prior_income
            if adjusted_price <= 0 or adjusted_profit < 0:
                raise ValueError(f"{what}: the reduced maximum leaves no gain on the payments still to come; a loss "
                                 "(15a.453-1(c)(2)(iii) Example (5)) is not figured (TODO 13.30)")
            line[19] = (adjusted_profit / adjusted_price).quantize(Decimal("0.0000001"), ROUND_HALF_UP)
            contract = reduced_max
        line[20] = line[17] if sold.year == year else ZERO
        pledge = ZERO
        if s.get("pledged"):   # the net proceeds of the secured debt are a payment, up to the unpaid contract price
            proceeds = _d(s.get("pledge_proceeds"), f"{what} pledge_proceeds")
            before = _d(s.get("payments_before_pledge", 0), f"{what} payments_before_pledge")
            if proceeds < 0 or before < 0:
                raise ValueError(f"{what}: pledge_proceeds and payments_before_pledge cannot be negative")
            if before > amt["payments"]:
                raise ValueError(f"{what}: payments_before_pledge is more than payments")
            pledge = min(proceeds, max(ZERO, line[18] - line[20] - amt["prior_payments"] - before))
        line[21] = amt["payments"] + pledge
        line[22] = line[20] + line[21]
        line[23] = amt["prior_payments"]
        if line[22] + line[23] > contract:
            raise ValueError(f"{what}: payments to date exceed the contract price (line 18"
                             f"{', less the price reduction' if reduced is not None else ''}"
                             f"{', the reduced maximum' if reduced_max is not None else ''})")
        line[24] = max(ZERO, line[22] * line[19])
        if reduced is not None or reduced_max is not None:
            line[24] = line[24].quantize(Decimal("0.01"), ROUND_HALF_UP)
        line[25] = min(recapture_25, line[24])   # "Don't enter on line 25 more than the amount shown on line 24"
        line[26] = line[24] - line[25]
        line[37] = ZERO
        if related and sold.year + 2 >= year and line[22] + line[23] < line[18]:   # Part III
            second = s.get("second_disposition")
            if second is not False and not isinstance(second, dict):
                raise ValueError(f"{what}: a sale to a related party: give second_disposition false (no resale or "
                                 "other disposition by the related party this year) or its amount_realized (line 28)")
            if isinstance(second, dict):
                if set(second) - {"amount_realized", "exception"}:
                    raise ValueError(f"{what}: second_disposition keys are amount_realized and exception")
                second_exception = second.get("exception")
                if second_exception not in (None, "a", "b", "c", "d", "e"):
                    raise ValueError(f"{what}: second_disposition exception is a line 29 box, a through e")
                if second_exception is None:
                    line[30] = _d(second.get("amount_realized"), f"{what} second_disposition amount_realized")
                    if line[30] < 0:
                        raise ValueError(f"{what}: second_disposition amount_realized cannot be negative")
                    line[31] = line[18]
                    line[32] = min(line[30], line[31])
                    line[33] = line[22] + line[23]
                    line[34] = max(ZERO, line[32] - line[33])
                    line[35] = line[34] * line[19]
                    line[36] = ZERO
                    line[37] = line[35] - line[36]
        row = {"description": s.get("description", ""), "property_type": kind, "term": term, "lines": line,
               "year_of_sale": sold.year == year, "unrecaptured_1250": ZERO, "pledge_payment": pledge}
        if recapture_25:
            row["line_25_remaining"] = recapture_25 - line[25]
            totals["f4797_ordinary"] += line[25]                               # Form 4797 line 15
        if worksheet_b:
            row["worksheet_b"] = worksheet_b
            row["reduced_contract_price"] = contract
        if reduced_max is not None:
            row["reduced_contract_price"] = contract
            row["contingent_prior_income"] = prior_income + line[24]
        if price > PLEDGE_AND_453A_PRICE and s.get("section_453a_interest"):
            unpaid = max(ZERO, line[18] - line[22] - line[23] - line.get(34, ZERO))
            gain = unpaid * line[19]
            deferred_1250 = ZERO
            if (kind == "1250" or home_office and dep) and term != "short":   # IRC 453A(c)(3), 1(h)(1)(E)
                reported = max(ZERO, line[23] * line[19]) + line[26] + line.get(37, ZERO)   # reported first
                deferred_1250 = min(gain, max(ZERO, min(dep, total_gain) - recapture - reported))
            row["section_453a"] = {"gain_ordinary": gain if term == "short" else ZERO,
                                   "gain_capital": ZERO if term == "short" else gain - deferred_1250,
                                   "gain_unrecaptured_1250": deferred_1250,
                                   "applicable_pct": None if sold.year == year else
                                   _pct(s.get("section_453a_percentage"), f"{what} section_453a_percentage")}
        if sold.year == year:
            totals["f4797_ordinary"] += recapture                              # Form 4797 line 13
        gain = line[26] + line[37]   # line 37 goes where line 26 goes
        reported = max(ZERO, line[23] * line[19]) if kind == "1250" or home_office else ZERO
        _place(totals, row, kind, term, gain, dep, total_gain, recapture, nii,
               line[25] + (recapture if sold.year == year else ZERO), reported, year=year)
        rows.append(row)
        if sold.year == year and price > PLEDGE_AND_453A_PRICE and not exception:
            arising += max(ZERO, line[18] - line[22] - line.get(34, ZERO))
    owes = arising > OUTSTANDING_453A
    pct = ((arising - OUTSTANDING_453A) / arising).quantize(Decimal("0.000001"), ROUND_HALF_UP) if owes else ZERO
    for s, row in zip(sales, rows):
        if row["year_of_sale"] and "contingent_schedule" not in row \
                and _d(s.get("selling_price"), "") > PLEDGE_AND_453A_PRICE \
                and not s.get("section_453a_exception") and bool(s.get("section_453a_interest")) != owes:
            raise ValueError(f"installment sale {row['description']!r}: obligations over $150,000 arising in {year} and "
                             f"outstanding at its close total {arising}, {'more' if owes else 'not more'} than $5 million, "
                             f"so give section_453a_interest {str(owes).lower()}")
        if "section_453a" in row and row["section_453a"]["applicable_pct"] is None:
            row["section_453a"]["applicable_pct"] = pct
    return {"rows": rows, "facts": totals}


def _place(totals: dict, row: dict, kind: str, term: str, gain: Decimal, dep: Decimal, total_gain: Decimal,
           recapture: Decimal, nii, other_nii: Decimal, reported: Decimal = ZERO, year: int = 2025) -> None:
    """Where the gain goes: Schedule D line 4 or 11 for a capital asset, else Form 4797 line 10 (2026: line 11; held
    1 year or less) or line 4, with the unrecaptured section 1250 gain reported first, and Form 8960 line 5b for a
    nonpassive business."""
    if kind == "capital":
        row["to"] = "Schedule D line 4" if term == "short" else "Schedule D line 11"
        totals["f6252_schedule_d_short" if term == "short" else "f6252_schedule_d_long"] += gain
        if dep and term != "short":   # a home office: Unrecaptured Section 1250 Gain Worksheet line 12, reported first
            row["unrecaptured_1250"] = max(ZERO, min(gain, min(dep, total_gain) - reported))
            totals["unrecaptured_1250_other"] += row["unrecaptured_1250"]
    elif term == "short":
        row["to"] = "Form 4797 line 11" if year >= 2026 else "Form 4797 line 10"
        totals["f4797_ordinary"] += gain
    else:
        row["to"] = "Form 4797 line 4"
        totals["f4797_section_1231"] += gain
        if kind == "1250":   # Unrecaptured Section 1250 Gain Worksheet line 4: reported first
            unrecaptured = min(dep, total_gain) - recapture
            row["unrecaptured_1250"] = max(ZERO, min(gain, unrecaptured - reported))
            totals["f6252_unrecaptured_1250"] += row["unrecaptured_1250"]
    if kind != "capital" and not nii:
        totals["f8960_line5b"] -= gain + other_nii


CENTS = Decimal("0.01")
LEVEL_YEARS = 15   # Temporary Regulations section 15a.453-1(c)(4): "a period of 15 years commencing with the date of sale"


def _no_maximum(s: dict, what: str, year: int, sold: date, kind: str, term: str, amt: dict) -> dict:
    """A contingent payment sale with no stated maximum selling price: this year's basis recovered and gain
    (Temporary Regulations section 15a.453-1(c)(3) and (4))."""
    c = s["contingent_payments"]
    if kind not in ("capital", "nondepreciable"):
        raise ValueError(f"{what}: a contingent payment sale without a stated maximum selling price is figured for "
                         "capital or nondepreciable property (depreciation recapture is not figured; TODO 13.30)")
    if s.get("selling_price") is not None:
        raise ValueError(f"{what}: without a stated maximum there is no selling_price: give the basis (cost, "
                         "expenses) and this year's payments")
    for key in ("debt_assumed", "excluded_home_gain", "like_kind_fmv", "like_kind_deferred_gain"):
        if amt[key]:
            raise ValueError(f"{what}: a contingent payment sale without a stated maximum with {key} is not supported "
                             "(TODO 13.30)")
    if s.get("pledged") or s.get("section_453a_interest") or s.get("line_25_recapture"):
        raise ValueError(f"{what}: a contingent payment sale without a stated maximum with the pledge rule, section "
                         "453A interest or line 25 recapture is not supported (TODO 13.30)")
    period = c["fixed_period_years"]
    if period is not None and (not isinstance(period, int) or isinstance(period, bool) or period < 1):
        raise ValueError(f"{what}: fixed_period_years is a whole number of years, or null when the agreement fixes no "
                         "period")
    k = year - sold.year + 1                     # the year of the agreement this is, the year of sale being year 1
    cost_val = _d(s.get("cost"), f"{what} cost")
    if cost_val < 0:
        raise ValueError(f"{what}: cost cannot be negative")
    basis = cost_val + amt["expenses"]   # "basis (inclusive of selling expenses)"
    recovered = _d(c["basis_recovered"], f"{what} basis_recovered")
    if k == 1 and (recovered or amt["prior_payments"]):
        raise ValueError(f"{what}: basis_recovered and prior_payments are 0 in the year of sale")
    if not ZERO <= recovered <= basis:
        raise ValueError(f"{what}: basis_recovered must be from 0 to the basis with selling expenses ({basis})")
    if period is not None:
        if k > period:
            raise ValueError(f"{what}: a payment after the {period}-year fixed period is not supported (TODO 13.30)")
        allocated = basis * k / period - recovered          # equal increments, an unrecovered part carried forward
    elif k <= LEVEL_YEARS:
        allocated = (basis - recovered) / (LEVEL_YEARS + 1 - k)   # the excess reallocated over the rest of the term
    else:
        allocated = basis - recovered                       # carried forward after the 15th year
    allocated = max(ZERO, allocated).quantize(CENTS, ROUND_HALF_UP)
    pay = amt["payments"]
    if period is not None and k == period and pay < allocated:
        raise ValueError(f"{what}: a loss in the final payment year (basis not recovered) is not supported")
    used = min(pay, allocated)
    line = {13: basis, 21: pay, 22: pay, 23: amt["prior_payments"], 24: pay - used, 25: ZERO, 26: pay - used, 37: ZERO}
    return {"description": s.get("description", ""), "property_type": kind, "term": term, "lines": line,
            "year_of_sale": k == 1, "unrecaptured_1250": ZERO, "pledge_payment": ZERO,
            "contingent_schedule": {"year": k, "period": period or LEVEL_YEARS, "fixed_period": period is not None,
                                    "basis_allocated": allocated, "basis_recovered": used,
                                    "basis_recovered_to_date": recovered + used}}


def _pct(v, what: str) -> Decimal:
    d = _d(v, what)
    if not 0 < d <= 1:
        raise ValueError(f"{what}: give the applicable percentage from the year of sale, more than 0 and at most 1")
    return d


def next_year(sales: list[dict], prepared: dict) -> tuple[list[dict], list[dict]]:
    """The installment sales with principal still due, for next year: prior_payments becomes this year's lines 22 plus
    23 and payments is left for next year's case to give. Returns (carried, finished)."""
    carried, finished = [], []
    for s, row in zip(sales, prepared["rows"]):
        line = row["lines"]
        sched = row.get("contingent_schedule")
        if sched:   # no stated maximum: the basis recovered so far goes on, until the fixed period ends
            if sched["fixed_period"] and sched["year"] >= sched["period"]:
                finished.append({"description": s.get("description", ""), "reason": "fixed payment period ended"})
                continue
            nxt = {k: v for k, v in s.items() if k != "payments"}
            nxt["contingent_payments"] = {**s["contingent_payments"],
                                          "basis_recovered": sched["basis_recovered_to_date"]}
            nxt["prior_payments"] = line[22] + line[23]
            carried.append(nxt)
            continue
        paid = line[22] + line[23] + line.get(34, ZERO)   # line 34 is next year's line 23 (a deemed payment)
        if paid >= row.get("reduced_contract_price", line[18]):
            finished.append({"description": s.get("description", ""), "reason": "contract price received"})
            continue
        nxt = {k: v for k, v in s.items() if k not in ("payments", "second_disposition", "pledge_proceeds",
                                                         "payments_before_pledge", "line_25_recapture")}
        if row.get("line_25_remaining"):
            nxt["line_25_recapture"] = row["line_25_remaining"]
        if "section_453a" in row:
            nxt["section_453a_percentage"] = row["section_453a"]["applicable_pct"]
        if s.get("pledged"):
            nxt["pledged"] = False   # next year: true again only for a new secured debt
        if s.get("related_party"):
            nxt["second_disposition"] = False   # next year's line 28: give the amount realized if it resells
        if "contingent_prior_income" in row:   # a reduced stated maximum: the gain reported so far
            nxt["contingent_payments"] = {**s["contingent_payments"], "prior_income": row["contingent_prior_income"]}
        nxt["prior_payments"] = paid
        carried.append(nxt)
    return carried, finished
