"""Form 8824 (like-kind exchanges), Parts I and III, from a list of exchanges of real property.

An exchange is a dict (Form 8824 line numbers in brackets):

    description                 the real property given up and received [1, 2]
    real_property               must be true: since 2018 section 1031 applies only to real property held for use in
                                a trade or business or for investment
    property_use                "business" (a trade or business: Form 4797) or "investment" (a capital asset:
                                Schedule D)
    date_acquired               the property given up was originally acquired [3]
    date_transferred            you transferred it, in the tax year [4]
    date_identified             the replacement was identified in writing [5]
    date_received               you received the replacement [6]
    related_party               required: true for an exchange made directly or indirectly with a related party [7]
    related_disposition         required when related_party: true when, this year and within 2 years of the last
                                transfer, the related party or you disposed of property received in the exchange
                                [9, 10]; with no exception the exchange is reported as a sale (refused here)
    exception                   "a", "b" or "c" when a line 11 exception applies to that disposition
    related_party_sold_in       true when a related party sold the replacement property into the exchange for cash or
                                other property (through an intermediary); with no exception it is not a like-kind
                                exchange (refused)
    net_investment_income       required for "business": false when held in a nonpassive trade or business
    adjusted_basis              of the like-kind property given up [18]
    like_kind_received_fmv      FMV of the like-kind property received [16]
    cash_received               cash and FMV of other (non-like-kind) property received [15] (0)
    received_properties         instead of like_kind_received_fmv, each property received: {"description", "fmv",
                                "like_kind" (true for real property like kind to the property given up)}; the FMV
                                of other property is added to cash_received (then cash only), and each property's
                                basis is returned in "received_bases" (Regulations section 1.1031(j)-1(c): line 25
                                allocated over the like-kind properties by FMV; other property takes its FMV)
    section_121_exclusion       the gain excluded under section 121 (Pub. 523) when the property given up was your main
                                home for 2 of the 5 years before the exchange and is now wholly business or investment
                                property (Instructions for Form 8824, Property Used as Home): line 20 is the smaller of
                                line 15 less the exclusion or line 19, and line 25 adds the exclusion back. Refused with
                                a related party, other property given, section 1245 depreciation, or depreciation when
                                line 20 is more than zero; a property used partly as a home (partly_home) is refused
    installment_note            the buyer's installment note received with the like-kind property: {"face" (its face
                                amount, without interest), "payments" (principal received this year, 0), and for a
                                selling price over $150,000 "pledged" and "section_453a_interest" (and any
                                "section_453a_exception") as for Form 6252}. The note is other property on line 15,
                                and the recognized gain is reported on Form 6252 (section 453(f)(6); Pub. 537,
                                Like-Kind Exchange: the like-kind FMV is taken out of the contract price and is not a
                                payment, and the postponed gain out of the gross profit) instead of line 22's form; the
                                sale is returned in "installment_sales". Refused with a related party, a section 121
                                exclusion, received_properties, other property given, liabilities, cash paid,
                                exchange expenses or depreciation
    liabilities_relieved        liabilities the other party assumed [15] (0)
    liabilities_assumed         liabilities you assumed [18] (0)
    cash_paid                   cash you paid [18] (0)
    exchange_expenses           [15, 18] (0)
    section_1245_depreciation   depreciation on section 1245 real property given up [21] (0)
    depreciation                for "business": all other depreciation of the property given up (section 1250,
                                straight line), allowed or allowable (required; 0 for land)
    received_section_1250_fmv   FMV of the section 1250 property received; required when depreciation and line 20
                                are more than zero, or with additional_depreciation
    additional_depreciation     for "business" section 1250 property held more than 1 year: the depreciation over
                                straight line (Form 4797 line 26a; 2026: 28a). Line 21 is then the section 1250 rule:
                                the smaller of the recapture a sale would have had (the gain up to the additional
                                depreciation) or the larger of line 20 or that recapture less the FMV of the section
                                1250 property received (section 1250(d)(4)); the rest carries to the property received
                                ("additional_depreciation_carried")
    related_party_disposition   true for a later year in which the related party or you disposed of the property
                                within 2 years of a related-party exchange with no line 11 exception: give
                                property_use, date_acquired, date_transferred (the exchange), deferred_gain (its line
                                24), net_investment_income (business) and any exception; the gain is reported as a sale.
                                Depreciated property also gives depreciation and section_1245_depreciation, and from the
                                exchange year realized_gain (line 19), ordinary_reported (line 21) and
                                unrecaptured_1250_reported: the recapture a sale would have had, less what was reported
    other_property_given        other (non-like-kind) property you gave up [12-14]: {"description", "property_type":
                                "capital", "nondepreciable", "1245" or "1250" (with the Form 4797 sale keys:
                                macrs_real_property or additional_depreciation, net_investment_income), "date_acquired",
                                "fmv" [12], "cost" and "depreciation" (0), so line 13 is cost less depreciation}. Line 14
                                is reported as if the property were sold: a capital asset on Schedule D (line 4 or 11,
                                with the Form 8824 amounts), other property through Form 4797

Lines (Instructions for Form 8824): line 15 is cash and other property received plus the liabilities relieved over
those assumed, the cash paid and the FMV of other property given up, less exchange expenses; line 18 is the adjusted basis plus the rest of the expenses
plus the net amount paid; line 21 is section 1245 recapture, the smaller of the depreciation (up to the line 19
gain) or the line 20 gain plus the FMV of the non-section 1245 property received; line 22 goes to Form 4797 line 5
(business, held more than 1 year), Form 4797 line 16 (2026: 17; held 1 year or less) or Schedule D. The Schedule D
worksheet has no Form 8824 line, so the unrecaptured section 1250 gain in line 22 is figured from section
1(h)(6)(A): the gain that would be ordinary under the line 21 section 1250 rule if all depreciation counted.
Multi-asset exchanges, a property used partly as a home, additional
depreciation with section 1245 depreciation, a section 121 exclusion or a holding of 1 year or less, the 45- and 180-day limits being missed are refused by name.
"""
from __future__ import annotations
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .form4797 import section_1250_d4
from .form8949 import holding_term
from .money import D

