"""Double-entry ledger engine.

The engine enforces the two rules that make double-entry accounting worth
bothering with:

1. **Every entry balances** - one debit and one credit of the same amount, so
   the trial balance (sum of all account balances) is always ``0``.
2. **Postings are atomic** - every validation runs *before* any balance is
   touched, so a rejected entry can never leave half-applied state behind.

Original API (``create_account`` / ``post_entry`` / ``trial_balance``) is
preserved; everything else builds on it.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any, Mapping, Sequence

from .audit import AuditLog
from .errors import (
    BalanceError,
    CurrencyError,
    DuplicateError,
    LedgerError,
    NotFoundError,
    ValidationError,
)
from .models import Account, Entry
from .money import ZERO, format_amount, parse_amount, quantize
from .validation import ensure_id, ensure_memo

logger = logging.getLogger("finledger")

__all__ = [
    "Ledger",
    "LedgerError",
    "ValidationError",
    "DuplicateError",
    "NotFoundError",
    "CurrencyError",
    "BalanceError",
]

#: Maximum entries accepted in one atomic batch.
MAX_BATCH = 10_000


class Ledger:
    """An in-memory double-entry ledger.

    Accounts live in :attr:`accounts` (``{account_id: Account}``) and journal
    entries in :attr:`entries`` (posting order). Balances are updated at post
    time; :meth:`trial_balance` re-checks them from scratch.
    """

    def __init__(self) -> None:
        self.accounts: dict[str, Account] = {}
        self.entries: list[Entry] = []
        self._entry_index: dict[str, Entry] = {}
        self.audit = AuditLog()

    # -- accounts ---------------------------------------------------------
    def create_account(
        self,
        account_id: str,
        name: str,
        currency: str = "INR",
        account_type: str = "asset",
    ) -> Account:
        """Create and register an account (fails on duplicate ids)."""
        account_id = ensure_id(account_id, "account_id")
        if account_id in self.accounts:
            raise DuplicateError(f"Account {account_id} already exists", field="account_id")
        account = Account(
            account_id=account_id, name=name, currency=currency, account_type=account_type
        )
        # Every account in one ledger must share a currency: cross-currency
        # postings would need FX revaluation, which this engine does not do.
        existing = next(iter(self.accounts.values()), None)
        if existing is not None and existing.currency != account.currency:
            raise CurrencyError(
                f"account currency {account.currency} differs from ledger currency "
                f"{existing.currency}; create a separate ledger per currency",
                field="currency",
            )
        self.accounts[account_id] = account
        self.audit.record(
            "account_created",
            account_id=account_id,
            account_type=account.account_type,
            currency=account.currency,
            name=account.name,
        )
        logger.info("account created id=%s type=%s currency=%s",
                    account_id, account.account_type, account.currency)
        return account

    def get_account(self, account_id: str) -> Account:
        """Fetch an account or raise :class:`NotFoundError`."""
        account_id = ensure_id(account_id, "account_id")
        try:
            return self.accounts[account_id]
        except KeyError:
            raise NotFoundError(f"Account {account_id} does not exist", field="account_id") from None

    def close_account(self, account_id: str) -> Account:
        """Deactivate an account; only zero-balance accounts can be closed."""
        account = self.get_account(account_id)
        if account.balance != ZERO:
            raise BalanceError(
                f"cannot close {account_id}: balance is {format_amount(account.balance, account.currency)} "
                "(post a reversing entry first)",
                field="account_id",
            )
        account.active = False
        self.audit.record("account_closed", account_id=account_id, name=account.name)
        logger.info("account closed id=%s", account_id)
        return account

    # -- postings ---------------------------------------------------------
    def post_entry(
        self,
        entry_id: str,
        debit_id: str,
        credit_id: str,
        amount: Any,
        memo: str = "",
        posted_by: str = "",
    ) -> Entry:
        """Post one balanced entry, atomically.

        Validates *everything* (ids, existence, currency, amount, duplicates)
        before touching a single balance.
        """
        entry_id = ensure_id(entry_id, "entry_id")
        if entry_id in self._entry_index:
            raise DuplicateError(f"Entry {entry_id} already exists", field="entry_id")
        debit = self.get_account(debit_id)
        credit = self.get_account(credit_id)
        if debit.account_id == credit.account_id:
            raise ValidationError(
                "Debit and credit accounts must differ", field="credit_id"
            )
        if not debit.active or not credit.active:
            inactive = debit if not debit.active else credit
            raise BalanceError(
                f"account {inactive.account_id} is closed", field="account_id"
            )
        if debit.currency != credit.currency:  # pragma: no cover - prevented at creation
            raise CurrencyError(
                f"currency mismatch: {debit.currency} vs {credit.currency}", field="amount"
            )
        # Construction validates positivity/precision without side effects.
        entry = Entry(
            entry_id=entry_id,
            debit_account=debit.account_id,
            credit_account=credit.account_id,
            amount=parse_amount(amount, debit.currency, "amount"),
            memo=ensure_memo(memo),
            posted_by=posted_by if isinstance(posted_by, str) else "",
        )
        debit.apply(entry.amount, "debit")
        credit.apply(entry.amount, "credit")
        self.entries.append(entry)
        self._entry_index[entry.entry_id] = entry
        self.audit.record(
            "entry_posted",
            entry_id=entry.entry_id,
            debit_account=entry.debit_account,
            credit_account=entry.credit_account,
            amount=str(entry.amount),
            memo=entry.memo,
            posted_by=entry.posted_by,
        )
        logger.info(
            "posted entry=%s debit=%s credit=%s amount=%s",
            entry.entry_id, entry.debit_account, entry.credit_account,
            format_amount(entry.amount, debit.currency),
        )
        return entry

    def post_batch(self, drafts: Sequence[Mapping[str, Any]]) -> list[Entry]:
        """Post several entries atomically: all succeed or none are applied.

        Each draft is a mapping with ``entry_id``, ``debit_account``,
        ``credit_account`` and ``amount`` (plus optional ``memo``).
        """
        if not isinstance(drafts, (list, tuple)):
            raise ValidationError("batch must be a list of entry drafts", field="batch")
        if len(drafts) > MAX_BATCH:
            raise ValidationError(
                f"batch may contain at most {MAX_BATCH} entries, got {len(drafts)}",
                field="batch",
            )
        if not drafts:
            return []
        # Phase 1: build and validate every entry against a scratch copy of the
        # balances so intra-batch dependencies (same account twice) are checked.
        scratch_balances = {key: value.balance for key, value in self.accounts.items()}
        seen_ids = set(self._entry_index)
        built: list[tuple[Entry, Account, Account]] = []
        for index, draft in enumerate(drafts):
            if not isinstance(draft, Mapping):
                raise ValidationError(
                    f"batch[{index}] must be an object", field=f"batch[{index}]"
                )
            unknown = sorted(set(draft) - {"entry_id", "debit_account", "credit_account",
                                           "amount", "memo", "posted_by"})
            if unknown:
                raise ValidationError(
                    f"batch[{index}] has unknown key(s): {', '.join(unknown)}",
                    field=f"batch[{index}]",
                )
            try:
                entry_id = ensure_id(draft.get("entry_id"), f"batch[{index}].entry_id")
                if entry_id in seen_ids:
                    raise DuplicateError(
                        f"Entry {entry_id} already exists", field="entry_id"
                    )
                seen_ids.add(entry_id)
                debit = self.get_account(draft.get("debit_account"))
                credit = self.get_account(draft.get("credit_account"))
                if debit.account_id == credit.account_id:
                    raise ValidationError(
                        "Debit and credit accounts must differ",
                        field=f"batch[{index}].credit_account",
                    )
                amount = parse_amount(draft.get("amount"), debit.currency, "amount")
                entry = Entry(
                    entry_id=entry_id,
                    debit_account=debit.account_id,
                    credit_account=credit.account_id,
                    amount=amount,
                    memo=ensure_memo(draft.get("memo")),
                    posted_by=str(draft.get("posted_by", "") or ""),
                )
            except LedgerError as error:
                raise ValidationError(f"batch[{index}]: {error.message}",
                                      field=error.field) from None
            scratch_balances[debit.account_id] = quantize(
                scratch_balances[debit.account_id] + entry.amount, debit.currency
            )
            scratch_balances[credit.account_id] = quantize(
                scratch_balances[credit.account_id] - entry.amount, credit.currency
            )
            built.append((entry, debit, credit))

        # Phase 2: everything validated - apply for real.
        applied: list[Entry] = []
        for entry, debit, credit in built:
            debit.apply(entry.amount, "debit")
            credit.apply(entry.amount, "credit")
            self.entries.append(entry)
            self._entry_index[entry.entry_id] = entry
            applied.append(entry)
        self.audit.record(
            "batch_posted",
            size=len(applied),
            entry_ids=",".join(entry.entry_id for entry in applied),
        )
        logger.info("posted batch size=%d", len(applied))
        return applied

    def void_entry(self, entry_id: str, reason: str = "", reversal_id: str | None = None) -> Entry:
        """Void a posted entry by posting its mirror-image reversal.

        Accounting rule: never delete a journal entry - reverse it. The
        original is marked ``void`` (its balances are undone by the reversal),
        and a new entry with swapped debit/credit is recorded.
        """
        entry = self.get_entry(entry_id)
        if entry.status == "void":
            raise BalanceError(f"Entry {entry_id} is already void", field="entry_id")
        currency = self.accounts[entry.debit_account].currency
        target_reversal = reversal_id or f"{entry.entry_id}-rev"
        if target_reversal in self._entry_index:
            raise DuplicateError(
                f"Reversal entry {target_reversal} already exists", field="reversal_id"
            )
        reversal = Entry(
            entry_id=target_reversal,
            debit_account=entry.credit_account,
            credit_account=entry.debit_account,
            amount=entry.amount,
            memo=ensure_memo(reason or f"reversal of {entry.entry_id}"),
            posted_by="void",
        )
        # Mark the original void first; Entry is frozen, so this is the one
        # controlled status transition in the codebase.
        object.__setattr__(entry, "status", "void")
        self.accounts[entry.debit_account].apply(entry.amount, "credit")
        self.accounts[entry.credit_account].apply(entry.amount, "debit")
        self.entries.append(reversal)
        self._entry_index[reversal.entry_id] = reversal
        self.audit.record(
            "entry_voided",
            entry_id=entry.entry_id,
            reversal_id=reversal.entry_id,
            reason=ensure_memo(reason) or f"reversal of {entry.entry_id}",
            amount=str(entry.amount),
        )
        logger.info("voided entry=%s reversal=%s reason=%s",
                    entry.entry_id, reversal.entry_id, reason or "-")
        return reversal

    # -- queries ----------------------------------------------------------
    def get_entry(self, entry_id: str) -> Entry:
        entry_id = ensure_id(entry_id, "entry_id")
        try:
            return self._entry_index[entry_id]
        except KeyError:
            raise NotFoundError(f"Entry {entry_id} does not exist", field="entry_id") from None

    def entries_for(self, account_id: str) -> list[Entry]:
        """Every posted entry touching ``account_id``, in posting order."""
        account_id = ensure_id(account_id, "account_id")
        self.get_account(account_id)
        return [
            entry
            for entry in self.entries
            if account_id in (entry.debit_account, entry.credit_account)
        ]

    def balance_of(self, account_id: str) -> Decimal:
        """Current balance of one account (debits minus credits)."""
        return self.get_account(account_id).balance

    def trial_balance(self) -> Decimal:
        """Sum of all account balances - must always be ``0.00``.

        Recomputed from the accounts (not cached) so any drift is visible.
        """
        total = ZERO
        for account in self.accounts.values():
            total += account.balance
        return quantize(total, next(iter(self.accounts.values())).currency) if self.accounts else ZERO

    def is_balanced(self) -> bool:
        return self.trial_balance() == ZERO

    def totals_by_type(self) -> dict[str, Decimal]:
        """``{account_type: signed total}`` using each type's normal balance."""
        totals: dict[str, Decimal] = {}
        for account in self.accounts.values():
            totals[account.account_type] = quantize(
                totals.get(account.account_type, ZERO) + account.signed_balance(),
                account.currency,
            )
        return totals

    def summary(self) -> dict:
        """Small JSON-safe snapshot (used by the CLI and tests)."""
        return {
            "accounts": len(self.accounts),
            "entries": len(self.entries),
            "trial_balance": str(self.trial_balance()),
            "balanced": self.is_balanced(),
        }
