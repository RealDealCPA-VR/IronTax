"""Reviewer sign-off and the client-file memo.

Sign-off (who approved what, when) is stored inside the work product JSON. Each record holds a
SHA-256 of the work product as it was reviewed, so any later change makes the sign-off *stale*.
The engine cannot sign its own work, and an approval cannot override a firm policy that blocks
release: the escalations must be resolved (and the case re-run) first.

``to_html`` renders a work product (signed or not) as a standalone, printable HTML memo.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import html
import json

from .compliance import LABELS
from .errors import IronTaxError

DECISIONS = ("approved", "changes_requested", "rejected")


def content_hash(wp: dict) -> str:
    body = {k: v for k, v in wp.items() if k != "signoffs"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def sign_off(wp: dict, reviewer: str, decision: str, role: str = "", notes: str = "",
             scope: list[str] | None = None) -> dict:
    """Append a sign-off to ``wp`` (a work product dict) and return the record."""
    reviewer = (reviewer or "").strip()
    if not reviewer or reviewer.lower().startswith("irontax"):
        raise IronTaxError("a sign-off needs a named human reviewer; the engine cannot sign its own work")
    if decision not in DECISIONS:
        raise IronTaxError(f"decision must be one of {', '.join(DECISIONS)}")
    names = {c["name"] for c in wp.get("conclusions", [])}
    scope = scope or ["all"]
    unknown = [s for s in scope if s != "all" and s not in names]
    if unknown:
        raise IronTaxError(f"scope names unknown conclusions: {', '.join(unknown)}")
    if decision == "approved":
        blocks = [p for p in wp.get("policy_actions", []) if p.get("action") == "block"]
        if blocks:
            raise IronTaxError("cannot approve: blocked by firm policy (" + "; ".join(
                p.get("policy", p.get("id", "?")) for p in blocks) + "). Resolve the escalations and re-run first.")
        if not wp.get("conclusions"):
            raise IronTaxError("cannot approve: work product has no conclusions. Resolve the escalations and re-run first.")
        if wp.get("classification") in ("uncertain", "unsupported"):
            raise IronTaxError(f"cannot approve: work product classification is {wp['classification']!r}. "
                               "Resolve the escalations and re-run first.")
        if wp.get("releasable") is False:
            raise IronTaxError("cannot approve: work product is not releasable. Resolve the escalations and re-run first.")
    rec = {"reviewer": reviewer, "role": role, "decision": decision, "scope": scope, "notes": notes,
           "at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
           "content_sha256": content_hash(wp)}
    wp.setdefault("signoffs", []).append(rec)
    return rec


def signoff_status(wp: dict) -> list[dict]:
    current = content_hash(wp)
    return [{**s, "valid": s["content_sha256"] == current} for s in wp.get("signoffs", [])]


# ---------------------------------------------------------------------------- memo
_CSS = """body{font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;max-width:960px;margin:2em auto;color:#111;padding:0 1em}
h1{font-size:22px}h2{font-size:16px;margin-top:1.6em;border-bottom:1px solid #ccc}h3{font-size:14px;margin-top:1.1em}
table{border-collapse:collapse;width:100%;font-size:13px;margin:0.5em 0}td,th{border:1px solid #ddd;padding:4px 6px;text-align:left;vertical-align:top}
th{background:#f8fafc}.num{text-align:right;white-space:nowrap}.muted{color:#555}.badge{padding:1px 6px;border-radius:8px;font-size:12px;color:#fff}
.established{background:#166534}.conditional{background:#a16207}.uncertain{background:#c2410c}.unsupported{background:#991b1b}
.banner-warn{background:#fef3c7;border:1px solid #d97706;border-left:4px solid #b45309;padding:8px 12px;margin:1em 0;border-radius:4px}
.banner-err{background:#fee2e2;border:1px solid #dc2626;border-left:4px solid #991b1b;padding:8px 12px;margin:1em 0;border-radius:4px}
details{margin:0.5em 0}summary{cursor:pointer;color:#334155;font-weight:500}
code{font-size:12px}.stale{color:#991b1b}@media print{body{margin:0}a{color:inherit}details:not([open])>ul{display:none}}"""


def _e(x) -> str:
    return html.escape("" if x is None else str(x))


def _money(v) -> str:
    if isinstance(v, bool) or v is None:
        return _e(v if v is not None else "—")
    if isinstance(v, (int, float)):
        return f"{v:,.2f}"
    return _e(v)


def _table(headers: list[str], rows: list[list[str]], num_cols: set[int] | None = None) -> str:
    num_cols = num_cols or set()
    ths = "".join(f"<th{' class=\"num\"' if i in num_cols else ''}>{_e(h)}</th>" for i, h in enumerate(headers))
    trs = []
    for r in rows:
        tds = "".join(f"<td{' class=\"num\"' if i in num_cols else ''}>{c}</td>" for i, c in enumerate(r))
        trs.append(f"<tr>{tds}</tr>")
    return f"<table><tr>{ths}</tr>{''.join(trs)}</table>"


def _list(title: str, items: list[str]) -> str:
    return f"<h2>{_e(title)}</h2><ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>" if items else ""


def _is_default_zero(a: dict) -> bool:
    if a.get("origin") != "default":
        return False
    v = a.get("value")
    if v is False or v is None or v == "":
        return True
    if v is True:
        return False
    return v == 0


def _alt_summary_html(a: dict, return_type: str) -> str:
    from .pipeline import RETURN_SUMMARY_LINES
    vals = a.get("values") or {}
    if return_type == "1040" or "total_tax" in vals:
        change = a.get("total_tax_change")
        chg_str = f" (change {_money(change)})" if change is not None else ""
        return f"{_e(a['election'])} = {_e(a['value'])}: total tax {_money(vals.get('total_tax'))}{chg_str}"
    keys = [k for k in RETURN_SUMMARY_LINES.get(return_type, ()) if k and k in vals and vals[k] is not None]
    if keys:
        body = ", ".join(f"{_e(k)} {_money(vals[k])}" for k in keys)
    else:
        body = ", ".join(f"{_e(k)} {_money(v)}" for k, v in vals.items() if v is not None) or "—"
    return f"{_e(a['election'])} = {_e(a['value'])}: {body}"


def _render_schedules_html(wp: dict) -> list[str]:
    out: list[str] = []
    ret = (wp.get("meta") or {}).get("return", "1040")

    # 1. Form 8949
    f8949 = wp.get("form_8949")
    if f8949 and f8949.get("boxes"):
        out.append("<h2>Form 8949 (totals by check box)</h2>")
        out.append(_table(
            ["Box", "Part", "Schedule D line", "Sales", "Proceeds", "Cost", "Adjustments", "Gain or (loss)"],
            [[_e(b["box"]), _e(b["part"]), _e(b["schedule_d_line"]), _e(b["count"]),
              _money(b["proceeds"]), _money(b["cost"]), _money(b["adjustment"]), _money(b["gain_or_loss"])]
             for b in f8949["boxes"]],
            {3, 4, 5, 6, 7},
        ))

    # 2. Form 8863
    f8863 = wp.get("form_8863")
    if f8863:
        out.append("<h2>Form 8863 Part III (by student)</h2>")
        out.append(_table(
            ["Student", "Credit", "Expenses", "Line 30", "Line 31", "Note"],
            [[_e(r["name"]), _e(r.get("credit") or "-"), _money(r["expenses"]),
              _money(r["line30"]), _money(r["line31"]), _e(r.get("note", ""))]
             for r in f8863],
            {2, 3, 4},
        ))

    # 3. Owner / Beneficiary K-1s
    owner_k1s = wp.get("owner_k1s")
    if owner_k1s:
        who = ("beneficiaries", "Beneficiary", "Share of DNI") if ret == "1041" else ("owners", "Owner", "Share")
        out.append(f"<h2>Schedule K-1s to the {_e(who[0])}</h2>")
        rows = []
        for o in owner_k1s:
            boxes = ", ".join(f"{k} {_money(v)}" for k, v in (o.get("k1") or {}).items() if k.startswith("box"))
            rows.append([_e(o["name"]), f"{_e(o['share'])}%", _e(boxes)])
        out.append(_table([who[1], who[2], "Schedule K-1 boxes"], rows, {1}))

    # 4. Form 990-T Unrelated trades
    trades = wp.get("unrelated_trades")
    if trades:
        out.append("<h2>Schedules A (Form 990-T): unrelated trades or businesses</h2>")
        out.append(_table(
            ["Trade or business", "Line 13 (C)", "Line 15", "Line 16", "Pre-2018 NOL allocated", "NOL (line 17)", "Line 18"],
            [[_e(r["activity"] + (f" ({r['code']})" if r.get("code") else "")),
              _money(r["ut_line13c"]), _money(r["deductions"]), _money(r["ut_line16"]),
              _money(r.get("pre2018_allocated", 0)), _money(r["ut_line17"]), _money(r["ut_line18"])]
             for r in trades],
            {1, 2, 3, 4, 5, 6},
        ))

    # 5. Form 8621 (PFIC)
    f8621 = wp.get("form_8621")
    if f8621:
        out.append("<h2>Forms 8621: passive foreign investment companies</h2>")
        rows = []
        for r in f8621:
            kind = "QEF (A)" if r["kind"] == "qef" else "Mark-to-market (C)" + (", disposed" if r.get("disposed") else "")
            rows.append([_e(r["name"]), _e(kind), _money(r["pf_ordinary"]), _money(r["pf_line7c"])])
        out.append(_table(["PFIC", "Election", "Ordinary income or (loss)", "QEF net capital gain (line 7c)"], rows, {2, 3}))

    # 6. Form 4684 (Casualties and thefts)
    f4684 = wp.get("form_4684")
    if f4684:
        out.append("<h2>Form 4684: casualties and thefts</h2>")
        events = f4684.get("events") or []
        if events:
            out.append("<h3>Section A: personal-use property</h3>")
            rows = []
            for ev in events:
                for prop in ev.get("properties", []):
                    rows.append([_e(ev["event"]), "yes" if ev.get("declared_disaster") else "no",
                                 _e(prop["description"]), _money(prop["line4"]), _money(prop["line9"])])
                rows.append([f"{_e(ev['event'])}: line 12 after $100 reduction", "", "", "", _money(ev["line12"])])
            out.append(_table(["Event", "Declared disaster", "Property", "Line 4 gain", "Line 9 loss"], rows, {3, 4}))
            out.append(f"<p>Line 13 (gains) {_money(f4684.get('line13'))}; line 14 (losses) {_money(f4684.get('line14'))}.</p>")
        sb = f4684.get("section_b")
        if sb:
            out.append("<h3>Section B: business and income-producing property</h3>")
            rows = [
                [_e(p["event"]), _e(p["description"]), _e(p["use"].replace("_", " ")),
                 "over 1 year" if p.get("long_term") else "1 year or less",
                 _money(p["line22"]), _money(p["line27"])]
                for p in sb.get("properties", [])
            ]
            out.append(_table(["Event", "Property", "Use", "Held", "Line 22 gain", "Line 27 loss"], rows, {4, 5}))
            out.append(f"<p>Line 31 {_money(sb.get('line31'))}; line 32 {_money(sb.get('line32'))}; "
                       f"line 38a {_money(sb.get('line38a'))}; line 38b {_money(sb.get('line38b'))}; "
                       f"line 39 {_money(sb.get('line39'))}.</p>")

    # 7. Form 2290 (HVUT)
    f2290 = wp.get("form_2290")
    if f2290:
        out.append("<h2>Form 2290 Schedule 1: vehicles</h2>")
        out.append(_table(
            ["VIN", "Taxable gross weight", "Category", "First used", "Tax"],
            [[_e(r["vin"]), f"{r['weight']:,}" if isinstance(r.get("weight"), (int, float)) else _e(r.get("weight")),
              _e(str(r["category"]) + (" (logging)" if r.get("logging") else "")),
              _e(r["first_used"]), _money(r["tax"])]
             for r in f2290],
            {1, 4},
        ))

    # 8. Form 8992 (CFCs / GILTI)
    f8992 = wp.get("form_8992")
    if f8992 and f8992.get("cfcs"):
        out.append("<h2>Forms 5471 and 8992: controlled foreign corporations</h2>")
        out.append(_table(
            ["CFC", "Tested income", "Tested loss", "QBAI", "Tested interest income", "Tested interest expense", "Schedule I (line 8n)"],
            [[_e(r["name"]), _money(r["tested_income"]), _money(r["tested_loss"]), _money(r["qbai"]),
              _money(r["tested_interest_income"]), _money(r["tested_interest_expense"]), _money(r["subpart_f"])]
             for r in f8992["cfcs"]],
            {1, 2, 3, 4, 5, 6},
        ))
        out.append(f"<p>Form 8992: net CFC tested income {_money(f8992.get('f8992_line3'))}, "
                   f"deemed tangible income return {_money(f8992.get('f8992_dtir'))}, "
                   f"specified interest expense {_money(f8992.get('f8992_line3c'))}, "
                   f"net DTIR {_money(f8992.get('f8992_line4'))}; Schedule 1 line 8o {_money(f8992.get('f8992_inclusion'))}.</p>")

    # 9. Gift / Estate schedules (Form 709 / Form 706)
    gs = wp.get("gift_schedule")
    if gs:
        if gs.get("rows") is not None:
            split_note = " (gift splitting: the donor's half)" if gs.get("split") else ""
            out.append(f"<h2>Form 709 Schedule A: gifts by donee{_e(split_note)}</h2>")
            rows = [
                [_e(r["donee"]), _e(r["kind"]), _money(r["total"]), _money(r["present"]),
                 _money(r["exclusion"]), _money(r["charitable"]), _money(r["taxable"])]
                for r in gs["rows"]
            ]
            for r in gs.get("not_reported", []):
                rows.append([_e(r["donee"]), "U.S. citizen spouse (marital deduction)", _money(r["value"]), "", "", "", "0.00"])
            out.append(_table(["Donee", "Kind", "Gifts", "Present interests", "Annual exclusion", "Charitable deduction", "Taxable"], rows, {2, 3, 4, 5, 6}))
            if gs.get("qtp_elections"):
                out.append("<h3>Section 529(c)(2)(B) 5-year QTP elections</h3>")
                out.append(_table(
                    ["Beneficiary", "Donor's share contributed", "Elected", "Gift this year", "Each of next 4 years"],
                    [[_e(q["donee"]), _money(q["share"]), _money(q["elected"]), _money(q["this_year"]), _money(q["qtp_later_years"])]
                     for q in gs["qtp_elections"]],
                    {1, 2, 3, 4},
                ))
            if gs.get("schedule_d"):
                sd = gs["schedule_d"]
                out.append("<h3>Form 709 Schedule D: generation-skipping transfer tax</h3>")
                out.append(_table(
                    ["Item", "Donee", "Date", "Value", "Net transfer", "GST exemption", "Inclusion ratio", "GST tax"],
                    [[_e(i["item"]), _e(i["donee"]), _e(i["date"]), _money(i["value"]),
                      _money(i["net_transfer"]), _money(i["exemption"]), _e(i["inclusion_ratio"]), _money(i["tax"])]
                     for i in sd.get("items", [])],
                    {3, 4, 5, 7},
                ))
                out.append(f"<p>Total GST tax {_money(sd.get('tax'))}.</p>")
        if gs.get("schedule_b"):
            sb = gs["schedule_b"]
            out.append("<h2>Form 709 Schedule B: prior periods</h2>")
            out.append(_table(
                ["Period", "Taxable gifts", "Cumulative", "Allowable credit"],
                [[_e(r["period"]), _money(r.get("B")), _money(r.get("D")), _money(r.get("N"))]
                 for r in sb.get("rows", [])],
                {1, 2, 3},
            ))
        if gs.get("estate_worksheets"):
            ew = gs["estate_worksheets"]
            out.append("<h2>Form 706 Line 4 and Line 7 Worksheets</h2>")
            out.append(_table(
                ["Period", "Taxable gifts", "Cumulative", "Tax payable", "Gifts taxed"],
                [[_e(r["period"]), _money(r.get("B")), _money(r.get("D")), _money(r.get("O")), _money(r.get("R"))]
                 for r in ew.get("rows", [])],
                {1, 2, 3, 4},
            ))
        if gs.get("schedule_r1"):
            out.append("<h2>Schedule R-1 (Form 706): GST tax on direct skips from trusts</h2>")
            out.append(_table(
                ["Trust", "Estate tax value", "Charges borne", "Line 6", "GST exemption", "Line 8", "GST tax due"],
                [[_e(r["trust"]), _money(r["value"]), _money(r["charges"]), _money(r["line6"]),
                  _money(r["exemption"]), _money(r["line8"]), _money(r["tax"])]
                 for r in gs["schedule_r1"].get("rows", [])],
                {1, 2, 3, 4, 5, 6},
            ))

    # 10. Form 720 / 8849 fuel claims
    f720 = wp.get("form_720_claims")
    if f720:
        heading = (f"Schedule {f720[0].get('schedule', 1)} (Form 8849): claims (line 1a)"
                   if ret == "8849" else "Form 720 Schedule C: claims (Part III line 4)")
        out.append(f"<h2>{_e(heading)}</h2>")
        rows = []
        for r in f720:
            tou = "Bus (5)" if r.get("type_of_use") == 5 and (str(r["line"]).startswith("6") or (ret == "8849" and r["line"] == "7a")) else (r.get("type_of_use") or "")
            gallons = "" if r.get("stated") else (f"{r['gallons']:,}" if isinstance(r.get("gallons"), (int, float)) else _e(r.get("gallons")))
            rows.append([_e(f"{r['line']}{' ' + r['description'] if r.get('description') else ''}"),
                         _e(tou), _e(gallons), "stated" if r.get("stated") else _e(r.get("rate")), _money(r["amount"])])
        out.append(_table(["Line", "Type of use", "Gallons", "Rate", "Amount of claim"], rows, {2, 3, 4}))

    # 11. Schedule C line 3 (Form 1120 debt-financed stock)
    sc3 = wp.get("schedule_c_line3")
    if sc3:
        out.append("<h2>Schedule C line 3: debt-financed stock (sections 245(a) and 246A)</h2>")
        rows = []
        for r in sc3:
            owned = "20% or more" if r["class"] == "20_or_more" else "less than 20%"
            rows.append([
                _e((r.get("description") or "-") + (" (foreign)" if r.get("foreign") else "")),
                _e(owned), _money(r["amount"]), _money(r["base"]),
                f"{r['rate'] * 100:.0f}%", f"{r['average_indebtedness_pct'] * 100:.2f}%",
                _money(r["reduction"]), _money(r["deduction"]),
            ])
        out.append(_table(["Stock", "Ownership", "Dividends", "Base", "Rate", "Avg indebtedness", "Reduction", "Column (c)"], rows, {2, 3, 4, 5, 6, 7}))

    # 12. Form 5452 (Corporate distributions)
    f5452 = wp.get("form_5452")
    if f5452 and f5452.get("rows"):
        out.append("<h2>Form 5452: distributions and earnings and profits</h2>")
        out.append(_table(
            ["Date", "Amount", "From current E&P", "From accumulated E&P", "Dividend", "Nondividend"],
            [[_e(r["date"]), _money(r["amount"]), _money(r["from_current"]),
              _money(r["from_accumulated"]), _money(r["dividend"]), _money(r["nondividend"])]
             for r in f5452["rows"]],
            {1, 2, 3, 4, 5},
        ))

    # 13. Schedule K-1s (carried to next year)
    sk1 = wp.get("schedule_k1")
    if sk1:
        out.append("<h2>Schedule K-1s (carried to next year)</h2>")
        if sk1.get("partnerships"):
            rows = []
            for r in sk1["partnerships"]:
                held = ", ".join(f"{k} {_money(v)}" for k, v in (r.get("suspended_by_basis") or {}).items()) or "-"
                rows.append([_e(r["partnership"] + (" (Form 8865)" if r.get("form") == "8865" else "")),
                             _money(r["ending_basis"]), _e(held), _money(r.get("at_risk_carryforward", 0))])
            out.append(_table(["Partnership", "Ending basis", "Suspended by basis", "At-risk carryforward"], rows, {1, 3}))
        if sk1.get("s_corporations"):
            rows = []
            for r in sk1["s_corporations"]:
                held = ", ".join(f"{k} {_money(v)}" for k, v in (r.get("suspended_by_basis") or {}).items()) or "-"
                rows.append([_e(r["corporation"]), _money(r["ending_stock_basis"]), _money(r["ending_debt_basis"]),
                             _e(held), _money(r.get("at_risk_carryforward", 0))])
            out.append(_table(["S corporation", "Ending stock basis", "Ending debt basis", "Suspended by basis", "At-risk carryforward"], rows, {1, 2, 4}))
        f8582 = sk1.get("form_8582")
        if f8582:
            out.append(f"<p>Form 8582: line 3 {_money(f8582.get('line3'))}, line 9 {_money(f8582.get('line9'))}, "
                       f"line 10 {_money(f8582.get('line10'))}, line 11 {_money(f8582.get('line11'))}.</p>")
            out.append(_table(
                ["Activity", "Part", "Income", "Loss", "Prior unallowed", "Allowed", "Unallowed"],
                [[_e(f"{x['partnership']} ({x['class']})"), _e(x["part"]), _money(x["income"]), _money(x["loss"]),
                  _money(x["prior"]), _money(x["allowed"]), _money(x["unallowed"])]
                 for x in f8582.get("activities", [])],
                {2, 3, 4, 5, 6},
            ))

    # 14. Schedule E Part I
    se = wp.get("schedule_e")
    if se and se.get("totals"):
        t = se["totals"]
        out.append("<h2>Schedule E Part I</h2>")
        rows = []
        for r in se.get("rows", []):
            rows.append([
                _e(r["description"]), _e(r["type"]), _money(r["line3"]), _money(r["line4"]),
                _money(r["line20"]), _money(r["line21"]),
                _money(r["line22"]) if "line22" in r else "-",
                _money(r["unallowed"]) if "unallowed" in r else "-",
            ])
        out.append(_table(["Property", "Type", "Line 3 rents", "Line 4 royalties", "Line 20 expenses",
                           "Line 21", "Line 22 (Form 8582)", "Unallowed"], rows, {2, 3, 4, 5, 6, 7}))
        for r in se.get("rows", []):
            ws = r.get("worksheet_5_1")
            if ws:
                out.append(f"<p>Pub. 527 Worksheet 5-1 ({_e(r['description'])}): line F {_e(ws.get('line_f'))}; "
                           f"carried to next year — operating (line 7a) {_money(ws.get('line7a'))}, "
                           f"depreciation (line 7b) {_money(ws.get('line7b'))}.</p>")
        out.append(f"<p>Totals: lines 23a {_money(t.get('line23a'))}, 23b {_money(t.get('line23b'))}, "
                   f"23c {_money(t.get('line23c'))}, 23d {_money(t.get('line23d'))}, 23e {_money(t.get('line23e'))}; "
                   f"line 24 {_money(t.get('line24'))}, line 25 {_money(t.get('line25'))}, line 26 {_money(t.get('line26'))}"
                   + (f"; line 43 {_money(t.get('line43'))}." if "line43" in t else ".") + "</p>")
        for r in se.get("not_reported", []):
            out.append(f"<p class='muted'>Not on Schedule E: {_e(r['description'])} ({_e(r['fair_rental_days'])} days rented, "
                       f"{_e(r['personal_use_days'])} personal use): {_e(r['reason'])}.</p>")

    return out


def to_html(wp: dict) -> str:
    if hasattr(wp, "to_dict"):
        wp = wp.to_dict()
    m = wp["meta"]
    ret = m.get("return", "1040")
    form_tag = f" (Form {_e(ret)})" if ret != "1040" else ""
    juris = m.get("jurisdiction", "US")
    kb_sha = m.get("knowledge_sha256", "")
    sha_html = f" · KB <code title='{_e(kb_sha)}'>{_e(kb_sha[:12])}</code>" if kb_sha else ""

    p = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>IronTax memo {_e(m.get('case_id') or '')} "
         f"TY{_e(m['tax_year'])}</title><style>{_CSS}</style></head><body>",
         f"<h1>Tax memorandum — tax year {_e(m['tax_year'])}{form_tag}</h1>"]
    if m.get("question"):
        p.append(f"<p><b>Question:</b> {_e(m['question'])}</p>")
    p.append(f"<p><b>Overall:</b> <span class='badge {_e(wp['classification'])}'>{_e(LABELS[wp['classification']])}</span> · "
             f"<b>Releasable:</b> {'yes' if wp['releasable'] else 'no (blocked by firm policy)'}<br>"
             f"<span class='muted'>IronTax {_e(m['irontax_version'])} · jurisdiction {_e(juris)}{sha_html} · "
             f"generated {_e(m['generated_at'])}"
             f"{' · case ' + _e(m['case_id']) if m.get('case_id') else ''}</span></p>")

    # Prominent draft-authority warning banner
    drafts = m.get("draft_authorities") or []
    if drafts:
        preview = ", ".join(drafts[:6]) + (f" (+{len(drafts) - 6} more)" if len(drafts) > 6 else "")
        p.append(f"<div class='banner-warn'><b>Draft IRS authorities ({len(drafts)}):</b> "
                 f"This memorandum relies on IRS early-release draft authority record(s) (not for filing; "
                 f"confirm against final IRS releases before signing): <code>{_e(preview)}</code>.</div>")

    # Conclusions
    p.append("<h2>Conclusions</h2><table><tr><th>Item</th><th class='num'>Result</th><th>Classification</th><th>Why</th></tr>")
    for c in wp["conclusions"]:
        cond_n = c.get("conditions_count", len(c.get("conditions", [])))
        why = "; ".join(c["reasons"]) or (f"{cond_n} condition(s)" if cond_n else "")
        p.append(f"<tr><td>{_e(c['name'])}</td><td class='num'>{_money(c['value'])}</td>"
                 f"<td><span class='badge {_e(c['classification'])}'>{_e(c['label'])}</span></td><td>{_e(why)}</td></tr>")
    p.append("</table>")

    # Provided & model-proposed facts
    facts_block = wp.get("facts") or {}
    provided = facts_block.get("provided") or {}
    model_proposed = facts_block.get("model_proposed") or {}
    if provided or model_proposed:
        p.append("<h2>Provided and model-proposed facts</h2>")
        fact_rows = []
        for k, f in sorted(provided.items()):
            if isinstance(f, dict) and "value" in f:
                fact_rows.append([f"<code>{_e(k)}</code>", _money(f["value"]), _e(f.get("source", "")), _e(f.get("ref", ""))])
            else:
                fact_rows.append([f"<code>{_e(k)}</code>", _money(f), "user", ""])
        for k, val in sorted(model_proposed.items()):
            fact_rows.append([f"<code>{_e(k)}</code>", _money(val), "model_proposed (unconfirmed)", "proposed by language model; confirm"])
        p.append(_table(["Fact", "Value", "Source", "Reference"], fact_rows, {1}))

    # Unrecognized facts
    unknown_facts = facts_block.get("unknown") or []
    suggestions = wp.get("unknown_fact_suggestions") or {}
    if unknown_facts:
        unk_items = []
        for u in unknown_facts:
            sugg = suggestions.get(u)
            hint = f" <span class='muted'>(did you mean: {_e(', '.join(sugg))}?)</span>" if sugg else ""
            unk_items.append(f"<code>{_e(u)}</code>{hint}")
        p.append(_list("Unrecognized facts", unk_items))

    # Missing facts
    missing_facts = wp.get("missing_facts") or []
    if missing_facts:
        p.append("<h2>Missing facts</h2>")
        p.append(_table(
            ["Fact", "Description", "Needed for"],
            [[f"<code>{_e(mf['name'])}</code>", _e(mf.get("description", "")), _e(", ".join(mf.get("needed_for", [])))]
             for mf in missing_facts],
        ))

    # Conflicting facts
    conflicts = wp.get("conflicts") or []
    if conflicts:
        p.append(_list("Conflicting facts", [
            f"<b>{_e(c['id'])}</b> ({_e(', '.join(c.get('facts', [])))}): {_e(c['message'])}" for c in conflicts
        ]))

    # Not supported in this case
    unsupported = wp.get("unsupported") or []
    if unsupported:
        p.append(_list("Not supported in this case", [
            f"<b>{_e(u.get('provision') or u.get('name') or u.get('jurisdiction') or u.get('kind'))}</b>: "
            f"{_e(u.get('message') or u.get('reason') or '')}"
            for u in unsupported
        ]))

    # Tax return positions (Circular 230 §10.34 / §6694 / Form 8275)
    positions = wp.get("positions") or []
    if positions:
        p.append("<h2>Tax return positions (Circular 230 §10.34, IRC §6694(a)(2), Form 8275)</h2>")
        p.append(_table(
            ["Position", "Authority", "Disclosed", "Findings"],
            [[_e(pos["description"]), _e(pos["authority"].replace("_", " ")),
              _e(pos.get("form") or "no"), _e("; ".join(pos.get("findings") or []) or "meets the standards")]
             for pos in positions],
        ))

    # Escalations
    p.append(_list("Escalations", [f"[{_e(e['level'])}] {_e(e['kind'])}: {_e(e['action'])}" for e in wp["escalations"]]))

    # Conditions (active always visible, default-zero collapsible)
    conds = list(dict.fromkeys(x for c in wp["conclusions"] for x in c.get("conditions", [])))
    raw_assumptions = (wp.get("calculation") or {}).get("assumptions") or facts_block.get("assumed") or []
    zero_notes = {a["note"] for a in raw_assumptions if _is_default_zero(a)}
    active_conds = [x for x in conds if x not in zero_notes]
    zero_conds = [x for x in conds if x in zero_notes]
    if active_conds or zero_conds:
        p.append("<h2>Conditions (assumed unless the client says otherwise)</h2>")
        if active_conds:
            p.append("<ul>" + "".join(f"<li>{_e(x)}</li>" for x in active_conds) + "</ul>")
        if zero_conds:
            p.append(f"<details><summary>{len(zero_conds)} default-zero/false conditions assumed</summary><ul>"
                     + "".join(f"<li>{_e(x)}</li>" for x in zero_conds) + "</ul></details>")

    # Alternatives
    p.append(_list("Alternatives (client elections)", [
        _alt_summary_html(a, ret) for a in wp.get("alternatives", [])
    ]))

    # All 14 schedule tables
    p.extend(_render_schedules_html(wp))

    # Independent challenge
    p.append(_list("Independent challenge", [f"{'PASS' if c['ok'] else 'FAIL'} {_e(c['id'])}: {_e(c['detail'])}"
                                             for c in wp.get("challenges", [])]))

    # Calculation trace
    trace = (wp.get("calculation") or {}).get("trace") or []
    if trace:
        p.append("<h2>Calculation trace</h2><table><tr><th>Rule</th><th>Line</th><th>Expression</th><th class='num'>Result</th></tr>")
        for s in trace:
            p.append(f"<tr><td>{_e(s['rule'])}</td><td>{_e(s['line'] or s['step'])}</td><td><code>{_e(s['expr'])}</code></td>"
                     f"<td class='num'>{_money(s['result'])}</td></tr>")
        p.append("</table>")

    # Authorities
    p.append(_list("Authorities", [f"{_e(a['citation'])} — {_e(a['title'])} <span class='muted'>({_e(a['type'])}, "
                                   f"{'binding' if a['binding'] else 'interpretive'}, {_e(a['verification'])})</span>"
                                   for a in wp["authorities"]]))
    p.append(_list("Client decisions (documentation only)", [
        f"{_e(d['decision'])} — disclosed: {_e(', '.join(d['disclosed']) or 'nothing recorded')}"
        for d in wp.get("client_decisions", [])]))
    p.append(_list("Questions raised for the reviewer (model critic)", [_e(q) for q in wp.get("reviewer_questions", [])]))
    so = signoff_status(wp)
    p.append("<h2>Review and sign-off</h2>")
    if so:
        p.append("<table><tr><th>Reviewer</th><th>Role</th><th>Decision</th><th>Scope</th><th>When (UTC)</th><th>Notes</th></tr>")
        for s in so:
            stale = "" if s["valid"] else " <span class='stale'>(stale: work product changed after sign-off)</span>"
            p.append(f"<tr><td>{_e(s['reviewer'])}</td><td>{_e(s['role'])}</td><td>{_e(s['decision'])}{stale}</td>"
                     f"<td>{_e(', '.join(s['scope']))}</td><td>{_e(s['at'])}</td><td>{_e(s['notes'])}</td></tr>")
        p.append("</table>")
    else:
        p.append("<p class='stale'>Not reviewed. This memo is not tax advice until a qualified preparer signs off.</p>")
    p.append("</body></html>")
    return "\n".join(x for x in p if x)
