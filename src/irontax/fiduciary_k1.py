"""Schedule K-1 (Form 1041) for each beneficiary: an estate's or trust's distributable net income by tier and class.

A Form 1041 case for ``irontax simulate`` lists its ``beneficiaries`` and ``dni_classes``:

    beneficiaries  [{"name", "income_required" (first tier), "other_amounts" (second tier), "case" (the beneficiary's
                   Form 1040 case, optional), "owner_type" ("individual" by default), "k1" (the beneficiary's own
                   answers the K-1 asks, such as material_participation or active_participation)}]. Their totals become
                   Schedule B lines 9 and 10 (fid_income_required, fid_other_distributions).
    dni_classes    the classes of income making up DNI after the deductions are allocated among them, by Schedule
                   K-1 box: box1 (interest), box2a (ordinary dividends) with box2b (the qualified part of box2a), box3
                   (net short-term gain), box4a (net long-term gain), box5 (other portfolio and nonbusiness income),
                   box6 (ordinary business income), box7 (net rental real estate income), box8 (other rental income)
                   and box14a (tax-exempt interest). Deductions directly attributable to a class come off that class;
                   the others may go to any class, with a reasonable part to tax-exempt income, and the charitable
                   deduction ratably to every class (Instructions for Form 1041, Allocation of deductions). That
                   choice is the fiduciary's, so the net classes are stated; they must add up to DNI (Schedule B line
                   7), box14a must be Schedule B line 2, and no class in boxes 1-8 can be negative.

Inclusion (sections 652 and 662; Instructions for Form 1041, Inclusion of Amounts in Beneficiaries' Income): each
first-tier beneficiary includes the income required to be distributed to it, or its proportionate share of DNI when
the first-tier total is more; each second-tier beneficiary includes the other amounts paid, or its proportionate share
of DNI less the first-tier amounts when the second-tier total is more. Character (sections 652(b) and 662(b)): each
amount has the same proportion of each class as the class has to DNI. Amounts are rounded to the cent, the remainder
going to the largest class.

The case says whether the governing instrument or local law allocates different classes to different beneficiaries
(governing_instrument_allocates_classes); true, which overrides the proportion (Treas. Reg. 1.652(b)-2(a), 1.662(b)-1),
is refused by name. Authorities: reg-1.652b-2, reg-1.662a-2, reg-1.662a-3, reg-1.662b-1, and the examples in
reg-1.652c-4 and reg-1.662c-4, which are the tests.

Box 9, the directly apportioned deductions, each {amount, box, accounting_income, reserve} in the case:
- code A, "depreciation": apportioned between the income beneficiaries and the trustee on the trust income allocable
  to each (each beneficiary's accounting_income), after the income set aside for a depreciation reserve, which takes
  the deduction first (Treas. Reg. 1.167(h)-1(b); estates, (c));
- code B, "depletion": the same, but on the trust income from the mineral or timber property allocable to each
  (accounting_income is the trust's income from the property; allocable gives each beneficiary's part by name), after
  any depletion reserve (Treas. Reg. 1.611-1(c)(4); estates, (c)(5));
- code C, "amortization": apportioned on the principles for depreciation and depletion (Treas. Reg. 1.642(f)-1), so
  as code A.
Each beneficiary's shares are added by the box of their activity. The trustee's share is part of the return's own
stated amounts.

Box 11, the final year (section 642(h)): the case's "final_year" gives what the fiduciary figured for the beneficiaries
succeeding to the property: box11a, the excess deductions on termination allowed in arriving at AGI (section 67(e)
expenses); box11b, those that are non-miscellaneous itemized deductions, an object by the Schedule A fact each goes to;
box11c and box11d, the short-term and long-term capital loss carryovers; box11e and box11f, the NOL and ATNOL
carryovers. The character of the excess deductions follows the fiduciary's allocation of deductions to income (Treas.
Reg. 1.642(h)-2(b)(2), 1.652(b)-3), which is given, as dni_classes are; their total is checked against the return:
deductions other than the exemption, the charitable deduction and an NOL carryover deduction, less gross income, less
the year's own NOL (Treas. Reg. 1.642(h)-2(a) and (d)). Each amount is allocated on each beneficiary's
succeeding_share, its share of the burden of the loss or deductions (Treas. Reg. 1.642(h)-4); a beneficiary without
one succeeds to none. Authorities: reg-1.642h-1, reg-1.642h-2, reg-1.642h-4 and the examples in reg-1.642h-5,
which are the tests.

Separate shares (section 663(c)): the case's "separate_shares" is a list of {name, beneficiaries (their names),
dni_classes}, each share's DNI by K-1 box as the fiduciary allocated income and deductions to it. Each share is a
separate trust or estate for DNI only (Treas. Reg. 1.663(c)-1, -2): its beneficiaries' tiers and classes are figured
against its own DNI, and the return's income distribution deduction is the total of each share's Schedule B line 15
(fid_separate_share_idd, with fid_separate_shares). The shares' DNI must add up to Schedule B line 7 and their box14a
to line 2. Tests: the examples in reg-1.663c-5.

Refused by name: a first tier larger than DNI when there is a charitable deduction (the first tier is measured against
DNI figured without it), separate shares with a charitable deduction or a beneficiary in more than one share, a final year with a section 691(c)
deduction or an NOL carryover in the last year of its carryover period (whose unabsorbed part is an excess deduction),
and a negative class.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from .money import D
from .schedule_k1_1041 import SCHEDULE_A

CLASSES = ("box1", "box2a", "box3", "box4a", "box5", "box6", "box7", "box8", "box14a")
BENEFICIARY_KEYS = {"name", "income_required", "other_amounts", "case", "owner_type", "k1", "accounting_income",
                    "succeeding_share"}
CENT = Decimal("0.01")


def _d(value, what: str) -> Decimal:
    try:
        return D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def _cents(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def beneficiaries(case: dict) -> list[dict]:
    """The case's beneficiaries, checked, with income_required and other_amounts as Decimals."""
    rows = case.get("beneficiaries") or []
    if not rows:
        raise ValueError("a Form 1041 simulation needs the case's beneficiaries list")
    out, names = [], set()
    for i, b in enumerate(rows, 1):
        name = str(b.get("name") or f"beneficiary {i}")
        if name in names:
            raise ValueError(f"two beneficiaries are named {name!r}")
        names.add(name)
        extra = set(b) - BENEFICIARY_KEYS
        if extra:
            raise ValueError(f"beneficiary {name}: unknown keys {sorted(extra)}; valid keys: {sorted(BENEFICIARY_KEYS)}")
        req, other = _d(b.get("income_required", 0), "income_required"), _d(b.get("other_amounts", 0), "other_amounts")
        if req < 0 or other < 0:
            raise ValueError(f"beneficiary {name}: income_required and other_amounts cannot be negative")
        out.append({**b, "name": name, "income_required": req, "other_amounts": other})
    return out


