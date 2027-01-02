"""Form 1120 Schedule C line 3: dividends on debt-financed portfolio stock, one entry per stock (section 246A).

Each entry gives the dividends (column (a)), whether the corporation owns 20% or more of the payer (section
243(c)(2)), the average indebtedness percentage (section 246A(d)) and the interest deduction allocable to the
dividends. The 50% or 65% rate is multiplied by 100% minus the average indebtedness percentage (section 246A(a)),
and the reduction is at most the allocable interest (section 246A(e)). For a foreign corporation the rate applies to
the U.S.-source portion of the dividends (section 245(a)(1)), which the entry gives. The rows are the statement the
Instructions for Form 1120 ask to attach showing how line 3, column (c), was figured.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

KEYS = {"description", "amount", "owned_20_or_more", "average_indebtedness_pct", "allocable_interest", "foreign",
        "us_source_portion"}
CENT = Decimal("0.01")


def _d(value, what: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{what} must be a number, not {value!r}")
    try:
        d = Decimal(str(value))
    except Exception:
        raise ValueError(f"{what} must be a number, not {value!r}") from None
    if not d.is_finite():
        raise ValueError(f"{what} must be a finite number, not {value!r}")
    return d


def prepare(items: list[dict]) -> dict:
    """The debt-financed stock list -> one row per stock and the column (a) and (c) totals by ownership class."""
    rows = []
    totals = {"less_than_20": [Decimal(0), Decimal(0)], "20_or_more": [Decimal(0), Decimal(0)]}
    for n, s in enumerate(items, 1):
        what = f"debt-financed stock {n}"
        unknown = set(s) - KEYS
        if unknown:
            raise ValueError(f"{what}: unknown keys {sorted(unknown)}")
        for key in ("amount", "owned_20_or_more", "average_indebtedness_pct", "allocable_interest"):
            if key not in s:
                raise ValueError(f"{what} needs {key}")
        if not isinstance(s["owned_20_or_more"], bool) or not isinstance(s.get("foreign", False), bool):
            raise ValueError(f"{what}: owned_20_or_more and foreign are true or false")
        amount = _d(s["amount"], f"{what} amount")
        pct = _d(s["average_indebtedness_pct"], f"{what} average_indebtedness_pct")
        interest = _d(s["allocable_interest"], f"{what} allocable_interest")
        if amount <= 0 or interest < 0 or not 0 <= pct <= 1:
            raise ValueError(f"{what}: amount must be more than zero, allocable_interest zero or more, and "
                             "average_indebtedness_pct a decimal from 0 to 1 (0.40 for 40%)")
        if s.get("foreign"):
            if "us_source_portion" not in s:
                raise ValueError(f"{what}: a foreign corporation's dividends need their us_source_portion "
                                 "(section 245(a)(3))")
            base = _d(s["us_source_portion"], f"{what} us_source_portion")
            if not 0 <= base <= amount:
                raise ValueError(f"{what}: us_source_portion must be from zero to the amount")
        elif "us_source_portion" in s:
            raise ValueError(f"{what}: us_source_portion is for a foreign corporation (give foreign: true)")
        else:
            base = amount
        cls = "20_or_more" if s["owned_20_or_more"] else "less_than_20"
        rate = Decimal("0.65") if s["owned_20_or_more"] else Decimal("0.50")
        full = base * rate
        reduction = min(full * pct, interest)
        deduction = (full - reduction).quantize(CENT, ROUND_HALF_UP)
        rows.append({"description": s.get("description", ""), "class": cls, "foreign": bool(s.get("foreign")),
                     "amount": amount, "base": base, "rate": rate, "average_indebtedness_pct": pct,
                     "percentage": rate * (1 - pct), "reduction_before_cap": full * pct,
                     "allocable_interest": interest, "reduction": reduction, "deduction": deduction})
        totals[cls][0] += amount
        totals[cls][1] += deduction
    facts = {}
    for cls, (a, c) in totals.items():
        if a:
            facts[f"corp_div_debt_financed_{cls}"] = a
            facts[f"corp_debt_financed_deduction_{cls}"] = c
    return {"rows": rows, "facts": facts}
