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

from .money import D

KEYS = {"description", "amount", "owned_20_or_more", "owned_10_or_more", "average_indebtedness_pct",
        "allocable_interest", "foreign", "us_source_portion"}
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


def prepare(items: list[dict]) -> dict:
    """The debt-financed stock list -> one row per stock and the column (a) and (c) totals by ownership class."""
    if not isinstance(items, list):
        raise ValueError("debt_financed_stock must be a list of objects")
    rows = []
    totals = {"less_than_20": [Decimal(0), Decimal(0)], "20_or_more": [Decimal(0), Decimal(0)]}
    for n, s in enumerate(items, 1):
        what = f"debt-financed stock {n}"
        if not isinstance(s, dict):
            raise ValueError(f"{what}: must be an object")
        unknown = set(s) - KEYS
        if unknown:
            raise ValueError(f"{what}: unknown keys {sorted(unknown)}; valid keys: {sorted(KEYS)}")
        for key in ("amount", "owned_20_or_more", "average_indebtedness_pct", "allocable_interest"):
            if key not in s:
                raise ValueError(f"{what} needs {key}")
        if not isinstance(s["owned_20_or_more"], bool) or not isinstance(s.get("foreign", False), bool):
            raise ValueError(f"{what}: owned_20_or_more and foreign are true or false")
        amount = _d(s["amount"], f"{what} amount")
        pct = _d(s["average_indebtedness_pct"], f"{what} average_indebtedness_pct")
        interest = _d(s["allocable_interest"], f"{what} allocable_interest")
        if amount <= 0:
            raise ValueError(f"{what}: amount ({amount}) must be more than zero")
        if interest < 0:
            raise ValueError(f"{what}: allocable_interest ({interest}) must be zero or more")
        if not 0 <= pct <= 1:
            raise ValueError(f"{what}: average_indebtedness_pct ({pct}) must be a decimal from 0 to 1 (0.40 for 40%)")
        if s.get("foreign"):
            if not s["owned_20_or_more"]:
                if not isinstance(s.get("owned_10_or_more"), bool):
                    raise ValueError(f"{what}: for a less-than-20%-owned foreign corporation, give owned_10_or_more "
                                     "true or false (section 245(a)(2) requires at least 10% ownership by vote and value)")
                if not s["owned_10_or_more"]:
                    raise ValueError(f"{what}: dividends from a less-than-10%-owned foreign corporation do not qualify "
                                     "for the section 245(a) dividends-received deduction (section 245(a)(2)); leave "
                                     "this stock off Form 1120 Schedule C line 3")
            elif "owned_10_or_more" in s:
                raise ValueError(f"{what}: owned_10_or_more is only for a foreign corporation with owned_20_or_more: false")
            if "us_source_portion" not in s:
                raise ValueError(f"{what}: a foreign corporation's dividends need their us_source_portion "
                                 "(section 245(a)(3))")
            base = _d(s["us_source_portion"], f"{what} us_source_portion")
            if not 0 <= base <= amount:
                raise ValueError(f"{what}: us_source_portion must be from zero to the amount")
        else:
            if "us_source_portion" in s:
                raise ValueError(f"{what}: us_source_portion is for a foreign corporation (give foreign: true)")
            if "owned_10_or_more" in s:
                raise ValueError(f"{what}: owned_10_or_more is for a foreign corporation with owned_20_or_more: false "
                                 "(give foreign: true)")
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
