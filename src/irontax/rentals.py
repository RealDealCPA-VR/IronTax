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
    all_at_risk         asked for a loss (or with prior_at_risk): false when some amounts are not at risk (Form 6198)
    at_risk             with all_at_risk false: Form 6198 Part II, {"adjusted_basis_begin" (line 6), "increases"
                        (line 7), "decreases" (line 9)}
    prior_at_risk       the loss the at-risk rules did not allow in earlier years (positive), part of Form 6198 line 1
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
    significant_personal_services  type 3 with longer stays: whether the average stay is 30 days or less and you
                        provided significant personal services (then, as with 7 days or less, not a rental activity)
    material_participation  type 3 that is not a rental activity: whether you materially participated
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
the at-risk rules (Form 6198) are figured: see below.

A rental or royalty with a loss (line 21 less prior_at_risk) and amounts not at risk (all_at_risk false) goes through
Form 6198 Parts I, II and IV (Instructions for Schedule E, line 21; Instructions for Form 6198): line 5 is line 21 less
the prior at-risk loss, the amount at risk is the simplified computation (lines 6 + 7 - 9, not below zero), and the
deductible loss (the smaller of the two) is line 21; the rest carries forward (at_risk_carryforward). A profit on line
5 is line 21 in full. at_risk may add part_iii, Form 6198 Part III (irontax.schedule_k1.part_iii): line 20 is then
the larger of line 10b or line 19b.

A real estate professional's rental in which they materially participated is not a passive activity (Instructions
for Schedule E; Pub. 925): line 21 is nonpassive income or loss, line 22 the whole loss, and line 43 the net of these
rentals. A loss also counts in the Form 461 screen. A prior unallowed loss on such a rental makes it a former passive
activity (Pub. 925; Instructions for Form 8582, Former Passive Activities): the prior loss goes on Form 8582 with the
year's net income up to that loss (none in a loss year), in Part IV or V by active_participation; the rest of the
year's income, or the year's loss, stays nonpassive. Line 22 is the year's loss and the prior loss Form 8582 allows.

A vacation or short-term rental (type 3) whose average period of customer use is 7 days or less, or 30 days or less
with significant personal services, is not a rental activity (Instructions for Form 8582, Exceptions): it must be a trade or business (trade_or_business true; one that is
not is refused by name), passive in Form 8582 Part V without the special allowance when you did not materially
participate, and nonpassive (like a real estate professional's rental, Form 461 screen and net investment income
asked) when you did; with a prior unallowed loss it is then a former passive activity, as above. With longer stays it
is a rental like type 1.

A rental that is a trade or business for the QBI deduction adds to qualified business income what is included in
taxable income (Instructions for Form 8995): line 21 when it is income, the part of this year's loss Form 8582 allows
when it is a loss. Its prior unallowed losses are tracked by year on the QBI Loss Tracking Worksheet
(prior_unallowed_qbi: [{"year", "amount" (column A), "qbi" (column I, the part that was QBI; 0 before 2018)}], adding
up to prior_unallowed). The loss allowed is used first from the prior losses, oldest first (Regulations section
1.199A-3(b)(1)(iv)(A): first-in, first-out), and each year's part allowed is QBI by that year's percentage (column
B). That QBI is a loss from a separate trade or business, added to the Form 8995 line 3 carryforward
(qbi_loss_carryforward). What stays suspended, with this year's unallowed loss (all QBI), carries to next year by
year (qbi_loss_tracking_next).

A dwelling unit with personal-use days (Instructions for Schedule E, line 2; Pub. 527 chapter 5): each expense is
multiplied by fair rental days / (fair rental days + personal-use days), to the cent. The unit is used as a home when
its personal-use days are more than the greater of 14 and 10% of its fair rental days. Not used as a home, it is a
rental like any other. Used as a home and rented fewer than 15 days, it is left off Schedule E (``not_reported``;
its interest, taxes and casualty losses go on Schedule A as the case states them). Used as a home and rented 15 days
or more, it is not a passive activity: with net income (or none) every rental expense is deducted and line 21 is
nonpassive net investment income. A prior unallowed loss makes it a former passive activity (Instructions for Form
8582): the prior loss goes on Form 8582 with the year's net income up to that loss, in Part IV or V by
active_participation, and line 22 is the prior loss Form 8582 allows.
A short-term rental (type 3) used as a home is figured the same way: the rental
of a dwelling unit used as a home is not a passive activity whatever the average stay (Instructions for Form 8582,
Activities That Are Not Passive Activities, item 4), so it takes trade_or_business false.

Expenses that belong only to the rental (rental agency fees, advertising, office supplies; Pub. 527 chapter 4 and
Worksheet 5-1 line 2d) go in ``direct_expenses`` and are not divided by days.

