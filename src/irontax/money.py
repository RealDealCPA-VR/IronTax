"""Decimal helpers. All tax arithmetic in IronTax is Decimal; floats never enter a calculation."""
from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

ZERO = Decimal(0)


def D(value: Any) -> Decimal:
    """Convert a JSON-ish number (int, str, Decimal, float) to Decimal exactly.

    Floats go through ``str`` so that 0.1 becomes Decimal('0.1'), not its binary expansion.
    Booleans are rejected: ``True`` is not a dollar amount.
    """
    if isinstance(value, bool):
        raise ValueError(f"expected a number, got boolean {value!r}")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace("$", "")
        try:
            return Decimal(text)
        except InvalidOperation:
            raise ValueError(f"not a number: {value!r}") from None
    raise ValueError(f"expected a number, got {type(value).__name__}")


def round_half_up(value: Decimal, places: int = 0) -> Decimal:
    quantum = Decimal(1).scaleb(-places)
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


def ceil_to_multiple(value: Decimal, multiple: Decimal) -> Decimal:
    """Smallest multiple of ``multiple`` that is >= value (e.g. Schedule 8812 line 10)."""
    if multiple <= 0:
        raise ValueError("multiple must be positive")
    return (value / multiple).to_integral_value(rounding=ROUND_CEILING) * multiple


def floor_to_multiple(value: Decimal, multiple: Decimal) -> Decimal:
    """Largest multiple of ``multiple`` that is <= value (e.g. Schedule 1-A line 11)."""
    if multiple <= 0:
        raise ValueError("multiple must be positive")
    return (value / multiple).to_integral_value(rounding=ROUND_FLOOR) * multiple


def to_jsonable(value: Any) -> Any:
    """Decimals become int when integral, else float (display only; never fed back into math)."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]
    return value
