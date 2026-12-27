"""Schedule E Part I from a list of rental real estate and royalty properties held directly.

A property is a dict:

    description         line 1a (the address or a short name)
    type                line 1b: 1 single family residence, 2 multi-family residence, 3 vacation or short-term
                        rental, 4 commercial, 5 land, 6 royalties, 7 self-rental or 8 other (rental real estate)
    fair_rental_days    line 2, for rental real estate
    personal_use_days   line 2, for rental real estate; more than 0 only for a dwelling unit (type 1, 2, 3 or 8), whose
                        expenses are then the unit's total expenses for the year (see below)
    rents               line 3 (rental real estate) / royalties: line 4 (type 6)
    expenses            lines 5-19 by name: advertising, auto_travel, cleaning_maintenance, commissions, insurance,
                        legal_professional, management, mortgage_interest, other_interest, repairs, supplies,
                        taxes, utilities, depreciation, other
    active_participation  rental real estate: whether you (and your spouse) actively participated (Form 8582 Part IV
                        with the special allowance) or not (Part V)
    prior_unallowed     rental real estate: the loss Form 8582 did not allow in earlier years (column (c)), positive
    all_at_risk         asked for a loss: false (Form 6198) is refused
    trade_or_business   rental real estate: whether the rental is a trade or business for the qualified business
                        income deduction (section 199A; Rev. Proc. 2019-38 gives a safe harbor); true puts the part
                        of line 21 included in taxable income in qualified business income
    less_than_30_percent_depreciable  land (type 5): whether less than 30% of the property's unadjusted basis is
                        subject to depreciation
    net_investment_income  self-rental (type 7) with net income: false when the trade or business it is rented to is
                        not subject to the net investment income tax (Form 8960 line 4b); for a real estate
                        professional's rental, false when its income or loss is derived in the ordinary course of a
                        trade or business that is not a passive activity (Form 8960 line 4b)
    average_stay_7_days_or_less  type 3: whether the average period of customer use is 7 days or less
    significant_personal_services  type 3 with longer stays: whether you provided significant personal services with
                        rentals averaging 30 days or less; true is refused by name (TODO 13.16)
    material_participation  type 3 with stays of 7 days or less: whether you materially participated
    real_estate_professional  rental real estate (type 1, 2, 4 or 8): true when you qualified as a real estate
                        professional for the year (more than half of your personal services, and more than 750 hours,
                        in real property trades or businesses in which you materially participated) and materially
                        participated in this rental

Line 21 is line 3 or 4 less line 20. Royalties are not a passive activity (Instructions for Schedule E, line 22):
their line 21 goes to line 26 as it is. Each rental real estate property is a passive activity (section 469),
in Form 8582 Part IV with active participation and Part V without; rule fed.ind.form_8582 figures the loss
allowed with the partnership and S corporation passive activities, and line 22 is the part of the property's loss
(and prior unallowed loss) that Form 8582 allows. Land with less than 30% of its basis depreciable (type 5) and
property rented to a trade or business in which you materially participate (type 7, self-rental) are recharacterized
(Pub. 925): when the year's line 21 less the prior unallowed loss is net income, it is nonpassive and stays off Form
8582 (the prior loss is allowed on line 22); a net loss is passive like any rental. Real estate professionals and
the at-risk rules (Form 6198) are refused by name.

A real estate professional's rental in which they materially participated is not a passive activity (Instructions
for Schedule E; Pub. 925): line 21 is nonpassive income or loss, line 22 the whole loss, and line 43 the net of these
rentals. A loss also counts in the Form 461 screen. A prior unallowed loss on such a rental (a former passive
activity) is refused by name (TODO 13.16).

A vacation or short-term rental (type 3) whose average period of customer use is 7 days or less is not a rental
activity (Instructions for Form 8582, Exceptions): it must be a trade or business (trade_or_business true; one that is
not is refused by name), passive in Form 8582 Part V without the special allowance when you did not materially
participate, and nonpassive (like a real estate professional's rental, Form 461 screen and net investment income
asked) when you did. With longer stays it is a rental like type 1.

A rental that is a trade or business for the QBI deduction adds to qualified business income what is included in
taxable income (Instructions for Form 8995): line 21 when it is income, the loss Form 8582 allows (line 22) when it is
a loss. Its prior unallowed losses would need the QBI Loss Tracking Worksheet and are refused by name (TODO 13.16).

A dwelling unit with personal-use days (Instructions for Schedule E, line 2; Pub. 527 chapter 5): each expense is
multiplied by fair rental days / (fair rental days + personal-use days), to the cent. The unit is used as a home when
its personal-use days are more than the greater of 14 and 10% of its fair rental days. Not used as a home, it is a
rental like any other. Used as a home and rented fewer than 15 days, it is left off Schedule E (``not_reported``;
its interest, taxes and casualty losses go on Schedule A as the case states them). Used as a home and rented 15 days
or more, it is not a passive activity: with net income (or none) every rental expense is deducted and line 21 is
nonpassive net investment income; a net loss needs Pub. 527 Worksheet 5-1 and is refused by name (TODO 13.16), as
is a prior unallowed loss on such a unit.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

EXPENSES = ("advertising", "auto_travel", "cleaning_maintenance", "commissions", "insurance", "legal_professional",
            "management", "mortgage_interest", "other_interest", "repairs", "supplies", "taxes", "utilities",
            "depreciation", "other")
LINES = dict(zip(EXPENSES, range(5, 20)))
KEYS = {"description", "type", "fair_rental_days", "personal_use_days", "rents", "expenses", "active_participation",
        "prior_unallowed", "all_at_risk", "trade_or_business", "less_than_30_percent_depreciable",
        "net_investment_income", "real_estate_professional", "average_stay_7_days_or_less",
        "significant_personal_services", "material_participation"}
REAL_ESTATE = (1, 2, 3, 4, 5, 7, 8)
DWELLING = (1, 2, 3, 8)
CENT = Decimal("0.01")
TODO = "TODO 13.16"


def _d(v, what: str) -> Decimal:
    try:
        return Decimal(str(v))
    except Exception:
        raise ValueError(f"{what}: {v!r} is not an amount") from None


def _flag(p: dict, key: str, what: str) -> bool:
    if not isinstance(p.get(key), bool):
        raise ValueError(f"{what}: give {key} true or false")
    return p[key]


def _professional(p: dict, kind, what: str) -> bool:
    if "real_estate_professional" not in p:
        return False
    if _flag(p, "real_estate_professional", what) and kind not in (1, 2, 4, 8):
        raise ValueError(f"{what}: real_estate_professional is for rental real estate of type 1, 2, 4 or 8")
    return p["real_estate_professional"]


def _short_term(p: dict, kind, what: str) -> bool:
    """Type 3: True when the average stay is 7 days or less (not a rental activity)."""
    for key in ("average_stay_7_days_or_less", "significant_personal_services", "material_participation"):
        if key in p and kind != 3:
            raise ValueError(f"{what}: {key} is for type 3 (vacation or short-term rental)")
    if kind != 3:
        return False
    if _flag(p, "average_stay_7_days_or_less", what):
        if "significant_personal_services" in p:
            raise ValueError(f"{what}: significant_personal_services is for average stays over 7 days")
        return True
    if "material_participation" in p:
        raise ValueError(f"{what}: material_participation is for average stays of 7 days or less")
    if _flag(p, "significant_personal_services", what):
        raise ValueError(f"{what}: a rental averaging 30 days or less with significant personal services is not "
                         f"supported ({TODO})")
    return False


def prepare(rentals: list, year: int) -> dict:
    """Lines 1-21 per property, the passive activities for Form 8582 and the facts for the Schedule E rule."""
    if not isinstance(rentals, list) or not rentals:
        raise ValueError("rentals is a list of rental real estate and royalty properties (Schedule E Part I)")
    rows, passive, not_reported = [], [], []
    facts = {k: Decimal(0) for k in ("rental_royalty_income", "rental_nonpassive_income", "rental_nonpassive_nii",
                                     "rental_business_losses",
                                     "eic_ws1_royalty_rental_income",
                                     "eic_ws1_royalty_rental_expenses", "f8582_line1a", "f8582_line1b",
                                     "f8582_line1c", "f8582_line2a", "f8582_line2b", "f8582_line2c")}
    for n, p in enumerate(rentals, 1):
        what = f"rental {n} ({p.get('description', '') if isinstance(p, dict) else ''})"
        if not isinstance(p, dict) or set(p) - KEYS:
            raise ValueError(f"{what}: keys are {sorted(KEYS)}")
        kind = p.get("type")
        if kind not in REAL_ESTATE + (6,):
            raise ValueError(f"{what}: type is 1, 2, 4, 5, 6, 7 or 8 (Schedule E line 1b)")
        if "less_than_30_percent_depreciable" in p and kind != 5:
            raise ValueError(f"{what}: less_than_30_percent_depreciable is for type 5")
        professional = _professional(p, kind, what)
        short = _short_term(p, kind, what)
        if "net_investment_income" in p and kind != 7 and not professional and not short:
            raise ValueError(f"{what}: net_investment_income is for type 7 (self-rental), a real estate "
                             f"professional's rental or a short-term rental")
        expenses = p.get("expenses") or {}
        if not isinstance(expenses, dict) or set(expenses) - set(EXPENSES):
            raise ValueError(f"{what}: expenses are {', '.join(EXPENSES)}")
        lines = {LINES[k]: _d(v, f"{what} {k}") for k, v in expenses.items()}
        income = _d(p.get("rents", 0), f"{what} rents")
        home = False
        if kind != 6:
            for key in ("fair_rental_days", "personal_use_days"):
                days = p.get(key)
                if not isinstance(days, int) or isinstance(days, bool) or not 0 <= days <= 366:
                    raise ValueError(f"{what}: give {key} (Schedule E line 2) as a number of days")
            rented, personal = p["fair_rental_days"], p["personal_use_days"]
            if personal and kind not in DWELLING:
                raise ValueError(f"{what}: personal-use days are for a dwelling unit (type 1, 2 or 8)")
            if personal:
                # Instructions for Schedule E, line 2: expenses are allocated by days of personal use to total use
                share = Decimal(rented) / Decimal(rented + personal)
                lines = {k: (v * share).quantize(CENT, ROUND_HALF_UP) for k, v in lines.items()}
                home = personal > max(Decimal(14), Decimal(rented) / 10)
                if home and rented < 15:
                    not_reported.append({
                        "description": str(p.get("description", f"Property {chr(64 + n)}")), "type": kind,
                        "fair_rental_days": rented, "personal_use_days": personal, "rents": income,
                        "reason": "used as a home and rented fewer than 15 days: the rent is not reported and no "
                                  "rental expense is deducted (Instructions for Schedule E, line 2)"})
                    continue
        line20 = sum(lines.values(), Decimal(0))
        line21 = income - line20
        row = {"description": str(p.get("description", f"Property {chr(64 + n)}")), "type": kind,
               "line3": income if kind != 6 else Decimal(0), "line4": income if kind == 6 else Decimal(0),
               "expenses": {LINES[k]: lines[LINES[k]] for k in EXPENSES if LINES[k] in lines},
               "line20": line20, "line21": line21}
        if line21 < 0 and not _flag(p, "all_at_risk", what):
            raise ValueError(f"{what}: amounts not at risk (Form 6198) are not supported ({TODO})")
        if kind == 6:
            if set(p) & {"fair_rental_days", "personal_use_days", "active_participation", "prior_unallowed",
                         "trade_or_business"}:
                raise ValueError(f"{what}: royalties take only description, type, rents, expenses and all_at_risk")
            facts["rental_royalty_income"] += line21
            facts["eic_ws1_royalty_rental_income"] += income
            facts["eic_ws1_royalty_rental_expenses"] += line20
            rows.append(row)
            continue
        business = _flag(p, "trade_or_business", what)
        prior = _d(p.get("prior_unallowed", 0), f"{what} prior_unallowed")
        if prior < 0:
            raise ValueError(f"{what}: prior_unallowed is a positive amount")
        if business and prior:
            raise ValueError(f"{what}: a prior unallowed loss on a rental that is a trade or business for the QBI "
                             f"deduction (the QBI Loss Tracking Worksheet) is not supported ({TODO})")
        row["trade_or_business"] = business
        if home:
            # Pub. 527: renting a dwelling unit used as a home is not a passive activity
            if short:
                raise ValueError(f"{what}: a short-term rental (average stay of 7 days or less) that is also used as "
                                 f"a home is not supported ({TODO})")
            if professional or business:
                raise ValueError(f"{what}: {'real_estate_professional' if professional else 'trade_or_business'} "
                                 f"true is for a rental not used as a home")
            if line21 < 0:
                raise ValueError(f"{what}: a net loss on a dwelling unit used as a home (Pub. 527 Worksheet 5-1) is "
                                 f"not supported ({TODO})")
            if prior:
                raise ValueError(f"{what}: a prior unallowed loss on a dwelling unit used as a home is not "
                                 f"supported ({TODO})")
            facts["rental_nonpassive_income"] += line21
            facts["rental_nonpassive_nii"] += line21
            row.update(fair_rental_days=rented, personal_use_days=personal, used_as_home=True, prior_unallowed=prior,
                       nonpassive=True, line22=Decimal(0), unallowed=Decimal(0))
            rows.append(row)
            continue
        if short and not business:
            raise ValueError(f"{what}: a short-term rental (not a rental activity) that is not a trade or business "
                             f"activity is not supported ({TODO})")
        if short and _flag(p, "material_participation", what):
            # Instructions for Form 8582: a trade or business activity with material participation is not passive
            # (a prior unallowed loss was refused above with the QBI rentals)
            facts["rental_nonpassive_income"] += line21
            if _flag(p, "net_investment_income", what):
                facts["rental_nonpassive_nii"] += line21
            facts["rental_business_losses"] += max(Decimal(0), -line21)
            row.update(fair_rental_days=rented, personal_use_days=personal, material_participation=True,
                       prior_unallowed=prior, nonpassive=True, line22=min(Decimal(0), line21), unallowed=Decimal(0))
            rows.append(row)
            continue
        if professional:
            # Instructions for Schedule E: not a passive activity; the whole of line 21 is reported
            if prior:
                raise ValueError(f"{what}: a prior unallowed loss on a real estate professional's rental (a former "
                                 f"passive activity) is not supported ({TODO})")
            facts["rental_nonpassive_income"] += line21
            if _flag(p, "net_investment_income", what):
                facts["rental_nonpassive_nii"] += line21
            facts["rental_business_losses"] += max(Decimal(0), -line21)
            row.update(fair_rental_days=rented, personal_use_days=personal, real_estate_professional=True,
                       prior_unallowed=prior, nonpassive=True, line22=min(Decimal(0), line21), unallowed=Decimal(0))
            rows.append(row)
            continue
        active = False if short else _flag(p, "active_participation", what)
        row.update(fair_rental_days=rented, personal_use_days=personal, active_participation=active,
                   prior_unallowed=prior)
        if (kind == 7 or (kind == 5 and _flag(p, "less_than_30_percent_depreciable", what))) and line21 - prior > 0:
            # Pub. 925: net income with the prior unallowed loss is nonpassive and stays off Form 8582
            net = line21 - prior
            facts["rental_nonpassive_income"] += net
            if kind == 5 or _flag(p, "net_investment_income", what):
                facts["rental_nonpassive_nii"] += net
            row.update(nonpassive=True, line22=-prior, unallowed=Decimal(0))
            rows.append(row)
            continue
        part = "IV" if active else "V"
        act = {"partnership": None, "property": row["description"],
               "class": "trade_or_business" if short else "rental_real_estate", "part": part,
               "income": max(Decimal(0), line21), "loss": max(Decimal(0), -line21), "prior": prior}
        line = "1" if active else "2"
        facts[f"f8582_line{line}a"] += act["income"]
        facts[f"f8582_line{line}b"] += act["loss"]
        facts[f"f8582_line{line}c"] += act["prior"]
        row["form_8582_part"] = part
        passive.append(act)
        rows.append(row)
    return {"rows": rows, "passive": passive, "facts": facts, "not_reported": not_reported}


def finish(prepared: dict, activities: list | None) -> dict:
    """Line 22 per rental real estate property from Form 8582's allocation (``activities``: the allocated rows of
    every passive activity, or None when Form 8582 could not be figured), lines 23a-26, and the rentals' passive
    amount (their income less the losses Form 8582 allows)."""
    rows = prepared["rows"]
    if activities is None:
        return prepared
    allocated = {a["property"]: a for a in activities if a.get("property") is not None}
    reported = Decimal(0)
    for row in rows:
        if row["type"] == 6 or row.get("nonpassive"):
            continue
        a = allocated[row["description"]]
        # Line 22: the loss allowed, this year's and a prior year's unallowed loss alike (Instructions for
        # Schedule E, line 22).
        row["line22"], row["unallowed"] = -a["allowed"], a["unallowed"]
        reported += max(Decimal(0), row["line21"]) - a["allowed"]
    line24 = sum((r["line21"] for r in rows if r["line21"] > 0), Decimal(0))
    line25 = sum((r["line21"] for r in rows if r["type"] == 6 and r["line21"] < 0), Decimal(0)) + \
        sum((r["line22"] for r in rows if r["type"] != 6), Decimal(0))
    prepared["totals"] = {"line23a": sum((r["line3"] for r in rows), Decimal(0)),
                          "line23b": sum((r["line4"] for r in rows), Decimal(0)),
                          "line23c": sum((r["expenses"].get(12, Decimal(0)) for r in rows), Decimal(0)),
                          "line23d": sum((r["expenses"].get(18, Decimal(0)) for r in rows), Decimal(0)),
                          "line23e": sum((r["line20"] for r in rows), Decimal(0)),
                          "line24": line24, "line25": line25, "line26": line24 + line25}
    if any(r.get("real_estate_professional") for r in rows):
        prepared["totals"]["line43"] = sum((r["line21"] for r in rows if r.get("real_estate_professional")),
                                           Decimal(0))
    prepared["rental_passive_reported"] = reported
    # Instructions for Form 8995: only the part of a loss included in taxable income is qualified business income
    prepared["rental_qbi"] = sum((r["line21"] if r["line21"] >= 0 else r["line22"] for r in rows
                                  if r.get("trade_or_business")), Decimal(0))
    return prepared
