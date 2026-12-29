"""Amount-to-words: numbering systems, currency defaults, validation."""

import pytest

from src.errors import CurrencyError, ValidationError
from src.words import MINOR_UNIT_NAMES, SYSTEMS, amount_in_words, number_to_words


class TestNumberToWords:
    @pytest.mark.parametrize(
        "value,system,expected",
        [
            (0, "international", "Zero"),
            (0, "indian", "Zero"),
            (5, "international", "Five"),
            (19, "international", "Nineteen"),
            (21, "international", "Twenty-One"),
            (50, "international", "Fifty"),
            (101, "international", "One Hundred One"),
            (200, "international", "Two Hundred"),
            (999, "international", "Nine Hundred Ninety-Nine"),
            (1000, "international", "One Thousand"),
            (1500, "international", "One Thousand Five Hundred"),
            (1_000_000, "international", "One Million"),
            (1_500_000, "international", "One Million Five Hundred Thousand"),
            (2_000_000_000, "international", "Two Billion"),
            # indian: thousand / lakh / crore grouping
            (1000, "indian", "One Thousand"),
            (99_999, "indian", "Ninety-Nine Thousand Nine Hundred Ninety-Nine"),
            (100_000, "indian", "One Lakh"),
            (1_234_567, "indian", "Twelve Lakh Thirty-Four Thousand Five Hundred Sixty-Seven"),
            (10_000_000, "indian", "One Crore"),
            (1_000_000_000, "indian", "One Arab"),
        ],
    )
    def test_spellings(self, value, system, expected):
        assert number_to_words(value, system=system) == expected

    def test_default_system_is_international(self):
        assert number_to_words(1_000_000) == "One Million"

    @pytest.mark.parametrize("bad", ["5", 5.0, True, None, [1], {"a": 1}])
    def test_rejects_non_integers(self, bad):
        with pytest.raises(ValidationError, match="integer"):
            number_to_words(bad)

    def test_rejects_negative(self):
        with pytest.raises(ValidationError, match=">= 0"):
            number_to_words(-1)

    @pytest.mark.parametrize("bad", ["", "roman", None, 3])
    def test_rejects_unknown_system(self, bad):
        with pytest.raises(ValidationError, match="system"):
            number_to_words(1, system=bad)

    @pytest.mark.parametrize(
        "value,system",
        [(10**18, "indian"), (10**21, "international")],
    )
    def test_values_beyond_the_scale_are_rejected(self, value, system):
        with pytest.raises(ValidationError, match="too large"):
            number_to_words(value, system=system)

    def test_systems_constant(self):
        assert SYSTEMS == ("indian", "international")


class TestAmountInWords:
    def test_inr_uses_the_indian_system(self):
        assert amount_in_words("100000", "INR") == "INR One Lakh Only"

    def test_usd_uses_the_international_system(self):
        assert amount_in_words("100000", "USD") == "USD One Hundred Thousand Only"

    def test_minor_unit_is_appended(self):
        assert amount_in_words("250.25", "INR") == (
            "INR Two Hundred Fifty and Twenty-Five Paise Only"
        )
        assert amount_in_words("0.05", "USD") == "USD Zero and Five Cents Only"

    def test_minor_unit_names_per_currency(self):
        assert "Pence" in amount_in_words("10.10", "GBP")
        assert "Rappen" in amount_in_words("10.10", "CHF")
        assert MINOR_UNIT_NAMES["INR"] == "Paise"

    def test_zero_decimal_currency_has_no_minor_part(self):
        assert amount_in_words("1500", "JPY") == "JPY One Thousand Five Hundred Only"
        assert amount_in_words("0", "JPY") == "JPY Zero Only"

    def test_negative_amount_reads_as_minus(self):
        assert amount_in_words("-5", "INR") == "INR Minus Five Only"

    def test_system_can_be_overridden(self):
        assert amount_in_words("100000", "INR", system="international") == (
            "INR One Hundred Thousand Only"
        )
        assert amount_in_words("100000", "USD", system="indian") == "USD One Lakh Only"

    def test_amount_is_quantized_before_spelling(self):
        # 10.005 rounds to 10.01 for INR, so the words follow the rounding.
        assert amount_in_words("10.005", "INR") == "INR Ten and One Paise Only"

    def test_float_amounts_must_be_exact(self):
        with pytest.raises(ValidationError, match="string or Decimal"):
            amount_in_words(0.1, "INR")
        assert amount_in_words(250.0, "INR") == "INR Two Hundred Fifty Only"

    @pytest.mark.parametrize("bad", ["XYZ", "", None, 7])
    def test_bad_currency(self, bad):
        with pytest.raises((ValidationError, CurrencyError)):
            amount_in_words("1.00", bad)

    @pytest.mark.parametrize("bad", ["abc", "1,000", None, "nan"])
    def test_bad_amount(self, bad):
        with pytest.raises(ValidationError):
            amount_in_words(bad, "INR")

    def test_bad_system(self):
        with pytest.raises(ValidationError, match="system"):
            amount_in_words("1.00", "INR", system="roman")
