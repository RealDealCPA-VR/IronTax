"""Schedule K-1 (Form 1065): a partner's share of partnership items, limited by the partner's basis.

For each K-1 this module completes the Worksheet for Adjusting the Basis of a Partner's Interest in the
Partnership (Partner's Instructions for Schedule K-1 (Form 1065)): Part I (lines 1-11), the nondeductible
expenses of Part II (lines 12 and 14) and the pro rata allocation of losses and deductions to the remaining basis
(lines 15-18, section 704(d)); what basis does not allow is suspended and carried forward by category. It then
places each box where the Partner's Instructions say: boxes 1-4 on Schedule E Part II, box 5 on Form 1040 line 2b,
boxes 6a-6b on lines 3b and 3a, box 7 on Schedule E line 4, box 8 on Schedule D line 5, box 9a on line 12, box 9b
on the 28% Rate Gain Worksheet line 4, box 9c on the Unrecaptured Section 1250 Gain Worksheet line 5, box 10 on
Form 4797 line 2 and box 14 code A on Schedule SE.

A K-1 is a dict. Money keys (default 0): box1, box2, box3, box4a, box4b, box5, box6a, box6b, box7, box8, box9a,
box9b, box9c, box10, box14a, box18a, box18b, box18c (as a positive amount), box19a, contributions,
liabilities_begin, liabilities_end. beginning_basis is required. prior_suspended may give the losses suspended by
basis in earlier years (positive amounts) under ordinary, rental_real_estate, other_rental, short_term, long_term,
section_1231 and nondeductible. qbi (box 20 code Z) may give amount, w2_wages, ubia and sstb.

Asked only when they matter: material_participation (box 1 or box 10 not zero), trading_business (a nonpassive box
1 or box 10: a trade or business of trading financial instruments or commodities, whose income is net investment
income), box4b_net_investment_income (box 4b not zero) and all_at_risk (a loss or deduction is allowed: every
amount in the activity is at risk, so Form 6198 is not needed).

Not computed and refused by name: losses from passive activities (Form 8582), amounts not at risk (Form 6198),
any other box or code, distributions in excess of basis (line 11b), and the QBI or self-employment loss of a K-1
whose losses basis limits.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

MONEY = ("box1", "box2", "box3", "box4a", "box4b", "box5", "box6a", "box6b", "box7", "box8", "box9a", "box9b",
         "box9c", "box10", "box14a", "box18a", "box18b", "box18c", "box19a", "contributions", "liabilities_begin",
         "liabilities_end", "beginning_basis")
BOOLS = ("material_participation", "trading_business", "box4b_net_investment_income", "all_at_risk")
OTHER = ("partnership", "prior_suspended", "qbi")
# Worksheet Part II line 15 loss classes this module carries, with the box that feeds each.
CLASSES = {"ordinary": "box1", "rental_real_estate": "box2", "other_rental": "box3", "short_term": "box8",
           "long_term": "box9a", "section_1231": "box10"}
QBI_KEYS = ("amount", "w2_wages", "ubia", "sstb")
TODO = "TODO 13.3"


def _d(v) -> Decimal:
    return Decimal(str(v))


def _cents(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _flag(k1: dict, key: str, what: str) -> bool:
    if not isinstance(k1.get(key), bool):
        raise ValueError(f"{what}: {key} must be given as true or false")
    return k1[key]


def basis(k1: dict, what: str = "K-1") -> dict:
    """The Worksheet for Adjusting the Basis of a Partner's Interest, lines 1-18, for one K-1."""
    a = {k: _d(k1.get(k, 0)) for k in MONEY}
    prior = {k: _d(v) for k, v in (k1.get("prior_suspended") or {}).items()}
    for k, v in prior.items():
        if k not in CLASSES and k != "nondeductible":
            raise ValueError(f"{what}: prior_suspended {k} is not supported ({TODO})")
        if v < 0:
            raise ValueError(f"{what}: prior_suspended {k} must be a positive amount")
    for k in ("beginning_basis", "contributions", "liabilities_begin", "liabilities_end", "box5", "box6a",
              "box6b", "box7", "box18a", "box18b", "box18c", "box19a", "box4a", "box4b"):
        if a[k] < 0:
            raise ValueError(f"{what}: {k} can't be negative")
    line3c = a["liabilities_end"] - a["liabilities_begin"]
    line3e = max(Decimal(0), line3c)
    increases = {"4a": max(Decimal(0), a["box1"]), "4b": max(Decimal(0), a["box2"]),
                 "4c": max(Decimal(0), a["box3"]), "4d": a["box5"], "4e": a["box6a"], "4g": a["box7"],
                 "4h": max(Decimal(0), a["box8"]), "4i": max(Decimal(0), a["box9a"]),
                 "4j": max(Decimal(0), a["box10"]), "4l": a["box18a"] + a["box18b"]}
    line4o = sum(increases.values(), Decimal(0))
    line7 = a["beginning_basis"] + a["contributions"] + line3e + line4o
    line8d = a["box19a"]
    line9c = max(Decimal(0), -line3c)
    line10 = line8d + line9c
    line11a = max(Decimal(0), line7 - line10)
    line11b = max(Decimal(0), line10 - line7)
    if line11b:
        raise ValueError(f"{what}: distributions and decreases in liabilities exceed basis by {line11b} (worksheet "
                         f"line 11b, a gain under section 731); this is not supported ({TODO})")
    # Part II line 12: nondeductible expenses (box 18 code C), then line 14.
    line12c = a["box18c"] + prior.get("nondeductible", Decimal(0))
    line12d = min(line12c, line11a)
    line14 = line11a - line12d
    # Lines 15a-15t: each loss class, current year (column A) plus suspended (column B), allowed pro rata (column D).
    col_c = {c: max(Decimal(0), -a[box]) + prior.get(c, Decimal(0)) for c, box in CLASSES.items()}
    total = sum(col_c.values(), Decimal(0))
    if total <= line14:
        allowed = dict(col_c)
    else:
        allowed = {c: _cents(v * line14 / total) for c, v in col_c.items()}
        diff = line14 - sum(allowed.values(), Decimal(0))
        if diff:  # keep column D's total equal to line 14 after rounding to cents
            big = max(allowed, key=lambda c: col_c[c])
            allowed[big] += diff
    line16 = sum(allowed.values(), Decimal(0))
    return {"line1": a["beginning_basis"], "line2": a["contributions"], "line3e": line3e, "line4o": line4o,
            "line7": line7, "line8d": line8d, "line9c": line9c, "line10": line10, "line11a": line11a,
            "line12d": line12d, "line14": line14, "line15c": col_c, "line15d": allowed, "line16": line16,
            "line18": line14 - line16,
            "suspended": {**{c: col_c[c] - allowed[c] for c in CLASSES}, "nondeductible": line12c - line12d}}