def _classes(case: dict) -> dict[str, Decimal]:
    raw = case.get("dni_classes")
    if raw is not None and case.get("separate_shares") is not None:
        raise ValueError("give separate_shares (with each share's dni_classes) or dni_classes, not both")
    if raw is None and case.get("separate_shares") is not None:
        raw = {}
        for share in case["separate_shares"]:
            for k, x in (share.get("dni_classes") or {}).items():
                raw[k] = _d(raw.get(k, 0), k) + _d(x, k)
        raw = raw or {"box1": 0}
    if raw is None and case.get("final_year") is not None:
        raw = {"box1": 0}
    if not isinstance(raw, dict) or not raw:
        raise ValueError("a Form 1041 simulation needs dni_classes: DNI by Schedule K-1 box after the deductions are "
                         "allocated among the classes of income")
    valid_boxes = set(CLASSES) | {"box2b"}
    unknown = set(raw) - valid_boxes
    if unknown:
        raise ValueError(f"dni_classes: unknown boxes {sorted(unknown)}; valid keys: {sorted(valid_boxes)} "
                         "(box 9 is given as the case's depreciation, depletion and amortization; box 11 final-year "
                         "items are given as final_year)")
    out = {k: _d(raw.get(k, 0), k) for k in CLASSES + ("box2b",)}
    negative = [k for k in CLASSES if k != "box14a" and out[k] < 0]
    if negative:
        raise ValueError(f"dni_classes: {negative} are negative; no class in boxes 1 through 8 can be negative "
                         "(Instructions for Form 1041, Allocation of deductions)")
    if out["box14a"] < 0 or out["box2b"] < 0 or out["box2b"] > out["box2a"]:
        raise ValueError("dni_classes: box14a and box2b cannot be negative, and box2b (qualified dividends) is part "
                         "of box2a")
    return out


def _split(amount: Decimal, classes: dict[str, Decimal], dni: Decimal) -> dict[str, Decimal]:
    """amount in the proportion each class has to DNI, to the cent, the remainder on the largest class."""
    parts = {k: _cents(amount * classes[k] / dni) for k in CLASSES if classes[k]}
    if parts:
        largest = max(parts, key=lambda k: (classes[k], -CLASSES.index(k)))
        parts[largest] += _cents(amount) - sum(parts.values())
    if classes["box2b"] and "box2a" in parts:
        parts["box2b"] = min(parts["box2a"], _cents(amount * classes["box2b"] / dni))
    return parts


