"""Reconciliation against external statements + independent trial-balance check."""

from decimal import Decimal

import pytest

from src.errors import ReconciliationError
from src.ledger import Ledger
from src.reconciliation import (
    DEFAULT_TOLERANCE,
    RECONCILIATION_STATUSES,
    normalize_statement,
    reconcile,
    verify_trial_balance,
)


def build_ledger():
    ledger = Ledger()
    ledger.create_account("cash", "Cash")
    ledger.create_account("bank", "Bank")
    ledger.create_account("sales", "Sales", account_type="revenue")
    ledger.post_entry("e1", "cash", "sales", "100.00")
    ledger.post_entry("e2", "bank", "sales", "50.00")
    return ledger


def statement_for(ledger):
    return {
        account_id: str(account.balance)
        for account_id, account in ledger.accounts.items()
    }


class TestNormalizeStatement:
    def test_valid(self):
        normalized = normalize_statement({"cash": "10.00", "bank": -5})
        assert normalized["cash"] == Decimal("10.00")
        assert normalized["bank"] == Decimal("-5.00")

    @pytest.mark.parametrize("bad", ["nope", ["cash"], 42])
    def test_rejects_non_mapping(self, bad):
        with pytest.raises(ReconciliationError, match="object"):
            normalize_statement(bad)

    def test_rejects_bad_account_id(self):
        with pytest.raises(ReconciliationError):
            normalize_statement({"bad id": "1.00"})

    def test_rejects_bad_balance(self):
        with pytest.raises(ReconciliationError):
            normalize_statement({"cash": "lots"})

    def test_rejects_duplicates_after_normalization(self):
        with pytest.raises(ReconciliationError, match="twice"):
            normalize_statement({"cash": "1.00", " cash ": "2.00"})


class TestReconcile:
    def test_exact_match(self):
        ledger = build_ledger()
        report = reconcile(ledger, statement_for(ledger))
        assert report.status == "reconciled"
        assert report.is_reconciled
        assert report.total_difference == Decimal("0.00")
        assert report.differences == []
        assert "reconciliation: reconciled" in report.render_text()

    def test_difference_beyond_tolerance(self):
        ledger = build_ledger()
        statement = statement_for(ledger)
        statement["cash"] = "90.00"
        report = reconcile(ledger, statement)
        assert report.status == "unreconciled"
        assert not report.is_reconciled
        cash = next(r for r in report.account_results if r.account_id == "cash")
        assert cash.difference == Decimal("10.00")
        assert cash.matched is False
        assert report.differences == [cash]

    def test_difference_within_tolerance(self):
        ledger = build_ledger()
        statement = statement_for(ledger)
        statement["cash"] = "99.50"
        report = reconcile(ledger, statement, tolerance="1.00")
        assert report.status == "reconciled"
        cash = next(r for r in report.account_results if r.account_id == "cash")
        assert "tolerance" in cash.note

    def test_missing_accounts_non_strict(self):
        ledger = build_ledger()
        report = reconcile(ledger, {"cash": "100.00"})  # bank + sales missing
        assert report.status == "reconciled"
        assert set(report.missing_from_statement) == {"bank", "sales"}

    def test_missing_accounts_strict(self):
        ledger = build_ledger()
        report = reconcile(ledger, {"cash": "100.00"}, strict=True)
        assert report.status == "unreconciled"
        notes = {r.account_id: r.note for r in report.account_results}
        assert notes["bank"] == "missing from statement"

    def test_unknown_statement_account(self):
        ledger = build_ledger()
        statement = statement_for(ledger)
        statement["ghost"] = "5.00"
        report = reconcile(ledger, statement)
        assert report.unmatched_accounts == ["ghost"]
        ghost = next(r for r in report.account_results if r.account_id == "ghost")
        assert ghost.status == "unreconciled"
        assert ghost.note == "unknown account"
        # Rendering must survive the missing currency.
        assert "ghost" in report.render_text()

    def test_empty_statement_against_populated_ledger(self):
        ledger = build_ledger()
        with pytest.raises(ReconciliationError, match="empty"):
            reconcile(ledger, {})

    @pytest.mark.parametrize("bad", [None, "cash=1", 42])
    def test_rejects_non_mapping_statement(self, bad):
        with pytest.raises(ReconciliationError, match="object"):
            reconcile(build_ledger(), bad)

    @pytest.mark.parametrize("bad", ["abc", "-1"])
    def test_rejects_bad_tolerance(self, bad):
        ledger = build_ledger()
        with pytest.raises(ReconciliationError):
            reconcile(ledger, statement_for(ledger), tolerance=bad)

    def test_report_serializes(self):
        ledger = build_ledger()
        payload = reconcile(ledger, statement_for(ledger)).to_dict()
        assert set(payload) == {
            "status",
            "tolerance",
            "total_difference",
            "accounts",
            "unmatched_accounts",
            "missing_from_statement",
        }
        assert payload["status"] == "reconciled"
        assert len(payload["accounts"]) == 3

    def test_status_ordering_constant(self):
        assert RECONCILIATION_STATUSES[0] == "reconciled"
        assert DEFAULT_TOLERANCE == Decimal("0.00")


class TestVerifyTrialBalance:
    def test_healthy_ledger(self):
        ledger = build_ledger()
        result = verify_trial_balance(ledger)
        assert result["balanced"] is True
        assert result["total_debits"] == "150.00"
        assert result["total_credits"] == "150.00"
        assert result["drift"] == {}
        assert result["recomputed"]["cash"] == "100.00"

    def test_detects_drift(self):
        ledger = build_ledger()
        ledger.accounts["cash"].balance = Decimal("999.00")
        result = verify_trial_balance(ledger)
        assert result["balanced"] is False
        # recomputed 100.00 vs live 999.00
        assert result["drift"]["cash"] == "-899.00"
