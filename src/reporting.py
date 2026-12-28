"""Deterministic ledger reporting helpers."""
import csv
from io import StringIO
from .ledger import Ledger

def export_summary(ledger: Ledger) -> dict:
    return {
        "accounts": {key: str(value.balance) for key, value in sorted(ledger.accounts.items())},
        "entry_count": len(ledger.entries),
        "trial_balance": str(ledger.trial_balance()),
        "integrity_verified": ledger.verify_integrity(),
    }

def export_entries_csv(ledger: Ledger) -> str:
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["entry_id", "debit_account", "credit_account", "amount", "memo", "timestamp"])
    for entry in ledger.entries:
        writer.writerow([entry.entry_id, entry.debit_account, entry.credit_account,
                         str(entry.amount), entry.memo, entry.timestamp])
    return buffer.getvalue()