"""Benchmarks: measure IronTax against answers established outside IronTax.

Every case carries evidence for its expected values:
  {"kind": "source", "source_id": ..., "quote": ...}  the quote must appear in the stored snapshot
  {"kind": "worked", "derivation": ...}               worked by hand from cited form lines; counted
                                                      separately so the share of source-proven
                                                      expectations is always visible
The full 2024, 2025 and 2026 Tax Tables (2,062 rows x 4 statuses each) and EIC Tables are parsed straight
from the IRS booklets. The 2026 Tax Table comes from the IRS early-release draft of the 2026 Form 1040
instructions (the final release was not yet published); the 2026 EIC Table from the final Pub. 596 (2026).
"""
from __future__ import annotations

import json
import re
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from .authority import normalize
from .engine import evaluate
from .knowledge import KnowledgeBase, load_knowledge
from .money import D, to_jsonable
from .pipeline import resolve

TABLE_STATUSES = ("single", "mfj", "mfs", "hoh")
# Basic standard deductions, used only to turn a taxable income into wages: 2024 from rp-2023-34-3.15,
# 2025 from i1040gi-2025-std (Pub. L. 119-21 amounts), 2026 from rp-2025-32-4.14.
STANDARD_DEDUCTION = {2024: {"single": 14600, "mfj": 29200, "mfs": 14600, "hoh": 21900},
                      2025: {"single": 15750, "mfj": 31500, "mfs": 15750, "hoh": 23625},
                      2026: {"single": 16100, "mfj": 32200, "mfs": 16100, "hoh": 24150}}
STD_2024 = STANDARD_DEDUCTION[2024]
# Where each year's tables are printed: (source id, text that starts the table, text that ends it).
TAX_TABLES = {2024: ("irs-i1040tt-2024-raw", "", "2024 Tax Computation Worksheet"),
              2025: ("irs-i1040gi-2025-raw", "Sample Table", "2025 Tax Computation Worksheet—Line 16"),
              2026: ("irs-i1040gi-2026-draft-raw", "Sample Table", "2026 Tax Computation Worksheet—Line 16")}
EIC_TABLES = {2024: ("irs-i1040gi-2024-raw", "2024 Earned Income Credit (EIC) Table", "is $66,819 or more"),
              2025: ("irs-i1040gi-2025-raw", "2025 Earned Income Credit (EIC) Table", "is $68,675 or more"),
              2026: ("irs-p596-2026-raw", "Your credit is– Your credit is–", "is $70,244 or more")}


def parse_tax_table(text: str, start: str = "", end: str = "2024 Tax Computation Worksheet") -> dict[int, tuple[int, list[int]]]:
    """Rows of the published Tax Table: {lower: (upper, [single, mfj, mfs, hoh])}."""
    text = text[text.index(start) if start else 0:]
    text = text.split(end)[0]
    n = r"(\d{1,3}(?:,\d{3})*)"
    pat = re.compile(r"^" + r" ".join([n] * 6) + r"$")
    rows = {}
    for line in text.splitlines():
        m = pat.match(line.strip())
        if m:
            lo, hi, *taxes = [int(x.replace(",", "")) for x in m.groups()]
            if hi - lo in (5, 10, 25, 50) and lo < 100000:
                rows[lo] = (hi, taxes)
    return rows


def tax_table_benchmark(kb: KnowledgeBase, year: int = 2024) -> dict:
    """Every row of the year's Tax Table, every filing status, through the full engine."""
    source, start, end = TAX_TABLES[year]
    rows = parse_tax_table(kb.store.source_text(source), start, end)
    std = STANDARD_DEDUCTION[year]
    mismatches = []
    for lo, (hi, taxes) in sorted(rows.items()):
        ti = Decimal(lo) + Decimal(hi - lo) / 2
        for status, expected in zip(TABLE_STATUSES, taxes):
            r = evaluate(kb.registry, year, {"filing_status": status, "wages": ti + std[status]}, ["regular_tax"],
                         guards=False, trace=False)
            got = r.values.get("regular_tax")
            if got != expected:
                mismatches.append({"row": f"{lo}-{hi}", "status": status, "expected": expected, "got": to_jsonable(got)})
    total = len(rows) * len(TABLE_STATUSES)
    return {"id": f"irs-{year}-tax-table", "rows": len(rows), "points": total,
            "matched": total - len(mismatches), "mismatches": mismatches[:20], "source": source}


