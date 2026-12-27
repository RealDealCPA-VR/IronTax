"""Form 990-T Part I line 1 from a list of unrelated trades or businesses.

A Form 990-T case ("return": "990T") may give each separate unrelated trade or business (one Schedule A (Form
990-T) each) instead of the Part I line 1 total:

    {"tax_year": 2025, "return": "990T", "facts": {"eo_org_type": "corporation"},
     "unrelated_trades": [{"activity": "Gift shop", "code": "453220", "income": 150000, "expenses": 40000,
                           "deductions": 30000, "nol_carryover": 50000},
                          {"activity": "Parking lot", "income": 20000, "expenses": 5000, "deductions": 25000}]}

income is Schedule A Part I line 13 column (A), expenses line 13 column (B), deductions Part II line 15 and
nol_carryover the trade's available post-2017 NOL carryover. fed.eo.schedule_a figures each trade's lines 16-18;
Part I line 1 is the sum of the positive line 18 amounts (a loss in one trade does not offset another), the
filing requirement uses the trades' gross income, and Part IV line 5 the carryovers.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .engine import Evaluation, Fact

TRADE_KEYS = {"activity", "code", "income", "expenses", "deductions", "nol_carryover"}
FIGURED = {"eo_ubti_trades", "eo_gross_income", "eo_nol_post2017"}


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
        v = Evaluation(registry, year, {"ut_income": Fact.of(amounts["income"]), "ut_expenses": Fact.of(amounts["expenses"]),
                                        "ut_deductions": Fact.of(amounts["deductions"]),
                                        "ut_nol_carryover": Fact.of(amounts["nol_carryover"])}
                       ).run(["ut_line13c", "ut_line16", "ut_line17", "ut_line18"], guards=False)
        if v.unresolved or v.abstained:
            raise ValueError(f"{where}: could not figure Schedule A ({v.missing or v.abstained})")
        rows.append({"activity": str(t["activity"]), "code": str(t.get("code", "")), **amounts,
                     **{k: v.values[k] for k in ("ut_line13c", "ut_line16", "ut_line17", "ut_line18")}})
    facts = {"eo_ubti_trades": sum((max(Decimal(0), r["ut_line18"]) for r in rows), Decimal(0)),
             "eo_gross_income": sum((r["income"] for r in rows), Decimal(0)),
             "eo_nol_post2017": sum((r["nol_carryover"] for r in rows), Decimal(0))}
    return {"facts": facts, "rows": rows,
            "authorities": ["p598" if year == 2024 else f"i990t-{year}"]}
