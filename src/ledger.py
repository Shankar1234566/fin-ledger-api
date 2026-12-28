"""In-memory double-entry ledger with validation and atomic posting."""
from decimal import Decimal
from threading import RLock
from typing import Dict, List
from .models import Account, Entry

class LedgerError(ValueError):
    """Raised when a ledger operation would violate an accounting invariant."""

class Ledger:
    def __init__(self) -> None:
        self.accounts: Dict[str, Account] = {}
        self.entries: List[Entry] = []
        self._entry_ids = set()
        self._lock = RLock()

    def create_account(self, account_id: str, name: str, currency: str = "INR") -> Account:
        if not account_id or not account_id.strip():
            raise LedgerError("Account id is required")
        if not name or not name.strip():
            raise LedgerError("Account name is required")
        if len(currency) != 3 or not currency.isalpha():
            raise LedgerError("Currency must be a three-letter code")
        with self._lock:
            if account_id in self.accounts:
                raise LedgerError(f"Account {account_id} already exists")
            account = Account(account_id, name.strip(), currency.upper())
            self.accounts[account_id] = account
            return account

    def post_entry(self, entry_id: str, debit_id: str, credit_id: str,
                   amount: Decimal, memo: str = "") -> Entry:
        if not entry_id or not entry_id.strip():
            raise LedgerError("Entry id is required")
        try:
            amount = Decimal(str(amount))
        except Exception as exc:
            raise LedgerError("Amount must be a valid decimal") from exc
        if not amount.is_finite() or amount <= Decimal("0"):
            raise LedgerError("Amount must be finite and positive")
        if amount.as_tuple().exponent < -2:
            raise LedgerError("INR ledger supports at most two decimal places")
        with self._lock:
            if entry_id in self._entry_ids:
                raise LedgerError(f"Entry {entry_id} already exists")
            if debit_id not in self.accounts or credit_id not in self.accounts:
                raise LedgerError("Both accounts must exist")
            if debit_id == credit_id:
                raise LedgerError("Debit and credit accounts must differ")
            debit = self.accounts[debit_id]
            credit = self.accounts[credit_id]
            if debit.currency != credit.currency:
                raise LedgerError("Cross-currency entries require an exchange workflow")
            # Validate every condition before mutating either balance.
            debit.balance -= amount
            credit.balance += amount
            entry = Entry(entry_id, debit_id, credit_id, amount, memo.strip())
            self.entries.append(entry)
            self._entry_ids.add(entry_id)
            return entry

    def balance_for(self, account_id: str) -> Decimal:
        try:
            return self.accounts[account_id].balance
        except KeyError as exc:
            raise LedgerError(f"Unknown account: {account_id}") from exc

    def trial_balance(self) -> Decimal:
        with self._lock:
            return sum((a.balance for a in self.accounts.values()), Decimal("0.00"))

    def verify_integrity(self) -> bool:
        with self._lock:
            return (len(self.entries) == len(self._entry_ids)
                    and len(self._entry_ids) == len(set(self._entry_ids))
                    and self.trial_balance() == Decimal("0.00"))