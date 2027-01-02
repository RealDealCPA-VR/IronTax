"""Form 4562 from a list of assets: special depreciation allowance, MACRS, listed property and section 197 amortization.

An asset is a dict:

    description         what it is
    property_class      "3", "5", "7", "10", "15", "20" (MACRS GDS), "27.5" (residential rental), "39" (nonresidential
                        real) or "197" (a section 197 intangible, amortized over 15 years)
    cost                cost or other basis, before the business-use share
    business_use        share used in the business, 0-1 (default 1)
    placed_in_service   "YYYY-MM-DD" (for a section 197 intangible: the month amortization begins)
    acquired            "YYYY-MM-DD" (default: placed_in_service); decides the special allowance rate
    section_179         elected section 179 cost (default 0)
    special_allowance   false to elect out (the election is by property class, so every asset of the class placed
                        in service that year must agree); default true
    listed              listed property (Form 4562 Part V); passenger_auto implies it
    passenger_auto      a passenger automobile, truck or van subject to the depreciation limits
    suv                 a sport utility vehicle subject to the section 179 SUV limit
    ads_period          ADS recovery period, required for listed property used 50% or less in the business
    first_year_business_use   for listed property placed in service earlier (default: business_use)
    unrecovered_basis   for a passenger automobile past its recovery period: its cost less the depreciation and
                        section 179 deduction allowable through last year as if used 100% for business (Pub. 946,
                        Deductions After the Recovery Period)
    For an asset placed in service in an earlier year, also:
    convention          "HY" or "MQ1"-"MQ4" (the convention used in its first year; real property uses mid-month)
    special_allowance_percent   the special allowance rate claimed in its first year (0 if none)
    disposed            for an asset sold this year: {"date", "gross_sales_price", "expense_of_sale" (0),
                        "net_investment_income" (required: false when held in a nonpassive trade or business),
                        "prior_depreciation" (optional: the depreciation allowed or allowable before this year,
                        including section 179 and the special allowance; default: figured from the tables),
                        "section_1245" (required for 15- and 20-year property: false for section 1250 property such
                        as land improvements, whose depreciation over straight line is recaptured)}

Each figure comes from the parameters of rule fed.ind.form_4562 for the tax year: the Pub. 946 Appendix A
percentage tables, the section 179 limits, the special allowance rates and the passenger automobile limits.
A disposed asset takes the year-of-disposition depreciation (Pub. 946: half a full year under the half-year
convention, the quarter's percentage under the mid-quarter convention, the months in service with the month of
disposition as one half under the mid-month convention), and its sale is returned for Form 4797 with the depreciation
allowed or allowable to date. An asset used partly for personal purposes (business_use under 1, listed property
included) is sold in two parts (Pub. 544, Property Used Partly for Business or Rental): the selling price and
expense of sale are allocated by business_use, the business part goes to Form 4797, and the personal part is
returned in "personal" with its gain (a capital gain) or its loss (not deductible). What it does not compute raises
ValueError naming the gap: short tax years, recapture of listed property, the ADS mid-quarter tables, passenger
automobiles with section 179, a 100% allowance or sold past the recovery period, and an asset placed in
service the same year. A loss on a section 197 intangible sold while others from the same transaction (asset key
transaction, a label) are kept is not recognized: it increases their bases by their adjusted bases (Regulations section
1.197-2(g)(1)(i)(A)), amortized over the rest of the 15-year period from the month of the sale (basis_increases,
carried to next year); when such an intangible is sold, its increases are in its cost and their amortization in its
depreciation. A passenger
automobile sold this year takes its depreciation allowed before this year as stated (disposed.prior_depreciation,
after the limits), and this year's reduced amount is capped by the limit (Pub. 463, Depreciation deduction for the
year of disposition).
"""
from __future__ import annotations
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from .form8949 import holding_term
from .money import D

RULE = "fed.ind.form_4562"
PERSONAL = ("3", "5", "7", "10", "15", "20")
REAL = {"27.5": "RR", "39": "NR"}
QUALIFIED_AFTER = date(2017, 9, 27)
OBBBA_AFTER = date(2025, 1, 19)
ASSET_KEYS = {"description", "property_class", "cost", "business_use", "placed_in_service", "acquired", "section_179",
              "special_allowance", "listed", "passenger_auto", "suv", "ads_period", "first_year_business_use",
              "unrecovered_basis", "convention", "special_allowance_percent", "disposed", "transaction",
              "basis_increases", "adjusted_basis_on_disposition", "term"}
DISPOSED_KEYS = {"date", "gross_sales_price", "expense_of_sale", "net_investment_income", "prior_depreciation",
                 "section_1245", "amortization", "prior_amortization", "retained_same_transaction", "sale"}


def _d(v, what: str) -> Decimal:
    try:
        return D(v)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what}: {v!r} is not a finite number") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what}: {v!r} is not a number") from None


