"""Spell amounts out in words - required on invoices, cheques and promissory notes.

Two numbering systems are supported:

- ``indian``   - thousand / lakh / crore / arab (customary for INR)
- ``international`` - thousand / million / billion (USD, EUR, ...)

``amount_in_words`` quantizes to the currency first, so the words always match
the printed figure: ``INR 250.25`` -> "INR Two Hundred Fifty and Twenty-Five
Paise Only".
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .errors import ValidationError
from .money import DEFAULT_CURRENCY, minor_units, normalize_currency, quantize, to_decimal

SYSTEMS: tuple[str, ...] = ("indian", "international")

#: Name of the minor unit per currency (only used when the currency has one).
MINOR_UNIT_NAMES: dict[str, str] = {
    "INR": "Paise",
    "USD": "Cents",
    "EUR": "Cents",
    "GBP": "Pence",
    "AUD": "Cents",
    "CAD": "Cents",
    "CHF": "Rappen",
    "SGD": "Cents",
    "AED": "Fils",
}

_ONES = (
    "Zero",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
)

_TENS = (
    "",
    "",
    "Twenty",
    "Thirty",
    "Forty",
    "Fifty",
    "Sixty",
    "Seventy",
    "Eighty",
    "Ninety",
)

#: Scale labels for 2-digit groups after the leading 3 digits (indian system).
_INDIAN_SCALE = ("Thousand", "Lakh", "Crore", "Arab", "Kharab")

#: Scale labels for 3-digit groups (international system); index 0 = units.
_INTERNATIONAL_SCALE = ("", "Thousand", "Million", "Billion", "Trillion", "Quadrillion")


def _two(value: int) -> str:
    """Words for 0..99."""
    if value < 20:
        return _ONES[value]
    tens = _TENS[value // 10]
    ones = value % 10
    return f"{tens}-{_ONES[ones]}" if ones else tens


def _three(value: int) -> str:
    """Words for 0..999."""
    if value >= 100:
        rest = value % 100
        head = f"{_ONES[value // 100]} Hundred"
        return f"{head} {_three(rest)}" if rest else head
    return _two(value)


def _indian(value: int) -> str:
    parts: list[str] = []
    head = value % 1000
    rest = value // 1000
    if head:
        parts.append(_three(head))
    index = 0
    while rest:
        chunk = rest % 100
        rest //= 100
        if chunk:
            if index >= len(_INDIAN_SCALE):
                raise ValidationError(
                    "value too large to spell out", field="value"
                )
            parts.append(f"{_two(chunk)} {_INDIAN_SCALE[index]}")
        index += 1
    return " ".join(reversed(parts))


def _international(value: int) -> str:
    parts: list[str] = []
    rest = value
    index = 0
    while rest:
        chunk = rest % 1000
        rest //= 1000
        if chunk:
            if index >= len(_INTERNATIONAL_SCALE):
                raise ValidationError(
                    "value too large to spell out", field="value"
                )
            label = _INTERNATIONAL_SCALE[index]
            parts.append(f"{_three(chunk)} {label}" if label else _three(chunk))
        index += 1
    return " ".join(reversed(parts))


def number_to_words(value: int, *, system: str = "international") -> str:
    """Spell out a non-negative integer (``0`` -> ``"Zero"``)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(
            f"value must be an integer, got {type(value).__name__}", field="value"
        )
    if value < 0:
        raise ValidationError(f"value must be >= 0, got {value}", field="value")
    if system not in SYSTEMS:
        raise ValidationError(
            f"system must be one of: {', '.join(SYSTEMS)}; got {system!r}",
            field="system",
        )
    if value == 0:
        return "Zero"
    return _indian(value) if system == "indian" else _international(value)


def amount_in_words(
    amount: Any, currency: str = DEFAULT_CURRENCY, *, system: str | None = None
) -> str:
    """Render ``amount`` as ``"<CCY> <words> Only"`` (major and minor units).

    ``system`` defaults to ``indian`` for INR and ``international`` for every
    other currency. Negative amounts read as "Minus ...".
    """
    code = normalize_currency(currency, "currency")
    units = minor_units(code)
    value = quantize(to_decimal(amount, "amount"), code)
    chosen = system or ("indian" if code == "INR" else "international")
    if chosen not in SYSTEMS:
        raise ValidationError(
            f"system must be one of: {', '.join(SYSTEMS)}; got {system!r}",
            field="system",
        )

    scaled = int(abs(value).scaleb(units))
    major, minor = divmod(scaled, 10**units)
    words = number_to_words(major, system=chosen)
    if minor:
        minor_name = MINOR_UNIT_NAMES.get(
            code, "Cents" if units == 2 else "Minor Units"
        )
        words = f"{words} and {number_to_words(minor, system=chosen)} {minor_name}"
    prefix = f"{code} "
    if value < 0:
        prefix += "Minus "
    return f"{prefix}{words} Only"