When the rental expenses of a unit used as a home are more than its rents, or a carryover from last year's
worksheet is given, Pub. 527 Worksheet 5-1 limits them. Asked then: itemizes_deductions (whether the return itemizes on
Schedule A; the work product flags it for review when the return's own choice differs). With the standard deduction,
the rental portions of mortgage interest and real estate taxes go on lines 4b and 4c; itemizing, the rental portions of
the interest and taxes that would not be deductible as personal expenses (excess_mortgage_interest and
excess_real_estate_taxes, as Pub. 527 figures them) go on lines 4b and 4c and the rest on lines 2a and 2b. Lines 2a,
2b and 2d are deducted in full; operating expenses (lines 4a-4d, with prior_operating_carryover) up to line 3; and
depreciation (lines 6b-6c, with prior_depreciation_carryover) up to line 5. The limited amounts are spread over their
Schedule E lines pro rata (Pub. 527 lets you allocate them any way you wish; a carryover goes on line 19), and lines
7a and 7b are carried to next year. Casualty and theft losses (lines 2c and 6a) are not figured.
"""
from __future__ import annotations

from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

from .money import D

EXPENSES = ("advertising", "auto_travel", "cleaning_maintenance", "commissions", "insurance", "legal_professional",
            "management", "mortgage_interest", "other_interest", "repairs", "supplies", "taxes", "utilities",
            "depreciation", "other")
LINES = dict(zip(EXPENSES, range(5, 20)))
KEYS = {"description", "type", "fair_rental_days", "personal_use_days", "rents", "expenses", "active_participation",
        "prior_unallowed", "all_at_risk", "trade_or_business", "less_than_30_percent_depreciable",
        "net_investment_income", "real_estate_professional", "average_stay_7_days_or_less",
        "significant_personal_services", "material_participation", "direct_expenses", "itemizes_deductions",
        "excess_mortgage_interest", "excess_real_estate_taxes", "prior_operating_carryover",
        "prior_depreciation_carryover", "at_risk", "prior_at_risk", "prior_at_risk_qbi", "prior_unallowed_qbi"}
WORKSHEET_5_1 = ("itemizes_deductions", "excess_mortgage_interest", "excess_real_estate_taxes",
                 "prior_operating_carryover", "prior_depreciation_carryover")
REAL_ESTATE = (1, 2, 3, 4, 5, 7, 8)
DWELLING = (1, 2, 3, 8)
CENT = Decimal("0.01")
TODO = "TODO 13.16"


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


AT_RISK = ("adjusted_basis_begin", "increases", "decreases")   # and part_iii (irontax.schedule_k1.part_iii)


def _at_risk(p: dict, line21: Decimal, what: str) -> tuple:
    """(Schedule E line 21, the Form 6198 lines or None) for a property (Instructions for Schedule E, line 21)."""
    prior = _d(p.get("prior_at_risk", 0), f"{what} prior_at_risk")
    if prior < 0:
        raise ValueError(f"{what}: prior_at_risk is a positive amount")
    if line21 >= 0 and not prior:
        return line21, None
    if _flag(p, "all_at_risk", what):
        if "at_risk" in p or prior:
            raise ValueError(f"{what}: all_at_risk is true, so at_risk and prior_at_risk can't be given")
        return line21, None
    at = p.get("at_risk")
    if not isinstance(at, dict) or set(at) - set(AT_RISK) - {"part_iii"} or "adjusted_basis_begin" not in at:
        raise ValueError(f"{what}: some amounts are not at risk, so give at_risk {{\"adjusted_basis_begin\" (Form 6198 "
                         f"line 6), \"increases\" (line 7), \"decreases\" (line 9), and \"part_iii\" for Part III "
                         f"(the detailed computation)}}")
    v = {k: _d(at.get(k, 0), f"{what} at_risk {k}") for k in AT_RISK}
    if v["increases"] < 0 or v["decreases"] < 0:
        raise ValueError(f"{what}: at_risk increases and decreases are positive amounts")
    line5 = line21 - prior
    form = {"line1": line5, "line5": line5}
    if line5 >= 0:   # a profit: the prior at-risk loss is absorbed in full
        return line5, {**form, "line21": Decimal(0), "carryforward": Decimal(0)}
    line6 = max(Decimal(0), v["adjusted_basis_begin"])
    line8 = line6 + v["increases"]
    line10a = line8 - v["decreases"]
    line10b = max(Decimal(0), line10a)
    from .schedule_k1 import part_iii
    p3 = part_iii(at, line10b, what)
    deductible = min(-line5, p3["line20"])
    return -deductible, {**form, "line6": line6, "line7": v["increases"], "line8": line8, "line9": v["decreases"],
                         "line10a": line10a, "line10b": line10b, **p3, "line21": -deductible,
                         "carryforward": -line5 - deductible}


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
    """Type 3: True when it is not a rental activity: an average stay of 7 days or less, or of 30 days or less with
    significant personal services (Instructions for Form 8582, Exceptions, 1a and 1b)."""
    for key in ("average_stay_7_days_or_less", "significant_personal_services", "material_participation"):
        if key in p and kind != 3:
            raise ValueError(f"{what}: {key} is for type 3 (vacation or short-term rental)")
    if kind != 3:
        return False
    if _flag(p, "average_stay_7_days_or_less", what):
        if "significant_personal_services" in p:
            raise ValueError(f"{what}: significant_personal_services is for average stays over 7 days")
        return True
    if _flag(p, "significant_personal_services", what):
        return True
    if "material_participation" in p:
        raise ValueError(f"{what}: material_participation is for a short-term rental that is not a rental activity "
                         f"(an average stay of 7 days or less, or 30 days or less with significant personal services)")
    return False


def _spread(amounts: dict, limit: Decimal) -> dict:
    """``limit`` spread over ``amounts`` pro rata, to the cent, adjusting remainders without negative shares."""
    total = sum(amounts.values(), Decimal(0))
    if total <= limit:
        return dict(amounts)
    out = {k: (v * limit / total).quantize(CENT, ROUND_HALF_UP) for k, v in amounts.items()}
    target = limit.quantize(CENT, ROUND_FLOOR)
    diff = target - sum(out.values(), Decimal(0))
    if diff < 0:
        for k in sorted(out, key=lambda x: (out[x], amounts[x]), reverse=True):
            if diff >= 0:
                break
            take = min(-diff, out[k])
            if take > 0:
                out[k] -= take
                diff += take
    elif diff > 0:
        for k in sorted(out, key=lambda x: (amounts[x] - out[x], amounts[x]), reverse=True):
            if diff <= 0:
                break
            give = min(diff, max(Decimal(0), amounts[k] - out[k]))
            if give > 0:
                out[k] += give
                diff -= give
    return out


def worksheet_5_1(p: dict, income: Decimal, divided: dict, direct: dict, share: Decimal, what: str) -> tuple:
    """Pub. 527 Worksheet 5-1 Parts I-III for a dwelling unit used as a home: the Schedule E lines allowed (by line
    number) and the worksheet."""
    money = {k: _d(p.get(k, 0), f"{what} {k}") for k in WORKSHEET_5_1[1:]}
    if min(money.values()) < 0:
        raise ValueError(f"{what}: {', '.join(WORKSHEET_5_1[1:])} are amounts of zero or more")
    itemizes = _flag(p, "itemizes_deductions", what)
    interest, taxes = divided.get(12, Decimal(0)), divided.get(16, Decimal(0))
    if not itemizes and (money["excess_mortgage_interest"] or money["excess_real_estate_taxes"]):
        raise ValueError(f"{what}: excess_mortgage_interest and excess_real_estate_taxes are for a return that "
                         f"itemizes (with the standard deduction all the rental interest and taxes are lines 4b-4c)")
    if money["excess_mortgage_interest"] > interest or money["excess_real_estate_taxes"] > taxes:
        raise ValueError(f"{what}: the excess interest and taxes are parts of the rental portions of mortgage_interest "
                         f"and taxes")
    w = {"line_f": share.quantize(Decimal("0.0001"), ROUND_HALF_UP), "line1": income,
         "line4b": money["excess_mortgage_interest"] if itemizes else interest,
         "line4c": money["excess_real_estate_taxes"] if itemizes else taxes}
    w["line2a"], w["line2b"], w["line2c"] = interest - w["line4b"], taxes - w["line4c"], Decimal(0)
    w["line2d"] = sum(direct.values(), Decimal(0))
    w["line2e"] = w["line2a"] + w["line2b"] + w["line2d"]
    w["line3"] = max(Decimal(0), income - w["line2e"])
    operating = {k: v for k, v in divided.items() if k not in (12, 16, 18)}
    w["line4a"] = sum(operating.values(), Decimal(0))
    w["line4d"] = money["prior_operating_carryover"]
    w["line4e"] = w["line4a"] + w["line4b"] + w["line4c"] + w["line4d"]
    w["line4f"] = min(w["line3"], w["line4e"])
    w["line5"] = max(Decimal(0), w["line3"] - w["line4f"])
    w["line6a"], w["line6b"], w["line6c"] = Decimal(0), divided.get(18, Decimal(0)), money["prior_depreciation_carryover"]
    w["line6d"] = w["line6a"] + w["line6b"] + w["line6c"]
    w["line6e"] = min(w["line5"], w["line6d"])
    w["line7a"], w["line7b"] = w["line4e"] - w["line4f"], w["line6d"] - w["line6e"]
    allowed = dict(direct)
    for line, v in ((12, w["line2a"]), (16, w["line2b"])):
        if v:
            allowed[line] = allowed.get(line, Decimal(0)) + v
    keys = {**{("4a", k): v for k, v in operating.items()}, ("4b", 12): w["line4b"], ("4c", 16): w["line4c"],
            ("4d", 19): w["line4d"]}
    for (_, line), v in _spread({k: v for k, v in keys.items() if v}, w["line4f"]).items():
        allowed[line] = allowed.get(line, Decimal(0)) + v
    if w["line6e"]:
        allowed[18] = allowed.get(18, Decimal(0)) + w["line6e"]
    return allowed, w


def _qbi_tracking(rows, prior: Decimal, year: int | None, what: str, key: str = "prior_unallowed_qbi",
                  total: str = "prior_unallowed", holder: str = "a rental that is a trade or business for the QBI "
                                                              "deduction") -> list:
    """The QBI Loss Tracking Worksheet rows still suspended (Instructions for Form 8995): [{"year", "amount", "qbi"}],
    oldest first, adding up to the prior unallowed loss."""
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{what}: a prior unallowed loss on {holder} is QBI by the year it was suspended: give "
                         f"{key}, the QBI Loss Tracking Worksheet rows [{{\"year\", \"amount\" (column A), \"qbi\" "
                         f"(column I, 0 before 2018)}}] adding up to {total}")
    out = []
    for n, r in enumerate(rows, 1):
        w = f"{what} {key} {n}"
        if not isinstance(r, dict) or set(r) != {"year", "amount", "qbi"} or isinstance(r["year"], bool) or not isinstance(r["year"], int):
            raise ValueError(f"{w}: give year (the year suspended), amount and qbi")
        amount, qbi = _d(r["amount"], f"{w} amount"), _d(r["qbi"], f"{w} qbi")
        if not (amount > 0 and 0 <= qbi <= amount) or (year is not None and r["year"] >= year):
            raise ValueError(f"{w}: amount is a positive loss from an earlier year, qbi from 0 to amount")
        if r["year"] < 2018 and qbi:
            raise ValueError(f"{w}: all pre-2018 losses are allocable to non-QBI (Instructions for Form 8995)")
        out.append({"year": r["year"], "amount": amount, "qbi": qbi})
    out.sort(key=lambda r: r["year"])
    if sum((r["amount"] for r in out), Decimal(0)) != prior:
        raise ValueError(f"{what}: {key} amounts add up to {sum((r['amount'] for r in out), Decimal(0))}, "
                         f"not {total} ({prior})")
    return out


def fifo_qbi(tracking: list, prior_allowed: Decimal) -> tuple:
    """(the QBI part of the prior loss allowed, a positive loss; the rows still suspended), using the prior loss allowed
    oldest first over the QBI Loss Tracking Worksheet rows (Regulations section 1.199A-3(b)(1)(iv)(A))."""
    left, qbi, nxt = prior_allowed, Decimal(0), []
    for r in tracking:
        take = min(left, r["amount"])
        part = r["qbi"] if take == r["amount"] else (take * r["qbi"] / r["amount"]).quantize(CENT, ROUND_HALF_UP)
        left -= take
        qbi += part
        if r["amount"] - take:
            nxt.append({"year": r["year"], "amount": r["amount"] - take, "qbi": r["qbi"] - part})
    return qbi, nxt


def _fifo_split(tracking: list, prior_allowed: Decimal) -> tuple[Decimal, list, list]:
    """FIFO over QBI Loss Tracking Worksheet rows: returns (qbi_part, freed_rows, remaining_rows)."""
    left, qbi, freed, nxt = prior_allowed, Decimal(0), [], []
    for r in tracking:
        take = min(left, r["amount"])
        part = r["qbi"] if take == r["amount"] else (take * r["qbi"] / r["amount"]).quantize(CENT, ROUND_HALF_UP)
        left -= take
        qbi += part
        if take:
            freed.append({"year": r["year"], "amount": take, "qbi": part})
        if r["amount"] - take:
            nxt.append({"year": r["year"], "amount": r["amount"] - take, "qbi": r["qbi"] - part})
    return qbi, freed, nxt


def _qbi_allowed(row: dict, prior_allowed: Decimal, extra_prior: list | None = None,
                 extra_prior_total: Decimal = Decimal(0)) -> None:
    """Uses the prior loss allowed FIFO over the tracked years: row["qbi_prior_allowed"] (the QBI part, a positive
    loss) and row["qbi_loss_tracking_next"], with this year's unallowed loss added."""
    tracking = sorted((row.get("qbi_tracking") or []) + list(extra_prior or []), key=lambda x: x["year"])
    qbi, _, nxt = _fifo_split(tracking, prior_allowed)
    prior_total = row["prior_unallowed"] + extra_prior_total
    current = row["unallowed"] - (prior_total - prior_allowed)
    if current > 0:
        nxt.append({"year": row["qbi_year"], "amount": current, "qbi": current})
    row["qbi_prior_allowed"] = row.get("at_risk_qbi_absorbed", Decimal(0)) + qbi
    row["qbi_loss_tracking_next"] = nxt


def prepare(rentals: list, year: int) -> dict:
    """Lines 1-21 per property, the passive activities for Form 8582 and the facts for the Schedule E rule."""
    if not isinstance(rentals, list) or not rentals:
        raise ValueError("rentals is a list of rental real estate and royalty properties (Schedule E Part I)")
    rows, passive, not_reported, checks, seen_descriptions = [], [], [], [], set()
    facts = {k: Decimal(0) for k in ("rental_royalty_income", "rental_nonpassive_income", "rental_nonpassive_nii",
                                     "rental_business_losses",
                                     "eic_ws1_royalty_rental_income",
                                     "eic_ws1_royalty_rental_expenses", "f8582_line1a", "f8582_line1b",
                                     "f8582_line1c", "f8582_line2a", "f8582_line2b", "f8582_line2c")}
    for n, p in enumerate(rentals, 1):
        what = f"rental {n} ({p.get('description', '') if isinstance(p, dict) else ''})"
        if not isinstance(p, dict) or set(p) - KEYS:
            raise ValueError(f"{what}: keys are {sorted(KEYS)}")
        desc = str(p.get("description", f"Property {chr(64 + n)}"))
        if desc in seen_descriptions:
            raise ValueError(f"{what}: duplicate rental description {desc!r}; give each property a distinct description")
        seen_descriptions.add(desc)
        kind = p.get("type")
        if kind not in REAL_ESTATE + (6,):
            raise ValueError(f"{what}: type is 1, 2, 3, 4, 5, 6, 7 or 8 (Schedule E line 1b)")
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
        if any(v < 0 for v in lines.values()):
            raise ValueError(f"{what}: expenses cannot be negative")
        direct = p.get("direct_expenses") or {}
        if not isinstance(direct, dict) or set(direct) - set(EXPENSES):
            raise ValueError(f"{what}: direct_expenses are {', '.join(EXPENSES)}")
        direct = {LINES[k]: _d(v, f"{what} direct {k}") for k, v in direct.items()}
        if any(v < 0 for v in direct.values()):
            raise ValueError(f"{what}: direct_expenses cannot be negative")
        income = _d(p.get("rents", 0), f"{what} rents")
        if income < 0:
            raise ValueError(f"{what}: rents cannot be negative")
        home, share = False, Decimal(1)
        if kind != 6:
            for key in ("fair_rental_days", "personal_use_days"):
                days = p.get(key)
                if not isinstance(days, int) or isinstance(days, bool) or not 0 <= days <= 366:
                    raise ValueError(f"{what}: give {key} (Schedule E line 2) as a number of days")
            rented, personal = p["fair_rental_days"], p["personal_use_days"]
            if rented + personal > 366:
                raise ValueError(f"{what}: fair_rental_days + personal_use_days ({rented + personal}) cannot exceed 366")
            if personal and kind not in DWELLING:
                raise ValueError(f"{what}: personal-use days are for a dwelling unit (type 1, 2, 3 or 8)")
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
        divided = lines
        lines = {k: lines.get(k, Decimal(0)) + direct.get(k, Decimal(0)) for k in sorted(set(lines) | set(direct))}
        line20 = sum(lines.values(), Decimal(0))
        raw_line21 = line21 = income - line20
        row = {"description": str(p.get("description", f"Property {chr(64 + n)}")), "type": kind,
               "line3": income if kind != 6 else Decimal(0), "line4": income if kind == 6 else Decimal(0),
               "expenses": {line: lines[line] for line in sorted(lines)},
               "line20": line20, "line21": line21}
        if not home:
            line21, at_risk = _at_risk(p, line21, what)
            if at_risk:
                row.update(line21=line21, form_6198=at_risk, at_risk_carryforward=at_risk["carryforward"])
        if kind == 6:
            if set(p) & {"fair_rental_days", "personal_use_days", "active_participation", "prior_unallowed",
                         "trade_or_business", "direct_expenses", "prior_at_risk_qbi", "prior_unallowed_qbi",
                         *WORKSHEET_5_1}:
                raise ValueError(f"{what}: royalties take only description, type, rents, expenses, all_at_risk, at_risk "
                                 "and prior_at_risk")
            facts["rental_royalty_income"] += line21
            facts["eic_ws1_royalty_rental_income"] += income
            facts["eic_ws1_royalty_rental_expenses"] += line20
            rows.append(row)
            continue
        business = _flag(p, "trade_or_business", what)
        prior_ar = _d(p.get("prior_at_risk", 0), f"{what} prior_at_risk")
        if business and prior_ar > 0:
            ar_tracking = _qbi_tracking(p.get("prior_at_risk_qbi"), prior_ar, year, what,
                                        key="prior_at_risk_qbi", total="prior_at_risk")
        elif "prior_at_risk_qbi" in p:
            raise ValueError(f"{what}: prior_at_risk_qbi is for a rental that is a trade or business for the QBI "
                             f"deduction, with a prior at-risk loss")
        else:
            ar_tracking = []
        if business and row.get("form_6198"):
            ar_carry = row["at_risk_carryforward"]
            ar_current_loss = max(Decimal(0), -raw_line21)
            ar_total_allowed = prior_ar + ar_current_loss - ar_carry
            ar_prior_allowed = min(prior_ar, ar_total_allowed)
            ar_current_allowed = ar_total_allowed - ar_prior_allowed
            ar_qbi_freed, ar_freed_rows, ar_nxt = _fifo_split(ar_tracking, ar_prior_allowed)
            if ar_current_loss - ar_current_allowed > 0:
                ar_nxt.append({"year": year, "amount": ar_current_loss - ar_current_allowed,
                               "qbi": ar_current_loss - ar_current_allowed})
            row["at_risk_qbi_tracking_next"] = ar_nxt
            row["_ar_qbi"] = {"raw_line21": raw_line21, "prior_allowed": ar_prior_allowed,
                              "qbi_freed": ar_qbi_freed, "freed_rows": ar_freed_rows,
                              "current_allowed": ar_current_allowed}
            row["qbi_year"] = year
        prior = _d(p.get("prior_unallowed", 0), f"{what} prior_unallowed")
        if prior < 0:
            raise ValueError(f"{what}: prior_unallowed is a positive amount")
        if business and prior:
            row["qbi_tracking"], row["qbi_year"] = _qbi_tracking(p.get("prior_unallowed_qbi"), prior, year, what), year
        elif "prior_unallowed_qbi" in p:
            raise ValueError(f"{what}: prior_unallowed_qbi is for a rental that is a trade or business for the QBI "
                             f"deduction, with a prior unallowed loss")
        row["trade_or_business"] = business
        if home:
            # Pub. 527; Instructions for Form 8582, Activities That Are Not Passive Activities (item 4): renting a
            # dwelling unit used as a home is not a passive activity, whatever the average period of customer use
            if short and business:
                raise ValueError(f"{what}: a short-term rental that is also used as a home is not a passive activity "
                                 f"and is figured like any unit used as a home: give trade_or_business false")
            if professional or business:
                raise ValueError(f"{what}: {'real_estate_professional' if professional else 'trade_or_business'} "
                                 f"true is for a rental not used as a home")
            carried = (_d(p.get("prior_operating_carryover", 0), f"{what} prior_operating_carryover")
                       or _d(p.get("prior_depreciation_carryover", 0), f"{what} prior_depreciation_carryover"))
            if line21 < 0 or carried:
                # Pub. 527 Worksheet 5-1: rental expenses limited to the rents
                allowed, ws = worksheet_5_1(p, income, divided, direct, share, what)
                row["expenses"] = {line: allowed[line] for line in sorted(allowed) if allowed[line]}
                row["line20"] = sum(row["expenses"].values(), Decimal(0))
                row["line21"] = line21 = income - row["line20"]
                row["worksheet_5_1"] = ws
                checks.append({"description": row["description"], "itemizes": p["itemizes_deductions"]})
            elif set(p) & set(WORKSHEET_5_1):
                raise ValueError(f"{what}: {', '.join(sorted(set(p) & set(WORKSHEET_5_1)))} are for Pub. 527 "
                                 f"Worksheet 5-1 (a unit used as a home whose expenses are more than its rents)")
            line21, at_risk = _at_risk(p, line21, what)
            if at_risk:
                row.update(line21=line21, form_6198=at_risk, at_risk_carryforward=at_risk["carryforward"])
            row.update(fair_rental_days=rented, personal_use_days=personal, used_as_home=True, prior_unallowed=prior)
            if prior:
                # A former passive activity (Instructions for Form 8582): the prior loss and the year's net income up
                # to it go on Form 8582, in Part IV or V; the rest of the income, or the year's loss, is nonpassive.
                on_8582 = min(max(Decimal(0), line21), prior)
                facts["rental_nonpassive_income"] += line21 - on_8582
                facts["rental_nonpassive_nii"] += line21 - on_8582
                active = _flag(p, "active_participation", what)
                part = "IV" if active else "V"
                passive.append({"partnership": None, "property": row["description"], "rental_index": len(rows),
                                "class": "rental_real_estate", "part": part, "income": on_8582, "loss": Decimal(0),
                                "prior": prior})
                line = "1" if active else "2"
                facts[f"f8582_line{line}a"] += on_8582
                facts[f"f8582_line{line}c"] += prior
                row.update(former_passive=True, active_participation=active, form_8582_part=part)
                rows.append(row)
                continue
            facts["rental_nonpassive_income"] += line21
            facts["rental_nonpassive_nii"] += line21
            row.update(nonpassive=True, line22=min(Decimal(0), line21), unallowed=Decimal(0))
            rows.append(row)
            continue
        if set(p) & set(WORKSHEET_5_1):
            # Pub. 527: a carryover stays limited even when the unit is not used as a home in a later year
            raise ValueError(f"{what}: {', '.join(sorted(set(p) & set(WORKSHEET_5_1)))} are for Pub. 527 Worksheet "
                             f"5-1, a unit used as a home; a carryover on a unit not used as a home this year is not "
                             f"supported ({TODO})")
        if short and not business:
            raise ValueError(f"{what}: a short-term rental (not a rental activity) that is not a trade or business "
                             f"activity is not supported ({TODO})")
        if short and _flag(p, "material_participation", what):
            # Instructions for Form 8582: a trade or business activity with material participation is not passive
            # A former passive activity (Instructions for Form 8582): the prior loss and the year's net income up to it
            # go on Form 8582 (line 2, a trade or business activity); the rest of the income, or the loss, is
            # nonpassive.
            on_8582 = min(max(Decimal(0), line21), prior)
            facts["rental_nonpassive_income"] += line21 - on_8582
            if _flag(p, "net_investment_income", what):
                facts["rental_nonpassive_nii"] += line21 - on_8582
            facts["rental_business_losses"] += max(Decimal(0), -line21)
            row.update(fair_rental_days=rented, personal_use_days=personal, material_participation=True,
                       prior_unallowed=prior)
            if prior:
                passive.append({"partnership": None, "property": row["description"], "rental_index": len(rows),
                                "class": "trade_or_business", "part": "V", "income": on_8582, "loss": Decimal(0),
                                "prior": prior})
                facts["f8582_line2a"] += on_8582
                facts["f8582_line2c"] += prior
                row.update(former_passive=True, active_participation=False, form_8582_part="V")
                rows.append(row)
                continue
            row.update(nonpassive=True, line22=min(Decimal(0), line21), unallowed=Decimal(0))
            rows.append(row)
            continue
        if professional:
            # Instructions for Schedule E: not a passive activity; the whole of line 21 is reported
            row.update(fair_rental_days=rented, personal_use_days=personal, real_estate_professional=True,
                       prior_unallowed=prior)
            # A former passive activity (Instructions for Form 8582): the prior loss and the year's net income up to
            # it go on Form 8582; the rest is nonpassive.
            on_8582 = min(max(Decimal(0), line21), prior)
            nonpassive = line21 - on_8582
            facts["rental_nonpassive_income"] += nonpassive
            if _flag(p, "net_investment_income", what):
                facts["rental_nonpassive_nii"] += nonpassive
            facts["rental_business_losses"] += max(Decimal(0), -line21)
            if not prior:
                row.update(nonpassive=True, line22=min(Decimal(0), line21), unallowed=Decimal(0))
                rows.append(row)
                continue
            active = _flag(p, "active_participation", what)
            part = "IV" if active else "V"
            act = {"partnership": None, "property": row["description"], "rental_index": len(rows),
                   "class": "rental_real_estate", "part": part, "income": on_8582, "loss": Decimal(0), "prior": prior}
            line = "1" if active else "2"
            facts[f"f8582_line{line}a"] += on_8582
            facts[f"f8582_line{line}c"] += prior
            row.update(former_passive=True, active_participation=active, form_8582_part=part)
            passive.append(act)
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
        act = {"partnership": None, "property": row["description"], "rental_index": len(rows),
               "class": "trade_or_business" if short else "rental_real_estate", "part": part,
               "income": max(Decimal(0), line21), "loss": max(Decimal(0), -line21), "prior": prior}
        line = "1" if active else "2"
        facts[f"f8582_line{line}a"] += act["income"]
        facts[f"f8582_line{line}b"] += act["loss"]
        facts[f"f8582_line{line}c"] += act["prior"]
        row["form_8582_part"] = part
        passive.append(act)
        rows.append(row)
    return {"rows": rows, "passive": passive, "facts": facts, "not_reported": not_reported,
            "deduction_checks": checks}


def finish(prepared: dict, activities: list | None) -> dict:
    """Line 22 per rental real estate property from Form 8582's allocation (``activities``: the allocated rows of
    every passive activity, or None when Form 8582 could not be figured), lines 23a-26, and the rentals' passive
    amount (their income less the losses Form 8582 allows)."""
    rows = prepared["rows"]
    if activities is None:
        return prepared
    by_index = {a["rental_index"]: a for a in activities if a.get("rental_index") is not None}
    allocated = {a["property"]: a for a in activities if a.get("property") is not None}
    reported = Decimal(0)
    for idx, row in enumerate(rows):
        if row["type"] == 6 or row.get("nonpassive"):
            continue
        a = by_index[idx] if idx in by_index else allocated[row["description"]]
        if row.get("former_passive"):
            # Line 22: the year's (nonpassive) loss and the prior loss Form 8582 allows; only the income entered on
            # Form 8582 is passive.
            row["line22"], row["unallowed"] = min(Decimal(0), row["line21"]) - a["allowed"], a["unallowed"]
            reported += a["income"] - a["allowed"]
            continue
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
    rental_qbi = Decimal(0)
    for r in rows:
        ar = r.pop("_ar_qbi", None)
        if ar is not None:
            raw21 = ar["raw_line21"]
            if r.get("nonpassive") or r.get("former_passive") or r["line21"] >= 0:
                # All freed prior at-risk losses are allowed immediately (not suspended by Form 8582).
                r["at_risk_qbi_absorbed"] = ar["qbi_freed"]
                if r.get("qbi_tracking"):
                    if r.get("former_passive"):
                        prior_allowed = min(Decimal(0), r["line21"]) - r["line22"]
                    elif r.get("nonpassive"):
                        prior_allowed = r["prior_unallowed"]
                    else:
                        prior_allowed = min(r["prior_unallowed"], -r["line22"])
                    r["prior_allowed"] = prior_allowed
                    _qbi_allowed(r, prior_allowed)
                else:
                    r["qbi_prior_allowed"] = ar["qbi_freed"]
                if r.get("trade_or_business"):
                    rental_qbi += raw21 if raw21 >= 0 else -ar["current_allowed"]
            else:
                # Passive loss on line 21: current-year profit (if any) absorbs oldest freed at-risk losses immediately;
                # any remaining freed at-risk losses enter Form 8582 alongside prior_unallowed.
                absorbed = min(max(Decimal(0), raw21), ar["prior_allowed"])
                qbi_abs, _, ar_to_8582 = _fifo_split(ar["freed_rows"], absorbed)
                r["at_risk_qbi_absorbed"] = qbi_abs
                extra_total = sum((x["amount"] for x in ar_to_8582), Decimal(0))
                prior_total = r["prior_unallowed"] + extra_total
                prior_allowed = min(prior_total, -r["line22"])
                r["prior_allowed"] = prior_allowed
                _qbi_allowed(r, prior_allowed, ar_to_8582, extra_total)
                if r.get("trade_or_business"):
                    rental_qbi += raw21 if raw21 >= 0 else r["line22"] + prior_allowed
        else:
            if r.get("qbi_tracking"):
                if r.get("former_passive"):
                    prior_allowed = min(Decimal(0), r["line21"]) - r["line22"]
                elif r.get("nonpassive"):
                    prior_allowed = r["prior_unallowed"]
                else:   # Regulations section 1.199A-3(b)(1)(iv)(A): the oldest losses are used first
                    prior_allowed = min(r["prior_unallowed"], -r["line22"])
                r["prior_allowed"] = prior_allowed
                _qbi_allowed(r, prior_allowed)
            if r.get("trade_or_business"):
                rental_qbi += r["line21"] if r["line21"] >= 0 else r["line22"] + r.get("prior_allowed", Decimal(0))
    # Instructions for Form 8995: only the part of a loss included in taxable income is qualified business income;
    # the prior losses allowed are a loss from a separate trade or business (line 3)
    prepared["rental_qbi"] = rental_qbi
    prepared["rental_qbi_prior_allowed"] = sum((r.get("qbi_prior_allowed", Decimal(0)) for r in rows), Decimal(0))
    return prepared
