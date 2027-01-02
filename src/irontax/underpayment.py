"""Underpayment of estimated tax with payments on their actual dates (Form 2210 Penalty Worksheet).

Payments go first to the earliest installment still unpaid, whatever period they were meant for (IRC 6654(b)(3)
and the Form 2210 instructions, Section B); each part of an underpayment runs from its due date to the day it was
paid, or to the end of the last rate period, and is figured in each rate period it spans, rounded to cents as the
worksheet lines are. A payment made on the next day that is not a Saturday or Sunday after a due date that falls on
one counts as made on the due date.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from .errors import Abstain, ExprError
from .money import round_half_up


def _dec(value, what: str = "amount") -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ExprError(f"{what} must be a number, not {value!r}")
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ExprError(f"{what} must be a number, not {value!r}") from None
    if not d.is_finite():
        raise ExprError(f"{what} must be a finite number, not {value!r}")
    return d


def iso(text) -> date:
    try:
        return date.fromisoformat(str(text).strip())
    except ValueError:
        raise ExprError(f"expected a date as YYYY-MM-DD, got {text!r}") from None


def _deemed_due(day: date, due: list[date]) -> date:
    """A payment on the first weekday after a due date that fell on a Saturday or Sunday counts as on the due date."""
    for d in due:
        nxt = d
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
        if d < day <= nxt:
            return d
    return day


def in_column(text, column, due_dates) -> bool:
    """True when a payment dated ``text`` belongs on Form 2210 line 11 of ``column`` (0-3): paid after the previous
    due date and by this one."""
    due = [iso(d) for d in due_dates]
    day = _deemed_due(iso(text), due)
    k = int(column)
    return (k == 0 or day > due[k - 1]) and day <= due[k]


def installment_penalty(required, credits, due_dates, period_ends, rates, year_days, round_each=True) -> Decimal:
    """The Penalty Worksheet total. ``required``: the four required installments (Form 2210 line 10); ``credits``:
    (date, amount) pairs, withholding included; ``due_dates``: the four due dates; ``period_ends``: the last day of
    each rate period, the last being the day the penalty stops (April 15 of the next year); ``rates`` and
    ``year_days``: each period's rate and days in its year. ``round_each``: round each part of an underpayment (Form
    2210, one row per payment); otherwise each column's amount in each rate period is rounded once (FTB 5805 lines 11
    and 13)."""
    due = [iso(d) for d in due_dates]
    if not period_ends:
        raise Abstain("unsupported", "the rate periods for this year are not published")
    ends = [iso(d) for d in period_ends]
    starts = [due[0]] + ends[:-1]
    stop = ends[-1]

    column_period: dict = {}        # (installment, period) -> unrounded penalty, when not round_each

    def piece(amount: Decimal, frm: date, to: date) -> Decimal:
        total = Decimal(0)
        for p, (lo, hi, rate, days) in enumerate(zip(starts, ends, rates, year_days)):
            n = (min(to, stop, hi) - max(frm, lo)).days
            if n > 0:
                raw = amount * n / Decimal(days) * Decimal(rate)
                if round_each:
                    total += round_half_up(raw, 2)
                else:
                    key = (due.index(frm), p)
                    column_period[key] = column_period.get(key, Decimal(0)) + raw
        return total

    events = sorted(((_deemed_due(iso(d), due), _dec(a, "payment")) for d, a in credits if _dec(a, "payment") > 0),
                    key=lambda e: e[0])
    open_: list[list] = []          # [due date, unpaid amount], earliest first
    pool = Decimal(0)               # paid ahead of the next installment
    nxt = 0
    penalty = Decimal(0)

    def fall_due(until: date):
        nonlocal nxt, pool
        while nxt < 4 and due[nxt] <= until:
            need = Decimal(required[nxt])
            used = min(pool, need)
            pool -= used
            if need - used > 0:
                open_.append([due[nxt], need - used])
            nxt += 1

    for day, amount in events:
        fall_due(day)
        while amount > 0 and open_:
            d, owed = open_[0]
            paid = min(amount, owed)
            penalty += piece(paid, d, day)
            amount -= paid
            if paid == owed:
                open_.pop(0)
            else:
                open_[0][1] = owed - paid
        pool += amount
    fall_due(stop)
    for d, owed in open_:
        penalty += piece(owed, d, stop)
    return penalty + sum((round_half_up(v, 2) for v in column_period.values()), Decimal(0))


def _pairs(pairs) -> list[tuple]:
    if len(pairs) % 2:
        raise ExprError("dated payments come in pairs: a date, then an amount")
    out = []
    for i in range(0, len(pairs), 2):
        amt = _dec(pairs[i + 1], "dated payment amount")
        if amt > 0:
            out.append((pairs[i], amt))
    return out


def paid_in_column(column, dates, *pairs) -> Decimal:
    """Form 2210 line 11 of ``column`` (0-3): the dated payments (date, amount, date, amount, ...) made after the
    previous due date and by this one. ``dates`` is the rule parameter with the due dates."""
    return sum((Decimal(a) for d, a in _pairs(pairs) if in_column(d, column, dates["due"])), Decimal(0))


def dated_penalty(req_a, req_b, req_c, req_d, withheld_each, dates, rates, year_days, *pairs) -> Decimal:
    """The Penalty Worksheet with dated payments: the four required installments (Form 2210 line 10); withholding ``withheld_each``
    paid on each due date; ``dates``, ``rates`` and ``year_days`` are the rule parameters (due dates and period
    ends; each period's rate and year length, keyed p1-p4)."""
    if not dates.get("ends"):
        raise Abstain("unsupported", "the Penalty Worksheet rate periods for this year are not published")
    keys = ["p1", "p2", "p3", "p4"]
    credits = [(d, withheld_each) for d in dates["due"]] + _pairs(pairs)
    return installment_penalty([req_a, req_b, req_c, req_d], credits, dates["due"], dates["ends"],
                               [rates[k] for k in keys], [year_days[k] for k in keys])


def on_due(column, dates) -> str:
    """The due date of ``column`` (0-3) from the rule parameter, for a payment made on it."""
    return dates["due"][int(column)]


def ca_dated_penalty(dates, rates, req_a, req_b, req_c, req_d, wh_a, wh_b, wh_c, wh_d, *pairs) -> Decimal:
    """Form FTB 5805 Worksheet II line 14 with estimated payments on their actual dates: the required installments
    (line 1), the withholding taken as paid on each due date (line 2), and the dated payments (date, amount, ...).
    ``dates``: the due dates and the two rate periods' ends; ``rates``: the rule parameter with r1, y1, r2, y2."""
    if not dates.get("ends"):
        raise Abstain("unsupported", "the California FTB 5805 rate periods for this year are not published")
    credits = list(zip(dates["due"], [wh_a, wh_b, wh_c, wh_d])) + _pairs(pairs)
    return installment_penalty([req_a, req_b, req_c, req_d], credits, dates["due"], dates["ends"],
                               [rates["r1"], rates["r2"]], [rates["y1"], rates["y2"]], round_each=False)