# California Form 540 Tax Tables (FTB booklets, stored as text): columns "1 or 3", "2 or 5" and "4".
CA_TAX_TABLES = {2024: "ftb-540-booklet-2024-raw", 2025: "ftb-540-booklet-2025-raw"}
CA_TABLE_STATUSES = ("single", "mfj", "hoh")
# California standard deductions, used only to turn a taxable income into wages (ftb-540-2024, ftb-540-2025).
CA_STANDARD_DEDUCTION = {2024: {"single": 5540, "mfj": 11080, "hoh": 11080},
                         2025: {"single": 5706, "mfj": 11412, "hoh": 11412}}


def parse_ca_tax_table(text: str, year: int) -> dict[int, tuple[int, list[int]]]:
    """Rows of the FTB's published Tax Table: {lower: (upper, [1 or 3, 2 or 5, 4])}."""
    begin = text.index("To Find Your Tax", text.index(f"{year} California Tax Table", 5000))
    text = text[begin:text.index("Use only if your taxable income on Form 540", begin)]
    n = r"\$?(\d{1,3}(?:,\d{3})*)"
    pat = re.compile(r"^" + r" ".join([n] * 5) + r"$")
    rows = {}
    for line in text.splitlines():
        m = pat.match(line.strip())
        if m:
            lo, hi, *taxes = [int(x.replace(",", "")) for x in m.groups()]
            if hi - lo in (49, 99) and lo < 100000:
                rows[lo] = (hi, taxes)
    return rows


def ca_tax_table_benchmark(kb: KnowledgeBase, year: int) -> dict:
    """Every row of the year's California Tax Table, each column, through the engine (Form 540 line 31)."""
    source = CA_TAX_TABLES[year]
    rows = parse_ca_tax_table(kb.store.source_text(source), year)
    std = CA_STANDARD_DEDUCTION[year]
    mismatches = []
    for lo, (hi, taxes) in sorted(rows.items()):
        ti = Decimal(lo) + Decimal(hi - lo) / 2
        for status, expected in zip(CA_TABLE_STATUSES, taxes):
            facts = {"filing_status": status, "wages": ti + std[status], "ca_other_subtractions": 0,
                     "ca_line16_additions": 0}
            got = evaluate(kb.registry, year, facts, ["ca_line31"], guards=False, trace=False).values.get("ca_line31")
            if got != expected:
                mismatches.append({"row": f"{lo}-{hi}", "status": status, "expected": expected, "got": to_jsonable(got)})
    total = len(rows) * len(CA_TABLE_STATUSES)
    return {"id": f"ftb-{year}-tax-table", "rows": len(rows), "points": total,
            "matched": total - len(mismatches), "mismatches": mismatches[:20], "source": source}


EIC_COLUMNS = [("single", 0), ("single", 1), ("single", 2), ("single", 3), ("mfj", 0), ("mfj", 1), ("mfj", 2), ("mfj", 3)]
EIC_ELIGIBLE = {"eic_valid_ssn": True, "eic_qualifying_child_of_another": False,
                "eic_age_25_to_64": True, "eic_main_home_us": True}