ZERO = Decimal(0)
CENT = Decimal("0.01")
USES = ("business", "investment")
EXCHANGE_KEYS = {"description", "real_property", "property_use", "date_acquired", "date_transferred", "date_identified",
                 "date_received", "return_extended", "related_party", "related_disposition", "exception",
                 "related_party_sold_in", "net_investment_income", "adjusted_basis", "like_kind_received_fmv",
                 "cash_received", "received_properties", "section_121_exclusion", "installment_note",
                 "liabilities_relieved", "liabilities_assumed", "cash_paid", "exchange_expenses",
                 "section_1245_depreciation", "depreciation", "received_section_1250_fmv", "additional_depreciation",
                 "other_property_given", "related_party_disposition", "multi_asset", "partly_home", "term"}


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


def _is_legal_holiday(d: date) -> bool:
    """IRC section 7503 federal/DC legal holidays affecting April 15 / October 15 return due dates."""
    if d.month == 4:
        emanc = date(d.year, 4, 16)
        observed = date(d.year, 4, 15) if emanc.weekday() == 5 else (
            date(d.year, 4, 17) if emanc.weekday() == 6 else emanc)
        return d == observed
    return False


def _next_business_day(d: date) -> date:
    while d.weekday() >= 5 or _is_legal_holiday(d):
        d += timedelta(days=1)
    return d


def _date(v, what: str) -> date:
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        raise ValueError(f"{what}: {v!r} is not a date (YYYY-MM-DD)") from None


