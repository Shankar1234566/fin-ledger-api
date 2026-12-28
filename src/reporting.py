from .ledger import Ledger

def export_summary(ledger: Ledger) -> dict:
    return {
        'accounts': {k: str(v.balance) for k, v in ledger.accounts.items()},
        'entry_count': len(ledger.entries),
        'trial_balance': str(ledger.trial_balance()),
    }
