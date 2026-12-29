"""Money helpers: currency rules, quantization and float-safety."""

from decimal import Decimal

import pytest

from src.errors import CurrencyError, ValidationError
from src.money import (
    CURRENCIES,
    DEFAULT_CURRENCY,
    ZERO,
    format_amount,
    is_positive,
    minor_units,
    normalize_currency,
    parse_amount,
    quantize,
    sum_amounts,
    to_decimal,
)


class TestCurrencies:
    def test_defaults(self):
        assert DEFAULT_CURRENCY == "INR"
        assert ZERO == Decimal("0.00")
        assert "INR" in CURRENCIES
        assert "JPY" in CURRENCIES

    def test_minor_units(self):
        assert minor_units("USD") == 2
        assert minor_units("inr") == 2
        assert minor_units("JPY") == 0

    def test_normalize_uppercases_and_strips(self):
        assert normalize_currency(" inr ") == "INR"
        assert normalize_currency("jpy") == "JPY"

    @pytest.mark.parametrize("bad", ["", "  ", "US", "USDD", "1N2", 123, None, "XY$"])
    def test_rejects_bad_codes(self, bad):
        with pytest.raises((ValidationError, CurrencyError)):
            normalize_currency(bad)

    def test_unknown_code_is_currency_error(self):
        with pytest.raises(CurrencyError, match="unsupported"):
            normalize_currency("XYZ")


class TestQuantize:
    def test_half_up(self):
        assert quantize(Decimal("10.005"), "INR") == Decimal("10.01")
        assert quantize(Decimal("10.004"), "INR") == Decimal("10.00")

    def test_zero_decimal_currency(self):
        assert quantize(Decimal("10.5"), "JPY") == Decimal("11")
        assert quantize(Decimal("10.4"), "JPY") == Decimal("10")

    def test_already_quantized_is_stable(self):
        assert quantize(Decimal("7.77"), "INR") == Decimal("7.77")


class TestToDecimal:
    def test_string_and_int(self):
        assert to_decimal("0.1") == Decimal("0.1")
        assert to_decimal(42) == Decimal("42")
        assert to_decimal(Decimal("1.5")) == Decimal("1.5")

    def test_exact_floats_are_accepted(self):
        assert to_decimal(250.0) == Decimal("250.0")
        assert to_decimal(0.5) == Decimal("0.5")

    def test_lossy_floats_are_rejected(self):
        with pytest.raises(ValidationError, match="string or Decimal"):
            to_decimal(0.1)
        with pytest.raises(ValidationError, match="string or Decimal"):
            to_decimal(0.1 + 0.2)

    def test_non_finite_rejected(self):
        with pytest.raises(ValidationError, match="finite"):
            to_decimal(float("nan"))
        with pytest.raises(ValidationError, match="finite"):
            to_decimal(float("inf"))
        with pytest.raises(ValidationError, match="finite"):
            to_decimal("nan")
        with pytest.raises(ValidationError, match="finite"):
            to_decimal("inf")

    @pytest.mark.parametrize("bad", [None, True, "", "  ", "abc", "1,000", [], {}])
    def test_garbage_rejected(self, bad):
        with pytest.raises(ValidationError):
            to_decimal(bad)


class TestParseAmount:
    def test_quantizes_to_currency(self):
        assert parse_amount("10.005", "INR") == Decimal("10.01")
        assert parse_amount("10.5", "JPY") == Decimal("11")

    def test_accepts_int_and_decimal(self):
        assert parse_amount(5, "INR") == Decimal("5.00")
        assert parse_amount(Decimal("2.5"), "INR") == Decimal("2.50")

    def test_rejects_lossy_float(self):
        with pytest.raises(ValidationError):
            parse_amount(0.1, "INR")


class TestFormatAmount:
    def test_currency_precision(self):
        assert format_amount(Decimal("250"), "INR") == "250.00"
        assert format_amount(Decimal("250"), "JPY") == "250"

    def test_negative(self):
        assert format_amount(Decimal("-3.5"), "INR") == "-3.50"


class TestSumAmounts:
    def test_sums_strings(self):
        assert sum_amounts(["1.10", "2.20"], "INR") == Decimal("3.30")

    def test_empty(self):
        assert sum_amounts([], "INR") == Decimal("0.00")

    def test_is_positive(self):
        assert is_positive(Decimal("0.01"))
        assert not is_positive(Decimal("0.00"))
