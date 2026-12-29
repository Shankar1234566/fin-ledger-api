"""fin-ledger-api: a double-entry financial ledger engine.

Public API::

    from src import Ledger, LedgerError, reconcile, export_summary

    ledger = Ledger()
    ledger.create_account("cash", "Cash", account_type="asset")
    ledger.create_account("sales", "Sales", account_type="revenue")
    ledger.post_entry("e1", "cash", "sales", "250.00", memo="Sale")
    assert ledger.is_balanced()
"""

__version__ = "1.0.0"

from .api import LedgerApp, create_server, serve
from .audit import AuditEvent, AuditLog
from .errors import (
    BalanceError,
    CurrencyError,
    DuplicateError,
    LedgerError,
    NotFoundError,
    ReconciliationError,
    SerializationError,
    ValidationError,
)
from .importers import export_entries_csv, import_entries_csv, parse_entries_csv
from .ledger import Ledger
from .models import Account, Entry
from .money import CURRENCIES, format_amount, parse_amount, quantize
from .reconciliation import ReconciliationReport, reconcile, verify_trial_balance
from .reporting import (
    balance_sheet,
    export_summary,
    income_statement,
    trial_balance_report,
)
from .serialization import from_document, load_ledger, save_ledger, to_document
from .words import amount_in_words, number_to_words

__all__ = [
    "__version__",
    "Ledger",
    "Account",
    "Entry",
    "LedgerError",
    "ValidationError",
    "DuplicateError",
    "NotFoundError",
    "CurrencyError",
    "BalanceError",
    "ReconciliationError",
    "SerializationError",
    "reconcile",
    "ReconciliationReport",
    "verify_trial_balance",
    "export_summary",
    "trial_balance_report",
    "income_statement",
    "balance_sheet",
    "AuditLog",
    "AuditEvent",
    "to_document",
    "from_document",
    "save_ledger",
    "load_ledger",
    "parse_amount",
    "quantize",
    "format_amount",
    "CURRENCIES",
    "LedgerApp",
    "create_server",
    "serve",
    "amount_in_words",
    "number_to_words",
    "parse_entries_csv",
    "import_entries_csv",
    "export_entries_csv",
]
