"""Money arithmetic on :class:`decimal.Decimal`.

Financial code must never use binary floats: ``0.1 + 0.2 != 0.3`` in IEEE-754
and a ledger that drifts by a cent is a broken ledger. Everything here keeps
values as ``Decimal`` quantized to the currency's minor unit.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Mapping

from .errors import CurrencyError, ValidationError

#: ISO-4217 codes we accept, with their number of decimal places (minor units).
CURRENCIES: Mapping[str, int] = {
    "INR": 2,
    "USD": 2,
    "EUR": 2,
    "GBP": 2,
    "AUD": 2,
    "CAD": 2,
    "CHF": 2,
    "SGD": 2,
    "AED": 2,
    "JPY": 0,
    "KRW": 0,
    "VND": 0,
}

DEFAULT_CURRENCY = "INR"
ZERO = Decimal("0.00")


def normalize_currency(code: Any, path: str = "currency") -> str:
    """Return the upper-case currency code, rejecting unknown ones."""
    if not isinstance(code, str) or not code.strip():
        raise _ve(f"{path} must be a currency code, got {code!r}", path)
    normalized = code.strip().upper()
    if len(normalized) != 3 or not normalized.isalpha():
        raise _ve(f"{path} must be a 3-letter ISO-4217 code, got {code!r}", path)
    if normalized not in CURRENCIES:
        raise CurrencyError(
            f"unsupported currency {normalized!r}; supported: {', '.join(sorted(CURRENCIES))}",
            field=path,
        )
    return normalized


def _ve(message: str, path: str) -> ValidationError:
    return ValidationError(message, field=path)


def minor_units(currency: str) -> int:
    """Number of decimal places for ``currency`` (e.g. 2 for USD, 0 for JPY)."""
    return CURRENCIES[normalize_currency(currency)]


def quantize(amount: Decimal, currency: str = DEFAULT_CURRENCY) -> Decimal:
    """Round ``amount`` to the currency's minor unit (half-up, banker's-free)."""
    exponent = Decimal(1).scaleb(-minor_units(currency))
    return amount.quantize(exponent, rounding=ROUND_HALF_UP)


def to_decimal(value: Any, path: str = "amount") -> Decimal:
    """Convert ``value`` to ``Decimal`` without introducing float error.

    Accepts ``Decimal``, ``int``, and ``str``. Floats are accepted only when
    their ``repr`` round-trips exactly (so ``250.0`` works but ``0.1`` is
    rejected in favour of ``"0.1"``), because ``Decimal(0.1)`` is
    0.1000000000000000055511151231257827 and would poison every sum.
    """
    if isinstance(value, bool) or value is None:
        raise _ve(f"{path} must be a decimal number, got {type(value).__name__}", path)
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise _ve(f"{path} must be finite, got {value}", path)
        # The exact binary value must equal its shortest decimal form, or the
        # float carries error the caller never asked for (0.1, 0.1 + 0.2, ...).
        text = repr(value)
        if Decimal(value) != Decimal(text):
            raise _ve(
                f"{path} must be passed as a string or Decimal to avoid float error; got {value!r}",
                path,
            )
        result = Decimal(text)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise _ve(f"{path} must not be empty", path)
        try:
            result = Decimal(text)
        except InvalidOperation:
            raise _ve(f"{path} must be a decimal number, got {value!r}", path) from None
    else:
        raise _ve(f"{path} must be a decimal number, got {type(value).__name__}", path)
    if not result.is_finite():
        raise _ve(f"{path} must be finite", path)
    return result


def parse_amount(value: Any, currency: str = DEFAULT_CURRENCY, path: str = "amount") -> Decimal:
    """Convert and quantize ``value`` for ``currency`` (half-up rounding)."""
    return quantize(to_decimal(value, path), currency)


def is_positive(amount: Decimal) -> bool:
    return amount > 0


def format_amount(amount: Decimal, currency: str = DEFAULT_CURRENCY) -> str:
    """Render ``amount`` with the currency's precision, e.g. ``'250.00'``."""
    return str(quantize(amount, currency))


def sum_amounts(amounts: Any, currency: str = DEFAULT_CURRENCY) -> Decimal:
    """Sum ``amounts`` as a quantized Decimal (empty -> ``0.00``/``0``)."""
    total = Decimal(0)
    for amount in amounts:
        total += to_decimal(amount)
    return quantize(total, currency)