def prepare(exchanges: list[dict], year: int) -> dict:
    """Lines 15-25 per exchange, and the totals for Form 4797, Schedule D, the section 1250 amounts and Form 8960."""
    if not isinstance(exchanges, list):
        raise ValueError("like_kind_exchanges must be a list of exchanges")
    totals = {"f4797_section_1231": ZERO, "f4797_ordinary": ZERO, "f8824_schedule_d_short": ZERO,
              "f8824_schedule_d_long": ZERO, "f8824_unrecaptured_1250": ZERO, "f8960_line5b": ZERO}
    rows, installment_sales = [], []
    for n, x in enumerate(exchanges, 1):
        if not isinstance(x, dict):
            raise ValueError(f"exchange {n}: must be an object")
        what = f"exchange {n} ({x.get('description', '')})"
        rpd = x.get("related_party_disposition", False)
        if not isinstance(rpd, bool):
            raise ValueError(f"{what}: related_party_disposition must be true or false")
        if rpd:
            rows.append(_deferred_gain_recognized(x, what, year, totals))
            continue
        unknown = set(x) - EXCHANGE_KEYS
        if unknown:
            raise ValueError(f"{what}: unknown keys {sorted(unknown)}; valid keys: {sorted(EXCHANGE_KEYS)}")
        if x.get("real_property") is not True:
            raise ValueError(f"{what}: section 1031 applies only to real property; give real_property true")
        use = x.get("property_use")
        if use not in USES:
            raise ValueError(f"{what}: property_use must be business or investment")
        for key in ("related_party_sold_in", "multi_asset", "partly_home", "return_extended"):
            if key in x and not isinstance(x[key], bool):
                raise ValueError(f"{what}: {key} must be true or false")
        related = x.get("related_party")
        if not isinstance(related, bool):
            raise ValueError(f"{what}: give related_party true or false (an exchange with a related party, line 7)")
        if related:
            exception = x.get("exception")
            if exception not in (None, "a", "b", "c"):
                raise ValueError(f"{what}: exception is a line 11 box, a, b or c")
            if not isinstance(x.get("related_disposition"), bool):
                raise ValueError(f"{what}: an exchange with a related party: give related_disposition true or false "
                                 "(lines 9 and 10)")
            if (x["related_disposition"] or x.get("related_party_sold_in")) and exception is None:
                raise ValueError(f"{what}: with a disposition within 2 years (or replacement property a related party "
                                 "sold into the exchange) and no line 11 exception, report the property given up as if "
                                 "the exchange had been a sale (property_sales or transactions)")
        for key in ("multi_asset", "partly_home"):
            if x.get(key):
                raise ValueError(f"{what}: {key.replace('_', ' ')} is not supported (TODO 13.30)")
        transferred = _date(x.get("date_transferred"), f"{what} date_transferred")
        if transferred.year != year:
            raise ValueError(f"{what}: transferred in {transferred.year}, not {year}")
        identified = _date(x.get("date_identified"), f"{what} date_identified")
        received = _date(x.get("date_received"), f"{what} date_received")
        if identified < transferred or received < transferred:
            raise ValueError(f"{what}: date_identified and date_received cannot be before date_transferred "
                             "(reverse exchanges under Rev. Proc. 2000-37 are not supported)")
        if identified > transferred + timedelta(days=45) or received > transferred + timedelta(days=180):
            raise ValueError(f"{what}: the replacement must be identified within 45 days and received within 180 "
                             "days of the transfer; this exchange does not qualify (report it as a sale)")
        due_unextended = _next_business_day(date(year + 1, 4, 15))
        if received > due_unextended:
            if not isinstance(x.get("return_extended"), bool):
                raise ValueError(f"{what}: date_received ({received}) is after the {year} return due date "
                                 f"({due_unextended}); under section 1031(a)(3)(B)(ii) the replacement must be "
                                 "received by the earlier of 180 days or the return due date including extensions — "
                                 "give return_extended true or false")
            if not x["return_extended"]:
                raise ValueError(f"{what}: date_received ({received}) is after the unextended {year} return due date "
                                 f"({due_unextended}); under section 1031(a)(3)(B)(ii) this exchange does not qualify "
                                 "(report it as a sale)")
            due_extended = _next_business_day(date(year + 1, 10, 15))
            if received > due_extended:
                raise ValueError(f"{what}: date_received ({received}) is after the extended {year} return due date "
                                 f"({due_extended}); under section 1031(a)(3)(B)(ii) this exchange does not qualify "
                                 "(report it as a sale)")
        try:
            term = holding_term(str(x.get("date_acquired")), transferred, x.get("term"))
        except ValueError as e:
            raise ValueError(f"{what}: {e}") from None
        a = {k: _d(x.get(k, 0), f"{what} {k}") for k in (
            "cash_received", "liabilities_relieved", "liabilities_assumed", "cash_paid", "exchange_expenses",
            "section_1245_depreciation")}
        for k, val in a.items():
            if val < 0:
                raise ValueError(f"{what}: {k} cannot be negative")
        if a["cash_received"] > 0 and a["cash_paid"] > 0:
            raise ValueError(f"{what}: give net cash as either cash_received or cash_paid, not both "
                             "(enter the net cash received or paid, not gross closing debits and credits)")
        basis = _d(x.get("adjusted_basis"), f"{what} adjusted_basis")
        if basis < 0:
            raise ValueError(f"{what}: adjusted_basis cannot be negative")
        note = x.get("installment_note")
        note_payments = ZERO
        if note is not None:
            if not isinstance(note, dict) or "face" not in note or set(note) - {
                    "face", "payments", "pledged", "pledge_proceeds", "payments_before_pledge",
                    "section_453a_interest", "section_453a_exception"}:
                raise ValueError(f"{what}: installment_note is {{face, payments, pledged, pledge_proceeds, "
                                 "payments_before_pledge, section_453a_interest, section_453a_exception}")
            if related or x.get("section_121_exclusion") or x.get("received_properties") \
                    or x.get("other_property_given") or any(_d(x.get(k, 0), f"{what} {k}") for k in (
                        "liabilities_relieved", "liabilities_assumed", "cash_paid", "exchange_expenses",
                        "depreciation", "section_1245_depreciation", "additional_depreciation")):
                raise ValueError(f"{what}: an installment note with a related party, a section 121 exclusion, several "
                                 "properties received, other property given, liabilities, cash paid, exchange "
                                 "expenses or depreciation is not supported (TODO 13.30)")
            face = _d(note["face"], f"{what} installment_note face")
            if face <= 0:
                raise ValueError(f"{what}: installment_note face must be more than 0")
            note_payments = _d(note.get("payments", 0), f"{what} installment_note payments")
            if note_payments < 0:
                raise ValueError(f"{what}: installment_note payments cannot be negative")
        props = _received(x, what)
        if props:
            received_fmv = sum((q["fmv"] for q in props if q["like_kind"]), ZERO)
            a["cash_received"] += sum((q["fmv"] for q in props if not q["like_kind"]), ZERO)
        else:
            received_fmv = _d(x.get("like_kind_received_fmv"), f"{what} like_kind_received_fmv")
            if received_fmv < 0:
                raise ValueError(f"{what}: like_kind_received_fmv cannot be negative")
        if use == "business":
            if "depreciation" not in x:
                raise ValueError(f"{what}: give depreciation (the section 1250 depreciation allowed or allowable on "
                                 "the property given up; 0 for land)")
            if not isinstance(x.get("net_investment_income"), bool):
                raise ValueError(f"{what}: give net_investment_income true (passive or investment property) or "
                                 "false (held in a nonpassive trade or business; Form 8960 line 5b)")
        dep = _d(x.get("depreciation", 0), f"{what} depreciation")
        if dep < 0:
            raise ValueError(f"{what}: depreciation cannot be negative")
        if use == "investment" and (dep or a["section_1245_depreciation"]):
            raise ValueError(f"{what}: depreciated property is business property; give property_use business")
        other = _other_given(x.get("other_property_given"), what, transferred, totals)
        net_relief = a["liabilities_relieved"] - a["liabilities_assumed"] - a["cash_paid"] - other.get(12, ZERO)
        line = {16: received_fmv, **other}
        before_expenses = a["cash_received"] + max(ZERO, net_relief) + (face if note is not None else ZERO)
        used = min(a["exchange_expenses"], before_expenses)
        line[15] = before_expenses - used
        line[17] = line[15] + line[16]
        line[18] = basis + (a["exchange_expenses"] - used) + max(ZERO, -net_relief)
        line[19] = line[17] - line[18]
        excluded = _d(x.get("section_121_exclusion", 0), f"{what} section_121_exclusion")
        if excluded:
            if not ZERO < excluded <= line[19]:
                raise ValueError(f"{what}: the section 121 exclusion must be more than 0 and not more than the realized "
                                 "gain (line 19)")
            if related or x.get("other_property_given") or a["section_1245_depreciation"]:
                raise ValueError(f"{what}: a section 121 exclusion with a related party, other property given or "
                                 "section 1245 depreciation is not supported (TODO 13.30)")
        line[20] = max(ZERO, min(line[15] - excluded, line[19]))   # Property Used as Home, step 2
        if excluded and dep and line[20] > 0:
            raise ValueError(f"{what}: a section 121 exclusion with depreciation and recognized gain (line 20) is not "
                             "supported: the unrecaptured section 1250 gain is not figured for it (TODO 13.30)")
        received_non_1245 = line[16]   # the replacement is real property; section 1245 property received is refused
        line[21] = ZERO
        if a["section_1245_depreciation"] and line[19] > 0:
            line[21] = min(min(a["section_1245_depreciation"], line[19]), line[20] + received_non_1245)
        additional, d4 = _d(x.get("additional_depreciation", 0), f"{what} additional_depreciation"), None
        if additional:
            if use != "business" or not ZERO < additional <= dep:
                raise ValueError(f"{what}: additional_depreciation is for business property, from 0 to the depreciation")
            if a["section_1245_depreciation"] or excluded or term == "short":
                raise ValueError(f"{what}: additional depreciation with section 1245 depreciation, a section 121 "
                                 "exclusion or a holding of 1 year or less is not supported (TODO 13.30)")
            if "received_section_1250_fmv" not in x:
                raise ValueError(f"{what}: give received_section_1250_fmv (the FMV of the section 1250 property "
                                 "received) for the section 1250 recapture on line 21")
            fmv_1250 = _d(x["received_section_1250_fmv"], f"{what} received_section_1250_fmv")
            if fmv_1250 < 0:
                raise ValueError(f"{what}: received_section_1250_fmv cannot be negative")
            if line[19] > 0:   # Instructions for Form 8824, line 21, section 1250 property; section 1250(d)(4)
                _, line[21], unrecaptured, carried = section_1250_d4(
                    line[19], line[20], dep, additional, fmv_1250, ZERO)
                d4 = (unrecaptured, carried)
        line[22] = max(ZERO, line[20] - line[21])
        line[23] = line[21] + line[22]
        line[24] = line[19] if line[19] < 0 else line[19] - line[23]
        line[25] = line[18] + line[23] - line[15] + excluded          # step 3 adds the exclusion back
        row = {"description": x.get("description", ""), "property_use": use, "term": term, "lines": line,
               "unrecaptured_1250": ZERO}
        if excluded:
            row["section_121_exclusion"] = excluded
        if props:
            row["received_bases"] = _allocate(props, line[25])
        if note is not None:   # section 453(f)(6): the recognized gain is installment sale income on Form 6252
            if line[22] > 0:
                sale = {"description": row["description"], "property_type": "capital" if use == "investment"
                        else "nondepreciable", "date_acquired": str(x.get("date_acquired")),
                        "date_sold": str(transferred), "related_party": False, "selling_price": line[17],
                        "cost": basis, "payments": a["cash_received"] + note_payments,
                        "like_kind_fmv": line[16], "like_kind_deferred_gain": line[24],
                        **({"term": x["term"]} if "term" in x else {}),
                        **{k: note[k] for k in ("pledged", "pledge_proceeds", "payments_before_pledge",
                                                "section_453a_interest", "section_453a_exception")
                           if k in note}}
                if use == "business":
                    sale["net_investment_income"] = x["net_investment_income"]
                installment_sales.append(sale)
                row["to"] = "Form 6252"
            rows.append(row)
            continue
        totals["f4797_ordinary"] += line[21]                     # Form 4797 line 16 (2026: 17)
        if use == "investment":
            row["to"] = "Schedule D line 4" if term == "short" else "Schedule D line 11"
            totals["f8824_schedule_d_short" if term == "short" else "f8824_schedule_d_long"] += line[22]
        elif term == "short":
            row["to"] = "Form 4797 line 16" if year < 2026 else "Form 4797 line 17"
            totals["f4797_ordinary"] += line[22]
        else:
            row["to"] = "Form 4797 line 5"
            totals["f4797_section_1231"] += line[22]
            if d4:
                row["unrecaptured_1250"], row["additional_depreciation_carried"] = d4
                totals["f8824_unrecaptured_1250"] += row["unrecaptured_1250"]
            elif dep and line[22] > 0:
                if "received_section_1250_fmv" not in x:
                    raise ValueError(f"{what}: give received_section_1250_fmv (the FMV of the section 1250 property "
                                     "received) to figure the unrecaptured section 1250 gain")
                fmv_1250 = _d(x["received_section_1250_fmv"], f"{what} received_section_1250_fmv")
                if fmv_1250 < 0:
                    raise ValueError(f"{what}: received_section_1250_fmv cannot be negative")
                all_dep = min(dep, max(ZERO, line[19] - line[21]))
                would_be_ordinary = min(all_dep, max(line[20] - line[21], all_dep - fmv_1250))
                row["unrecaptured_1250"] = max(ZERO, min(line[22], would_be_ordinary))
                totals["f8824_unrecaptured_1250"] += row["unrecaptured_1250"]
        if use == "business" and not x["net_investment_income"]:
            totals["f8960_line5b"] -= line[21] + line[22]
        rows.append(row)
    return {"rows": rows, "facts": totals, "installment_sales": installment_sales}


