"""Domain model: accounts and journal entries.

Both dataclasses validate themselves on construction, so an object that exists
is always usable - the ledger layer never has to re-check field by field.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Mapping

from .errors import ValidationError
from .money import DEFAULT_CURRENCY, ZERO, normalize_currency, quantize, to_decimal
from .validation import NORMAL_BALANCE, ACCOUNT_TYPES, check_unknown_keys, ensure_choice, ensure_id, ensure_memo, ensure_name

ENTRY_STATUSES: tuple[str, ...] = ("posted", "void")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Account:
    """A ledger account with a running balance.

    ``balance`` is maintained as debits minus credits (double-entry sign
    convention); use :meth:`signed_balance` for the natural-balance reading.
    """

    account_id: str
    name: str
    currency: str = DEFAULT_CURRENCY
    account_type: str = "asset"
    balance: Decimal = ZERO
    created_at: datetime = field(default_factory=_utc_now)
    active: bool = True

    def __post_init__(self) -> None:
        self.account_id = ensure_id(self.account_id, "account.account_id")
        self.name = ensure_name(self.name, "account.name")
        self.currency = normalize_currency(self.currency, "account.currency")
        self.account_type = ensure_choice(self.account_type, "account.account_type", ACCOUNT_TYPES)
        self.balance = quantize(to_decimal(self.balance, "account.balance"), self.currency)
        if not isinstance(self.active, bool):
            raise ValidationError("account.active must be a boolean", field="account.active")
        if self.created_at.tzinfo is None:
            self.created_at = self.created_at.replace(tzinfo=timezone.utc)

    @property
    def normal_balance(self) -> str:
        """``'debit'`` or ``'credit'`` - the side that increases this account."""
        return NORMAL_BALANCE[self.account_type]

    def signed_balance(self) -> Decimal:
        """Balance in the account's natural direction (credit accounts negate)."""
        if self.normal_balance == "credit":
            return -self.balance
        return self.balance

    def apply(self, amount: Decimal, side: str) -> None:
        """Apply a debit or credit to this account (quantized to its currency)."""
        if side not in ("debit", "credit"):
            raise ValidationError(f"side must be debit or credit, got {side!r}", field="side")
        delta = quantize(amount, self.currency)
        self.balance = quantize(
            self.balance + (delta if side == "debit" else -delta), self.currency
        )

    def to_dict(self) -> dict:
        return {
            "account_id": self.account_id,
            "name": self.name,
            "currency": self.currency,
            "account_type": self.account_type,
            "balance": str(self.balance),
            "created_at": self.created_at.isoformat(),
            "active": self.active,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Account":
        if not isinstance(data, Mapping):
            raise ValidationError("account must be an object", field="account")
        check_unknown_keys(
            dict(data),
            ("account_id", "name", "currency", "account_type", "balance", "created_at", "active"),
            "account",
        )
        if "account_id" not in data or "name" not in data:
            raise ValidationError("account requires account_id and name", field="account")
        created = data.get("created_at")
        if isinstance(created, str):
            try:
                created = datetime.fromisoformat(created)
            except ValueError:
                raise ValidationError(
                    f"account.created_at must be ISO-8601, got {created!r}",
                    field="account.created_at",
                ) from None
        return cls(
            account_id=data["account_id"],
            name=data["name"],
            currency=data.get("currency", DEFAULT_CURRENCY),
            account_type=data.get("account_type", "asset"),
            balance=to_decimal(data.get("balance", 0), "account.balance"),
            created_at=created or _utc_now(),
            active=data.get("active", True),
        )


@dataclass(frozen=True)
class Entry:
    """One immutable double-entry journal entry (debit + credit of one amount).

    Frozen so a posted entry can never be edited in place: corrections are made
    by voiding the entry and posting a new one (see ``Ledger.void_entry``).
    """

    entry_id: str
    debit_account: str
    credit_account: str
    amount: Decimal
    memo: str = ""
    timestamp: str = field(default_factory=lambda: _utc_now().isoformat())
    status: str = "posted"
    posted_by: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "entry_id", ensure_id(self.entry_id, "entry.entry_id"))
        object.__setattr__(
            self, "debit_account", ensure_id(self.debit_account, "entry.debit_account")
        )
        object.__setattr__(
            self, "credit_account", ensure_id(self.credit_account, "entry.credit_account")
        )
        if self.debit_account == self.credit_account:
            raise ValidationError(
                "debit and credit accounts must differ", field="entry.credit_account"
            )
        object.__setattr__(self, "amount", to_decimal(self.amount, "entry.amount"))
        if self.amount <= 0:
            raise ValidationError("amount must be positive", field="entry.amount")
        object.__setattr__(self, "memo", ensure_memo(self.memo))
        object.__setattr__(
            self, "status", ensure_choice(self.status, "entry.status", ENTRY_STATUSES)
        )
        if not isinstance(self.posted_by, str):
            raise ValidationError("entry.posted_by must be a string", field="entry.posted_by")
        if isinstance(self.timestamp, datetime):
            object.__setattr__(self, "timestamp", self.timestamp.isoformat())

    @property
    def is_posted(self) -> bool:
        return self.status == "posted"

    def is_void(self) -> bool:
        return self.status == "void"

    def to_dict(self) -> dict:
        return {
            "entry_id": self.entry_id,
            "debit_account": self.debit_account,
            "credit_account": self.credit_account,
            "amount": str(self.amount),
            "memo": self.memo,
            "timestamp": self.timestamp,
            "status": self.status,
            "posted_by": self.posted_by,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Entry":
        if not isinstance(data, Mapping):
            raise ValidationError("entry must be an object", field="entry")
        check_unknown_keys(
            dict(data),
            (
                "entry_id",
                "debit_account",
                "credit_account",
                "amount",
                "memo",
                "timestamp",
                "status",
                "posted_by",
            ),
            "entry",
        )
        required = ("entry_id", "debit_account", "credit_account", "amount")
        missing = [key for key in required if key not in data]
        if missing:
            raise ValidationError(
                f"entry is missing: {', '.join(missing)}", field="entry"
            )
        return cls(
            entry_id=data["entry_id"],
            debit_account=data["debit_account"],
            credit_account=data["credit_account"],
            amount=to_decimal(data["amount"], "entry.amount"),
            memo=data.get("memo", ""),
            timestamp=data.get("timestamp") or _utc_now().isoformat(),
            status=data.get("status", "posted"),
            posted_by=data.get("posted_by", ""),
        )
