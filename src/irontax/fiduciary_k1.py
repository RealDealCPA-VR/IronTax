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

Refused by name: a first tier larger than DNI when there is a charitable deduction (the first tier is measured against
DNI figured without it), the separate share rule (guarded on the return), directly apportioned deductions (box 9),
amounts in the final year (box 11) and a negative class.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CLASSES = ("box1", "box2a", "box3", "box4a", "box5", "box6", "box7", "box8", "box14a")
CENT = Decimal("0.01")


def _d(value, what: str) -> Decimal:
    try:
        return Decimal(str(value))
    except Exception:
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
        extra = set(b) - {"name", "income_required", "other_amounts", "case", "owner_type", "k1"}
        if extra:
            raise ValueError(f"beneficiary {name}: unknown keys {sorted(extra)}")
        req, other = _d(b.get("income_required", 0), "income_required"), _d(b.get("other_amounts", 0), "other_amounts")
        if req < 0 or other < 0:
            raise ValueError(f"beneficiary {name}: income_required and other_amounts cannot be negative")
        out.append({**b, "name": name, "income_required": req, "other_amounts": other})
    return out


def _classes(case: dict) -> dict[str, Decimal]:
    raw = case.get("dni_classes")
    if not isinstance(raw, dict) or not raw:
        raise ValueError("a Form 1041 simulation needs dni_classes: DNI by Schedule K-1 box after the deductions are "
                         "allocated among the classes of income")
    unknown = set(raw) - set(CLASSES) - {"box2b"}
    if unknown:
        raise ValueError(f"dni_classes: unknown boxes {sorted(unknown)} (box 9 directly apportioned deductions and box "
                         f"11 final-year items are not figured)")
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
    if specific is not False:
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
    tier1 = sum((b["income_required"] for b in bens), Decimal(0))
    tier2 = sum((b["other_amounts"] for b in bens), Decimal(0))
    charity = Decimal(str(values.get("fid_sch_a_line7", 0)))
    if charity > 0 and tier1 > dni:
        raise ValueError("the income required to be distributed currently is more than DNI and there is a charitable "
                         "deduction: the first tier is measured against DNI figured without the charitable deduction "
                         "(section 662(a)(1)), which is not figured")
    rows = []
    for b in bens:
        first = b["income_required"] if tier1 <= dni or not tier1 else b["income_required"] * dni / tier1
        rows.append({"name": b["name"], "first": first})
    left = max(Decimal(0), dni - sum((r["first"] for r in rows), Decimal(0)))
    for b, r in zip(bens, rows):
        r["second"] = b["other_amounts"] if tier2 <= left or not tier2 else b["other_amounts"] * left / tier2
        r["included"] = _cents(r["first"] + r["second"])
        r["first"], r["second"] = _cents(r["first"]), _cents(r["second"])
        r["k1"] = _split(r["first"] + r["second"], classes, dni) if dni > 0 else {}
    return rows
