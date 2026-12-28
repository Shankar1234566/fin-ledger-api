from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

@dataclass
class Account:
    account_id: str
    name: str
    currency: str = 'INR'
    balance: Decimal = Decimal('0.00')

@dataclass
class Entry:
    entry_id: str
    debit_account: str
    credit_account: str
    amount: Decimal
    memo: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
