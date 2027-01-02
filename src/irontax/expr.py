"""Safe expression language for rule steps.

Expressions use a small subset of Python syntax, parsed with ``ast`` and compiled once into
closures. There is no ``eval``. Allowed:

* arithmetic ``+ - * /``, unary ``-``, comparisons (incl. chained), ``in`` / ``not in``
* ``and`` / ``or`` / ``not``, conditional ``a if test else b``
* names, number/string/bool literals, lists/tuples of literals, subscripts ``table[key]``
* calls to the whitelisted functions in ``FUNCTIONS``
* ``supplied(a, b, ...)``: true when the caller stated any of the named facts. Its arguments are
  bare input names and are not evaluated; the resolver answers the query ``SUPPLIED + "a,b"``.
  Used where stating a fact selects a computation (Schedule A line items instead of a total).

Numbers are Decimal: a literal ``0.9235`` becomes ``Decimal('0.9235')`` from its source text.

Evaluation is lazy where Python's is (``and``/``or``/conditional), so a fact is only demanded if
the taxpayer's situation needs it. Elsewhere every operand is evaluated even if one is missing,
so a single run reports all missing facts in an arithmetic expression at once.
"""
from __future__ import annotations

import ast
import operator
from decimal import Decimal, DivisionByZero, InvalidOperation
from typing import Any, Callable

from .errors import Abstain, ExprError, Missing
from .money import ZERO, D, ceil_to_multiple, floor_to_multiple, round_half_up
from .underpayment import ca_dated_penalty, dated_penalty, on_due, paid_in_column

Resolver = Callable[[str], Any]
SUPPLIED = "supplied:"
Closure = Callable[[Resolver], Any]
MAX_AST_DEPTH = 64
MAX_AST_NODES = 2000


# ----------------------------------------------------------------- whitelisted functions
def _num(x: Any, fn: str) -> Decimal:
    if isinstance(x, bool) or not isinstance(x, Decimal):
        raise ExprError(f"{fn}() expects a number, got {x!r}")
    if not x.is_finite():
        raise ExprError(f"{fn}() expects a finite number, got {x!r}")
    return x


def bracket_tax(amount: Decimal, schedule: list[dict]) -> Decimal:
    """Tax on ``amount`` from a rate schedule [{"over": threshold, "rate": r}, ...] (ascending)."""
    amount = _num(amount, "bracket_tax")
    if amount <= 0:
        return ZERO
    tax = ZERO
    for i, row in enumerate(schedule):
        lower = row["over"]
        upper = schedule[i + 1]["over"] if i + 1 < len(schedule) else None
        if amount <= lower:
            break
        top = amount if upper is None else min(amount, upper)
        tax += (top - lower) * row["rate"]
    return tax


