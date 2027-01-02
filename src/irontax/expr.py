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

_D2 = Decimal(2)
_D5 = Decimal(5)
_D10 = Decimal(10)
_D12_5 = Decimal("12.5")
_D15 = Decimal(15)
_D20 = Decimal(20)
_D25 = Decimal(25)
_D50 = Decimal(50)
_D100 = Decimal(100)
_D3000 = Decimal(3000)
_D99950 = Decimal(99950)
_D99975 = Decimal(99975)
_D100000 = Decimal(100000)
_NO_CONST = object()


def _dec(v: Any) -> Decimal:
    return v if type(v) is Decimal else Decimal(v)


# ----------------------------------------------------------------- whitelisted functions
def _num(x: Any, fn: str) -> Decimal:
    if type(x) is Decimal:
        if x.is_finite():
            return x
        raise ExprError(f"{fn}() expects a finite number, got {x!r}")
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
    n = len(schedule)
    for i in range(n):
        row = schedule[i]
        lower = row["over"]
        if amount <= lower:
            break
        if i + 1 < n:
            upper = schedule[i + 1]["over"]
            top = amount if amount <= upper else upper
        else:
            top = amount
        tax += (top - lower) * row["rate"]
    return tax


def tax_table(amount: Decimal, schedule: list[dict]) -> Decimal:
    """Form 1040 Tax Table amount for taxable income under $100,000.

    Each table row is taxed at its midpoint and rounded half up to whole dollars. Rows are
    $0-5, $5-15, $15-25, then $25 wide to $3,000, then $50 wide to $100,000. This method is
    verified against rows read from the published table (see benchmarks/), not assumed.
    """
    amount = _num(amount, "tax_table")
    if amount >= _D100000:
        raise ExprError("tax_table() applies only to taxable income under $100,000")
    if amount < _D5:
        return ZERO
    if amount < _D15:
        mid = _D10
    elif amount < _D25:
        mid = _D20
    elif amount < _D3000:
        mid = (amount // _D25) * _D25 + _D12_5
    else:
        mid = (amount // _D50) * _D50 + _D25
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
    if amount <= _D50:
        return ZERO
    if amount > _D100000:
        return round_half_up(base_tax(amount, rows), 2)
    point = _D99975 if amount > _D99950 else ceil_to_multiple(amount - _D50, _D100)
    return round_half_up(round_half_up(base_tax(point, rows), 2), 0)


def ca_eitc_table(amount: Decimal, column: list) -> Decimal:
    """California EITC Table credit (FTB 3514 booklet): $50 rows from $1, one column per number of children.

    ``column`` holds the printed credits row by row; past the last row there is no credit.
    """
    amount = _num(amount, "ca_eitc_table")
    if amount < 1:
        return ZERO
    index = int(ceil_to_multiple(amount, _D50) / _D50) - 1
    return _dec(column[index]) if index < len(column) else ZERO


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
    completed = _dec(limits["completed"])
    if amount < 1 or amount >= completed:
        return ZERO
    lo = (amount // _D50) * _D50
    hi = lo + _D50
    if completed < hi:
        hi = completed
    mid = (lo + hi) / _D2
    maximum = _dec(amounts["maximum_credit"])
    earned_inc = _dec(amounts["earned_income_amount"])
    thresh = _dec(limits["threshold"])
    if (lo < earned_inc < hi) or (lo < thresh < hi):
        return maximum
    if mid >= earned_inc:
        phase_in = maximum
    else:
        p = _dec(rates["credit"]) * mid
        phase_in = p if p < maximum else maximum
    excess = mid - thresh
    credit = phase_in - _dec(rates["phaseout"]) * (excess if excess > ZERO else ZERO)
    rounded = round_half_up(credit)
    return rounded if rounded > ZERO else ZERO


def every(*tests) -> bool:
    """True when every test holds. Unlike ``and``, all tests are evaluated first, so every missing
    fact is reported in one round of questions instead of one at a time."""
    for t in tests:
        if not _truth(t):
            return False
    return True


def unsupported(message: str):
    """Stop: this branch of the law is not implemented. The engine abstains instead of guessing."""
    raise Abstain("unsupported", str(message))


def _min(*xs):
    n = len(xs)
    if n == 2:
        a = _num(xs[0], "min")
        b = _num(xs[1], "min")
        return a if a <= b else b
    if not n:
        raise ExprError("min() expects at least one argument")
    best = _num(xs[0], "min")
    for x in xs[1:]:
        v = _num(x, "min")
        if v < best:
            best = v
    return best


def _max(*xs):
    n = len(xs)
    if n == 2:
        a = _num(xs[0], "max")
        b = _num(xs[1], "max")
        return a if a >= b else b
    if not n:
        raise ExprError("max() expects at least one argument")
    best = _num(xs[0], "max")
    for x in xs[1:]:
        v = _num(x, "max")
        if v > best:
            best = v
    return best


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

    __slots__ = ("source", "_fn", "names")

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
    fn, _const = _compile(tree.body, src, src.isascii(), names, 1, counter)
    return Compiled(src, fn, frozenset(names))


def _all(closures: tuple[Closure, ...] | list[Closure], resolve: Resolver) -> list[Any]:
    """Evaluate every closure; if any are missing facts, raise one Missing with all of them."""
    values: list[Any] = []
    missing: set[str] | None = None
    for c in closures:
        try:
            values.append(c(resolve))
        except Missing as m:
            if missing is None:
                missing = set(m.names)
            else:
                missing |= m.names
    if missing is not None:
        raise Missing(missing)
    return values


def _compile(node: ast.AST, src: str, is_ascii: bool, names: set[str], depth: int,
             counter: list[int]) -> tuple[Closure, Any]:
    if depth > MAX_AST_DEPTH:
        raise ExprError(f"expression exceeds maximum nesting depth ({MAX_AST_DEPTH})")
    counter[0] += 1
    if counter[0] > MAX_AST_NODES:
        raise ExprError(f"expression exceeds maximum node count ({MAX_AST_NODES})")

    t = type(node)

    if t is ast.Constant:
        v = node.value
        vt = type(v)
        if vt is bool or v is None or vt is str:
            return (lambda r, v=v: v), v
        if vt is int or vt is float:
            if is_ascii and node.lineno == node.end_lineno and node.col_offset is not None and node.end_col_offset is not None:
                text = src[node.col_offset:node.end_col_offset]
            else:
                text = ast.get_source_segment(src, node) or repr(v)
            try:
                d = D(Decimal(text.replace("_", "")))
            except (InvalidOperation, ValueError):
                raise ExprError(f"unsupported numeric literal {text!r} in {src!r}") from None
            return (lambda r, d=d: d), d
        raise ExprError(f"unsupported literal {v!r}")

    if t is ast.Name:
        nid = node.id
        if nid == "true":
            return (lambda r: True), True
        if nid == "false":
            return (lambda r: False), False
        names.add(nid)
        return (lambda r, n=nid: r(n)), _NO_CONST

    if t is ast.BinOp:
        op = _BINOPS.get(type(node.op))
        if op is None:
            raise ExprError(f"unsupported operator {type(node.op).__name__} in {src!r}")
        left, lc = _compile(node.left, src, is_ascii, names, depth + 1, counter)
        right, rc = _compile(node.right, src, is_ascii, names, depth + 1, counter)
        lc_dec = type(lc) is Decimal
        rc_dec = type(rc) is Decimal

        if rc_dec and not lc_dec:
            def binop_rc(r, op=op, left=left, c=rc):
                a = _num(left(r), "arithmetic")
                try:
                    res = op(a, c)
                except (DivisionByZero, ZeroDivisionError):
                    raise ExprError(f"division by zero in {src!r}") from None
                except (InvalidOperation, OverflowError, ValueError) as exc:
                    raise ExprError(f"arithmetic error in {src!r}: {exc}") from None
                if type(res) is Decimal and not res.is_finite():
                    raise ExprError(f"non-finite arithmetic result in {src!r}")
                return res
            return binop_rc, _NO_CONST

        if lc_dec and not rc_dec:
            def binop_lc(r, op=op, c=lc, right=right):
                b = _num(right(r), "arithmetic")
                try:
                    res = op(c, b)
                except (DivisionByZero, ZeroDivisionError):
                    raise ExprError(f"division by zero in {src!r}") from None
                except (InvalidOperation, OverflowError, ValueError) as exc:
                    raise ExprError(f"arithmetic error in {src!r}: {exc}") from None
                if type(res) is Decimal and not res.is_finite():
                    raise ExprError(f"non-finite arithmetic result in {src!r}")
                return res
            return binop_lc, _NO_CONST

        def binop(r, op=op, left=left, right=right):
            try:
                a = left(r)
            except Missing as m1:
                try:
                    right(r)
                except Missing as m2:
                    raise Missing(m1.names | m2.names) from None
                raise
            b = right(r)
            if op is operator.add and type(a) is str and type(b) is str:
                return a + b            # joining text, for a refusal message that names a value
            try:
                res = op(_num(a, "arithmetic"), _num(b, "arithmetic"))
            except (DivisionByZero, ZeroDivisionError):
                raise ExprError(f"division by zero in {src!r}") from None
            except (InvalidOperation, OverflowError, ValueError) as exc:
                raise ExprError(f"arithmetic error in {src!r}: {exc}") from None
            if type(res) is Decimal and not res.is_finite():
                raise ExprError(f"non-finite arithmetic result in {src!r}")
            return res
        return binop, _NO_CONST

    if t is ast.Compare:
        first, fc = _compile(node.left, src, is_ascii, names, depth + 1, counter)
        rest_info = [_compile(c, src, is_ascii, names, depth + 1, counter) for c in node.comparators]
        ops = []
        for o in node.ops:
            cmp_fn = _CMPOPS.get(type(o))
            if cmp_fn is None:
                raise ExprError(f"unsupported comparison in {src!r}")
            ops.append(cmp_fn)

        if len(ops) == 1:
            op0 = ops[0]
            second, sc = rest_info[0]
            if sc is not _NO_CONST and fc is _NO_CONST:
                def cmp1_rc(r, op0=op0, first=first, c=sc):
                    a = first(r)
                    try:
                        return op0(a, c)
                    except (TypeError, InvalidOperation, ValueError) as exc:
                        raise ExprError(f"invalid comparison in {src!r}: {exc}") from None
                return cmp1_rc, _NO_CONST

            if fc is not _NO_CONST and sc is _NO_CONST:
                def cmp1_lc(r, op0=op0, c=fc, second=second):
                    b = second(r)
                    try:
                        return op0(c, b)
                    except (TypeError, InvalidOperation, ValueError) as exc:
                        raise ExprError(f"invalid comparison in {src!r}: {exc}") from None
                return cmp1_lc, _NO_CONST

            def cmp1(r, op0=op0, first=first, second=second):
                try:
                    a = first(r)
                except Missing as m1:
                    try:
                        second(r)
                    except Missing as m2:
                        raise Missing(m1.names | m2.names) from None
                    raise
                b = second(r)
                try:
                    return op0(a, b)
                except (TypeError, InvalidOperation, ValueError) as exc:
                    raise ExprError(f"invalid comparison in {src!r}: {exc}") from None
            return cmp1, _NO_CONST

        all_nodes = (first, *(fn for fn, _ in rest_info))
        ops_t = tuple(ops)

        def compare(r, all_nodes=all_nodes, ops_t=ops_t):
            vals = _all(all_nodes, r)
            try:
                for i, op in enumerate(ops_t):
                    if not op(vals[i], vals[i + 1]):
                        return False
                return True
            except (TypeError, InvalidOperation, ValueError) as exc:
                raise ExprError(f"invalid comparison in {src!r}: {exc}") from None
        return compare, _NO_CONST

    if t is ast.BoolOp:
        parts = tuple(_compile(v, src, is_ascii, names, depth + 1, counter)[0] for v in node.values)
        if type(node.op) is ast.And:
            if len(parts) == 2:
                p0, p1 = parts
                return (lambda r, p0=p0, p1=p1: _truth(p0(r)) and _truth(p1(r))), _NO_CONST

            def and_(r, parts=parts):
                for p in parts:
                    if not _truth(p(r)):
                        return False
                return True
            return and_, _NO_CONST

        if len(parts) == 2:
            p0, p1 = parts
            return (lambda r, p0=p0, p1=p1: _truth(p0(r)) or _truth(p1(r))), _NO_CONST

        def or_(r, parts=parts):
            for p in parts:
                if _truth(p(r)):
                    return True
            return False
        return or_, _NO_CONST

    if t is ast.IfExp:
        test = _compile(node.test, src, is_ascii, names, depth + 1, counter)[0]
        body = _compile(node.body, src, is_ascii, names, depth + 1, counter)[0]
        orelse = _compile(node.orelse, src, is_ascii, names, depth + 1, counter)[0]
        return (lambda r, test=test, body=body, orelse=orelse: body(r) if _truth(test(r)) else orelse(r)), _NO_CONST

    if t is ast.Call:
        if type(node.func) is ast.Name and node.func.id == "supplied":
            if node.keywords or not node.args or not all(type(a) is ast.Name for a in node.args):
                raise ExprError(f"supplied() takes one or more bare input names in {src!r}")
            ids = [a.id for a in node.args]
            names.update(ids)
            return (lambda r, key=SUPPLIED + ",".join(ids): r(key)), _NO_CONST
        if type(node.func) is not ast.Name or node.func.id not in FUNCTIONS:
            fname = getattr(node.func, "id", "?")
            raise ExprError(f"function {fname!r} is not allowed in {src!r}")
        if node.keywords:
            raise ExprError(f"keyword arguments are not allowed in {src!r}")
        fname = node.func.id
        f = FUNCTIONS[fname]
        arg_info = [_compile(a, src, is_ascii, names, depth + 1, counter) for a in node.args]
        nargs = len(arg_info)

        if nargs == 1:
            a0, c0 = arg_info[0]
            if c0 is not _NO_CONST:
                def call1_c(r, f=f, c0=c0, fname=fname):
                    try:
                        return f(c0)
                    except (TypeError, ValueError, InvalidOperation, ZeroDivisionError, OverflowError) as exc:
                        raise ExprError(f"error calling {fname}() in {src!r}: {exc}") from None
                return call1_c, _NO_CONST

            def call1(r, f=f, a0=a0, fname=fname):
                v0 = a0(r)
                try:
                    return f(v0)
                except (TypeError, ValueError, InvalidOperation, ZeroDivisionError, OverflowError) as exc:
                    raise ExprError(f"error calling {fname}() in {src!r}: {exc}") from None
            return call1, _NO_CONST

        if nargs == 2:
            (a0, c0), (a1, c1) = arg_info
            if c0 is not _NO_CONST and c1 is _NO_CONST:
                def call2_lc(r, f=f, c0=c0, a1=a1, fname=fname):
                    v1 = a1(r)
                    try:
                        return f(c0, v1)
                    except (TypeError, ValueError, InvalidOperation, ZeroDivisionError, OverflowError) as exc:
                        raise ExprError(f"error calling {fname}() in {src!r}: {exc}") from None
                return call2_lc, _NO_CONST

            if c1 is not _NO_CONST and c0 is _NO_CONST:
                def call2_rc(r, f=f, a0=a0, c1=c1, fname=fname):
                    v0 = a0(r)
                    try:
                        return f(v0, c1)
                    except (TypeError, ValueError, InvalidOperation, ZeroDivisionError, OverflowError) as exc:
                        raise ExprError(f"error calling {fname}() in {src!r}: {exc}") from None
                return call2_rc, _NO_CONST

            def call2(r, f=f, a0=a0, a1=a1, fname=fname):
                try:
                    v0 = a0(r)
                except Missing as m1:
                    try:
                        a1(r)
                    except Missing as m2:
                        raise Missing(m1.names | m2.names) from None
                    raise
                v1 = a1(r)
                try:
                    return f(v0, v1)
                except (TypeError, ValueError, InvalidOperation, ZeroDivisionError, OverflowError) as exc:
                    raise ExprError(f"error calling {fname}() in {src!r}: {exc}") from None
            return call2, _NO_CONST

        args = tuple(fn for fn, _ in arg_info)

        def call(r, f=f, args=args, fname=fname):
            vals = _all(args, r)
            try:
                return f(*vals)
            except (TypeError, ValueError, InvalidOperation, ZeroDivisionError, OverflowError) as exc:
                raise ExprError(f"error calling {fname}() in {src!r}: {exc}") from None
        return call, _NO_CONST

    if t is ast.UnaryOp:
        operand, oc = _compile(node.operand, src, is_ascii, names, depth + 1, counter)
        op_t = type(node.op)
        if op_t is ast.USub:
            if type(oc) is Decimal:
                d = -oc
                return (lambda r, d=d: d), d
            return (lambda r, operand=operand: -_num(operand(r), "-")), _NO_CONST
        if op_t is ast.UAdd:
            if type(oc) is Decimal:
                return (lambda r, d=oc: d), oc
            return (lambda r, operand=operand: _num(operand(r), "+")), _NO_CONST
        if op_t is ast.Not:
            return (lambda r, operand=operand: not _truth(operand(r))), _NO_CONST
        raise ExprError(f"unsupported unary operator in {src!r}")

    if t is ast.Subscript:
        value, _ = _compile(node.value, src, is_ascii, names, depth + 1, counter)
        key, kc = _compile(node.slice, src, is_ascii, names, depth + 1, counter)
        if kc is not _NO_CONST:
            def subscript_kc(r, value=value, k=kc):
                container = value(r)
                if type(container) is dict or isinstance(container, dict):
                    try:
                        present = k in container
                    except TypeError as exc:
                        raise ExprError(f"invalid key {k!r} in {src!r}: {exc}") from None
                    if not present:
                        raise ExprError(f"no entry {k!r} in table used by {src!r}")
                    return container[k]
                raise ExprError(f"cannot index {type(container).__name__} in {src!r}")
            return subscript_kc, _NO_CONST

        def subscript(r, value=value, key=key):
            try:
                container = value(r)
            except Missing as m1:
                try:
                    key(r)
                except Missing as m2:
                    raise Missing(m1.names | m2.names) from None
                raise
            k = key(r)
            if type(container) is dict or isinstance(container, dict):
                try:
                    present = k in container
                except TypeError as exc:
                    raise ExprError(f"invalid key {k!r} in {src!r}: {exc}") from None
                if not present:
                    raise ExprError(f"no entry {k!r} in table used by {src!r}")
                return container[k]
            raise ExprError(f"cannot index {type(container).__name__} in {src!r}")
        return subscript, _NO_CONST

    if t is ast.List or t is ast.Tuple:
        elt_info = [_compile(e, src, is_ascii, names, depth + 1, counter) for e in node.elts]
        if all(c is not _NO_CONST for _, c in elt_info):
            tup = tuple(c for _, c in elt_info)
            return (lambda r, tup=tup: tup), tup
        items = tuple(fn for fn, _ in elt_info)
        return (lambda r, items=items: tuple(_all(items, r))), _NO_CONST

    raise ExprError(f"unsupported syntax {t.__name__} in {src!r}")


def _truth(v: Any) -> bool:
    t = type(v)
    if t is bool:
        return v
    if t is Decimal:
        return v != 0
    if isinstance(v, bool):
        return v
    if isinstance(v, Decimal):
        return v != 0
    raise ExprError(f"expected a true/false value, got {v!r}")
