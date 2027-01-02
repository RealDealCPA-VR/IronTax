"""Decimal helpers. All tax arithmetic in IronTax is Decimal; floats never enter a calculation."""
from __future__ import annotations

import math
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

ZERO = Decimal(0)
MAX_EXPONENT = 100
MAX_MAGNITUDE = Decimal("1e20")
_MAX_INT = 10**20
_QUANTA: dict[int, Decimal] = {p: Decimal(1).scaleb(-p) for p in range(-6, 10)}


def _check_decimal(d: Decimal, raw: Any) -> Decimal:
    if not d.is_finite():
        raise ValueError(f"non-finite number: {raw!r}")
    exp = d.as_tuple().exponent
    adj = d.adjusted()
    if (
        not isinstance(exp, int)
        or exp < -MAX_EXPONENT
        or exp > MAX_EXPONENT
        or adj < -MAX_EXPONENT
        or adj > MAX_EXPONENT
        or (adj >= 20 and abs(d) > MAX_MAGNITUDE)
    ):
        raise ValueError(f"number out of supported range: {raw!r}")
    return d


def D(value: Any) -> Decimal:
    """Convert a JSON-ish number (int, str, Decimal, float) to Decimal exactly.

    Floats go through ``str`` so that 0.1 becomes Decimal('0.1'), not its binary expansion.
    Booleans, non-finite values (NaN, Infinity), and out-of-range magnitudes are rejected.
    """
    t = type(value)
    if t is Decimal:
        return _check_decimal(value, value)
    if t is int:
        if -_MAX_INT <= value <= _MAX_INT:
            return Decimal(value)
        raise ValueError(f"number out of supported range: {value!r}")
    if t is bool:
        raise ValueError(f"expected a number, got boolean {value!r}")
    if t is str:
        text = value.strip().replace(",", "").replace("$", "")
        if not text:
            raise ValueError(f"not a number: {value!r}")
        try:
            d = Decimal(text)
        except InvalidOperation:
            raise ValueError(f"not a number: {value!r}") from None
        return _check_decimal(d, value)
    if t is float:
        if not math.isfinite(value):
            raise ValueError(f"non-finite number: {value!r}")
        return _check_decimal(Decimal(str(value)), value)
    if isinstance(value, bool):
        raise ValueError(f"expected a number, got boolean {value!r}")
    if isinstance(value, Decimal):
        return _check_decimal(value, value)
    if isinstance(value, int):
        if abs(value) > _MAX_INT:
            raise ValueError(f"number out of supported range: {value!r}")
        return Decimal(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"non-finite number: {value!r}")
        return _check_decimal(Decimal(str(value)), value)
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace("$", "")
        if not text:
            raise ValueError(f"not a number: {value!r}")
        try:
            d = Decimal(text)
        except InvalidOperation:
            raise ValueError(f"not a number: {value!r}") from None
        return _check_decimal(d, value)
    raise ValueError(f"expected a number, got {type(value).__name__}")


def round_half_up(value: Decimal, places: int = 0) -> Decimal:
    value = _check_decimal(value, value)
    if type(places) is int:
        quantum = _QUANTA.get(places)
        if quantum is None:
            if abs(places) > MAX_EXPONENT:
                raise ValueError(f"invalid rounding places: {places!r}")
            quantum = Decimal(1).scaleb(-places)
    elif isinstance(places, bool) or not isinstance(places, int) or abs(places) > MAX_EXPONENT:
        raise ValueError(f"invalid rounding places: {places!r}")
    else:
        quantum = _QUANTA.get(places)
        if quantum is None:
            quantum = Decimal(1).scaleb(-places)
    try:
        return value.quantize(quantum, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise ValueError(f"cannot round {value!r} to {places} places") from None


def ceil_to_multiple(value: Decimal, multiple: Decimal) -> Decimal:
    """Smallest multiple of ``multiple`` that is >= value (e.g. Schedule 8812 line 10)."""
    value = _check_decimal(value, value)
    multiple = _check_decimal(multiple, multiple)
    if multiple <= 0:
        raise ValueError("multiple must be positive")
    return (value / multiple).to_integral_value(rounding=ROUND_CEILING) * multiple


def floor_to_multiple(value: Decimal, multiple: Decimal) -> Decimal:
    """Largest multiple of ``multiple`` that is <= value (e.g. Schedule 1-A line 11)."""
    value = _check_decimal(value, value)
    multiple = _check_decimal(multiple, multiple)
    if multiple <= 0:
        raise ValueError("multiple must be positive")
    return (value / multiple).to_integral_value(rounding=ROUND_FLOOR) * multiple


def to_jsonable(value: Any) -> Any:
    """Decimals become int when integral, else float (display only; never fed back into math)."""
    t = type(value)
    if t is Decimal:
        _check_decimal(value, value)
        iv = value.to_integral_value()
        return int(iv) if value == iv else float(value)
    if t is int or t is str or t is bool or value is None or t is float:
        return value
    if t is dict:
        return {k: to_jsonable(v) for k, v in value.items()}
    if t is list or t is tuple or t is set:
        return [to_jsonable(v) for v in value]
    if isinstance(value, Decimal):
        _check_decimal(value, value)
        iv = value.to_integral_value()
        return int(iv) if value == iv else float(value)
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]
    return value
