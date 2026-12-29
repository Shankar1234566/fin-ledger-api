"""Exception hierarchy for fin-ledger-api.

Every error carries a stable ``code`` so API layers (HTTP handlers, the CLI,
batch jobs) can map failures to responses without string matching.
"""

from __future__ import annotations


class LedgerError(Exception):
    """Base class for every ledger failure."""

    code = "ledger_error"

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field

    def to_dict(self) -> dict:
        payload = {"error": self.code, "message": self.message}
        if self.field is not None:
            payload["field"] = self.field
        return payload

    def __str__(self) -> str:  # pragma: no cover - trivial
        if self.field:
            return f"{self.message} ({self.field})"
        return self.message


class ValidationError(LedgerError):
    """Malformed input: bad ids, currencies, amounts or memos."""

    code = "validation_error"


class DuplicateError(LedgerError):
    """An account or entry id is already in use."""

    code = "duplicate_error"


class NotFoundError(LedgerError):
    """Referenced account or entry does not exist."""

    code = "not_found"


class CurrencyError(LedgerError):
    """A currency problem: unknown code or cross-currency posting."""

    code = "currency_error"


class BalanceError(LedgerError):
    """An operation would break the books (e.g. voiding a missing entry)."""

    code = "balance_error"


class ReconciliationError(LedgerError):
    """Reconciliation input is unusable (statement without accounts, ...)."""

    code = "reconciliation_error"


class SerializationError(LedgerError):
    """A ledger document is corrupt or structurally invalid."""

    code = "serialization_error"
