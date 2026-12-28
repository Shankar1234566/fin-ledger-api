from decimal import Decimal
import pytest
from src.ledger import Ledger, LedgerError
from src.reporting import export_summary, export_entries_csv

def sample():
    ledger = Ledger()
    ledger.create_account("cash", "Cash")
    ledger.create_account("revenue", "Revenue")
    return ledger

def test_post_entry_preserves_zero_trial_balance():
    ledger = sample()
    ledger.post_entry("e1", "cash", "revenue", Decimal("250.00"), "Sale")
    assert ledger.balance_for("cash") == Decimal("-250.00")
    assert ledger.balance_for("revenue") == Decimal("250.00")
    assert ledger.trial_balance() == Decimal("0.00")
    assert ledger.verify_integrity()

@pytest.mark.parametrize("amount", ["0", "-1", "NaN", "Infinity", "1.001"])
def test_rejects_invalid_amount_without_mutating_accounts(amount):
    ledger = sample()
    with pytest.raises(LedgerError):
        ledger.post_entry("e1", "cash", "revenue", Decimal(amount))
    assert ledger.balance_for("cash") == Decimal("0.00")
    assert ledger.balance_for("revenue") == Decimal("0.00")

def test_duplicate_entry_is_rejected():
    ledger = sample()
    ledger.post_entry("e1", "cash", "revenue", Decimal("1.00"))
    with pytest.raises(LedgerError, match="already exists"):
        ledger.post_entry("e1", "cash", "revenue", Decimal("2.00"))
    assert len(ledger.entries) == 1

def test_invalid_accounts_and_same_account_are_rejected():
    ledger = sample()
    with pytest.raises(LedgerError):
        ledger.post_entry("e1", "missing", "revenue", Decimal("1.00"))
    with pytest.raises(LedgerError):
        ledger.post_entry("e2", "cash", "cash", Decimal("1.00"))

def test_currency_mismatch_is_rejected():
    ledger = Ledger()
    ledger.create_account("inr", "INR", "INR")
    ledger.create_account("usd", "USD", "USD")
    with pytest.raises(LedgerError, match="Cross-currency"):
        ledger.post_entry("e1", "inr", "usd", Decimal("1.00"))

def test_reports_include_integrity_and_csv_header():
    ledger = sample()
    ledger.post_entry("e1", "cash", "revenue", Decimal("4.50"), "invoice")
    assert export_summary(ledger)["integrity_verified"] is True
    assert "entry_id,debit_account,credit_account,amount,memo,timestamp" in export_entries_csv(ledger)