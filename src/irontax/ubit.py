"""Form 990-T Part I line 1 from a list of unrelated trades or businesses.

A Form 990-T case ("return": "990T") may give each separate unrelated trade or business (one Schedule A (Form
990-T) each) instead of the Part I line 1 total:

    {"tax_year": 2025, "return": "990T", "facts": {"eo_org_type": "corporation"},
     "unrelated_trades": [{"activity": "Gift shop", "code": "453220", "income": 150000, "expenses": 40000,
                           "deductions": 30000, "nol_carryover": 50000},
                          {"activity": "Parking lot", "income": 20000, "expenses": 5000, "deductions": 25000}]}

income is Schedule A Part I line 13 column (A), expenses line 13 column (B), deductions Part II line 15 and
nol_carryover the trade's available post-2017 NOL carryover. With pre-2018 NOLs (the fact eo_nol_pre2018), they come
off total UBTI before any post-2017 NOL, in the way that leaves the most post-2017 NOL usable (Regulations section
1.512(a)-6(h)(2)). A dollar of pre-2018 NOL costs no post-2017 deduction while it stays within the part of a trade's
line 16 beyond its carryover divided by 0.80. Past that, every dollar costs 80 cents wherever it goes. So the
allocation fills those parts first, then the trades in list order. fed.eo.schedule_a figures each trade's lines 16-18;
Part I line 1 is the sum of the positive line 18 amounts (a loss in one trade does not offset another), the
filing requirement uses the trades' gross income, and Part IV line 5 the carryovers.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact

TRADE_KEYS = {"activity", "code", "income", "expenses", "deductions", "nol_carryover"}
FIGURED = {"eo_ubti_trades", "eo_gross_income", "eo_nol_post2017", "eo_nol_coordinated"}
LINES = ["ut_line13c", "ut_line16", "ut_line17", "ut_line18"]


def _d(value: Any, what: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError(f"{what} must be a number, not {value!r}")
    try:
        return Decimal(str(value))
    except Exception:
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def prepare(case: dict, year: int, registry) -> dict:
    """Part I line 1 and the filing-requirement facts from the case's trades, with a row per trade."""
    trades = case.get("unrelated_trades")
    if not isinstance(trades, list) or not trades:
        raise ValueError("unrelated_trades is a list of the organization's unrelated trades or businesses")
    clash = FIGURED & set(case.get("facts") or {})
    if clash:
        raise ValueError(f"{sorted(clash)} are figured from the case's unrelated_trades; leave them out of the facts")
    rows = []
    for i, t in enumerate(trades):
        if not isinstance(t, dict) or not t.get("activity"):
            raise ValueError(f"unrelated trade {i} needs an activity (what the trade or business is)")
        where = f"unrelated trade {i} ({t['activity']})"
        unknown = set(t) - TRADE_KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}")
        amounts = {k: _d(t.get(k, 0), f"{where} {k}") for k in ("income", "expenses", "deductions", "nol_carryover")}
        if "income" not in t:
            raise ValueError(f"{where} needs its income (Schedule A Part I line 13 column (A))")
        if amounts["nol_carryover"] < 0 or amounts["expenses"] < 0 or amounts["deductions"] < 0:
            raise ValueError(f"{where}: expenses, deductions and nol_carryover are not negative")
        rows.append({"activity": str(t["activity"]), "code": str(t.get("code", "")), **amounts, "where": where})
    pre = _pre2018(case)
    for r in rows:
        r.update(_schedule_a(registry, year, r, Decimal(0)))
    alloc = _allocate(pre, rows) if pre > 0 else [Decimal(0)] * len(rows)
    for r, a in zip(rows, alloc):
        r["pre2018_allocated"] = a
        if a:
            r.update(_schedule_a(registry, year, r, a))
        del r["where"]
    facts = {"eo_ubti_trades": sum((max(Decimal(0), r["ut_line18"]) for r in rows), Decimal(0)),
             "eo_gross_income": sum((r["income"] for r in rows), Decimal(0)),
             "eo_nol_post2017": sum((r["nol_carryover"] for r in rows), Decimal(0)),
             "eo_nol_coordinated": True}
    return {"facts": facts, "rows": rows,
            "authorities": ["p598" if year == 2024 else f"i990t-{year}"]}


def _pre2018(case: dict) -> Decimal:
    raw = (case.get("facts") or {}).get("eo_nol_pre2018", 0)
    if isinstance(raw, dict):
        raw = raw.get("value", 0)
    pre = _d(raw, "eo_nol_pre2018")
    if pre < 0:
        raise ValueError("eo_nol_pre2018 is not negative")
    return pre


def _schedule_a(registry, year: int, row: dict, allocated: Decimal) -> dict:
    v = Evaluation(registry, year, {"ut_income": Fact.of(row["income"]), "ut_expenses": Fact.of(row["expenses"]),
                                    "ut_deductions": Fact.of(row["deductions"]),
                                    "ut_nol_carryover": Fact.of(row["nol_carryover"]),
                                    "ut_pre2018_allocated": Fact.of(allocated)}).run(LINES, guards=False)
    if v.unresolved or v.abstained:
        raise ValueError(f"{row['where']}: could not figure Schedule A ({v.missing or v.abstained})")
    return {k: v.values[k] for k in LINES}


def _allocate(pre: Decimal, rows: list[dict]) -> list[Decimal]:
    """Pre-2018 NOLs per trade: first where they leave the post-2017 deduction whole (line 16 beyond the carryover
    divided by 0.80), then the rest in list order, never more than a trade's line 16 (Reg. 1.512(a)-6(h)(2))."""
    income = [max(Decimal(0), r["ut_line16"]) for r in rows]
    left = min(pre, sum(income, Decimal(0)))
    alloc = [Decimal(0)] * len(rows)
    for i, r in enumerate(rows):
        free = max(Decimal(0), income[i] - r["nol_carryover"] / Decimal("0.80"))
        take = min(free, left)
        alloc[i], left = take, left - take
    for i in range(len(rows)):
        take = min(income[i] - alloc[i], left)
        alloc[i], left = alloc[i] + take, left - take
    return [a.quantize(Decimal("0.01")) for a in alloc]