def parse_eic_table(text: str, start: str = "2024 Earned Income Credit (EIC) Table",
                    last: str = "is $66,819 or more") -> tuple[dict[int, tuple[int, list]], dict[tuple[int, int], tuple[int, int]]]:
    """Rows of the published EIC Table and its footnotes.

    rows: {lower: (upper, [8 cells])}, columns as in EIC_COLUMNS; a cell is an int or "*"/"**".
    notes: {(lower, children): (upper, credit)} for the shortened last rows the footnotes describe.
    """
    begin = text.index(start)
    end = text.index("you can’t take", text.index(last, begin)) + 20
    text = text[begin:end]
    n = r"(\d{1,3}(?:,\d{3})*)"
    cell = r"(\d{1,3}(?:,\d{3})*|\*\*?)"
    group = re.compile(n + r"\s+" + n + r"\s+" + r"\s+".join([cell] * 8) + r"(?=\s|$)")
    rows: dict[int, tuple[int, list]] = {}
    for line in text.splitlines():
        for m in group.finditer(line):
            lo, hi = (int(x.replace(",", "")) for x in m.groups()[:2])
            if not ((lo == 1 and hi == 50) or (hi - lo == 50 and lo % 50 == 0)):
                continue
            cells = [c if c.startswith("*") else int(c.replace(",", "")) for c in m.groups()[2:]]
            rows[lo] = (hi, cells)
    kids = {"no": 0, "one": 1, "two": 2, "three": 3}
    note = re.compile(r"at least \$([\d,]+) but less than \$([\d,]+), and you have (no|one|two|three) qualifying "
                      r"child(?:ren)? who ha(?:ve|s) (?:a )?valid SSNs?, your credit is \$(\d+)\.")
    notes = {}
    for m in note.finditer(normalize(text)):
        a, b, k, c = m.groups()
        notes[(int(a.replace(",", "")), kids[k])] = (int(b.replace(",", "")), int(c))
    return rows, notes


def eic_table_benchmark(kb: KnowledgeBase, year: int = 2024) -> dict:
    """Every cell of the year's EIC Table (single and joint columns, 0-3 children) through the full engine.

    Each row is checked at its lower bound; a starred cell is checked against its footnote at the
    row's lower bound and just below the completed phaseout amount, and for no credit at that amount."""
    source, start, last = EIC_TABLES[year]
    rows, notes = parse_eic_table(kb.store.source_text(source), start, last)

    def credit(status: str, kids: int, amount: Decimal):
        facts = {"filing_status": status, "wages": amount, "eic_qualifying_children": kids, **EIC_ELIGIBLE}
        return evaluate(kb.registry, year, facts, ["earned_income_credit"],
                        guards=False, trace=False).values.get("earned_income_credit")

    points, mismatches = 0, []
    for lo, (hi, cells) in sorted(rows.items()):
        for (status, kids), want in zip(EIC_COLUMNS, cells):
            checks = [(Decimal(lo), want)]
            if isinstance(want, str):
                if (lo, kids) not in notes:
                    mismatches.append({"row": f"{lo}-{hi}", "column": f"{status}/{kids}", "problem": "starred cell without a footnote"})
                    continue
                upper, c = notes[(lo, kids)]
                checks = [(Decimal(lo), c), (Decimal(upper) - Decimal("0.01"), c), (Decimal(upper), 0)]
            for amount, expected in checks:
                points += 1
                got = credit(status, kids, amount)
                if got != expected:
                    mismatches.append({"row": f"{lo}-{hi}", "column": f"{status}/{kids}", "amount": to_jsonable(amount),
                                       "expected": expected, "got": to_jsonable(got)})
    return {"id": f"irs-{year}-eic-table", "rows": len(rows), "footnotes": len(notes), "points": points,
            "matched": points - len(mismatches), "mismatches": mismatches[:20], "source": source}


# ---------------------------------------------------------------------------- cases
def load_cases(cases_dir: Path) -> list[dict]:
    cases = []
    for path in sorted(cases_dir.glob("*.json")):
        for c in json.loads(path.read_text(encoding="utf-8")).get("cases", []):
            c["_file"] = path.name
            cases.append(c)
    return cases


