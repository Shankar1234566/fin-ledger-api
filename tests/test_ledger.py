"""Core ledger behaviour: accounts, postings, voids, batches, audit wiring.

The first three tests are the original suite, preserved verbatim.
"""

from decimal import Decimal

import pytest

from src.errors import (
    BalanceError,
    CurrencyError,
    DuplicateError,
    LedgerError,
    NotFoundError,
    ValidationError,
)
from src.ledger import Ledger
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


class TestAccounts:
    def test_create_account_defaults(self):
        ledger = Ledger()
        account = ledger.create_account("cash", "Cash")
        assert account.currency == "INR"
        assert account.account_type == "asset"
        assert account.balance == Decimal("0.00")
        assert account.active is True

    def test_duplicate_account_rejected(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        with pytest.raises(DuplicateError, match="already exists"):
            ledger.create_account("cash", "Cash again")

    def test_mixed_currencies_rejected(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash", currency="INR")
        with pytest.raises(CurrencyError, match="differs from ledger currency"):
            ledger.create_account("usd_cash", "USD Cash", currency="USD")

    def test_account_types(self):
        ledger = Ledger()
        assert ledger.create_account("ar", "Receivable", account_type="asset").normal_balance == "debit"
        assert ledger.create_account("ap", "Payable", account_type="liability").normal_balance == "credit"
        with pytest.raises(ValidationError, match="asset"):
            ledger.create_account("x", "X", account_type="bitcoin")

    def test_invalid_account_ids(self):
        ledger = Ledger()
        for bad in ("", "  ", "has space", "9" * 65, None):
            with pytest.raises(ValidationError):
                ledger.create_account(bad, "Name")

    def test_get_account_missing(self):
        with pytest.raises(NotFoundError, match="ghost"):
            Ledger().get_account("ghost")

    def test_close_account_requires_zero_balance(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        ledger.post_entry("e1", "cash", "sales", "10.00")
        with pytest.raises(BalanceError, match="balance is"):
            ledger.close_account("cash")
        # Drain it first, then closing works and postings are refused.
        ledger.post_entry("e2", "sales", "cash", "10.00")
        ledger.close_account("cash")
        assert ledger.accounts["cash"].active is False
        with pytest.raises(BalanceError, match="closed"):
            ledger.post_entry("e3", "cash", "sales", "1.00")


class TestPostings:
    def test_post_entry_updates_balances(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        entry = ledger.post_entry("e1", "cash", "sales", "250.00", memo="Sale")
        assert ledger.balance_of("cash") == Decimal("250.00")
        assert ledger.balance_of("sales") == Decimal("-250.00")  # credit balance
        assert entry.is_posted
        assert ledger.is_balanced()

    def test_amount_accepted_as_string_int_decimal(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        ledger.post_entry("e1", "cash", "sales", "10")
        ledger.post_entry("e2", "cash", "sales", 5)
        ledger.post_entry("e3", "cash", "sales", Decimal("2.5"))
        assert ledger.balance_of("cash") == Decimal("17.50")

    def test_float_amount_rejected_when_lossy(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        # 0.1 has no exact binary representation -> must be passed as a string.
        with pytest.raises(ValidationError, match="string or Decimal"):
            ledger.post_entry("e1", "cash", "sales", 0.1)
        ledger.post_entry("e2", "cash", "sales", 0.5)  # exact in binary
        assert ledger.balance_of("cash") == Decimal("0.50")

    def test_duplicate_entry_rejected(self):
        ledger = Ledger()
        ledger.create_account("a", "A")
        ledger.create_account("b", "B")
        ledger.post_entry("e1", "a", "b", "1")
        with pytest.raises(DuplicateError, match="e1"):
            ledger.post_entry("e1", "a", "b", "2")

    def test_same_account_rejected(self):
        ledger = Ledger()
        ledger.create_account("a", "A")
        with pytest.raises(ValidationError, match="differ"):
            ledger.post_entry("e1", "a", "a", "1")

    def test_unknown_accounts_rejected_without_side_effects(self):
        ledger = Ledger()
        ledger.create_account("a", "A")
        with pytest.raises(NotFoundError):
            ledger.post_entry("e1", "a", "ghost", "1")
        assert ledger.entries == []
        assert ledger.balance_of("a") == Decimal("0.00")

    def test_rejected_posting_leaves_books_untouched(self):
        ledger = Ledger()
        ledger.create_account("a", "A")
        ledger.create_account("b", "B")
        ledger.post_entry("ok", "a", "b", "100")
        with pytest.raises(LedgerError):
            ledger.post_entry("bad", "a", "b", "-5")
        assert len(ledger.entries) == 1
        assert ledger.balance_of("a") == Decimal("100.00")
        assert ledger.is_balanced()

    def test_zero_amount_rejected(self):
        ledger = Ledger()
        ledger.create_account("a", "A")
        ledger.create_account("b", "B")
        with pytest.raises(ValidationError, match="positive"):
            ledger.post_entry("e1", "a", "b", "0")

    def test_precision_is_quantized_to_currency(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        ledger.post_entry("e1", "cash", "sales", "10.005")  # half-up -> 10.01
        assert ledger.balance_of("cash") == Decimal("10.01")

    def test_entries_for_and_get_entry(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        ledger.create_account("bank", "Bank")
        ledger.post_entry("e1", "cash", "sales", "10")
        ledger.post_entry("e2", "bank", "sales", "20")
        assert [e.entry_id for e in ledger.entries_for("cash")] == ["e1"]
        assert len(ledger.entries_for("sales")) == 2
        with pytest.raises(NotFoundError):
            ledger.get_entry("nope")

    def test_totals_by_type(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash", account_type="asset")
        ledger.create_account("loan", "Loan", account_type="liability")
        ledger.create_account("sales", "Sales", account_type="revenue")
        ledger.post_entry("e1", "cash", "loan", "100")
        ledger.post_entry("e2", "cash", "sales", "40")
        totals = ledger.totals_by_type()
        assert totals["asset"] == Decimal("140.00")
        assert totals["liability"] == Decimal("100.00")
        assert totals["revenue"] == Decimal("40.00")


class TestVoid:
    def test_void_posts_reversal_and_keeps_books_balanced(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        ledger.post_entry("e1", "cash", "sales", "250.00")
        reversal = ledger.void_entry("e1", reason="wrong customer")
        assert reversal.entry_id == "e1-rev"
        assert ledger.get_entry("e1").is_void()
        assert ledger.balance_of("cash") == Decimal("0.00")
        assert ledger.balance_of("sales") == Decimal("0.00")
        assert ledger.is_balanced()
        assert len(ledger.entries) == 2  # original kept + reversal

    def test_void_twice_is_an_error(self):
        ledger = Ledger()
        ledger.create_account("a", "A")
        ledger.create_account("b", "B")
        ledger.post_entry("e1", "a", "b", "10")
        ledger.void_entry("e1")
        with pytest.raises(BalanceError, match="already void"):
            ledger.void_entry("e1")

    def test_void_unknown_entry(self):
        with pytest.raises(NotFoundError):
            Ledger().void_entry("ghost")

    def test_voided_entry_cannot_be_reversed_twice(self):
        ledger = Ledger()
        ledger.create_account("a", "A")
        ledger.create_account("b", "B")
        ledger.post_entry("e1", "a", "b", "10")
        ledger.post_entry("e2", "a", "b", "20")
        ledger.void_entry("e1")
        with pytest.raises(BalanceError, match="already void"):
            ledger.void_entry("e1")
        with pytest.raises(DuplicateError, match="e1-rev"):
            ledger.void_entry("e2", reversal_id="e1-rev")

    def test_void_pair_nets_to_zero_in_statement(self):
        from src.reporting import account_statement

        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        ledger.post_entry("e1", "cash", "sales", "10.00")
        ledger.void_entry("e1")
        statement = account_statement(ledger, "cash")
        # Both sides of the void pair appear (audit trail) and net to zero,
        # matching the live balance of 0.00.
        assert [row["entry_id"] for row in statement["rows"]] == ["e1", "e1-rev"]
        assert [row["running_balance"] for row in statement["rows"]] == [
            "10.00",
            "0.00",
        ]
        assert statement["closing_balance"] == "0.00"


class TestBatch:
    def test_batch_posts_atomically(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        ledger.create_account("bank", "Bank")
        entries = ledger.post_batch(
            [
                {"entry_id": "b1", "debit_account": "cash", "credit_account": "sales",
                 "amount": "10.00"},
                {"entry_id": "b2", "debit_account": "bank", "credit_account": "sales",
                 "amount": "20.00", "memo": "card"},
            ]
        )
        assert len(entries) == 2
        assert ledger.balance_of("cash") == Decimal("10.00")
        assert ledger.is_balanced()

    def test_batch_failure_applies_nothing(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        with pytest.raises(ValidationError, match=r"batch\[1\]"):
            ledger.post_batch(
                [
                    {"entry_id": "b1", "debit_account": "cash",
                     "credit_account": "sales", "amount": "10.00"},
                    {"entry_id": "b2", "debit_account": "cash",
                     "credit_account": "sales", "amount": "-5.00"},
                ]
            )
        assert ledger.entries == []
        assert ledger.balance_of("cash") == Decimal("0.00")

    def test_batch_detects_duplicate_ids_within_batch(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        with pytest.raises(ValidationError, match="already exists"):
            ledger.post_batch(
                [
                    {"entry_id": "x", "debit_account": "cash",
                     "credit_account": "sales", "amount": "1"},
                    {"entry_id": "x", "debit_account": "cash",
                     "credit_account": "sales", "amount": "2"},
                ]
            )

    def test_batch_rejects_unknown_keys_and_bad_shapes(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        with pytest.raises(ValidationError, match="unknown key"):
            ledger.post_batch(
                [{"entry_id": "x", "debit_account": "cash",
                  "credit_account": "sales", "amount": "1", "colour": "red"}]
            )
        with pytest.raises(ValidationError, match="must be an object"):
            ledger.post_batch(["not-a-draft"])
        with pytest.raises(ValidationError, match="batch must be a list"):
            ledger.post_batch({"entry_id": "x"})
        with pytest.raises(ValidationError, match="at most"):
            ledger.post_batch([{}] * 10_001)

    def test_empty_batch_is_a_noop(self):
        assert Ledger().post_batch([]) == []

    def test_batch_same_account_pair_rejected(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        with pytest.raises(ValidationError, match="differ"):
            ledger.post_batch(
                [{"entry_id": "x", "debit_account": "cash",
                  "credit_account": "cash", "amount": "1"}]
            )


class TestAuditIntegration:
    def test_every_mutation_is_audited(self):
        ledger = Ledger()
        ledger.create_account("cash", "Cash")
        ledger.create_account("sales", "Sales", account_type="revenue")
        ledger.post_entry("e1", "cash", "sales", "10")
        ledger.void_entry("e1", reason="test")
        ledger.post_batch(
            [{"entry_id": "b1", "debit_account": "cash",
              "credit_account": "sales", "amount": "5"}]
        )
        ledger.close_account("sales") if ledger.balance_of("sales") == 0 else None
        actions = [event.action for event in ledger.audit]
        assert actions.count("account_created") == 2
        assert "entry_posted" in actions
        assert "entry_voided" in actions
        assert "batch_posted" in actions
        assert ledger.audit.counts()["entry_posted"] == 1

    def test_audit_sequence_is_monotonic(self):
        ledger = Ledger()
        ledger.create_account("a", "A")
        ledger.create_account("b", "B")
        ledger.post_entry("e1", "a", "b", "1")
        seqs = [event.seq for event in ledger.audit]
        assert seqs == sorted(seqs)
        assert seqs == list(range(1, len(seqs) + 1))
