from decimal import Decimal

import pytest

from irontax.errors import ExprError, Missing
from irontax.expr import bracket_tax, compile_expr, tax_table


def ev(src, **env):
    def resolve(n):
        if n not in env:
            raise Missing({n})
        return env[n]
    return compile_expr(src).evaluate(resolve)


def test_decimal_literals_are_exact():
    assert ev("0.1 + 0.2") == Decimal("0.3")
    assert ev("x * 0.9235", x=Decimal(10000)) == Decimal("9235.0000")


def test_names_and_conditionals_are_lazy():
    # 'b' is never needed, so it is never demanded
    assert ev("a if flag else b", a=Decimal(1), flag=True) == 1
    assert ev("flag and b > 0", flag=False) is False
    assert ev("flag or b > 0", flag=True) is True


def test_all_missing_names_reported_at_once():
    with pytest.raises(Missing) as e:
        ev("a + b * c", b=Decimal(2))
    assert e.value.names == {"a", "c"}


def test_subscript_comparisons_membership():
    table = {"single": Decimal(14600), "mfj": Decimal(29200)}
    assert ev("t[s]", t=table, s="mfj") == 29200
    assert ev("s in ['mfj', 'qss']", s="qss") is True
    assert ev("0 < x <= 10", x=Decimal(10)) is True


@pytest.mark.parametrize("src", [
    "__import__('os')", "x.attr", "open('f')", "lambda: 1", "[i for i in x]", "x ** 2", "x % 2",
    "f(x=1)",
])
def test_disallowed_syntax_rejected(src):
    with pytest.raises(ExprError):
        compile_expr(src)


def test_division_by_zero_is_an_error():
    with pytest.raises(ExprError):
        ev("1 / x", x=Decimal(0))


def test_numbers_required_for_arithmetic():
    with pytest.raises(ExprError):
        ev("x + 1", x=True)


SINGLE_2024 = [{"over": Decimal(o), "rate": Decimal(r)} for o, r in [
    (0, "0.10"), (11600, "0.12"), (47150, "0.22"), (100525, "0.24"), (191950, "0.32"),
    (243725, "0.35"), (609350, "0.37")]]


def test_bracket_tax():
    assert bracket_tax(Decimal(0), SINGLE_2024) == 0
    assert bracket_tax(Decimal(11600), SINGLE_2024) == Decimal("1160.00")
    assert bracket_tax(Decimal(47150), SINGLE_2024) == Decimal("5426.00")


def test_tax_table_rows():
    # midpoint method; independent checks against the published table live in benchmarks/
    assert tax_table(Decimal(4), SINGLE_2024) == 0
    assert tax_table(Decimal(20), SINGLE_2024) == 2
    assert tax_table(Decimal(3010), SINGLE_2024) == 303
    with pytest.raises(ExprError):
        tax_table(Decimal(100000), SINGLE_2024)


def test_whitelisted_functions():
    assert ev("ceil_to(x, 1000)", x=Decimal(425)) == 1000
    assert ev("ceil_to(x, 1000)", x=Decimal(1025)) == 2000
    assert ev("round_dollar(x)", x=Decimal("2.5")) == 3
    assert ev("max(0, x - 5)", x=Decimal(3)) == 0


def test_plus_joins_text_for_a_message_and_nothing_else():
    assert ev("'line 4 with the ' + m", m="Form 8615") == "line 4 with the Form 8615"
    with pytest.raises(ExprError):
        ev("'a' + x", x=Decimal(1))
    with pytest.raises(ExprError):
        ev("m - 'a'", m="b")
