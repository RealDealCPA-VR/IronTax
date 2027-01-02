"""Form 8863 Part III from a list of students: which credit each student gets, and Part I line 1 / Part II line 10.

A student is a dict:

    name                        the student (line 20)
    qualified_expenses          adjusted qualified education expenses for the year (lines 27 and 31)
    credit                      "american_opportunity", "lifetime_learning", or omitted: the American opportunity
                                credit when the student qualifies for it (lines 23-26), otherwise the lifetime
                                learning credit. Per student the American opportunity credit is never smaller.
    aotc_claimed_4_prior_years  line 23: the American opportunity credit was claimed for 4 prior tax years
    half_time_degree_program    line 24: enrolled at least half-time in a degree or credential program
    completed_first_4_years     line 25: completed the first 4 years of postsecondary education before the year
    felony_drug_conviction      line 26: convicted of a felony drug offense before the end of the year
    valid_ssn                   from 2026: the student has an SSN valid for employment issued by the return's due
                                date (needed when the student is your dependent; i8863-2026). A student without one
                                is left out.

Lines 23-26 are needed only when the American opportunity credit is considered. American opportunity credit
(lines 27-30): the expenses up to $4,000; the first $2,000 in full and 25% of the rest. Lifetime learning credit
(line 31): the expenses, totaled on line 10 (the $10,000 limit and 20% are applied on the return, in
fed.ind.form_8863). A student gets one credit or the other, never both (Form 8863, caution before line 27).
"""
from __future__ import annotations
from decimal import Decimal

from .money import D

AOTC, LLC = "american_opportunity", "lifetime_learning"
FIRST_SSN_YEAR = 2026          # identification requirement (i8863-2026, draft)
SUPPORTED_YEARS = (2024, 2026)
STUDENT_KEYS = {"name", "qualified_expenses", "credit", "aotc_claimed_4_prior_years", "half_time_degree_program",
                "completed_first_4_years", "felony_drug_conviction", "valid_ssn"}
AOTC_QUESTIONS = (("aotc_claimed_4_prior_years", True), ("half_time_degree_program", False),
                  ("completed_first_4_years", True), ("felony_drug_conviction", True))   # (field, answer that stops)


def authorities(tax_year: int) -> list[str]:
    if not SUPPORTED_YEARS[0] <= tax_year <= SUPPORTED_YEARS[1]:
        raise ValueError(f"Form 8863 is supported for {SUPPORTED_YEARS[0]}-{SUPPORTED_YEARS[1]}, not {tax_year}")
    return [f"f8863-{tax_year}", f"i8863-{tax_year}"]


def _money(v, what: str) -> Decimal:
    try:
        d = D(v)
    except ValueError as e:
        msg = str(e)
        if "non-finite" in msg:
            raise ValueError(f"{what}: {v!r} is not a finite amount") from None
        if "out of supported range" in msg:
            raise ValueError(f"{what}: {e}") from None
        raise ValueError(f"{what}: {v!r} is not an amount") from None
    if d < 0:
        raise ValueError(f"{what}: {v!r} is negative")
    return d


def _bool(s: dict, key: str, where: str) -> bool:
    if key not in s:
        raise ValueError(f"{where}: state {key} (true or false)")
    if not isinstance(s[key], bool):
        raise ValueError(f"{where}: {key} must be true or false")
    return s[key]


def aotc_amount(expenses: Decimal) -> Decimal:
    """Lines 27-30."""
    line27 = min(expenses, Decimal(4000))
    line28 = max(Decimal(0), line27 - 2000)
    return line27 if line28 == 0 else Decimal(2000) + line28 * Decimal("0.25")


def prepare(students: list[dict], tax_year: int) -> dict:
    """One Part III row per student, and the facts aotc_line1 (sum of line 30) and llc_line10 (sum of line 31)."""
    if not isinstance(students, list):
        raise ValueError("students must be a list of student objects")
    auths = authorities(tax_year)
    rows = []
    line1 = line10 = Decimal(0)
    for i, s in enumerate(students, 1):
        if not isinstance(s, dict):
            raise ValueError(f"student {i}: must be an object")
        where = f"student {i} ({s.get('name', '')})"
        unknown = set(s) - STUDENT_KEYS
        if unknown:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}; valid keys: {sorted(STUDENT_KEYS)}")
        expenses = _money(s.get("qualified_expenses"), f"{where}: qualified_expenses")
        if tax_year >= FIRST_SSN_YEAR and not _bool(s, "valid_ssn", where):
            rows.append({"name": s.get("name", ""), "credit": None, "expenses": expenses, "line30": Decimal(0),
                         "line31": Decimal(0), "note": "no valid SSN: no education credit for this student"})
            continue
        wanted = s.get("credit")
        if wanted not in (None, AOTC, LLC):
            raise ValueError(f"{where}: credit {wanted!r}: use {AOTC!r} or {LLC!r}")
        if wanted == LLC:
            credit, note = LLC, "lifetime learning credit chosen"
        else:
            stop = next((k for k, bad in AOTC_QUESTIONS if _bool(s, k, where) == bad), None)
            if stop is None:
                credit, note = AOTC, "qualifies for the American opportunity credit (lines 23-26)"
            elif wanted == AOTC:
                raise ValueError(f"{where}: the American opportunity credit was asked for, but {stop} rules it out")
            else:
                credit, note = LLC, f"not eligible for the American opportunity credit ({stop}); lifetime learning credit"
        l30 = aotc_amount(expenses) if credit == AOTC else Decimal(0)
        l31 = expenses if credit == LLC else Decimal(0)
        line1 += l30
        line10 += l31
        rows.append({"name": s.get("name", ""), "credit": credit, "expenses": expenses, "line30": l30, "line31": l31,
                     "note": note})
    return {"rows": rows, "facts": {"aotc_line1": line1, "llc_line10": line10}, "authorities": auths}
