"""Shared validation helpers."""

import pytest

from src.errors import ValidationError
from src.validation import (
    ACCOUNT_TYPES,
    ID_PATTERN,
    MAX_MEMO_LENGTH,
    NORMAL_BALANCE,
    ErrorCollector,
    check_unknown_keys,
    ensure_choice,
    ensure_id,
    ensure_list,
    ensure_mapping,
    ensure_memo,
    ensure_name,
)


class TestEnsureId:
    @pytest.mark.parametrize("value", ["cash", "cash-1", "a.b_c", "9lives", " Cash "])
    def test_valid(self, value):
        result = ensure_id(value, "id")
        assert result == value.strip()
        assert ID_PATTERN.match(result)

    @pytest.mark.parametrize(
        "bad", ["", "  ", "has space", "-lead", "_lead", ".lead", None, 7, "x" * 65]
    )
    def test_invalid(self, bad):
        with pytest.raises(ValidationError):
            ensure_id(bad, "id")


class TestEnsureNameAndMemo:
    def test_name_strips_and_bounds(self):
        assert ensure_name(" Cash ", "name") == "Cash"
        with pytest.raises(ValidationError):
            ensure_name("", "name")
        with pytest.raises(ValidationError, match="120"):
            ensure_name("n" * 121, "name")

    def test_memo_optional(self):
        assert ensure_memo(None) == ""
        assert ensure_memo("") == ""
        assert ensure_memo(" hi  ") == "hi"

    def test_memo_must_be_string_and_bounded(self):
        with pytest.raises(ValidationError):
            ensure_memo(42)
        with pytest.raises(ValidationError, match=str(MAX_MEMO_LENGTH)):
            ensure_memo("m" * (MAX_MEMO_LENGTH + 1))


class TestEnsureChoice:
    def test_lowercases(self):
        assert ensure_choice("ASSET", "type", ACCOUNT_TYPES) == "asset"

    @pytest.mark.parametrize("bad", ["", "bitcoin", None, 3])
    def test_rejects(self, bad):
        with pytest.raises(ValidationError, match="must be one of"):
            ensure_choice(bad, "type", ACCOUNT_TYPES)


class TestShapes:
    def test_ensure_mapping_and_list(self):
        assert ensure_mapping({"a": 1}, "x") == {"a": 1}
        assert ensure_list([1], "x") == [1]
        with pytest.raises(ValidationError, match="object"):
            ensure_mapping([1], "x")
        with pytest.raises(ValidationError, match="list"):
            ensure_list({"a": 1}, "x")

    def test_check_unknown_keys(self):
        check_unknown_keys({"a": 1}, ["a"], "cfg")  # no raise
        with pytest.raises(ValidationError, match="unknown key"):
            check_unknown_keys({"a": 1, "b": 2, "c": 3}, ["a"], "cfg")

    def test_normal_balance_covers_all_types(self):
        assert set(NORMAL_BALANCE) == set(ACCOUNT_TYPES)


class TestErrorCollector:
    def test_collects_multiple_errors(self):
        errors = ErrorCollector()
        assert errors.catch("a", ensure_id, "", "a") is None
        assert errors.catch("b", ensure_name, "", "b") is None
        assert errors.ok is False
        assert len(errors.errors) == 2
        with pytest.raises(ValidationError, match="invalid input"):
            errors.raise_if_failed("invalid input")

    def test_success_passes_through(self):
        errors = ErrorCollector()
        assert errors.catch("a", ensure_id, "cash", "a") == "cash"
        assert errors.ok is True
        errors.raise_if_failed("nope")  # does not raise
