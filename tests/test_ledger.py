from decimal import Decimal
import pytest
from src.ledger import Ledger, LedgerError
from src.reporting import export_summary

def test_post_entry_balances():
    l = Ledger()
    l.create_account('cash', 'Cash')
    l.create_account('rev', 'Revenue')
    l.post_entry('e1', 'cash', 'rev', Decimal('250.00'), 'Sale')
    assert l.trial_balance() == Decimal('0.00')

def test_rejects_negative_amount():
    l = Ledger()
    l.create_account('a', 'A')
    l.create_account('b', 'B')
    with pytest.raises(LedgerError):
        l.post_entry('e1', 'a', 'b', Decimal('-10.00'))

def test_export_summary():
    l = Ledger()
    l.create_account('a', 'A')
    assert export_summary(l)['entry_count'] == 0