def check_evidence(case: dict, kb: KnowledgeBase) -> tuple[str, str]:
    """Return (kind, problem). kind is 'source' or 'worked'; problem is '' when the evidence holds."""
    ev = case.get("evidence") or {}
    kind = ev.get("kind")
    if kind == "source":
        sid = ev.get("source_id")
        if sid not in kb.store.sources:
            return "source", f"unknown source {sid!r}"
        quotes = ev["quote"] if isinstance(ev.get("quote"), list) else [ev.get("quote", "")]
        text = kb.store.normalized_source_text(sid)
        for q in quotes:
            if not q or normalize(q) not in text:
                return "source", f"quote not found in {sid}: {q!r}"
        return "source", ""
    if kind == "worked":
        return ("worked", "") if ev.get("derivation") else ("worked", "worked evidence needs a derivation")
    return "none", "case has no evidence for its expected values"


def _run_multiyear(case: dict, kb: KnowledgeBase) -> dict:
    """A multiyear case: expect.years maps each tax year to its expected values."""
    from . import multiyear
    result = multiyear.simulate_years({"years": case["years"]}, kb)
    exp = case.get("expect", {})
    tol = D(exp.get("tolerance", 0))
    by_year = {str(y["tax_year"]): y["work_product"] for y in result["years"]}
    checks: list[dict] = []
    for year, wanted in exp.get("years", {}).items():
        wp = by_year.get(year)
        concl = {c.name: c for c in wp.conclusions} if wp else {}
        for name, want in wanted.get("values", {}).items():
            c = concl.get(name)
            got = c.value if c else (wp.calculation["values"].get(name) if wp else None)
            ok = got is not None and abs(D(got) - D(want)) <= tol
            certified = c is not None and c.classification in ("established", "conditional")
            checks.append({"type": "value", "name": f"{year}:{name}", "expected": want, "got": to_jsonable(got),
                           "ok": ok, "certified": certified, "false_certification": bool(certified and not ok)})
    wps = list(by_year.values())
    return {"id": case["id"], "category": case.get("category", ""), "ok": bool(checks) and all(c["ok"] for c in checks),
            "checks": checks, "unexpected_abstentions": [], "validation": [v for wp in wps for v in wp.validation],
            "authorities": sorted({a["id"] for wp in wps for a in wp.authorities}), "inference_calls": 0,
            "conclusions": sum(len(wp.conclusions) for wp in wps)}


def _run_flowthrough(case: dict, kb: KnowledgeBase) -> dict:
    """A partnership or S corporation case with owners: expect.values are the entity's, and expect.owners gives
    each owner's expected values by name."""
    from . import flowthrough
    result = flowthrough.simulate({k: v for k, v in case.items() if k not in ("expect", "evidence", "category", "_file")}, kb)
    exp = case.get("expect", {})
    tol = D(exp.get("tolerance", 0))
    checks: list[dict] = []

    def check(prefix: str, wp, wanted: dict) -> None:
        concl = {c.name: c for c in wp.conclusions}
        for name, want in wanted.items():
            c = concl.get(name)
            got = c.value if c else wp.calculation["values"].get(name)
            ok = got is not None and abs(D(got) - D(want)) <= tol
            certified = c is not None and c.classification in ("established", "conditional")
            checks.append({"type": "value", "name": prefix + name, "expected": want, "got": to_jsonable(got), "ok": ok,
                           "certified": certified, "false_certification": bool(certified and not ok)})
    check("", result["entity"], exp.get("values", {}))
    owners = {o["name"]: o for o in result["owners"]}
    for name, wanted in exp.get("owners", {}).items():
        if name not in owners:
            checks.append({"type": "value", "name": f"{name}:", "expected": "an owner work product", "got": None,
                           "ok": False, "certified": False, "false_certification": False})
            continue
        if owners[name]["work_product"] is None:
            for value in wanted.get("values", {}):
                checks.append({"type": "value", "name": f"{name}:{value}", "expected": wanted["values"][value],
                               "got": None, "ok": False, "certified": False, "false_certification": False})
        else:
            check(f"{name}:", owners[name]["work_product"], wanted.get("values", {}))
        for box, want in wanted.get("k1", {}).items():
            got = owners[name]["k1"].get(box)
            checks.append({"type": "value", "name": f"{name}:k1.{box}", "expected": want, "got": to_jsonable(got),
                           "ok": got is not None and abs(D(got) - D(want)) <= tol, "certified": False,
                           "false_certification": False})
    wps = [result["entity"]] + [o["work_product"] for o in result["owners"] if o["work_product"]]
    return {"id": case["id"], "category": case.get("category", ""), "ok": bool(checks) and all(c["ok"] for c in checks),
            "checks": checks, "unexpected_abstentions": [k for wp in wps for k in wp.calculation["abstained"]
                                                         if k in exp.get("values", {})],
            "authorities": sorted({a["id"] for wp in wps for a in wp.authorities}), "validation": result["entity"].validation,
            "inference_calls": 0, "conclusions": sum(len(wp.conclusions) for wp in wps)}


