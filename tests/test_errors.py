"""Error hierarchy: stable codes and JSON-safe payloads."""

import pytest

from src.errors import (
    BalanceError,
    CurrencyError,
    DuplicateError,
    LedgerError,
    NotFoundError,
    ReconciliationError,
    SerializationError,
    ValidationError,
)


def test_base_is_root_of_all_errors():
    for cls in (
        ValidationError,
        DuplicateError,
        NotFoundError,
        CurrencyError,
        BalanceError,
        ReconciliationError,
        SerializationError,
    ):
        assert issubclass(cls, LedgerError)
        assert issubclass(cls, Exception)


@pytest.mark.parametrize(
    "cls,code",
    [
        (LedgerError, "ledger_error"),
        (ValidationError, "validation_error"),
        (DuplicateError, "duplicate_error"),
        (NotFoundError, "not_found"),
        (CurrencyError, "currency_error"),
        (BalanceError, "balance_error"),
        (ReconciliationError, "reconciliation_error"),
        (SerializationError, "serialization_error"),
    ],
)
def test_stable_codes(cls, code):
    assert cls("boom").code == code


def test_to_dict_includes_field_when_present():
    error = ValidationError("bad amount", field="amount")
    assert error.to_dict() == {
        "error": "validation_error",
        "message": "bad amount",
        "field": "amount",
    }
    assert "field" not in LedgerError("plain").to_dict()


def test_str_appends_field():
    assert str(ValidationError("bad", field="x")) == "bad (x)"
    assert str(LedgerError("plain")) == "plain"


def test_message_attribute():
    assert LedgerError("hello").message == "hello"
    assert ValidationError("oops").message == "oops"
