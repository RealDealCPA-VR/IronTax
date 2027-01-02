"""The dividend part of a C corporation's distributions (Pub. 542, Reporting Dividends and Other Distributions).

Current year earnings and profits are shared among the year's distributions in proportion to their amounts;
accumulated earnings and profits go to the distributions in date order. When the current year's earnings and profits
are negative, the deficit is prorated to the date of each distribution: the case gives, on each distribution, the
part of the deficit accrued through its date (``current_ep_to_date``), because how to spread it is the preparer's
determination. What is not a dividend reduces the shareholder's stock basis (Form 5452 reports it).

With more than one class of stock, a distribution may name its class ("preferred" or "common", the default). As in
the example on Form 5452 (XYZ Corporation), the preferred distributions take current earnings and profits first and
what is left is shared pro rata among the common distributions; accumulated earnings and profits still go in date
order. Current earnings and profits less than the preferred distributions are refused by name.
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .money import D

TODO = "TODO 13.17"
KEYS = {"date", "amount", "current_ep_to_date", "description", "class"}
CLASSES = ("preferred", "common")
CENT = Decimal("0.01")


def _money(value, what: str) -> Decimal:
    try:
        return D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def allocate(distributions: list[dict], current_ep: Decimal, accumulated_begin: Decimal, year: int) -> dict:
    """Split each distribution into its part from current and from accumulated earnings and profits and the
    nondividend rest. Raises ValueError for what is not supported."""
    if not isinstance(distributions, list):
        raise ValueError("distributions must be a list of distribution objects")
    rows = []
    for i, d in enumerate(distributions, 1):
        what = f"distribution {i}"
        if not isinstance(d, dict):
            raise ValueError(f"{what}: must be an object")
        unknown = set(d) - KEYS
        if unknown:
            raise ValueError(f"{what}: unknown keys {sorted(unknown)}; valid keys: {sorted(KEYS)}")
        cls = d.get("class", "common")
        if cls not in CLASSES:
            raise ValueError(f"{what}: class must be preferred or common, not {cls!r}")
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
                     "to_date": d.get("current_ep_to_date"), **({"class": cls} if "class" in d else {})})
    rows.sort(key=lambda r: (r["date"], 0 if r.get("class") == "preferred" else 1))
    total = sum((r["amount"] for r in rows), Decimal(0))
    current_ep, accumulated = _money(current_ep, "current_ep"), _money(accumulated_begin, "accumulated_begin")

    if current_ep >= 0:
        # Preferred stock first (the Form 5452 example): its distributions take current earnings and profits in full.
        preferred = [r for r in rows if r.get("class") == "preferred"]
        common = [r for r in rows if r.get("class") != "preferred"]
        preferred_total = sum((r["amount"] for r in preferred), Decimal(0))
        if preferred_total > current_ep:
            raise ValueError(f"current earnings and profits ({current_ep}) are less than the distributions on "
                             f"preferred stock ({preferred_total}): sharing them among the preferred distributions "
                             f"is not computed ({TODO})")
        for r in preferred:
            r["from_current"] = r["amount"]
        # Pub. 542 steps 1-2: current earnings and profits pro rata; rounding remainder adjusted without negative rows.
        left, common_total = current_ep - preferred_total, sum((r["amount"] for r in common), Decimal(0))
        if left >= common_total:
            for r in common:
                r["from_current"] = r["amount"]
        elif common:
            for r in common:
                r["from_current"] = (r["amount"] * left / common_total).quantize(CENT, ROUND_HALF_UP)
            diff = left - sum((r["from_current"] for r in common), Decimal(0))
            while diff < 0:
                changed = False
                for r in reversed(common):
                    if diff >= 0:
                        break
                    take = min(-diff, r["from_current"])
                    if take > 0:
                        r["from_current"] -= take
                        diff += take
                        changed = True
                if not changed:
                    break
            while diff > 0:
                changed = False
                for r in reversed(common):
                    if diff <= 0:
                        break
                    give = min(diff, r["amount"] - r["from_current"])
                    if give > 0:
                        r["from_current"] += give
                        diff -= give
                        changed = True
                if not changed:
                    break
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
                raise ValueError(f"distribution {n} ({r['date']}): current year earnings and profits are negative "
                                 f"({current_ep}): give each distribution the part of the deficit prorated to its date "
                                 "as current_ep_to_date (Pub. 542, Used without current year earnings and profits)")
            to_date = _money(r["to_date"], f"distribution {n} ({r['date']}) current_ep_to_date")
            if not current_ep <= to_date <= accrued:
                raise ValueError(f"distribution {n} ({r['date']}) current_ep_to_date {to_date} must be between the "
                                 f"year's deficit {current_ep} and the amount given for the distribution before it ({accrued})")
            balance += to_date - accrued
            accrued = to_date
            r["from_current"] = Decimal(0)
            r["from_accumulated"] = min(r["amount"], max(Decimal(0), balance))
            balance -= r["from_accumulated"]
    for r in rows:
        r.pop("to_date")
        r["dividend"] = r["from_current"] + r["from_accumulated"]
        r["nondividend"] = r["amount"] - r["dividend"]
    return {"rows": rows, "total": total, "from_current": sum((r["from_current"] for r in rows), Decimal(0)),
            "from_accumulated": sum((r["from_accumulated"] for r in rows), Decimal(0)),
            "nondividend": sum((r["nondividend"] for r in rows), Decimal(0))}