def prepare(k1s: list, year: int) -> dict:
    """Partner K-1s -> per-K-1 rows and the facts they give the return."""
    f = {k: Decimal(0) for k in (
        "k1_nonpassive_income", "k1_passive_income", "k1_royalties", "k1_business_losses", "k1_se_earnings",
        "k1_qbi", "f8960_line4_k1", "taxable_interest", "tax_exempt_interest", "ordinary_dividends", "qualified_dividends",
        "schedule_d_line5", "schedule_d_line12", "collectibles_gain_reported", "unrecaptured_1250_k1",
        "f4797_section_1231", "f8960_line5b", "eic_ws1_royalty_rental_income", "eic_ws1_passive_income")}
    rows, qbi_rows = [], []
    for i, k1 in enumerate(k1s, 1):
        what = f"K-1 {i} ({k1.get('partnership', 'partnership')})"
        for key in k1:
            if key not in MONEY + BOOLS + OTHER:
                raise ValueError(f"{what}: {key} is not supported ({TODO})")
        if "beginning_basis" not in k1:
            raise ValueError(f"{what}: beginning_basis (worksheet line 1, the basis at the end of the prior year) "
                             "is required")
        a = {k: _d(k1.get(k, 0)) for k in MONEY}
        if a["box6b"] > a["box6a"]:
            raise ValueError(f"{what}: box6b (qualified dividends) can't exceed box6a")
        w = basis(k1, what)
        allowed, limited = w["line15d"], w["line16"] < sum(w["line15c"].values(), Decimal(0))
        net = {c: max(Decimal(0), a[box]) - allowed[c] for c, box in CLASSES.items()}
        mp = _flag(k1, "material_participation", what) if (a["box1"] or a["box10"] or allowed["ordinary"]
                                                            or allowed["section_1231"]) else None
        # Passive activity losses (section 469) and amounts not at risk (section 465) are not computed yet.
        passive_losses = [c for c in ("rental_real_estate", "other_rental") if net[c] < 0]
        passive_losses += [c for c in ("ordinary", "section_1231") if net[c] < 0 and mp is False]
        if passive_losses:
            raise ValueError(f"{what}: a loss from a passive activity ({', '.join(passive_losses)}) needs Form 8582, "
                             f"which is not supported ({TODO})")
        if w["line16"] and not _flag(k1, "all_at_risk", what):
            raise ValueError(f"{what}: amounts not at risk need Form 6198, which is not supported ({TODO})")
        trading = _flag(k1, "trading_business", what) if mp and (net["ordinary"] or net["section_1231"]) else False
        if a["box14a"] < 0 and limited:
            raise ValueError(f"{what}: a self-employment loss (box 14 code A) from a K-1 whose losses basis limits "
                             f"is not supported ({TODO})")
        if (a["box9b"] or a["box9c"]) and allowed["long_term"] < w["line15c"]["long_term"]:
            raise ValueError(f"{what}: box 9b or 9c with a long-term loss that basis limits is not supported ({TODO})")
        gp = a["box4a"] + a["box4b"]
        if mp:
            f["k1_nonpassive_income"] += net["ordinary"]
        else:
            f["k1_passive_income"] += net["ordinary"]
        f["k1_nonpassive_income"] += gp
        f["k1_passive_income"] += net["rental_real_estate"] + net["other_rental"]
        f["k1_royalties"] += a["box7"]
        f["k1_business_losses"] += allowed["ordinary"] + allowed["rental_real_estate"] + allowed["other_rental"] \
            + allowed["section_1231"]
        f["k1_se_earnings"] += a["box14a"]
        f["taxable_interest"] += a["box5"]
        f["tax_exempt_interest"] += a["box18a"]
        f["ordinary_dividends"] += a["box6a"]
        f["qualified_dividends"] += a["box6b"]
        f["schedule_d_line5"] += net["short_term"]
        f["schedule_d_line12"] += net["long_term"]
        f["collectibles_gain_reported"] += a["box9b"]
        f["unrecaptured_1250_k1"] += a["box9c"]
        f["f4797_section_1231"] += net["section_1231"]
        # Form 8960: Schedule 1 line 5 is line 4a; nonpassive, non-trading business income comes out on line 4b,
        # and a nonpassive box 10 amount comes out of line 5a on line 5b.
        nii = net["rental_real_estate"] + net["other_rental"] + a["box7"]
        if not mp or trading:
            nii += net["ordinary"]
        if a["box4b"] and _flag(k1, "box4b_net_investment_income", what):
            nii += a["box4b"]
        f["f8960_line4_k1"] += nii
        if mp and not trading:
            f["f8960_line5b"] -= net["section_1231"]
        f["eic_ws1_royalty_rental_income"] += a["box7"]
        passive_income = net["rental_real_estate"] + net["other_rental"] + (net["ordinary"] if mp is False else 0)
        f["eic_ws1_passive_income"] += passive_income
        q = k1.get("qbi")
        if q is not None:
            for key in q:
                if key not in QBI_KEYS:
                    raise ValueError(f"{what}: qbi {key} is not supported ({TODO})")
            if limited or any(_d(v) for c, v in (k1.get("prior_suspended") or {}).items()):
                raise ValueError(f"{what}: QBI from a K-1 whose losses basis limits, or with losses suspended in "
                                 f"earlier years, is not supported ({TODO})")
            f["k1_qbi"] += _d(q.get("amount", 0))
            qbi_rows.append(q)
        rows.append({"partnership": k1.get("partnership"), "worksheet": w, "material_participation": mp,
                     "net": net, "ending_basis": w["line18"], "suspended": w["suspended"]})
    return {"rows": rows, "facts": f, "qbi": qbi_rows}
