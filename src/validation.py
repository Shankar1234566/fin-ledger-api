"""Input validation helpers shared by the ledger, CLI and serialization layers.

All validators raise :class:`src.errors.ValidationError` with a ``field`` name
so callers can point at the exact problem instead of "something is wrong".
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from .errors import ValidationError

#: Account/entry ids: letters, digits, ``_``, ``-``, ``.`` (no spaces).
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")

ACCOUNT_TYPES: tuple[str, ...] = ("asset", "liability", "equity", "revenue", "expense")

#: Natural balance side for each account type (debit-positive / credit-positive).
NORMAL_BALANCE: dict[str, str] = {
    "asset": "debit",
    "expense": "debit",
    "liability": "credit",
    "equity": "credit",
    "revenue": "credit",
}

MAX_MEMO_LENGTH = 500
MAX_NAME_LENGTH = 120


def ensure_id(value: Any, path: str) -> str:
    """Return ``value`` as a well-formed identifier (no spaces, no symbols)."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{path} must be a non-empty string", field=path)
    text = value.strip()
    if not ID_PATTERN.match(text):
        raise ValidationError(
            f"{path} must start with a letter or digit and contain only "
            f"letters, digits, '_', '-' or '.'; got {value!r}",
            field=path,
        )
    if len(text) > 64:
        raise ValidationError(f"{path} must be at most 64 characters, got {len(text)}", field=path)
    return text


def ensure_name(value: Any, path: str) -> str:
    """Return ``value`` as a non-empty display name."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{path} must be a non-empty string", field=path)
    text = value.strip()
    if len(text) > MAX_NAME_LENGTH:
        raise ValidationError(
            f"{path} must be at most {MAX_NAME_LENGTH} characters, got {len(text)}", field=path
        )
    return text


def ensure_memo(value: Any, path: str = "memo") -> str:
    """Return ``value`` as a memo (optional, but bounded and a string)."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{path} must be a string, got {type(value).__name__}", field=path)
    text = value.strip()
    if len(text) > MAX_MEMO_LENGTH:
        raise ValidationError(
            f"{path} must be at most {MAX_MEMO_LENGTH} characters, got {len(text)}", field=path
        )
    return text


def ensure_choice(value: Any, path: str, choices: Iterable[str]) -> str:
    """Return ``value`` lower-cased if it is one of ``choices``."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{path} must be one of: {', '.join(choices)}", field=path)
    text = value.strip().lower()
    allowed = tuple(choices)
    if text not in allowed:
        raise ValidationError(
            f"{path} must be one of: {', '.join(allowed)}; got {value!r}", field=path
        )
    return text


def ensure_mapping(value: Any, path: str) -> dict:
    if not isinstance(value, dict):
        raise ValidationError(f"{path} must be an object, got {type(value).__name__}", field=path)
    return value


def ensure_list(value: Any, path: str) -> list:
    if not isinstance(value, list):
        raise ValidationError(f"{path} must be a list, got {type(value).__name__}", field=path)
    return value


def check_unknown_keys(data: dict, allowed: Iterable[str], path: str) -> None:
    """Reject unexpected keys so typos fail fast instead of being ignored."""
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise ValidationError(
            f"{path} has unknown key(s): {', '.join(unknown)}; "
            f"allowed: {', '.join(sorted(allowed))}",
            field=path,
        )


class ErrorCollector:
    """Collect every validation problem before raising once."""

    def __init__(self) -> None:
        self.errors: list[ValidationError] = []

    def catch(self, path: str, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ValidationError as error:
            self.errors.append(error)
            return None

    @property
    def ok(self) -> bool:
        return not self.errors

    def raise_if_failed(self, summary: str) -> None:
        if self.errors:
            detail = "; ".join(str(error) for error in self.errors)
            raise ValidationError(f"{summary}: {detail}")
