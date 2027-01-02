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

Instead of the three totals a trade may give its "schedule_a" lines: Part I ("gross_receipts", "returns",
"capital_gain", "form_4797", "trust_capital_loss", "partnerships", "other_income"), Part III ("cost_of_goods_sold":
beginning_inventory, purchases, labor, section_263a_costs, other_costs, ending_inventory), Part VI
("controlled_organizations": each one's name, ein, exempt (true or false), net_unrelated_income, taxable_income (a
nonexempt one), specified_payments, included (the part of specified_payments that reduced its net unrelated income)
and deductions), Part IV ("rents": each
property's personal_property_rent (line 2a), real_and_personal_rent (2b) and deductions (4)), Part V
("debt_financed": each property's gross_income, depreciation, other_deductions, average_acquisition_debt and
average_adjusted_basis, figured by rule fed.eo.debt_financed), Part X ("officers": name, title, time_percent,
compensation), Part VII ("investment_income": the organization's "subsection" ("501(c)(7)", "501(c)(9)" or
"501(c)(17)"), its "items", each with description, income, deductions and set_asides, and for a (9) or (17)
organization with set-asides "exempt_employers": true when substantially all of its contributions are made by
tax-exempt employers (section 512(a)(3)(E)(iii); otherwise its section 419A account limit is refused)), Part VIII
("exploited_activity": description, gross_income, expenses, exempt_income, exempt_expenses), Part IX ("advertising":
each periodical's name, advertising_income, direct_costs, readership_costs and circulation_income, figured by rule
fed.eo.periodical) and Part II ("salaries", "repairs", "bad_debts", "interest", "taxes", "depreciation",
"depreciation_elsewhere", "depletion", "deferred_compensation", "employee_benefits", "other_deductions"). Rule
fed.eo.schedule_a_lines totals them.
"""
from __future__ import annotations

from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any

from .engine import Evaluation, Fact
from .money import D

TRADE_KEYS = {"activity", "code", "income", "expenses", "deductions", "nol_carryover", "schedule_a"}
SA_LINES = {"gross_receipts": "eosa_line1a", "returns": "eosa_line1b", "capital_gain": "eosa_line4a", "form_4797": "eosa_line4b",
            "trust_capital_loss": "eosa_line4c", "partnerships": "eosa_line5", "other_income": "eosa_line12",
            "salaries": "eosa_p2_line2", "repairs": "eosa_p2_line3", "bad_debts": "eosa_p2_line4", "interest": "eosa_p2_line5",
            "taxes": "eosa_p2_line6", "depreciation": "eosa_p2_line7", "depreciation_elsewhere": "eosa_p2_line8a",
            "depletion": "eosa_p2_line9", "deferred_compensation": "eosa_p2_line10", "employee_benefits": "eosa_p2_line11",
            "other_deductions": "eosa_p2_line14"}
COGS = {"beginning_inventory": "eosa_inv_begin", "purchases": "eosa_purchases", "labor": "eosa_labor",
        "section_263a_costs": "eosa_263a", "other_costs": "eosa_other_costs", "ending_inventory": "eosa_inv_end"}
EXPLOITED = {"description": None, "gross_income": "eosa_p8_line2", "expenses": "eosa_p8_line3",
             "exempt_income": "eosa_p8_line5", "exempt_expenses": "eosa_p8_line6"}
LISTS = {"rents": {"property", "personal_property_rent", "real_and_personal_rent", "deductions"},
         "debt_financed": {"property", "gross_income", "depreciation", "other_deductions", "average_acquisition_debt",
                           "average_adjusted_basis"},
         "officers": {"name", "title", "time_percent", "compensation"},
         "advertising": {"name", "advertising_income", "direct_costs", "readership_costs", "circulation_income"},
         "controlled_organizations": {"name", "ein", "exempt", "net_unrelated_income", "taxable_income",
                                      "specified_payments", "included", "deductions"}}
FIGURED = {"eo_ubti_trades", "eo_gross_income", "eo_nol_post2017", "eo_nol_coordinated"}
LINES = ["ut_line13c", "ut_line16", "ut_line17", "ut_line18"]


SA_KEYS = set(SA_LINES) | set(LISTS) | {"cost_of_goods_sold", "investment_income", "exploited_activity"}


def _d(value: Any, what: str) -> Decimal:
    try:
        return D(value)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what} must be a finite number, not {value!r}") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what} must be a number, not {value!r}") from None


def _eval_err(v) -> str:
    return "; ".join(map(str, v.abstained.values())) if v.abstained else f"missing {', '.join(sorted(v.missing))}"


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
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(TRADE_KEYS)}")
        detail = None
        if "schedule_a" in t:
            if {"income", "expenses", "deductions"} & set(t):
                raise ValueError(f"{where}: give the schedule_a lines or the totals (income, expenses, deductions), "
                                 "not both")
            detail = _lines(registry, year, t["schedule_a"], where)
            t = {**t, "income": detail["eosa_line13a"], "expenses": detail["eosa_line13b"],
                 "deductions": detail["eosa_p2_line15"]}
        amounts = {k: _d(t.get(k, 0), f"{where} {k}") for k in ("income", "expenses", "deductions", "nol_carryover")}
        if "income" not in t:
            raise ValueError(f"{where} needs its income (Schedule A Part I line 13 column (A))")
        if amounts["nol_carryover"] < 0 or amounts["expenses"] < 0 or amounts["deductions"] < 0:
            raise ValueError(f"{where}: expenses, deductions and nol_carryover are not negative")
        rows.append({"activity": str(t["activity"]), "code": str(t.get("code", "")), **amounts, "where": where,
                     **({"schedule_a": detail} if detail else {})})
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
             "eo_gross_income": sum((max(Decimal(0), r["income"]) for r in rows), Decimal(0)),
             "eo_nol_post2017": sum((r["nol_carryover"] for r in rows), Decimal(0)),
             "eo_nol_coordinated": True}
    return {"facts": facts, "rows": rows,
            "authorities": ["p598" if year == 2024 else f"i990t-{year}"]}


def _lines(registry, year: int, sa: Any, where: str) -> dict:
    """A trade's Schedule A Parts I-V and X from its lines (rules fed.eo.debt_financed and fed.eo.schedule_a_lines)."""
    if not isinstance(sa, dict):
        raise ValueError(f"{where}: schedule_a is an object of Schedule A lines")
    unknown = set(sa) - SA_KEYS
    if unknown:
        raise ValueError(f"{where}: unknown schedule_a keys {sorted(unknown)}; valid keys: {sorted(SA_KEYS)}")
    facts = {SA_LINES[k]: Fact.of(_d(v, f"{where} {k}")) for k, v in sa.items() if k in SA_LINES}
    cogs = sa.get("cost_of_goods_sold") or {}
    if not isinstance(cogs, dict) or set(cogs) - set(COGS):
        raise ValueError(f"{where}: cost_of_goods_sold gives {sorted(COGS)}")
    facts.update({COGS[k]: Fact.of(_d(v, f"{where} {k}")) for k, v in cogs.items()})
    lists = {}
    for name, keys in LISTS.items():
        items = sa.get(name) or []
        if not isinstance(items, list) or any(not isinstance(x, dict) or set(x) - keys for x in items):
            raise ValueError(f"{where}: {name} is a list of objects with {sorted(keys)}")
        lists[name] = items
    num = lambda x, k, w: _d(x.get(k, 0), f"{where} {w} {k}")
    rents = [{"property": str(x.get("property", "")), "line2a": num(x, "personal_property_rent", "rent"),
              "line2b": num(x, "real_and_personal_rent", "rent"), "line4": num(x, "deductions", "rent")}
             for x in lists["rents"]]
    if any(r["line4"] < 0 for r in rents):
        raise ValueError(f"{where}: rent deductions cannot be negative")
    facts["eosa_rent_income"] = Fact.of(sum((r["line2a"] + r["line2b"] for r in rents), Decimal(0)))
    facts["eosa_rent_deductions"] = Fact.of(sum((r["line4"] for r in rents), Decimal(0)))
    dfp = []
    for x in lists["debt_financed"]:
        what = f"debt-financed property {x.get('property', '')}"
        if "average_adjusted_basis" not in x or "average_acquisition_debt" not in x or "gross_income" not in x:
            raise ValueError(f"{where}: {what} needs gross_income, average_acquisition_debt and average_adjusted_basis")
        f = {"dfp_gross_income": num(x, "gross_income", what), "dfp_depreciation": num(x, "depreciation", what),
             "dfp_other_deductions": num(x, "other_deductions", what), "dfp_debt": num(x, "average_acquisition_debt", what),
             "dfp_basis": num(x, "average_adjusted_basis", what)}
        v = Evaluation(registry, year, {k: Fact.of(a) for k, a in f.items()}).run(
            ["dfp_line3c", "dfp_line6", "dfp_line7", "dfp_line9"], guards=False)
        if v.unresolved or v.abstained:
            raise ValueError(f"{where}: {what}: {_eval_err(v)}")
        dfp.append({"property": str(x.get("property", "")), **f, **{k: v.values[k] for k in
                                                                   ("dfp_line3c", "dfp_line6", "dfp_line7", "dfp_line9")}})
    facts["eosa_dfp_income"] = Fact.of(sum((p["dfp_line7"] for p in dfp), Decimal(0)))
    facts["eosa_dfp_deductions"] = Fact.of(sum((p["dfp_line9"] for p in dfp), Decimal(0)))
    controlled = []
    for x in lists["controlled_organizations"]:
        what = f"controlled organization {x.get('name', '')}"
        if not isinstance(x.get("exempt"), bool):
            raise ValueError(f"{where}: {what}: exempt is true (columns 3-6) or false (columns 7-11)")
        if x["exempt"] and "taxable_income" in x:
            raise ValueError(f"{where}: {what}: taxable_income (column 7) is for a nonexempt controlled organization")
        row = {"name": str(x.get("name", "")), "ein": str(x.get("ein", "")), "exempt": x["exempt"],
               **{k: num(x, k, what) for k in ("net_unrelated_income", "taxable_income", "specified_payments",
                                               "included", "deductions")}}
        if row["included"] < 0 or row["specified_payments"] < 0 or row["deductions"] < 0:
            raise ValueError(f"{where}: {what}: specified_payments, included and deductions are not negative")
        if row["included"] > row["specified_payments"]:
            raise ValueError(f"{where}: {what}: included (column 5 or 10) is part of specified_payments (column 4 or 9)")
        controlled.append(row)
    facts["eosa_p6_income"] = Fact.of(sum((c["included"] for c in controlled), Decimal(0)))
    facts["eosa_p6_deductions"] = Fact.of(sum((c["deductions"] for c in controlled), Decimal(0)))
    periodicals = []
    for x in lists["advertising"]:
        what = f"periodical {x.get('name', '')}"
        f = {"per_ad_income": num(x, "advertising_income", what), "per_direct_costs": num(x, "direct_costs", what),
             "per_readership_costs": num(x, "readership_costs", what),
             "per_circulation_income": num(x, "circulation_income", what)}
        v = Evaluation(registry, year, {k: Fact.of(a) for k, a in f.items()}).run(
            ["per_line4", "per_line7", "per_line8"], guards=False)
        if v.unresolved or v.abstained:
            raise ValueError(f"{where}: {what}: {_eval_err(v)}")
        periodicals.append({"name": str(x.get("name", "")), **f, **{k: v.values[k] for k in
                                                                   ("per_line4", "per_line7", "per_line8")}})
    if len(periodicals) > 4:
        raise ValueError(f"{where}: Part IX has four columns; consolidate periodicals as the instructions allow")
    facts["eosa_p9_line2a"] = Fact.of(sum((p["per_ad_income"] for p in periodicals), Decimal(0)))
    facts["eosa_p9_line3a"] = Fact.of(sum((p["per_direct_costs"] for p in periodicals), Decimal(0)))
    facts["eosa_p9_line8a"] = Fact.of(sum((p["per_line8"] for p in periodicals), Decimal(0)))
    exploited = sa.get("exploited_activity")
    if exploited is not None:
        if not isinstance(exploited, dict) or set(exploited) - set(EXPLOITED):
            raise ValueError(f"{where}: exploited_activity gives {sorted(EXPLOITED)}")
        facts.update({k: Fact.of(_d(exploited.get(n, 0), f"{where} exploited_activity {n}"))
                      for n, k in EXPLOITED.items() if k})
    p7 = sa.get("investment_income")
    p7_rows = []
    if p7 is not None:
        if (not isinstance(p7, dict) or set(p7) - {"subsection", "items", "exempt_employers"}
                or not isinstance(p7.get("items"), list)):
            raise ValueError(f"{where}: investment_income gives the organization's subsection and its items")
        sub = p7.get("subsection")
        if sub not in ("501(c)(7)", "501(c)(9)", "501(c)(17)"):
            raise ValueError(f"{where}: Part VII is for a section 501(c)(7), (9) or (17) organization (subsection)")
        for x in p7["items"]:
            if not isinstance(x, dict) or set(x) - {"description", "income", "deductions", "set_asides"}:
                raise ValueError(f"{where}: each investment_income item gives description, income, deductions and "
                                 "set_asides")
            row = {"description": str(x.get("description", "")), "income": num(x, "income", "investment income"),
                   "deductions": num(x, "deductions", "investment income"),
                   "set_asides": num(x, "set_asides", "investment income")}
            if row["deductions"] < 0 or row["set_asides"] < 0:
                raise ValueError(f"{where}: investment_income deductions and set_asides cannot be negative")
            row["total"] = row["deductions"] + row["set_asides"]
            p7_rows.append(row)
        if sub != "501(c)(7)" and any(r["set_asides"] for r in p7_rows) and p7.get("exempt_employers") is not True:
            raise ValueError(f"{where}: the set-asides of a section {sub} organization are limited to its section 419A "
                             "account limit (section 512(a)(3)(E)), which is not figured; give the trade's totals "
                             "instead, or exempt_employers: true if substantially all of its contributions are made "
                             "by tax-exempt employers (TODO 13.24)")
    facts["eosa_p7_income"] = Fact.of(sum((r["income"] for r in p7_rows), Decimal(0)))
    facts["eosa_p7_deductions"] = Fact.of(sum((r["total"] for r in p7_rows), Decimal(0)))
    officers = [{"name": str(x.get("name", "")), "title": str(x.get("title", "")), "time_percent": x.get("time_percent"),
                 "compensation": num(x, "compensation", "officer")} for x in lists["officers"]]
    if any(o["compensation"] < 0 for o in officers):
        raise ValueError(f"{where}: officer compensation cannot be negative")
    facts["eosa_officers"] = Fact.of(sum((o["compensation"] for o in officers), Decimal(0)))
    outs = ["eosa_line1c", "eosa_line2", "eosa_line3", "eosa_line13a", "eosa_line13b", "eosa_p2_line8b", "eosa_p2_line15",
            "eosa_p8_line4", "eosa_p8_line7", "eosa_p2_line13"]
    v = Evaluation(registry, year, facts).run(outs, guards=False)
    if v.unresolved or v.abstained:
        raise ValueError(f"{where}: Schedule A lines: {_eval_err(v)}")
    return {**{k: v.values[k] for k in outs}, "rents": rents, "debt_financed": dfp, "officers": officers,
            "periodicals": periodicals, "investment_income": p7_rows, "controlled_organizations": controlled,
            "rent_income": facts["eosa_rent_income"].value, "dfp_income": facts["eosa_dfp_income"].value,
            "dfp_deductions": facts["eosa_dfp_deductions"].value}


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
        raise ValueError(f"{row['where']}: could not figure Schedule A ({_eval_err(v)})")
    return {k: v.values[k] for k in LINES}