def _received(x: dict, what: str) -> list:
    props = x.get("received_properties")
    if props is None:
        return []
    if "like_kind_received_fmv" in x:
        raise ValueError(f"{what}: give like_kind_received_fmv or received_properties, not both")
    if not isinstance(props, list) or not props:
        raise ValueError(f"{what}: received_properties is a list of {{description, fmv, like_kind}}")
    out = []
    for n, q in enumerate(props, 1):
        if not isinstance(q, dict) or set(q) - {"description", "fmv", "like_kind"} or \
                not isinstance(q.get("like_kind"), bool):
            raise ValueError(f"{what}: received property {n} takes description, fmv and like_kind (true or false)")
        fmv = _d(q.get("fmv"), f"{what} received property {n} fmv")
        if fmv < 0:
            raise ValueError(f"{what}: received property {n} fmv is negative")
        out.append({"description": q.get("description", ""), "fmv": fmv, "like_kind": q["like_kind"]})
    if not any(q["like_kind"] for q in out):
        raise ValueError(f"{what}: no like-kind property received; this is a sale, not a like-kind exchange")
    return out


def _allocate(props: list, basis: Decimal) -> list:
    """Regulations section 1.1031(j)-1(c): the exchange group's basis to each like-kind property by FMV (with safe
    cent-rounding adjustment so no share goes negative), and each other property received its FMV."""
    like = [q for q in props if q["like_kind"]]
    total = sum((q["fmv"] for q in like), ZERO)
    target = basis.quantize(CENT, ROUND_HALF_UP)
    shares = [(basis * q["fmv"] / total).quantize(CENT, ROUND_HALF_UP) if total else ZERO for q in like]
    diff = target - sum(shares, ZERO)
    if diff < 0 and like:
        for i in sorted(range(len(like)), key=lambda j: (shares[j], like[j]["fmv"]), reverse=True):
            if diff >= 0:
                break
            take = min(-diff, max(ZERO, shares[i]))
            if take > 0:
                shares[i] -= take
                diff += take
    elif diff > 0 and like:
        best = max(range(len(like)), key=lambda j: like[j]["fmv"])
        shares[best] += diff
    it = iter(shares)
    return [{"description": q["description"], "basis": next(it) if q["like_kind"] else q["fmv"]} for q in props]