def allocate(case: dict, values: dict) -> list[dict]:
    """Each beneficiary's inclusion by tier and its Schedule K-1 boxes, from the return's values (fid_sch_b_line7,
    fid_sch_a_line7, fid_adjusted_tax_exempt_interest)."""
    bens = beneficiaries(case)
    classes = _classes(case)
    specific = case.get("governing_instrument_allocates_classes")
    if specific is None:
        raise ValueError("say whether the governing instrument or local law allocates different classes of income to "
                         "different beneficiaries (governing_instrument_allocates_classes: true or false; Treas. Reg. "
                         "1.652(b)-2(a) and 1.662(b)-1)")
    if not isinstance(specific, bool):
        raise ValueError("governing_instrument_allocates_classes must be true or false")
    if specific is True:
        raise ValueError("classes of income allocated to particular beneficiaries by the governing instrument or local "
                         "law (Treas. Reg. 1.662(b)-1) are not figured: only the proportional allocation is")
    dni = Decimal(str(values["fid_sch_b_line7"]))
    total = sum((classes[k] for k in CLASSES), Decimal(0))
    if total != dni:
        raise ValueError(f"dni_classes add up to {total}, not the distributable net income on Schedule B line 7 ({dni})")
    tei = Decimal(str(values.get("fid_adjusted_tax_exempt_interest", 0)))
    if classes["box14a"] != tei:
        raise ValueError(f"dni_classes box14a ({classes['box14a']}) must be the adjusted tax-exempt interest on "
                         f"Schedule B line 2 ({tei})")
    charity = Decimal(str(values.get("fid_sch_a_line7", 0)))
    groups = [(bens, classes, dni)]
    if case.get("separate_shares") is not None:
        if charity > 0:
            raise ValueError("separate shares with a charitable deduction (Treas. Reg. 1.663(c)-2(b)(4)) are not figured")
        groups = _shares(case["separate_shares"], bens)
    rows = {}
    for members, cls, share_dni in groups:
        tier1 = sum((b["income_required"] for b in members), Decimal(0))
        tier2 = sum((b["other_amounts"] for b in members), Decimal(0))
        if charity > 0 and tier1 > share_dni:
            raise ValueError("the income required to be distributed currently is more than DNI and there is a "
                             "charitable deduction: the first tier is measured against DNI figured without the "
                             "charitable deduction (section 662(a)(1)), which is not figured")
        for b in members:
            first = b["income_required"] if tier1 <= share_dni or not tier1 else b["income_required"] * share_dni / tier1
            rows[b["name"]] = {"name": b["name"], "first": first}
        left = max(Decimal(0), share_dni - sum((rows[b["name"]]["first"] for b in members), Decimal(0)))
        for b in members:
            r = rows[b["name"]]
            r["second"] = b["other_amounts"] if tier2 <= left or not tier2 else b["other_amounts"] * left / tier2
            r["first"], r["second"] = _cents(r["first"]), _cents(r["second"])
            r["included"] = r["first"] + r["second"]
            r["k1"] = _split(r["included"], cls, share_dni) if share_dni > 0 else {}
    rows = [rows[b["name"]] for b in bens]
    for kind in APPORTIONED:
        if case.get(kind) is None:
            continue
        for r, share in zip(rows, _apportion(kind, case[kind], bens)):
            if share:
                box9 = r["k1"].setdefault("box9", {})
                box9[case[kind]["box"]] = box9.get(case[kind]["box"], Decimal(0)) + share
    if case.get("final_year") is not None:
        for r, box11 in zip(rows, _final_year(case["final_year"], bens, values)):
            r["k1"].update(box11)
    return rows