def _run_payroll(case: dict, kb: KnowledgeBase) -> dict:
    """A payroll case (irontax.payroll): expect.returns gives each return's expected values by key ("941-Q1" to
    "941-Q4", "944", "940", or "1040" for a household employer's Form 1040), and expect.w2 (by employee), expect.w3,
    expect.reconciliation and expect.schedule_h_facts the figured amounts."""
    from . import payroll
    result = payroll.figure({k: v for k, v in case.items() if k not in ("expect", "evidence", "category", "_file")}, kb)
    exp = case.get("expect", {})
    tol = D(exp.get("tolerance", 0))
    checks: list[dict] = []
    if result["kind"] == "household":
        wps = {"1040": result["work_product"]} if result["work_product"] is not None else {}
    else:
        wps = {("941-Q" + r["form"][-1] if r["form"].startswith("Form 941") else "944"): r["work_product"]
               for r in result["returns"]}
        if result["form_940"]["work_product"] is not None:
            wps["940"] = result["form_940"]["work_product"]

    def amount(name: str, got, want) -> None:
        checks.append({"type": "value", "name": name, "expected": want, "got": to_jsonable(got),
                       "ok": got is not None and abs(D(got) - D(want)) <= tol, "certified": False,
                       "false_certification": False})
    for key, wanted in exp.get("returns", {}).items():
        wp = wps.get(key)
        for name, want in wanted.get("values", {}).items():
            c = {x.name: x for x in wp.conclusions}.get(name) if wp else None
            got = c.value if c else (wp.calculation["values"].get(name) if wp else None)
            ok = got is not None and abs(D(got) - D(want)) <= tol
            certified = c is not None and c.classification in ("established", "conditional")
            checks.append({"type": "value", "name": f"{key}:{name}", "expected": want, "got": to_jsonable(got),
                           "ok": ok, "certified": certified, "false_certification": bool(certified and not ok)})
    w2s = {w["name"]: w for w in result.get("w2s", [])}
    for name, boxes in exp.get("w2", {}).items():
        for box, want in boxes.items():
            amount(f"W-2 {name}:{box}", (w2s.get(name) or {}).get(box), want)
    for box, want in exp.get("w3", {}).items():
        amount(f"W-3:{box}", result.get("w3_figured", {}).get(box), want)
    for name, want in exp.get("reconciliation", {}).items():
        amount(f"reconciliation:{name}", result.get("reconciliation", {}).get(name), want)
    for name, want in exp.get("schedule_h_facts", {}).items():
        amount(f"schedule_h:{name}", result.get("schedule_h_facts", {}).get(name, 0), want)
    every = list(wps.values())
    return {"id": case["id"], "category": case.get("category", ""), "ok": bool(checks) and all(c["ok"] for c in checks),
            "checks": checks, "unexpected_abstentions": [k for wp in every for k in wp.calculation["abstained"]
                                                         if any(k in w.get("values", {}) for w in exp.get("returns", {}).values())],
            "authorities": sorted({a["id"] for wp in every for a in wp.authorities}),
            "validation": [v for wp in every for v in wp.validation], "inference_calls": 0,
            "conclusions": sum(len(wp.conclusions) for wp in every)}


