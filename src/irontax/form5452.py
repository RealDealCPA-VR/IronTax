"""The dividend part of a C corporation's distributions (Pub. 542, Reporting Dividends and Other Distributions).

Current year earnings and profits are shared among the year's distributions in proportion to their amounts;
accumulated earnings and profits go to the distributions in date order. When the current year's earnings and profits
are negative, the deficit is prorated to the date of each distribution: the case gives, on each distribution, the
part of the deficit accrued through its date (``current_ep_to_date``), because how to spread it is the preparer's
determination. What is not a dividend reduces the shareholder's stock basis (Form 5452 reports it).
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

TODO = "TODO 13.17"
KEYS = {"date", "amount", "current_ep_to_date", "description"}
CENT = Decimal("0.01")


def _money(value, what: str) -> Decimal:
    try:
        return Decimal(str(value))
    except Exception:
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def allocate(distributions: list[dict], current_ep: Decimal, accumulated_begin: Decimal, year: int) -> dict:
    """Split each distribution into its part from current and from accumulated earnings and profits and the
    nondividend rest. Raises ValueError for what is not supported."""
    rows = []
    for i, d in enumerate(distributions, 1):
        what = f"distribution {i}"
        unknown = set(d) - KEYS
        if unknown:
            if "class" in unknown:
                raise ValueError(f"{what}: distributions on more than one class of stock (preferred stock first) are "
                                 f"not computed ({TODO})")
            raise ValueError(f"{what}: unknown keys {sorted(unknown)}")
        try:
            when = date.fromisoformat(str(d["date"]))
        except (KeyError, ValueError):
            raise ValueError(f"{what} needs a date (YYYY-MM-DD)") from None
        if when.year != year:
            raise ValueError(f"{what} is dated {when}, outside tax year {year} (a calendar tax year is assumed)")
        amount = _money(d.get("amount"), f"{what} amount")
        if amount <= 0:
            raise ValueError(f"{what} amount must be more than zero")
        rows.append({"date": when.isoformat(), "description": d.get("description", ""), "amount": amount,
                     "to_date": d.get("current_ep_to_date")})
    rows.sort(key=lambda r: r["date"])
    total = sum(r["amount"] for r in rows)
    current_ep, accumulated = Decimal(current_ep), Decimal(accumulated_begin)

    if current_ep >= 0:
        # Pub. 542 steps 1-2: current earnings and profits pro rata; the last distribution takes the rounding.
        shared = Decimal(0)
        for n, r in enumerate(rows):
            if current_ep >= total:
                r["from_current"] = r["amount"]
            elif n == len(rows) - 1:
                r["from_current"] = current_ep - shared
            else:
                r["from_current"] = (r["amount"] * current_ep / total).quantize(CENT, ROUND_HALF_UP)
            shared += r["from_current"]
        # Step 3: accumulated earnings and profits from the first distribution on.
        available = max(Decimal(0), accumulated)
        for r in rows:
            r["from_accumulated"] = min(r["amount"] - r["from_current"], available)
            available -= r["from_accumulated"]
    else:
        # The deficit prorated to each distribution's date reduces the accumulated balance available on that date.
        balance, accrued = accumulated, Decimal(0)
        for n, r in enumerate(rows, 1):
            if r["to_date"] is None:
                raise ValueError(f"current year earnings and profits are negative ({current_ep}): give each "
                                 f"distribution the part of the deficit prorated to its date as current_ep_to_date "
                                 f"(Pub. 542, Used without current year earnings and profits)")
            to_date = _money(r["to_date"], f"distribution {n} current_ep_to_date")
            if not current_ep <= to_date <= accrued:
                raise ValueError(f"distribution {n} current_ep_to_date {to_date} must be between the year's deficit "
                                 f"{current_ep} and the amount given for the distribution before it ({accrued})")
            balance += to_date - accrued
            accrued = to_date
            r["from_current"] = Decimal(0)
            r["from_accumulated"] = min(r["amount"], max(Decimal(0), balance))
            balance -= r["from_accumulated"]
    for r in rows:
        r.pop("to_date")
        r["dividend"] = r["from_current"] + r["from_accumulated"]
        r["nondividend"] = r["amount"] - r["dividend"]
    return {"rows": rows, "total": total, "from_current": sum(r["from_current"] for r in rows),
            "from_accumulated": sum(r["from_accumulated"] for r in rows),
            "nondividend": sum(r["nondividend"] for r in rows)}