def _shares(shares, bens: list[dict]) -> list[tuple]:
    """Each separate share's beneficiaries, DNI classes and DNI (Treas. Reg. 1.663(c)-2(b)(1))."""
    if not isinstance(shares, list) or len(shares) < 2:
        raise ValueError("separate_shares is a list of at least two shares, each {name, beneficiaries, dni_classes}")
    by_name = {b["name"]: b for b in bens}
    seen, out = set(), []
    for i, share in enumerate(shares, 1):
        if not isinstance(share, dict) or set(share) - {"name", "beneficiaries", "dni_classes"}:
            raise ValueError(f"separate share {i}: give name, beneficiaries (their names) and dni_classes")
        names = share.get("beneficiaries")
        if not isinstance(names, list) or not names:
            raise ValueError(f"separate share {share.get('name', i)}: beneficiaries must be a non-empty list of "
                             "beneficiary names")
        if len(names) != len(set(names)):
            raise ValueError(f"separate share {share.get('name', i)}: duplicate beneficiary in beneficiaries")
        unknown = [n for n in names if n not in by_name]
        if unknown:
            raise ValueError(f"separate share {share.get('name', i)}: {unknown} are not among the beneficiaries")
        if set(names) & seen:
            raise ValueError("a beneficiary of more than one separate share (Treas. Reg. 1.663(c)-4(a)) is not "
                             "figured")
        seen |= set(names)
        cls = _classes({"dni_classes": share.get("dni_classes") or {"box1": 0}})
        out.append(([by_name[n] for n in names], cls, sum((cls[k] for k in CLASSES), Decimal(0))))
    missing = [b["name"] for b in bens if b["name"] not in seen]
    if missing:
        raise ValueError(f"separate shares: {missing} are in no share")
    return out


def separate_share_idd(case: dict, values: dict) -> Decimal:
    """The income distribution deduction with separate shares: each share's Schedule B lines 11-15 with its own DNI and
    tax-exempt interest, added up (section 663(c); Instructions for Form 1041, Separate share rule)."""
    total = Decimal(0)
    for members, cls, dni in _shares(case["separate_shares"], beneficiaries(case)):
        paid = sum((b["income_required"] + b["other_amounts"] for b in members), Decimal(0))
        tei = cls["box14a"]
        line12 = tei if dni <= paid else (tei * paid / dni if dni else Decimal(0))
        total += min(max(Decimal(0), paid - line12), max(Decimal(0), dni - tei))
    return _cents(total)


FINAL = ("box11a", "box11b", "box11c", "box11d", "box11e", "box11f")


def _share_out(amount: Decimal, shares: list[Decimal]) -> list[Decimal]:
    """amount on the shares, to the cent, the remainder to the largest share."""
    parts = [_cents(amount * x) for x in shares]
    if amount and parts:
        i = max(range(len(shares)), key=lambda j: (shares[j], -j))
        parts[i] += _cents(amount) - sum(parts, Decimal(0))
    return parts


def _final_year(final: dict, bens: list[dict], values: dict) -> list[dict]:
    """Box 11 for each beneficiary succeeding to the property (section 642(h); Treas. Reg. 1.642(h)-1 to -4)."""
    if not isinstance(final, dict) or set(final) - set(FINAL):
        raise ValueError(f"final_year is an object of {', '.join(FINAL)} (box11b by Schedule A fact)")
    money = {k: _d(final.get(k, 0), f"final_year {k}") for k in FINAL if k != "box11b"}
    b11b = final.get("box11b") or {}
    if not isinstance(b11b, dict):
        raise ValueError("final_year box11b is an object by the Schedule A fact each non-miscellaneous itemized "
                         "deduction goes to")
    unknown_11b = set(b11b) - set(SCHEDULE_A)
    if unknown_11b:
        raise ValueError(f"final_year box11b: unknown keys {sorted(unknown_11b)}; valid keys: {sorted(SCHEDULE_A)}")
    b11b = {k: _d(x, f"final_year box11b {k}") for k, x in b11b.items()}
    if any(x < 0 for x in list(money.values()) + list(b11b.values())):
        raise ValueError("final_year amounts cannot be negative")
    if _d(values.get("fid_estate_tax_deduction", 0), "fid_estate_tax_deduction"):
        raise ValueError("box 11 in a final year with a section 691(c) deduction (Form 1041 line 19) is not figured")
    for k in ("fid_line17", "fid_sch_a_line7", "fid_nol_generated"):
        if k not in values:
            raise ValueError(f"box 11 needs the return's {k}")
    line17, charity, nol = (Decimal(str(values[k])) for k in ("fid_line17", "fid_sch_a_line7", "fid_nol_generated"))
    nol_deduction = _d(values.get("fid_nol_deduction", 0), "fid_nol_deduction")
    excess = max(Decimal(0), -line17 - charity - nol_deduction) - nol
    stated = money["box11a"] + sum(b11b.values(), Decimal(0))
    if stated != max(Decimal(0), excess):
        raise ValueError(f"final_year box11a and box11b add up to {stated}, but the excess deductions on termination "
                         f"are {max(Decimal(0), excess)}: deductions other than the exemption, the charitable deduction "
                         "and an NOL carryover deduction, less gross income, less the year's own NOL (Treas. Reg. "
                         "1.642(h)-2(a) and (d)); an NOL carryover in the last year of its carryover period is not "
                         "figured")
    raw = [b.get("succeeding_share") for b in bens]
    if all(x is None for x in raw):
        raise ValueError("with final_year, give each beneficiary succeeding to the property its succeeding_share: its "
                         "share of the burden of the loss or deductions, as a fraction (Treas. Reg. 1.642(h)-4)")
    shares = [_d(x if x is not None else 0, "succeeding_share") for x in raw]
    if any(x < 0 for x in shares) or sum(shares, Decimal(0)) != 1:
        raise ValueError("the beneficiaries' succeeding_share fractions cannot be negative and must add up to 1")
    out = [dict() for _ in bens]
    for k, amount in money.items():
        for o, part in zip(out, _share_out(amount, shares)):
            if part:
                o[k] = part
    for fact, amount in b11b.items():
        for o, part in zip(out, _share_out(amount, shares)):
            if part:
                o.setdefault("box11b", {})[fact] = part
    return out