def tax_table(amount: Decimal, schedule: list[dict]) -> Decimal:
    """Form 1040 Tax Table amount for taxable income under $100,000.

    Each table row is taxed at its midpoint and rounded half up to whole dollars. Rows are
    $0-5, $5-15, $15-25, then $25 wide to $3,000, then $50 wide to $100,000. This method is
    verified against rows read from the published table (see benchmarks/), not assumed.
    """
    amount = _num(amount, "tax_table")
    if amount >= 100000:
        raise ExprError("tax_table() applies only to taxable income under $100,000")
    if amount < 5:
        return ZERO
    if amount < 15:
        mid = Decimal(10)
    elif amount < 25:
        mid = Decimal(20)
    elif amount < 3000:
        mid = (amount // 25) * 25 + Decimal("12.5")
    else:
        mid = (amount // 50) * 50 + 25
    return round_half_up(bracket_tax(mid, schedule))


def _row_for(amount: Decimal, rows: list[dict]) -> dict:
    """Last row whose lower bound the amount reaches (rows ascending by "over")."""
    chosen = rows[0]
    for row in rows[1:]:
        if amount > row["over"]:
            chosen = row
    return chosen


def worksheet_tax(amount: Decimal, rows: list[dict]) -> Decimal:
    """Tax Computation Worksheet method: amount x rate - subtraction amount."""
    amount = _num(amount, "worksheet_tax")
    row = _row_for(amount, rows)
    return amount * row["rate"] - row["subtract"]


def base_tax(amount: Decimal, rows: list[dict]) -> Decimal:
    """Rate-table method as printed: base amount + rate x (amount - lower bound)."""
    amount = _num(amount, "base_tax")
    if amount <= 0:
        return ZERO
    row = _row_for(amount, rows)
    return row["base"] + row["rate"] * (amount - row["over"])


def ca_tax(amount: Decimal, rows: list[dict]) -> Decimal:
    """California Form 540 line 31 tax: the Tax Table at $100,000 or less, the Tax Rate Schedule above it.

    The Tax Table rows are $100 wide ($1-$50 first, $99,951-$100,000 last, $50 wide). Each row is the schedule
    tax at its centre (the multiple of $100 it contains, or $99,975 for the last row), rounded to whole dollars:
    the bench checks this against every published row (irontax.bench.ca_tax_table_benchmark). Above $100,000 the
    schedule amount is rounded to cents. ``rows`` are the printed schedule rows (over, rate, base).
    """
    amount = _num(amount, "ca_tax")
    if amount <= 50:
        return ZERO
    if amount > 100000:
        return round_half_up(base_tax(amount, rows), 2)
    point = Decimal(99975) if amount > 99950 else ceil_to_multiple(amount - 50, Decimal(100))
    return round_half_up(round_half_up(base_tax(point, rows), 2), 0)


def ca_eitc_table(amount: Decimal, column: list) -> Decimal:
    """California EITC Table credit (FTB 3514 booklet): $50 rows from $1, one column per number of children.

    ``column`` holds the printed credits row by row; past the last row there is no credit.
    """
    amount = _num(amount, "ca_eitc_table")
    if amount < 1:
        return ZERO
    index = int(ceil_to_multiple(amount, Decimal(50)) / 50) - 1
    return Decimal(str(column[index])) if index < len(column) else ZERO


def eic_table(amount: Decimal, rates: dict, amounts: dict, limits: dict) -> Decimal:
    """Earned Income Credit Table amount for one column (filing status x number of children).

    The table is read in $50 rows starting at $1; each row is valued at its midpoint and rounded
    half up. Three exceptions, all read from the printed 2024 table and its footnotes (the 2025 table
    follows the same pattern):
      * a row with the earned income amount or the threshold phaseout amount strictly inside it
        shows the maximum credit (e.g. $12,350-$12,400 and $22,700-$22,750 for one child);
      * the last row stops at the completed phaseout amount and is valued at the midpoint of that
        shorter row; at or above the completed phaseout amount there is no credit;
      * the phaseout starts from the published (rounded) maximum credit.
    Checked against every printed cell of the 2024 and 2025 tables (benchmarks/).
    """
    amount = _num(amount, "eic_table")
    completed = Decimal(limits["completed"])
    if amount < 1 or amount >= completed:
        return ZERO
    lo = (amount // 50) * 50
    hi = min(lo + 50, completed)
    mid = (lo + hi) / 2
    maximum = Decimal(amounts["maximum_credit"])
    if any(lo < Decimal(k) < hi for k in (amounts["earned_income_amount"], limits["threshold"])):
        return maximum
    phase_in = maximum if mid >= amounts["earned_income_amount"] else min(Decimal(rates["credit"]) * mid, maximum)
    credit = phase_in - Decimal(rates["phaseout"]) * max(ZERO, mid - Decimal(limits["threshold"]))
    return max(ZERO, round_half_up(credit))


def every(*tests) -> bool:
    """True when every test holds. Unlike ``and``, all tests are evaluated first, so every missing
    fact is reported in one round of questions instead of one at a time."""
    return all(_truth(t) for t in tests)


def unsupported(message: str):
    """Stop: this branch of the law is not implemented. The engine abstains instead of guessing."""
    raise Abstain("unsupported", str(message))


def _min(*xs):
    if not xs:
        raise ExprError("min() expects at least one argument")
    return min(_num(x, "min") for x in xs)


def _max(*xs):
    if not xs:
        raise ExprError("max() expects at least one argument")
    return max(_num(x, "max") for x in xs)


FUNCTIONS: dict[str, Callable[..., Any]] = {
    "min": _min,
    "max": _max,
    "abs": lambda x: abs(_num(x, "abs")),
    "round_dollar": lambda x: round_half_up(_num(x, "round_dollar"), 0),
    "round_cents": lambda x: round_half_up(_num(x, "round_cents"), 2),
    "round_to": lambda x, places: round_half_up(_num(x, "round_to"), int(_num(places, "round_to"))),
    "ceil_to": lambda x, m: ceil_to_multiple(_num(x, "ceil_to"), _num(m, "ceil_to")),
    "floor_to": lambda x, m: floor_to_multiple(_num(x, "floor_to"), _num(m, "floor_to")),
    "bracket_tax": bracket_tax,
    "tax_table": tax_table,
    "worksheet_tax": worksheet_tax,
    "base_tax": base_tax,
    "ca_tax": ca_tax,
    "ca_eitc_table": ca_eitc_table,
    "eic_table": eic_table,
    "every": every,
    "paid_in_column": paid_in_column,
    "dated_penalty": dated_penalty,
    "on_due": on_due,
    "ca_dated_penalty": ca_dated_penalty,
    "unsupported": unsupported,
}

_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_CMPOPS = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
}


class Compiled:
    """A compiled expression: ``source``, the free ``names`` it reads, and ``evaluate(resolve)``."""

    def __init__(self, source: str, fn: Closure, names: frozenset[str]):
        self.source = source
        self._fn = fn
        self.names = names

    def evaluate(self, resolve: Resolver) -> Any:
        return self._fn(resolve)

    def __repr__(self) -> str:
        return f"Compiled({self.source!r})"


def compile_expr(source: str) -> Compiled:
    if not isinstance(source, str) or not source.strip():
        raise ExprError("expression must be a non-empty string")
    src = source.strip()
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError as exc:
        raise ExprError(f"syntax error in {source!r}: {exc.msg}") from None
    except RecursionError:
        raise ExprError(f"expression exceeds maximum nesting depth ({MAX_AST_DEPTH})") from None
    names: set[str] = set()
    counter = [0]
    fn = _compile(tree.body, src, names, 1, counter)
    return Compiled(src, fn, frozenset(names))


def _all(closures: list[Closure], resolve: Resolver) -> list[Any]:
    """Evaluate every closure; if any are missing facts, raise one Missing with all of them."""
    values, missing = [], set()
    for c in closures:
        try:
            values.append(c(resolve))
        except Missing as m:
            missing |= m.names
    if missing:
        raise Missing(missing)
    return values


def _compile(node: ast.AST, src: str, names: set[str], depth: int, counter: list[int]) -> Closure:
    if depth > MAX_AST_DEPTH:
        raise ExprError(f"expression exceeds maximum nesting depth ({MAX_AST_DEPTH})")
    counter[0] += 1
    if counter[0] > MAX_AST_NODES:
        raise ExprError(f"expression exceeds maximum node count ({MAX_AST_NODES})")

    if isinstance(node, ast.Constant):
        v = node.value
        if isinstance(v, bool) or v is None or isinstance(v, str):
            return lambda r, v=v: v
        if isinstance(v, (int, float)):
            text = ast.get_source_segment(src, node) or repr(v)
            try:
                d = D(Decimal(text.replace("_", "")))
            except (InvalidOperation, ValueError):
                raise ExprError(f"unsupported numeric literal {text!r} in {src!r}") from None
            return lambda r, d=d: d
        raise ExprError(f"unsupported literal {v!r}")

    if isinstance(node, ast.Name):
        if node.id in ("true", "false"):
            b = node.id == "true"
            return lambda r, b=b: b
        names.add(node.id)
        return lambda r, n=node.id: r(n)

    if isinstance(node, (ast.List, ast.Tuple)):
        items = [_compile(e, src, names, depth + 1, counter) for e in node.elts]
        return lambda r: tuple(_all(items, r))

    if isinstance(node, ast.UnaryOp):
        operand = _compile(node.operand, src, names, depth + 1, counter)
        if isinstance(node.op, ast.USub):
            return lambda r: -_num(operand(r), "-")
        if isinstance(node.op, ast.UAdd):
            return lambda r: _num(operand(r), "+")
        if isinstance(node.op, ast.Not):
            return lambda r: not _truth(operand(r))
        raise ExprError(f"unsupported unary operator in {src!r}")

    if isinstance(node, ast.BinOp):
        op = _BINOPS.get(type(node.op))
        if op is None:
            raise ExprError(f"unsupported operator {type(node.op).__name__} in {src!r}")
        left = _compile(node.left, src, names, depth + 1, counter)
        right = _compile(node.right, src, names, depth + 1, counter)

        def binop(r, op=op, left=left, right=right):
            a, b = _all([left, right], r)
            if op is operator.add and isinstance(a, str) and isinstance(b, str):
                return a + b            # joining text, for a refusal message that names a value
            try:
                res = op(_num(a, "arithmetic"), _num(b, "arithmetic"))
            except (DivisionByZero, ZeroDivisionError):
                raise ExprError(f"division by zero in {src!r}") from None
            except (InvalidOperation, OverflowError, ValueError) as exc:
                raise ExprError(f"arithmetic error in {src!r}: {exc}") from None
            if isinstance(res, Decimal) and not res.is_finite():
                raise ExprError(f"non-finite arithmetic result in {src!r}")
            return res
        return binop

    if isinstance(node, ast.BoolOp):
        parts = [_compile(v, src, names, depth + 1, counter) for v in node.values]
        if isinstance(node.op, ast.And):
            def and_(r, parts=parts):
                for p in parts:
                    if not _truth(p(r)):
                        return False
                return True
            return and_

        def or_(r, parts=parts):
            for p in parts:
                if _truth(p(r)):
                    return True
            return False
        return or_

    if isinstance(node, ast.Compare):
        first = _compile(node.left, src, names, depth + 1, counter)
        rest = [_compile(c, src, names, depth + 1, counter) for c in node.comparators]
        ops = []
        for o in node.ops:
            if type(o) not in _CMPOPS:
                raise ExprError(f"unsupported comparison in {src!r}")
            ops.append(_CMPOPS[type(o)])

        def compare(r, first=first, rest=rest, ops=ops):
            vals = _all([first, *rest], r)
            try:
                return all(op(vals[i], vals[i + 1]) for i, op in enumerate(ops))
            except (TypeError, InvalidOperation, ValueError) as exc:
                raise ExprError(f"invalid comparison in {src!r}: {exc}") from None
        return compare

    if isinstance(node, ast.IfExp):
        test, body, orelse = (_compile(x, src, names, depth + 1, counter) for x in (node.test, node.body, node.orelse))
        return lambda r: body(r) if _truth(test(r)) else orelse(r)

    if isinstance(node, ast.Subscript):
        value = _compile(node.value, src, names, depth + 1, counter)
        key = _compile(node.slice, src, names, depth + 1, counter)

        def subscript(r, value=value, key=key):
            container, k = _all([value, key], r)
            if isinstance(container, dict):
                try:
                    present = k in container
                except TypeError as exc:
                    raise ExprError(f"invalid key {k!r} in {src!r}: {exc}") from None
                if not present:
                    raise ExprError(f"no entry {k!r} in table used by {src!r}")
                return container[k]
            raise ExprError(f"cannot index {type(container).__name__} in {src!r}")
        return subscript

    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "supplied":
        if node.keywords or not node.args or not all(isinstance(a, ast.Name) for a in node.args):
            raise ExprError(f"supplied() takes one or more bare input names in {src!r}")
        ids = [a.id for a in node.args]
        names.update(ids)
        return lambda r, key=SUPPLIED + ",".join(ids): r(key)

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
            fname = getattr(node.func, "id", "?")
            raise ExprError(f"function {fname!r} is not allowed in {src!r}")
        if node.keywords:
            raise ExprError(f"keyword arguments are not allowed in {src!r}")
        fname = node.func.id
        f = FUNCTIONS[fname]
        args = [_compile(a, src, names, depth + 1, counter) for a in node.args]

        def call(r, f=f, args=args, fname=fname):
            vals = _all(args, r)
            try:
                return f(*vals)
            except (TypeError, ValueError, InvalidOperation, ZeroDivisionError, OverflowError) as exc:
                raise ExprError(f"error calling {fname}() in {src!r}: {exc}") from None
        return call

    raise ExprError(f"unsupported syntax {type(node).__name__} in {src!r}")


def _truth(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, Decimal):
        return v != 0
    raise ExprError(f"expected a true/false value, got {v!r}")