def _exact(want) -> bool:
    """True/false and non-numeric text expected values are compared exactly (numbers, also as strings, by amount)."""
    if isinstance(want, bool):
        return True
    if isinstance(want, str):
        try:
            D(want)
        except Exception:
            return True
    return False


def run_case(case: dict, kb: KnowledgeBase) -> dict:
    if case.get("owners"):
        return _run_flowthrough(case, kb)
    if case.get("employees"):
        return _run_payroll(case, kb)
    if case.get("years"):
        return _run_multiyear(case, kb)
    exp = case.get("expect", {})
    wp = resolve({"tax_year": case["tax_year"], "facts": case.get("facts", {}), "question": case.get("question", ""),
                  "id": case["id"], **{k: case[k] for k in (
                      "transactions", "students", "assets", "depreciation", "property_sales", "installment_sales",
                      "like_kind_exchanges", "partnership_k1s", "s_corporation_k1s", "estate_trust_k1s", "return",
                      "distributions", "debt_financed_stock", "gifts", "spouse_gifts", "split_gifts",
                      "gst_exemption_used", "prior_periods", "lifetime_gifts", "schedule_r1", "positions",
                      "client_decisions", "jurisdiction", "unrelated_trades", "pfics", "cfcs", "vehicles",
                      "weight_increases", "credits", "automobiles", "chemicals", "imported_substances", "odcs",
                      "odc_products", "odc_floor_stocks", "fuel_claims", "form_8849_schedule",
                      "filed_electronically", "casualties", "rentals", "form_8814_children"
                  ) if k in case}}, kb)
    concl = {c.name: c for c in wp.conclusions}
    calc = wp.calculation
    values = {**calc["values"]}
    tol = D(exp.get("tolerance", 0))
    checks: list[dict] = []
    for name, want in exp.get("values", {}).items():
        c = concl.get(name)
        got = c.value if c else None
        if got is None and name in values:
            got = values[name] if _exact(want) else D(values[name])
        computed = wp.facts["provided"].get(name)
        if got is None and computed and computed.get("source") == "computed":  # e.g. Schedule C profit from assets
            got = D(computed["value"])
        if _exact(want):   # a filing requirement or the form to file: compared exactly
            ok = got is not None and type(got) is type(want) and got == want
        else:
            ok = got is not None and not isinstance(got, (bool, str)) and abs(D(got) - D(want)) <= tol
        certified = c is not None and c.classification in ("established", "conditional")
        checks.append({"type": "value", "name": name, "expected": want, "got": to_jsonable(got), "ok": ok,
                       "certified": certified, "false_certification": bool(certified and not ok)})
    for name in exp.get("abstain", []):
        checks.append({"type": "abstain", "name": name, "ok": name in calc["abstained"]})
    if "missing" in exp:
        checks.append({"type": "missing", "expected": sorted(exp["missing"]), "got": calc["missing_facts"],
                       "ok": sorted(exp["missing"]) == calc["missing_facts"]})
    found_issues = {i["id"] for i in wp.issues}
    for iid in exp.get("issues", []):
        checks.append({"type": "issue", "name": iid, "ok": iid in found_issues})
    if "classification_at_most" in exp:  # e.g. a case with gaps must not come out "established"
        order = ["established", "conditional", "uncertain", "unsupported"]
        checks.append({"type": "classification", "expected_at_least": exp["classification_at_most"],
                       "got": wp.classification,
                       "ok": order.index(wp.classification) >= order.index(exp["classification_at_most"])})
    unexpected_abstain = [k for k in calc["abstained"] if k in exp.get("values", {})]
    return {"id": case["id"], "category": case.get("category", ""), "ok": bool(checks) and all(c["ok"] for c in checks),
            "checks": checks, "unexpected_abstentions": unexpected_abstain,
            "authorities": [a["id"] for a in wp.authorities], "validation": wp.validation,
            "inference_calls": wp.inference.get("calls", 0), "conclusions": len(wp.conclusions)}