# Box 9 codes A-C and the regulation that apportions each.
APPORTIONED = {"depreciation": "Treas. Reg. 1.167(h)-1(b)", "depletion": "Treas. Reg. 1.611-1(c)(4)",
               "amortization": "Treas. Reg. 1.642(f)-1"}


def _apportion(kind: str, item: dict, bens: list[dict]) -> list[Decimal]:
    """Each beneficiary's share of a directly apportioned deduction: on the trust (or estate) income allocable to it
    (for depletion, the income from the property), after any income set aside for a reserve, which takes the deduction
    first (Treas. Reg. 1.167(h)-1(b) and (c), 1.611-1(c)(4) and (5), 1.642(f)-1)."""
    keys = {"amount", "box", "accounting_income", "reserve"} | ({"allocable"} if kind == "depletion" else set())
    base = ("the trust's income from the property, with allocable: each beneficiary's part of it by name"
            if kind == "depletion" else "the trust's income for the year")
    if not isinstance(item, dict) or set(item) - keys:
        raise ValueError(f"{kind} is {{amount, box (box5-box8, the activity it belongs to), accounting_income ({base}), "
                         f"reserve (income set aside for a {kind} reserve)}}")
    missing = sorted(k for k in keys if k not in item)
    if missing:
        raise ValueError(f"{kind}: give {missing} (reserve is 0 when the governing instrument and local law "
                         f"provide for no {kind} reserve)")
    if item["box"] not in ("box5", "box6", "box7", "box8"):
        raise ValueError(f"{kind} box must be box5, box6, box7 or box8, the box of the activity it belongs to")
    amount, fai, reserve = (_d(item[k], k) for k in ("amount", "accounting_income", "reserve"))
    if amount < 0 or reserve < 0 or fai <= reserve:
        raise ValueError(f"{kind}: amount and reserve cannot be negative, and accounting_income must be more than "
                         "the reserve")
    if kind == "depletion":
        given = item["allocable"]
        names = [b["name"] for b in bens]
        if not isinstance(given, dict) or set(given) - set(names):
            raise ValueError(f"depletion allocable must be an object by beneficiary name ({names}): the trust income "
                             "from the property allocable to each (Treas. Reg. 1.611-1(c)(4))")
        allocable = [_d(given.get(n, 0), f"depletion allocable {n}") for n in names]
    else:
        if any("accounting_income" not in b for b in bens):
            raise ValueError(f"with {kind}, every beneficiary gives accounting_income: the trust income allocable to "
                             f"it, on which the deduction is apportioned ({APPORTIONED[kind]})")
        allocable = [_d(b["accounting_income"], "accounting_income") for b in bens]
    if any(x < 0 for x in allocable) or sum(allocable, Decimal(0)) > fai - reserve:
        raise ValueError(f"{kind}: the beneficiaries' shares of the income cannot be negative or add up to more than "
                         "accounting_income less the reserve")
    rest = max(Decimal(0), amount - reserve)
    denom = fai - reserve
    shares = [_cents(rest * x / denom) for x in allocable]
    total_alloc = sum(allocable, Decimal(0))
    if rest and total_alloc > 0:
        target = _cents(rest) if total_alloc == denom else _cents(rest * total_alloc / denom)
        diff = target - sum(shares, Decimal(0))
        if diff < 0:
            for i in sorted(range(len(shares)), key=lambda j: (shares[j], allocable[j]), reverse=True):
                if diff >= 0:
                    break
                take = min(-diff, shares[i])
                if take > 0:
                    shares[i] -= take
                    diff += take
        elif diff > 0:
            eligible = [j for j in range(len(shares)) if allocable[j] > 0]
            if eligible:
                best = max(eligible, key=lambda j: (allocable[j], -j))
                shares[best] += diff
    return shares
