"""Domain model: Account and Entry invariants."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from src.errors import CurrencyError, ValidationError
from src.models import Account, Entry


class TestAccount:
    def test_defaults(self):
        account = Account(account_id="cash", name="Cash")
        assert account.currency == "INR"
        assert account.account_type == "asset"
        assert account.balance == Decimal("0.00")
        assert account.active is True
        assert account.created_at.tzinfo is not None
        assert account.normal_balance == "debit"

    def test_credit_normal_balance(self):
        account = Account(account_id="loan", name="Loan", account_type="liability")
        assert account.normal_balance == "credit"
        account.apply(Decimal("100.00"), "credit")
        assert account.balance == Decimal("-100.00")
        assert account.signed_balance() == Decimal("100.00")

    def test_apply_sides(self):
        account = Account(account_id="cash", name="Cash")
        account.apply(Decimal("10.00"), "debit")
        account.apply(Decimal("4.00"), "credit")
        assert account.balance == Decimal("6.00")
        with pytest.raises(ValidationError, match="debit or credit"):
            account.apply(Decimal("1.00"), "sideways")

    def test_validation(self):
        with pytest.raises(ValidationError):
            Account(account_id="has space", name="X")
        with pytest.raises(ValidationError):
            Account(account_id="a", name="")
        with pytest.raises(ValidationError, match="asset"):
            Account(account_id="a", name="X", account_type="bitcoin")
        with pytest.raises(CurrencyError, match="unsupported"):
            Account(account_id="a", name="X", currency="XYZ")
        with pytest.raises(ValidationError):
            Account(account_id="a", name="X", active="yes")
        with pytest.raises(ValidationError):
            Account(account_id="a", name="X", balance="lots")

    def test_to_dict_round_trip(self):
        account = Account(account_id="cash", name="Cash", account_type="asset")
        payload = account.to_dict()
        assert set(payload) == {
            "account_id",
            "name",
            "currency",
            "account_type",
            "balance",
            "created_at",
            "active",
        }
        clone = Account.from_dict(payload)
        assert clone.account_id == account.account_id
        assert clone.balance == account.balance
        assert clone.created_at == account.created_at

    def test_from_dict_naive_timestamp_becomes_utc(self):
        clone = Account.from_dict(
            {"account_id": "a", "name": "A", "created_at": "2026-01-01T00:00:00"}
        )
        assert clone.created_at.tzinfo == timezone.utc

    def test_from_dict_errors(self):
        with pytest.raises(ValidationError, match="must be an object"):
            Account.from_dict("nope")
        with pytest.raises(ValidationError, match="requires"):
            Account.from_dict({"name": "X"})
        with pytest.raises(ValidationError, match="unknown key"):
            Account.from_dict({"account_id": "a", "name": "A", "colour": "red"})
        with pytest.raises(ValidationError, match="ISO-8601"):
            Account.from_dict(
                {"account_id": "a", "name": "A", "created_at": "yesterday"}
            )


class TestEntry:
    @staticmethod
    def _entry(**overrides):
        base = {
            "entry_id": "e1",
            "debit_account": "cash",
            "credit_account": "sales",
            "amount": Decimal("10.00"),
        }
        base.update(overrides)
        return Entry(**base)

    def test_is_frozen(self):
        entry = self._entry()
        with pytest.raises(FrozenInstanceError):
            entry.amount = Decimal("999.00")

    def test_defaults(self):
        entry = self._entry(memo="sale")
        assert entry.status == "posted"
        assert entry.is_posted
        assert not entry.is_void()
        assert entry.memo == "sale"
        assert entry.posted_by == ""

    def test_validation(self):
        with pytest.raises(ValidationError, match="differ"):
            self._entry(credit_account="cash")
        with pytest.raises(ValidationError, match="positive"):
            self._entry(amount=Decimal("0"))
        with pytest.raises(ValidationError, match="positive"):
            self._entry(amount=Decimal("-5"))
        with pytest.raises(ValidationError, match="must be one of"):
            self._entry(status="archived")
        with pytest.raises(ValidationError):
            self._entry(entry_id="bad id")
        with pytest.raises(ValidationError, match="500"):
            self._entry(memo="x" * 501)

    def test_void_status(self):
        entry = self._entry(status="void")
        assert entry.is_void()
        assert not entry.is_posted

    def test_to_dict_round_trip(self):
        entry = self._entry(memo="hi", posted_by="alice")
        payload = entry.to_dict()
        assert set(payload) == {
            "entry_id",
            "debit_account",
            "credit_account",
            "amount",
            "memo",
            "timestamp",
            "status",
            "posted_by",
        }
        clone = Entry.from_dict(payload)
        assert clone.amount == entry.amount
        assert clone.timestamp == entry.timestamp
        assert clone.posted_by == "alice"

    def test_from_dict_errors(self):
        with pytest.raises(ValidationError, match="must be an object"):
            Entry.from_dict([])
        with pytest.raises(ValidationError, match="missing"):
            Entry.from_dict({"entry_id": "e1"})
        with pytest.raises(ValidationError, match="unknown key"):
            Entry.from_dict(
                {
                    "entry_id": "e1",
                    "debit_account": "a",
                    "credit_account": "b",
                    "amount": "1",
                    "colour": "red",
                }
            )

    def test_datetime_timestamp_becomes_iso(self):
        moment = datetime(2026, 1, 1, tzinfo=timezone.utc)
        entry = self._entry(timestamp=moment)
        assert entry.timestamp == moment.isoformat()