FOLLOWUP_KEYS = {"description", "related_party_disposition", "property_use", "date_acquired", "date_transferred",
                 "deferred_gain", "depreciation", "net_investment_income", "exception", "section_1245_depreciation",
                 "realized_gain", "ordinary_reported", "unrecaptured_1250_reported", "term"}


def _deferred_gain_recognized(x: dict, what: str, year: int, totals: dict) -> dict:
    """A year after a related-party exchange in which you or the related party disposed of the property within 2 years
    (lines 9-10) with no line 11 exception: the deferred gain or (loss) from the exchange's line 24 is reported as if
    the exchange had been a sale (Instructions for Form 8824, line 7)."""
    unknown = set(x) - FOLLOWUP_KEYS
    if unknown:
        raise ValueError(f"{what}: unknown keys {sorted(unknown)}; a related party disposition takes {sorted(FOLLOWUP_KEYS)}")
    transferred = _date(x.get("date_transferred"), f"{what} date_transferred")
    if not transferred.year < year <= transferred.year + 2:
        raise ValueError(f"{what}: a related party disposition is reported in one of the 2 years after the exchange")
    use = x.get("property_use")
    if use not in USES:
        raise ValueError(f"{what}: property_use must be business or investment")
    if x.get("exception") is not None:
        if x["exception"] not in ("a", "b", "c"):
            raise ValueError(f"{what}: exception is a line 11 box, a, b or c")
        return {"description": x.get("description", ""), "property_use": use, "related_party_disposition": True,
                "exception": x["exception"], "lines": {}, "unrecaptured_1250": ZERO}
    gain = _d(x.get("deferred_gain"), f"{what} deferred_gain")
    dep = _d(x.get("depreciation", 0), f"{what} depreciation")
    dep_1245 = _d(x.get("section_1245_depreciation", 0), f"{what} section_1245_depreciation")
    if dep < 0 or dep_1245 < 0:
        raise ValueError(f"{what}: depreciation and section_1245_depreciation cannot be negative")
    if use == "investment" and (dep or dep_1245):
        raise ValueError(f"{what}: depreciated property is business property; give property_use business")
    try:
        term = holding_term(str(x.get("date_acquired")), transferred, x.get("term"))
    except ValueError as e:
        raise ValueError(f"{what}: {e}") from None
    row = {"description": x.get("description", ""), "property_use": use, "term": term, "related_party_disposition": True,
           "lines": {24: gain}, "unrecaptured_1250": ZERO}
    if (dep or dep_1245) and term == "long" and gain > 0:
        # As if the exchange had been a sale: the recapture a sale would have had, less what the exchange year reported
        # (its lines 19 and 21 and the unrecaptured section 1250 gain in line 22)
        known = {k: _d(x.get(k), f"{what} {k} (from the exchange year's Form 8824)")
                 for k in ("realized_gain", "ordinary_reported", "unrecaptured_1250_reported")}
        if known["ordinary_reported"] < 0 or known["unrecaptured_1250_reported"] < 0:
            raise ValueError(f"{what}: ordinary_reported and unrecaptured_1250_reported cannot be negative")
        if gain > known["realized_gain"]:
            raise ValueError(f"{what}: deferred_gain is more than the realized gain (line 19)")
        as_sale_1245 = min(dep_1245, known["realized_gain"])
        ordinary = min(gain, max(ZERO, as_sale_1245 - known["ordinary_reported"]))
        as_sale_1250 = min(dep, known["realized_gain"] - as_sale_1245)
        row["unrecaptured_1250"] = min(gain - ordinary, max(ZERO, as_sale_1250 - known["unrecaptured_1250_reported"]))
        row["ordinary"] = ordinary
        totals["f4797_ordinary"] += ordinary
        totals["f8824_unrecaptured_1250"] += row["unrecaptured_1250"]
        gain -= ordinary
    if use == "investment":
        row["to"] = "Schedule D line 4" if term == "short" else "Schedule D line 11"
        totals["f8824_schedule_d_short" if term == "short" else "f8824_schedule_d_long"] += gain
    else:
        if not isinstance(x.get("net_investment_income"), bool):
            raise ValueError(f"{what}: give net_investment_income true or false (Form 8960 line 5b)")
        row["to"] = ("Form 4797 line 16" if year < 2026 else "Form 4797 line 17") if term == "short" else "Form 4797 line 5"
        totals["f4797_ordinary" if term == "short" else "f4797_section_1231"] += gain
        if not x["net_investment_income"]:
            totals["f8960_line5b"] -= gain + row.get("ordinary", ZERO)
    return row


