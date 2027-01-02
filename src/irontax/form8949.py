"""Form 8949 from a list of sales: holding period, check box, and the Schedule D line totals.

A sale is a dict:

    description     what was sold (column (a))
    date_acquired   "YYYY-MM-DD", "INHERITED" or "VARIOUS" (column (b))
    date_sold       "YYYY-MM-DD", in the tax year (column (c))
    proceeds, cost  columns (d) and (e)
    adjustment      column (g), default 0 (a wash sale loss disallowed is positive, for example)
    code            column (f), optional
    reported_on     "1099-B" (default), "1099-DA" (from 2025) or "none"
    basis_reported  whether the 1099 shows basis was reported to the IRS (default true)
    digital_asset   for a sale not reported on a 1099: whether it was a digital asset (boxes I and L, from 2025)
    term            "short" or "long": needed only for "VARIOUS" or an acquisition on February 29
    collectible     a long-term sale of collectibles: its gain or loss goes to line 1 of the 28% Rate Gain Worksheet

Holding period (Pub. 550, chapter 4; IRC §1222): more than 1 year is long-term; counting begins the day after
the day the property was acquired and includes the day it was sold. Inherited property is long-term however long
it was held. Column (h) is (d) - (e) + (g). The totals go to Schedule D lines 1b-3 and 8b-10; IronTax reports every
sale on Form 8949 (lines 1a and 8a are an optional shortcut and are left blank).
"""
from __future__ import annotations
import calendar
from datetime import date
from decimal import Decimal

from .money import D

SHORT_LINES = {"A": "1b", "G": "1b", "B": "2", "H": "2", "C": "3", "I": "3"}
LONG_LINES = {"D": "8b", "J": "8b", "E": "9", "K": "9", "F": "10", "L": "10"}
FIRST_1099_DA_YEAR = 2025      # Form 8949 boxes G-L and Form 1099-DA begin with tax year 2025 (f8949-2025-boxes)
SUPPORTED_YEARS = (2024, 2026)
SALE_KEYS = {"description", "date_acquired", "date_sold", "proceeds", "cost", "adjustment", "code", "reported_on",
             "basis_reported", "digital_asset", "term", "collectible", "source"}


def authorities(tax_year: int) -> list[str]:
    """Authority records behind the holding period and the check boxes for ``tax_year``."""
    if not SUPPORTED_YEARS[0] <= tax_year <= SUPPORTED_YEARS[1]:
        raise ValueError(f"Form 8949 is supported for {SUPPORTED_YEARS[0]}-{SUPPORTED_YEARS[1]}, not {tax_year}")
    ids = [f"f8949-{tax_year}-boxes", "irc-1222"]
    if tax_year <= 2025:
        ids.append(f"p550-{tax_year}-holding")   # Pub. 550 for 2026 is not yet published
    return ids


def _money(v, what: str) -> Decimal:
    try:
        return D(v)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what}: {v!r} is not an amount (must be finite)") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what}: {v!r} is not an amount") from None


def _date(v, what: str) -> date:
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        raise ValueError(f"{what}: {v!r} is not a date (YYYY-MM-DD)") from None


def holding_term(acquired: str, sold: date, stated: str | None = None) -> str:
    """'short' or 'long'. A stated term is used only where the dates cannot decide it."""
    text = str(acquired)
    if text.upper() == "INHERITED":
        return "long"
    if text.upper() == "VARIOUS":
        if stated not in ("short", "long"):
            raise ValueError(f"date acquired {acquired!r}: state term 'short' or 'long'")
        return stated
    got = _date(acquired, "date_acquired")
    if got > sold:
        raise ValueError(f"date acquired {acquired} is after the date sold {sold}")
    if got.month == 2 and got.day == 29:
        if stated not in ("short", "long"):
            raise ValueError(f"date acquired {acquired!r}: state term 'short' or 'long'")
        return stated
    # Held more than 1 year: sold after the anniversary of the acquisition date.
    # Rev. Rul. 66-7: property acquired on the last day of a month has a 1-year period ending on the last day of the
    # same month in the following year (so Feb 28 of a non-leap year -> Feb 29 of a leap year is short-term).
    anniv_year = got.year + 1
    if got.month == 2 and got.day == calendar.monthrange(got.year, 2)[1]:
        anniv_day = calendar.monthrange(anniv_year, 2)[1]
    else:
        anniv_day = got.day
    return "long" if sold > date(anniv_year, got.month, anniv_day) else "short"


