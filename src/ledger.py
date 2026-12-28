from decimal import Decimal
from typing import Dict, List
from .models import Account, Entry

class LedgerError(Exception):
    pass

class Ledger:
    def __init__(self) -> None:
        self.accounts: Dict[str, Account] = {}
        self.entries: List[Entry] = []

    def create_account(self, account_id: str, name: str, currency: str = 'INR') -> Account:
        if account_id in self.accounts:
            raise LedgerError(f'Account {account_id} already exists')
        acct = Account(account_id=account_id, name=name, currency=currency)
        self.accounts[account_id] = acct
        return acct

    def post_entry(self, entry_id: str, debit_id: str, credit_id: str, amount: Decimal, memo: str = '') -> Entry:
        if amount <= Decimal('0.00'):
            raise LedgerError('Amount must be positive')
        if debit_id not in self.accounts or credit_id not in self.accounts:
            raise LedgerError('Both accounts must exist')
        if debit_id == credit_id:
            raise LedgerError('Debit and credit accounts must differ')
        self.accounts[debit_id].balance -= amount
        self.accounts[credit_id].balance += amount
        entry = Entry(entry_id, debit_id, credit_id, amount, memo)
        self.entries.append(entry)
        return entry

    def trial_balance(self) -> Decimal:
        return sum((a.balance for a in self.accounts.values()), Decimal('0.00'))