def _allocate(pre: Decimal, rows: list[dict]) -> list[Decimal]:
    """Pre-2018 NOLs per trade: first where they leave the post-2017 deduction whole (line 16 beyond the carryover
    divided by 0.80), then the rest in list order, never more than a trade's line 16 (Reg. 1.512(a)-6(h)(2))."""
    income = [max(Decimal(0), r["ut_line16"]) for r in rows]
    cap = min(pre, sum(income, Decimal(0)))
    left = cap
    alloc = [Decimal(0)] * len(rows)
    for i, r in enumerate(rows):
        free = max(Decimal(0), income[i] - r["nol_carryover"] / Decimal("0.80"))
        take = min(free, left)
        alloc[i], left = take, left - take
    for i in range(len(rows)):
        take = min(income[i] - alloc[i], left)
        alloc[i], left = alloc[i] + take, left - take
    cent = Decimal("0.01")
    target = cap.quantize(cent, ROUND_FLOOR)
    rounded = [a.quantize(cent, ROUND_HALF_UP) for a in alloc]
    diff = target - sum(rounded, Decimal(0))
    if diff < 0:
        for i in range(len(rounded) - 1, -1, -1):
            if diff >= 0:
                break
            take = min(-diff, rounded[i])
            if take > 0:
                rounded[i] -= take
                diff += take
    elif diff > 0:
        for i in range(len(rounded) - 1, -1, -1):
            if diff <= 0:
                break
            room = max(Decimal(0), income[i].quantize(cent, ROUND_FLOOR) - rounded[i])
            give = min(diff, room)
            if give > 0:
                rounded[i] += give
                diff -= give
    return rounded