OTHER_KEYS = {"description", "property_type", "date_acquired", "fmv", "cost", "depreciation", "macrs_real_property",
              "additional_depreciation", "net_investment_income", "term"}


def _other_given(o, what: str, transferred: date, totals: dict) -> dict:
    """Lines 12-14 for other (non-like-kind) property given up; line 14 is reported as if the property were sold."""
    if not o:
        return {}
    if not isinstance(o, dict):
        raise ValueError(f"{what}: other_property_given must be an object; other_property_given keys are {sorted(OTHER_KEYS)}")
    unknown = set(o) - OTHER_KEYS
    if unknown:
        raise ValueError(f"{what}: unknown other_property_given keys {sorted(unknown)}; valid keys: {sorted(OTHER_KEYS)}")
    ow = f"{what} other property given up"
    kind = o.get("property_type")
    fmv, cost = _d(o.get("fmv"), f"{ow} fmv"), _d(o.get("cost"), f"{ow} cost")
    dep = _d(o.get("depreciation", 0), f"{ow} depreciation")
    if fmv < 0 or cost < 0 or dep < 0:
        raise ValueError(f"{ow}: fmv, cost and depreciation cannot be negative")
    lines = {12: fmv, 13: cost - dep, 14: fmv - (cost - dep)}
    if kind == "capital":
        if dep:
            raise ValueError(f"{ow}: a capital asset has no depreciation")
        try:
            term = holding_term(str(o.get("date_acquired")), transferred, o.get("term"))
        except ValueError as e:
            raise ValueError(f"{ow}: {e}") from None
        totals["f8824_schedule_d_short" if term == "short" else "f8824_schedule_d_long"] += lines[14]
        return lines
    from . import form4797
    sale = {k: v for k, v in o.items() if k not in ("fmv",)}
    sale.update(date_sold=transferred.isoformat(), gross_sales_price=fmv)
    for name, value in form4797.prepare([sale], transferred.year)["facts"].items():
        totals[name] = totals.get(name, ZERO) + value
    return lines