def box(term: str, reported_on: str, basis_reported: bool, digital_asset: bool, tax_year: int) -> str:
    if reported_on not in ("1099-B", "1099-DA", "none"):
        raise ValueError(f"reported_on {reported_on!r}: use '1099-B', '1099-DA' or 'none'")
    if reported_on == "1099-DA" and tax_year < FIRST_1099_DA_YEAR:
        raise ValueError(f"Form 1099-DA does not exist for {tax_year}")
    short = term == "short"
    if reported_on == "1099-B":
        return ("A" if basis_reported else "B") if short else ("D" if basis_reported else "E")
    if reported_on == "1099-DA":
        return ("G" if basis_reported else "H") if short else ("J" if basis_reported else "K")
    if digital_asset and tax_year >= FIRST_1099_DA_YEAR:
        return "I" if short else "L"
    return "C" if short else "F"


def prepare(sales: list[dict], tax_year: int) -> dict:
    """Form 8949 rows and totals by check box, and the Schedule D facts they produce."""
    if not isinstance(sales, list):
        raise ValueError("transactions must be a list of sales")
    auths = authorities(tax_year)
    rows, boxes = [], {}
    st_total = lt_total = Decimal(0)
    collectible_gain, any_collectible = Decimal(0), False
    for i, s in enumerate(sales, 1):
        if not isinstance(s, dict):
            raise ValueError(f"sale {i}: must be an object")
        where = f"sale {i} ({s.get('description', '')})"
        unknown = set(s) - SALE_KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(SALE_KEYS)}")
        sold = _date(s.get("date_sold"), f"{where}: date_sold")
        if sold.year != tax_year:
            raise ValueError(f"{where}: sold {sold}, not in tax year {tax_year}")
        try:
            term = holding_term(s.get("date_acquired"), sold, s.get("term"))
        except ValueError as e:
            raise ValueError(f"{where}: {e}") from None
        proceeds = _money(s.get("proceeds"), f"{where}: proceeds")
        cost = _money(s.get("cost"), f"{where}: cost")
        adjustment = _money(s.get("adjustment", 0), f"{where}: adjustment")
        gain = proceeds - cost + adjustment
        reported_on = s.get("reported_on", "1099-B")
        basis_reported = s.get("basis_reported", reported_on != "none")
        if not isinstance(basis_reported, bool):
            raise ValueError(f"{where}: basis_reported must be true or false")
        digital_asset = s.get("digital_asset", False)
        if not isinstance(digital_asset, bool):
            raise ValueError(f"{where}: digital_asset must be true or false")
        collectible = s.get("collectible", False)
        if not isinstance(collectible, bool):
            raise ValueError(f"{where}: collectible must be true or false")
        b = box(term, reported_on, basis_reported, digital_asset, tax_year)
        rows.append({"description": s.get("description", ""), "date_acquired": s.get("date_acquired"),
                     "date_sold": sold.isoformat(), "proceeds": proceeds, "cost": cost, "code": s.get("code", ""),
                     "adjustment": adjustment, "gain_or_loss": gain, "term": term, "box": b})
        t = boxes.setdefault(b, {"box": b, "part": "I" if term == "short" else "II",
                                 "schedule_d_line": (SHORT_LINES if term == "short" else LONG_LINES)[b],
                                 "proceeds": Decimal(0), "cost": Decimal(0), "adjustment": Decimal(0),
                                 "gain_or_loss": Decimal(0), "count": 0})
        for k, v in (("proceeds", proceeds), ("cost", cost), ("adjustment", adjustment), ("gain_or_loss", gain)):
            t[k] += v
        t["count"] += 1
        if term == "short":
            st_total += gain
        else:
            lt_total += gain
            if collectible:
                collectible_gain += gain
                any_collectible = True
    facts = {"schedule_d_short_term_transactions": st_total, "schedule_d_long_term_transactions": lt_total}
    if any_collectible:
        facts["collectibles_gain_8949"] = collectible_gain
    return {"rows": rows, "boxes": [boxes[k] for k in sorted(boxes)], "facts": facts,
            "authorities": auths}