def run(cases_dir: Path, kb: KnowledgeBase | None = None, include_tax_table: bool = True,
        *, allow_empty: bool = False) -> dict:
    kb = kb or load_knowledge()
    t0 = time.perf_counter()
    if not allow_empty and not cases_dir.exists():
        raise ValueError(f"benchmark cases directory does not exist: {cases_dir}")
    cases = load_cases(cases_dir)
    if not allow_empty and not cases:
        raise ValueError(f"no benchmark cases found in {cases_dir}")
    evidence = {"source": 0, "worked": 0, "invalid": []}
    results = []
    for case in cases:
        kind, problem = check_evidence(case, kb)
        if problem:
            evidence["invalid"].append({"id": case["id"], "problem": problem})
            continue
        evidence[kind] += 1
        results.append(run_case(case, kb))

    def rate(num, den):
        return round(num / den, 4) if den else None

    vals = [c for r in results for c in r["checks"] if c["type"] == "value"]
    abst = [c for r in results for c in r["checks"] if c["type"] == "abstain"]
    issues = [c for r in results for c in r["checks"] if c["type"] == "issue"]
    certified = [c for c in vals if c["certified"]]
    cited = {a for r in results for a in r["authorities"]}
    problems = kb.store.verify()
    bad_citations = {a for a in cited if a not in kb.store.authorities or any(a in p for p in problems)}
    unverified = {a for a in cited if a in kb.store.authorities and not kb.store.get(a).verified}
    year_checks = [v for r in results for v in r["validation"] if v["check"].startswith("rule ")]
    metrics = {
        "cases_run": len(results),
        "cases_passed": sum(1 for r in results if r["ok"]),
        "calculation_accuracy": rate(sum(c["ok"] for c in vals), len(vals)),
        "appropriate_abstention_rate": rate(sum(c["ok"] for c in abst), len(abst)),
        "unexpected_abstentions": sum(len(r["unexpected_abstentions"]) for r in results),
        "false_certification_rate": rate(sum(c["false_certification"] for c in vals), len(certified)),
        "issue_identification_completeness": rate(sum(c["ok"] for c in issues), len(issues)),
        "citation_validity": rate(len(cited) - len(bad_citations), len(cited)),
        "unverified_citation_share": rate(len(unverified), len(cited)),
        "tax_year_applicability": rate(sum(v["ok"] for v in year_checks), len(year_checks)),
        "deterministic_execution_coverage": 1.0 if results else None,
        "inference_calls": sum(r["inference_calls"] for r in results),
        "transaction_dependency_correctness": "not measured (planner benchmarks pending, TODO 8.6)",
        "evidence": {"source_proven_cases": evidence["source"], "hand_worked_cases": evidence["worked"],
                     "invalid_cases": evidence["invalid"]},
    }
    out = {"metrics": metrics, "cases": results}
    if include_tax_table:
        out["tax_table"] = tax_table_benchmark(kb, 2024)
        metrics["tax_table_accuracy"] = rate(out["tax_table"]["matched"], out["tax_table"]["points"])
        out["eic_table"] = eic_table_benchmark(kb, 2024)
        metrics["eic_table_accuracy"] = rate(out["eic_table"]["matched"], out["eic_table"]["points"])
        for year in (2025, 2026):
            for name, bench in (("tax_table", tax_table_benchmark), ("eic_table", eic_table_benchmark)):
                key = f"{name}_{year}"
                out[key] = bench(kb, year)
                metrics[f"{key}_accuracy"] = rate(out[key]["matched"], out[key]["points"])
        for year in CA_TAX_TABLES:
            key = f"ca_tax_table_{year}"
            out[key] = ca_tax_table_benchmark(kb, year)
            metrics[f"{key}_accuracy"] = rate(out[key]["matched"], out[key]["points"])
    metrics["seconds"] = round(time.perf_counter() - t0, 2)
    return out