def _date(v, what: str) -> date:
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        raise ValueError(f"{what}: {v!r} is not a date (YYYY-MM-DD)") from None


def _cents(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _params(registry, year: int) -> dict:
    rule = registry.rules[RULE]
    if not rule.years[0] <= year <= rule.years[1]:
        raise ValueError(f"Form 4562 for {year} is not supported: the {year} Publication 946 and Instructions for "
                         "Form 4562 are not yet stored (TODO 12.19)")
    return {name: p.by_year[year] for name, p in rule.params.items()}


def _rate(table: list, recovery_year: int) -> Decimal:
    return Decimal(str(table[recovery_year - 1])) / 100 if 1 <= recovery_year <= len(table) else Decimal(0)


def prepare(assets: list[dict], year: int, registry, *, filing_status: str | None = None,
            elect_40_percent: bool = False) -> dict:
    """Rows per asset, the Form 4562 lines, and the facts for rule fed.ind.form_4562."""
    if not isinstance(assets, list):
        raise ValueError("assets must be a list of asset objects")
    p = _params(registry, year)
    tables, rates = p["macrs_tables"], p["special_allowance"]
    if elect_40_percent and not rates["election_40"]:
        raise ValueError(f"the election to take a 40% special allowance does not apply for {year}")
    items = []
    for n, a in enumerate(assets, 1):
        if not isinstance(a, dict):
            raise ValueError(f"asset {n}: must be an object")
        what = f"asset {n} ({a.get('description', '')})"
        unknown = set(a) - ASSET_KEYS
        if unknown:
            raise ValueError(f"{what}: unknown keys {sorted(unknown)}; valid keys: {sorted(ASSET_KEYS)}")
        for flag in ("special_allowance", "listed", "passenger_auto", "suv"):
            if flag in a and not isinstance(a[flag], bool):
                raise ValueError(f"{what}: {flag} must be true or false")
        cls = str(a.get("property_class", ""))
        if cls not in PERSONAL and cls not in REAL and cls != "197":
            raise ValueError(f"{what}: property_class {cls!r} is not one of {', '.join(PERSONAL + tuple(REAL))} or 197")
        placed = _date(a.get("placed_in_service"), f"{what} placed_in_service")
        if placed.year > year:
            raise ValueError(f"{what}: placed in service after {year}")
        if "acquired" in a:
            acquired_date = _date(a["acquired"], f"{what} acquired")
            if acquired_date > placed:
                raise ValueError(f"{what}: acquired ({acquired_date}) cannot be after placed_in_service ({placed})")
        bu = _d(a.get("business_use", 1), f"{what} business_use")
        if not 0 < bu <= 1:
            raise ValueError(f"{what}: business_use must be more than 0 and at most 1")
        cost = _d(a.get("cost"), f"{what} cost")
        if cost < 0:
            raise ValueError(f"{what}: cost cannot be negative")
        basis = _cents(cost * bu)
        s179 = _d(a.get("section_179", 0), f"{what} section_179")
        if s179 < 0:
            raise ValueError(f"{what}: section_179 cannot be negative")
        auto = bool(a.get("passenger_auto"))
        disposed = a.get("disposed")
        if disposed:
            if not isinstance(disposed, dict):
                raise ValueError(f"{what}: disposed must give date, gross_sales_price and net_investment_income")
            unknown_d = set(disposed) - DISPOSED_KEYS
            if unknown_d:
                raise ValueError(f"{what}: unknown disposed keys {sorted(unknown_d)}; valid keys: {sorted(DISPOSED_KEYS)}")
            disposed = dict(disposed, when=_date(disposed.get("date"), f"{what} disposed date"))
            if disposed["when"].year != year:
                raise ValueError(f"{what}: disposed of in {disposed['when'].year}, not {year}")
            if placed.year == year:
                raise ValueError(f"{what}: property placed in service and disposed of in the same year cannot be "
                                 "depreciated (Pub. 946); leave it out of assets and give the sale in property_sales")
            if auto and "prior_depreciation" not in disposed:
                raise ValueError(f"{what}: give disposed.prior_depreciation, the depreciation allowed or allowable "
                                 "before this year after the automobile limits")
            if cls == "197":
                if "amortization" not in disposed:
                    raise ValueError(f"{what}: give disposed.amortization, this year's amortization of the intangible "
                                     "up to its disposition")
                if not isinstance(disposed.get("retained_same_transaction"), bool):
                    raise ValueError(f"{what}: give disposed.retained_same_transaction true when you keep other section "
                                     "197 intangibles acquired in the same transaction (section 197(f)(1))")
            if not isinstance(disposed.get("net_investment_income"), bool):
                raise ValueError(f"{what}: give disposed.net_investment_income true or false (Form 8960 line 5b)")
            if cls in ("15", "20") and not isinstance(disposed.get("section_1245"), bool):
                raise ValueError(f"{what}: give disposed.section_1245 true (personal property) or false (section 1250 "
                                 "property such as land improvements)")
        items.append({"a": a, "what": what, "cls": cls, "placed": placed, "bu": bu, "basis": basis, "auto": auto,
                      "listed": bool(a.get("listed")) or auto, "current": placed.year == year,
                      "s179": s179, "disposed": disposed})
    current = [i for i in items if i["current"]]
    # elections out of the special allowance are by class
    for cls in PERSONAL:
        flags = {bool(i["a"].get("special_allowance", True)) for i in current if i["cls"] == cls}
        if len(flags) > 1:
            raise ValueError(f"the election not to claim the special allowance applies to every {cls}-year asset "
                             f"placed in service in {year}: give the same special_allowance for each")
    for i in items:
        i["ads"] = i["listed"] and i["bu"] <= Decimal("0.5")
        if i["s179"] and (i["cls"] not in PERSONAL or i["ads"]):
            raise ValueError(f"{i['what']}: section 179 applies only to personal property used more than 50% in the "
                             "business (qualified real property is not supported)")
        if i["s179"] > i["basis"]:
            raise ValueError(f"{i['what']}: section_179 is more than the business-use cost")
        if i["current"] and i["a"].get("suv") and i["s179"] > p["sec179_suv_limit"]:
            raise ValueError(f"{i['what']}: section 179 for an SUV is limited to {p['sec179_suv_limit']}")
        if i["auto"] and i["s179"]:
            raise ValueError(f"{i['what']}: section 179 on a passenger automobile (with the depreciation limits) is "
                             "not supported yet")
        first_bu = _d(i["a"].get("first_year_business_use", i["bu"]), f"{i['what']} first_year_business_use")
        if not 0 < first_bu <= 1:
            raise ValueError(f"{i['what']}: first_year_business_use must be more than 0 and at most 1")
        if i["listed"] and first_bu > Decimal("0.5") >= i["bu"]:
            raise ValueError(f"{i['what']}: listed property whose business use fell to 50% or less must recapture "
                             "excess depreciation; that is not supported yet")
    # mid-quarter test: depreciable bases after section 179, before the special allowance (Pub. 946 chapter 4)
    bases = [(i["placed"].month, i["basis"] - i["s179"]) for i in current if i["cls"] in PERSONAL]
    total = sum(b for _, b in bases)
    q4 = sum(b for m, b in bases if m >= 10)
    mid_quarter = total > 0 and q4 > total * Decimal("0.4")
    lines = {k: Decimal(0) for k in ("2", "8", "14", "17", "19", "21", "42", "43")}
    if sum(1 for i in items if i["cls"] == "197" and i["disposed"]) > 1:
        for i in items:   # section 1245(b)(8): intangibles disposed of in one transaction are one section 1245 property
            if i["cls"] == "197" and i["disposed"] and not isinstance(i["disposed"].get("sale"), str):
                raise ValueError(f"{i['what']}: more than one section 197 intangible is disposed of this year: give "
                                 "disposed.sale, a label shared by the intangibles disposed of in one transaction or "
                                 "series of related transactions (section 1245(b)(8))")
    rows, sales, personal = [], [], []
    for i in items:
        a, cls, basis = i["a"], i["cls"], i["basis"]
        row = {"description": a.get("description", ""), "property_class": cls, "placed_in_service": str(i["placed"]),
               "business_use_basis": basis, "section_179": i["s179"], "special_allowance": Decimal(0),
               "depreciation": Decimal(0), "amortization": Decimal(0)}
        r = year - i["placed"].year + 1
        sold = i["disposed"]
        if cls == "197":
            months_before = (year - i["placed"].year) * 12 - (i["placed"].month - 1)
            months = max(0, min(12 if months_before > 0 else 13 - i["placed"].month, 180 - max(0, months_before)))
            row["amortization"] = _cents(basis * months / 180) + _increases_this_year(i, year)
            if sold:   # the stated amortization up to the disposition, no more than a full year's
                stated = _d(sold["amortization"], f"{i['what']} disposed.amortization")
                if not 0 <= stated <= row["amortization"]:
                    raise ValueError(f"{i['what']}: disposed.amortization must be from 0 to {row['amortization']}")
                row["amortization"] = stated
                sale = _sale_197(i, a, sold, basis, row["amortization"], year)
                if "loss_not_recognized" in sale:
                    row["loss_not_recognized"] = sale["loss_not_recognized"]
                else:
                    sales.append({**sale, "_sale_197": sold.get("sale")})
            row["form_line"] = "42" if i["current"] else "43"
            lines[row["form_line"]] += row["amortization"]
            rows.append(row)
            continue
        if cls in REAL:
            row["convention"] = "MM"
            table = tables[REAL[cls]][str(i["placed"].month)]
            row["depreciation"] = _cents(basis * _rate(table, r))
            if sold:   # mid-month: the months in service, the month of disposition as one half, over 12
                if r >= len(table):
                    raise ValueError(f"{i['what']}: a disposition in the last recovery year is not supported")
                row["depreciation"] = _cents(row["depreciation"] * (sold["when"].month - Decimal("0.5")) / 12)
                row["allowable_before"] = sum((_cents(basis * _rate(table, k)) for k in range(1, r)), Decimal(0))
            row["form_line"] = "19" if i["current"] else "17"
        else:
            if i["current"]:
                conv = f"MQ{(i['placed'].month - 1) // 3 + 1}" if mid_quarter else "HY"
                pct = Decimal(0)
                if not i["ads"] and a.get("special_allowance", True):
                    acquired = _date(a.get("acquired", a["placed_in_service"]), f"{i['what']} acquired")
                    if acquired <= QUALIFIED_AFTER:
                        raise ValueError(f"{i['what']}: property acquired before September 28, 2017 is not supported")
                    pct = Decimal(rates["after_2025_01_19"] if acquired > OBBBA_AFTER else rates["before_2025_01_20"])
                    if elect_40_percent and acquired > OBBBA_AFTER:
                        pct = Decimal(40)
                if i["auto"] and pct == 100:
                    raise ValueError(f"{i['what']}: a passenger automobile with a 100% special allowance is not "
                                     "supported yet")
            else:
                conv = str(a.get("convention", ""))
                if conv not in ("HY", "MQ1", "MQ2", "MQ3", "MQ4"):
                    raise ValueError(f"{i['what']}: give the convention used in its first year (HY or MQ1-MQ4)")
                pct = _d(a.get("special_allowance_percent", ""), f"{i['what']} special_allowance_percent")
                if not 0 <= pct <= 100:
                    raise ValueError(f"{i['what']}: special_allowance_percent must be between 0 and 100")
            row["convention"] = conv
            row["special_allowance_percent"] = pct
            remaining = basis - i["s179"]
            allowance = _cents(remaining * pct / 100)
            remaining -= allowance
            if i["ads"]:
                period = str(a.get("ads_period", ""))
                if conv != "HY":
                    raise ValueError(f"{i['what']}: ADS with the mid-quarter convention is not supported yet")
                if period not in tables["ADS"]:
                    raise ValueError(f"{i['what']}: listed property used 50% or less in the business needs "
                                     f"ads_period, one of {', '.join(tables['ADS'])}")
                row["method"] = f"ADS straight line, {period} years"
                table = tables["ADS"][period]
                dep = _cents(remaining * _rate(table, r))
                if sold:   # Table A-8 is half-year: a full year's depreciation divided by 2 before the last year
                    if r < len(table):
                        dep = _cents(dep / 2)
                    row["allowable_before"] = i["s179"] + allowance + sum(
                        (_cents(remaining * _rate(table, k)) for k in range(1, r)), Decimal(0))
            else:
                dep = _cents(remaining * _rate(tables[conv][cls], r))
                if sold:   # a full year times one half (HY) or the percentage for the quarter of disposition (MQ)
                    table = tables[conv][cls]
                    if r < len(table):
                        quarter = str((sold["when"].month - 1) // 3 + 1)
                        share = Decimal("0.5") if conv == "HY" else \
                            Decimal(str(p["disposition_quarter_percent"][quarter])) / 100
                        dep = _cents(dep * share)
                    elif r == len(table) and conv != "HY":
                        # Reg. 1.168(d)-1(b)(3)(ii): an MQ asset disposed before the quarter its recovery period ends
                        # takes only the disposition quarter's share of the final year's remaining recovery period.
                        quarter = str((sold["when"].month - 1) // 3 + 1)
                        disp_pct = Decimal(str(p["disposition_quarter_percent"][quarter]))
                        final_pct = Decimal(str(p["disposition_quarter_percent"][conv[2]]))
                        if disp_pct < final_pct:
                            dep = _cents(dep * disp_pct / final_pct)
                    row["allowable_before"] = i["s179"] + allowance + sum(
                        (_cents(remaining * _rate(table, k)) for k in range(1, r)), Decimal(0))
            if i["auto"]:
                lim = p["auto_limits"].get(str(i["placed"].year))
                if lim is None:
                    raise ValueError(f"{i['what']}: the depreciation limits for an automobile placed in service in "
                                     f"{i['placed'].year} are not stored")
                recovery = len(tables["ADS"][str(a.get("ads_period"))] if i["ads"] else tables[conv][cls])
                key = {1: "first" if pct > 0 else "first_no_bonus", 2: "second", 3: "third"}.get(r, "later")
                cap = _cents(Decimal(lim[key]) * i["bu"])
                if "unrecovered_basis" in a and r <= recovery:
                    raise ValueError(f"{i['what']}: unrecovered_basis is for a passenger automobile past its recovery "
                                     f"period")
                if r > recovery:
                    # Pub. 946, Deductions After the Recovery Period: each year the lesser of the limit or the
                    # unrecovered basis (as if used 100% for business), times the business-use share; the unrecovered
                    # basis goes down by the full amount.
                    if sold:
                        raise ValueError(f"{i['what']}: the sale of a passenger automobile past its recovery period is "
                                         "not supported yet")
                    if "unrecovered_basis" not in a:
                        raise ValueError(f"{i['what']}: a passenger automobile past its recovery period deducts its "
                                         "unrecovered basis (Pub. 946, Deductions After the Recovery Period): give "
                                         "unrecovered_basis, its cost less the depreciation and section 179 deduction "
                                         "allowable through last year as if used 100% for business")
                    left = _d(a["unrecovered_basis"], f"{i['what']} unrecovered_basis")
                    if left < 0:
                        raise ValueError(f"{i['what']}: unrecovered_basis can't be negative")
                    full = min(Decimal(lim["later"]), left)
                    dep = _cents(full * i["bu"])
                    row.update(unrecovered_basis=left, unrecovered_basis_next=left - full)
                elif r == 1 and allowance + dep > cap:
                    allowance = min(allowance, cap)
                    dep = cap - allowance
                elif r > 1:
                    dep = min(dep, cap)
                row["limit"] = cap
            if i["current"]:
                row["special_allowance"] = allowance
            row["depreciation"] = dep
            row["form_line"] = "21" if i["listed"] else ("19" if i["current"] else "17")
            if i["current"] and not i["ads"]:
                lines["2"] += basis
            if i["current"]:
                lines["8"] += i["s179"]
            if i["listed"]:   # Part V line 21 takes the special allowance and the depreciation together
                lines["21"] += row["special_allowance"] + dep
            else:
                lines["14"] += row["special_allowance"]
        if row["form_line"] != "21":
            lines[row["form_line"]] += row["depreciation"]
        rows.append(row)
        if sold:
            before = _d(sold["prior_depreciation"], f"{i['what']} prior_depreciation") \
                if "prior_depreciation" in sold else row["allowable_before"]
            if before < 0:
                raise ValueError(f"{i['what']}: prior_depreciation cannot be negative")
            row["depreciation_to_date"] = before + row["depreciation"]
            real = cls in REAL or sold.get("section_1245") is False
            price = _d(sold.get("gross_sales_price"), f"{i['what']} gross_sales_price")
            expense = _d(sold.get("expense_of_sale", 0), f"{i['what']} expense_of_sale")
            if price < 0 or expense < 0:
                raise ValueError(f"{i['what']}: gross_sales_price and expense_of_sale cannot be negative")
            acquired = str(a.get("acquired", a["placed_in_service"]))
            bu_price, bu_expense = (price, expense) if i["bu"] == 1 else (_cents(price * i["bu"]), _cents(expense * i["bu"]))
            if i["bu"] != 1:   # Pub. 544: the personal part is figured separately; its loss is not deductible
                p_basis = _d(a.get("cost"), f"{i['what']} cost") - basis + (expense - bu_expense)
                gain = price - bu_price - p_basis
                try:
                    p_term = holding_term(acquired, sold["when"], a.get("term"))
                except ValueError as e:
                    raise ValueError(f"{i['what']}: {e}") from None
                personal.append({"description": a.get("description", ""), "proceeds": price - bu_price,
                                 "basis": p_basis, "gain": gain, "term": p_term,
                                 "deductible": gain > 0})
            sale = {"description": a.get("description", ""), "property_type": "1250" if real else "1245",
                          "macrs_real_property": cls in REAL, "date_acquired": acquired,
                          "date_sold": str(sold["when"]), "gross_sales_price": bu_price,
                          "cost": basis + bu_expense,
                          "depreciation": row["depreciation_to_date"],
                          "net_investment_income": sold["net_investment_income"],
                          **({"term": a["term"]} if "term" in a else {})}
            if real and cls not in REAL:   # Form 4797 line 26a: actual depreciation over straight line
                sl = tables["ADS"].get(cls)
                r = year - i["placed"].year + 1
                if sl is not None and row["convention"] == "HY":
                    this_year = _cents(basis * _rate(sl, r))
                    if r < len(sl):
                        this_year = _cents(this_year / 2)
                    straight = sum((_cents(basis * _rate(sl, k)) for k in range(1, r)), Decimal(0)) + this_year
                else:
                    straight = _straight_line(basis, int(cls), row["convention"], r, sold["when"], p)
                row["additional_depreciation"] = max(Decimal(0), row["depreciation_to_date"] - straight)
                sale["additional_depreciation"] = row["additional_depreciation"]
            sales.append(sale)
    sales = _one_1245_property(sales, year)
    _retained_197(items, rows, lines)
    other = lines["14"] + lines["17"] + lines["19"] + lines["21"]
    amortization = lines["42"] + lines["43"]
    facts = {"f4562_line2": lines["2"], "f4562_line8": lines["8"], "f4562_other_depreciation": other}
    return {"rows": rows, "lines": {**lines, "44": amortization}, "mid_quarter": mid_quarter,
            "amortization": amortization, "facts": facts, "sales": sales, "personal": personal}


def _straight_line(basis: Decimal, period: int, convention: str, r: int, when, p: dict) -> Decimal:
    """Straight-line depreciation through the year of disposition, figured without the tables (Pub. 946 chapter 4): a
    full year is the basis over the recovery period; the first year takes the convention (half a year, or the
    percentage for the quarter placed in service), and so does the year of disposition before the end of the period."""
    full = basis / period
    first = Decimal("0.5") if convention == "HY" else Decimal(str(p["placed_quarter_percent"][convention[2]])) / 100
    quarter = str((when.month - 1) // 3 + 1)
    last = Decimal("0.5") if convention == "HY" else Decimal(str(p["disposition_quarter_percent"][quarter])) / 100
    total, left = Decimal(0), Decimal(period)
    for k in range(1, r + 1):
        share = first if k == 1 else min(Decimal(1), left)
        if k == r and k > 1:
            if left > 1:
                share = last
            elif convention != "HY" and last < share:
                share = last
        total += _cents(full * share)
        left -= share
    return min(total, basis)


def _months(d: date) -> int:
    return d.year * 12 + d.month - 1


def _increases_this_year(i: dict, year: int) -> Decimal:
    """This year's amortization of the basis increases (asset key basis_increases: {"amount", "month" "YYYY-MM",
    "months"}): each amortized ratably over the rest of the 15-year period from the first day of its month
    (Regulations section 1.197-2(f)(2)(i))."""
    total = Decimal(0)
    for n, inc in enumerate(i["a"].get("basis_increases") or [], 1):
        what = f"{i['what']} basis_increases {n}"
        if not isinstance(inc, dict) or set(inc) != {"amount", "month", "months"}:
            raise ValueError(f"{what}: give amount, month (YYYY-MM) and months (the rest of the 15-year period)")
        start = _months(_date(f"{inc['month']}-01", f"{what} month"))
        raw_months = inc["months"]
        if isinstance(raw_months, bool) or not isinstance(raw_months, int):
            raise ValueError(f"{what}: months must be a whole number")
        months = raw_months
        if i["cls"] != "197" or not 0 < months <= 180 or start + months != _months(i["placed"]) + 180:
            raise ValueError(f"{what}: a basis increase of a section 197 intangible runs to the end of its 180 months")
        amt = _d(inc["amount"], f"{what} amount")
        if amt < 0:
            raise ValueError(f"{what}: amount cannot be negative")
        used = max(0, min(start + months, year * 12 + 12) - max(start, year * 12))
        total += _cents(amt * used / months)
    return total


def _increases_before(a: dict, year: int, what: str) -> tuple[Decimal, Decimal]:
    """The basis increases (section 197(f)(1)) of an intangible and their amortization before this year, ratably by
    month from the first day of each increase's month (Regulations section 1.197-2(f)(2)(i))."""
    amount = prior = Decimal(0)
    for n, inc in enumerate(a.get("basis_increases") or [], 1):
        raw_months = inc["months"]
        if isinstance(raw_months, bool) or not isinstance(raw_months, int):
            raise ValueError(f"{what} basis_increases {n}: months must be a whole number")
        start, months = _months(_date(f"{inc['month']}-01", f"{what} basis_increases {n} month")), raw_months
        value = _d(inc["amount"], f"{what} basis_increases {n} amount")
        if value < 0:
            raise ValueError(f"{what} basis_increases {n}: amount cannot be negative")
        amount += value
        prior += _cents(value * max(0, min(start + months, year * 12) - start) / months)
    return amount, prior


def _retained_197(items: list, rows: list, lines: dict) -> None:
    """Section 197(f)(1): a loss on an intangible sold while others from the same transaction are kept is not
    recognized; it increases the adjusted basis of each retained intangible (the assets with the same transaction)
    by the loss times its adjusted basis on the date of the disposition over the total of theirs (Regulations section
    1.197-2(g)(1)(i)(A)), amortized ratably over the rest of its 15-year period from the first day of the month of
    the increase (1.197-2(f)(2)(i)). Where the retained intangibles were placed in service in different months or have
    earlier basis increases, their adjusted bases on the date of the disposition are the filer's
    (adjusted_basis_on_disposition on each), and each increase is amortized over the rest of that intangible's own
    period."""
    for i, row in zip(items, rows):
        loss = row.get("loss_not_recognized")
        if loss is None:
            continue
        label, when = i["a"].get("transaction"), i["disposed"]["when"]
        kept = [(j, r) for j, r in zip(items, rows) if j is not i and j["cls"] == "197" and not j["disposed"]
                and label is not None and j["a"].get("transaction") == label]
        if not kept:
            raise ValueError(f"{i['what']}: the loss on a section 197 intangible sold while others from the same "
                             "transaction are kept increases their bases (section 197(f)(1)): give each retained "
                             "intangible in assets, with the same transaction as this one")
        if any("basis_increase" in r for _, r in kept):
            raise ValueError(f"{i['what']}: a second loss not recognized this year on intangibles from the same "
                             "transaction is not supported (TODO 13.30)")
        if len({j["placed"].replace(day=1) for j, _ in kept}) > 1 or any(j["a"].get("basis_increases") for j, _ in kept):
            bases = []
            for j, _ in kept:   # 1.197-2(g)(1)(i)(A)(2): the adjusted basis of each on the date of the disposition
                stated = j["a"].get("adjusted_basis_on_disposition")
                if stated is None:
                    raise ValueError(f"{j['what']}: retained intangibles placed in service in different months or with "
                                     "earlier basis increases take the loss by their adjusted bases on the date of the "
                                     f"disposition ({when}): give adjusted_basis_on_disposition (Regulations section "
                                     "1.197-2(g)(1)(i)(A))")
                value = _d(stated, f"{j['what']} adjusted_basis_on_disposition")
                ceiling = j["basis"] + sum((_d(x["amount"], j["what"]) for x in j["a"].get("basis_increases") or []),
                                           Decimal(0))
                if not 0 <= value <= ceiling:
                    raise ValueError(f"{j['what']}: adjusted_basis_on_disposition must be between 0 and its cost plus "
                                     f"basis increases ({ceiling})")
                bases.append(value)
        else:
            bases = [j["basis"] for j, _ in kept]
        total = sum(bases, Decimal(0))
        if total <= 0:
            raise ValueError(f"{i['what']}: the retained intangibles have no adjusted basis left (TODO 13.30)")
        target = _cents(loss)
        shares = [_cents(loss * b / total) for b in bases]
        diff = target - sum(shares, Decimal(0))
        if diff < 0:
            for idx in sorted(range(len(shares)), key=lambda n: (shares[n], bases[n]), reverse=True):
                if diff >= 0:
                    break
                take = min(-diff, shares[idx])
                if take > 0:
                    shares[idx] -= take
                    diff += take
        elif diff > 0:
            shares[max(range(len(kept)), key=lambda n: bases[n])] += diff
        for (j, r), share in zip(kept, shares):
            if not share:
                continue
            months = _months(j["placed"]) + 180 - _months(when)
            if months <= 0:
                raise ValueError(f"{j['what']}: the retained intangible is fully amortized (TODO 13.30)")
            this_year = _cents(share * min(months, 12 - when.month + 1) / months)
            r["basis_increase"] = {"amount": share, "month": f"{when.year}-{when.month:02d}", "months": months}
            r["amortization"] += this_year
            lines[r["form_line"]] += this_year


def _one_1245_property(sales: list, year: int) -> list:
    """Section 1245(b)(8): section 197 intangibles disposed of in one transaction or series of related transactions
    (disposed.sale, the same label) are treated as one section 1245 property, except those whose adjusted basis exceeds
    their fair market value (the selling price): they are combined into one Form 4797 sale."""
    out, groups = [], {}
    for sale in sales:
        label = sale.pop("_sale_197", None)
        if label is not None and sale["gross_sales_price"] >= sale["cost"] - sale["depreciation"]:
            groups.setdefault(label, []).append(sale)
        else:
            out.append(sale)
    for label, group in groups.items():
        if len(group) == 1:
            out.extend(group)
            continue
        try:
            any_short = any(
                holding_term(g["date_acquired"], date.fromisoformat(g["date_sold"]), g.get("term")) == "short"
                for g in group)
        except ValueError as e:
            raise ValueError(f"section 197 intangibles ({label}): {e}") from None
        if any_short or len({g["net_investment_income"] for g in group}) > 1 or len({g["date_sold"] for g in group}) > 1:
            raise ValueError(f"section 197 intangibles disposed of together ({label}) held one year or less, sold on "
                             "different dates or with different net_investment_income answers are not supported as one "
                             "section 1245 property (TODO 13.30)")
        earliest = min(g["date_acquired"] for g in group)
        combined = {"description": f"Section 197 intangibles ({label}), one section 1245 property (section 1245(b)(8))",
                    "property_type": "1245", "date_acquired": earliest,
                    "date_sold": group[0]["date_sold"],
                    "gross_sales_price": sum((g["gross_sales_price"] for g in group), Decimal(0)),
                    "cost": sum((g["cost"] for g in group), Decimal(0)),
                    "depreciation": sum((g["depreciation"] for g in group), Decimal(0)),
                    "net_investment_income": group[0]["net_investment_income"]}
        if earliest[5:] == "02-29":
            combined["term"] = "long"
        out.append(combined)
    return out


def _sale_197(i: dict, a: dict, sold: dict, basis: Decimal, this_year: Decimal, year: int) -> dict:
    """A section 197 intangible sold this year: section 1245 property for Form 4797 (Instructions for Form 4562: gain up
    to the allowable amortization is ordinary income). A loss while other intangibles from the same transaction are kept
    is not recognized (section 197(f)(1)): it is returned as loss_not_recognized for _retained_197."""
    placed = i["placed"]
    months_before = (year - placed.year) * 12 - (placed.month - 1)
    increased, increases_prior = _increases_before(a, year, i["what"])   # section 197(f)(1) basis increases
    prior = _d(sold["prior_amortization"], f"{i['what']} prior_amortization") if "prior_amortization" in sold else \
        _cents(basis * min(180, max(0, months_before)) / 180) + increases_prior
    price = _d(sold.get("gross_sales_price"), f"{i['what']} gross_sales_price")
    expense = _d(sold.get("expense_of_sale", 0), f"{i['what']} expense_of_sale")
    if price < 0 or expense < 0 or prior < 0:
        raise ValueError(f"{i['what']}: gross_sales_price, expense_of_sale and prior_amortization cannot be negative")
    bu_price, bu_expense = (price, expense) if i["bu"] == 1 else (_cents(price * i["bu"]), _cents(expense * i["bu"]))
    cost = basis + increased + bu_expense
    total = prior + this_year
    if sold["retained_same_transaction"] and bu_price < cost - total:   # section 197(f)(1)(A)
        return {"loss_not_recognized": cost - total - bu_price}
    return {"description": a.get("description", ""), "property_type": "1245",
            "date_acquired": str(a.get("acquired", a["placed_in_service"])), "date_sold": str(sold["when"]),
            "gross_sales_price": bu_price, "cost": cost, "depreciation": total,
            "net_investment_income": sold["net_investment_income"],
            **({"term": a["term"]} if "term" in a else {})}


def next_year(assets: list[dict], prepared: dict, year: int, registry) -> tuple[list[dict], list[dict]]:
    """The assets to depreciate next year, from this year's assets and their prepared rows: each keeps its first-year
    convention and special allowance rate (and its section 179 amount, which reduced its basis). Returns
    (carried, finished): sold assets and those with nothing left to depreciate are finished, with the reason."""
    if len(prepared["rows"]) != len(assets):
        raise ValueError("the Form 4562 rows do not match the assets")
    tables = _params(registry, year)["macrs_tables"]
    carried, finished = [], []
    for a, row in zip(assets, prepared["rows"]):
        what = a.get("description", "")
        if a.get("disposed"):
            finished.append({"description": what, "reason": f"sold in {year}"})
            continue
        cls, placed = str(a["property_class"]), _date(a["placed_in_service"], what)
        nxt = dict(a)
        if row.get("basis_increase"):
            nxt["basis_increases"] = list(a.get("basis_increases") or []) + [
                {k: str(v) if k == "amount" else v for k, v in row["basis_increase"].items()}]
        r = year + 1 - placed.year + 1          # next year's recovery year
        if cls == "197":
            used = (year + 1 - placed.year) * 12 - (placed.month - 1)
            if used >= 180:
                finished.append({"description": what, "reason": "amortized over its 180 months"})
                continue
        elif cls in REAL:
            if r > len(tables[REAL[cls]][str(placed.month)]):
                finished.append({"description": what, "reason": "past its recovery period"})
                continue
        else:
            if placed.year == year:
                nxt["convention"], nxt["special_allowance_percent"] = row["convention"], row["special_allowance_percent"]
            pct = _d(nxt["special_allowance_percent"], f"{what} special_allowance_percent")
            left = row["business_use_basis"] - row["section_179"]
            if left - _cents(left * pct / 100) <= 0:
                finished.append({"description": what, "reason": "fully deducted in its first year"})
                continue
            table = tables["ADS"][str(a.get("ads_period"))] if (a.get("listed") or a.get("passenger_auto")) and \
                _d(a.get("business_use", 1), what) <= Decimal("0.5") else tables[str(nxt["convention"])][cls]
            if r > len(table):
                if a.get("passenger_auto") and "unrecovered_basis_next" in row:
                    if row["unrecovered_basis_next"] > 0:
                        nxt["unrecovered_basis"] = str(row["unrecovered_basis_next"])
                        carried.append(nxt)
                    else:
                        finished.append({"description": what, "reason": "its unrecovered basis deducted"})
                    continue
                finished.append({"description": what, "reason": "past its recovery period" + (
                    "; a passenger automobile with unrecovered basis deducts it in later years (Pub. 946, Deductions "
                    "After the Recovery Period): give unrecovered_basis" if a.get("passenger_auto") else "")})
                continue
        carried.append(nxt)
    return carried, finished
