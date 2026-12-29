"""Financial reports: summary, trial balance, income statement, balance sheet."""

import json

import pytest

from src.errors import NotFoundError, ValidationError
from src.ledger import Ledger
from src.reporting import (
    account_statement,
    balance_sheet,
    export_summary,
    income_statement,
    render_account_statement,
    render_balance_sheet,
    render_income_statement,
    render_trial_balance,
    to_json,
    trial_balance_csv,
    trial_balance_report,
)


def build_ledger():
    ledger = Ledger()
    ledger.create_account("cash", "Cash", account_type="asset")
    ledger.create_account("loan", "Loan", account_type="liability")
    ledger.create_account("capital", "Capital", account_type="equity")
    ledger.create_account("sales", "Sales", account_type="revenue")
    ledger.create_account("rent", "Rent", account_type="expense")
    ledger.post_entry("e1", "cash", "capital", "500.00")
    ledger.post_entry("e2", "cash", "loan", "200.00")
    ledger.post_entry("e3", "cash", "sales", "80.00")
    ledger.post_entry("e4", "rent", "cash", "30.00")
    return ledger


class TestExportSummary:
    def test_shape(self):
        summary = export_summary(build_ledger())
        assert set(summary) == {"accounts", "entry_count", "trial_balance"}
        assert summary["entry_count"] == 4
        assert summary["trial_balance"] == "0.00"
        assert summary["accounts"]["cash"] == "750.00"

    def test_empty_ledger(self):
        summary = export_summary(Ledger())
        assert summary["entry_count"] == 0
        assert summary["trial_balance"] == "0.00"


class TestTrialBalance:
    def test_totals_balance(self):
        report = trial_balance_report(build_ledger())
        assert report["total_debits"] == "780.00"
        assert report["total_credits"] == "780.00"
        assert report["balanced"] is True
        assert report["currency"] == "INR"
        assert len(report["rows"]) == 5
        cash = next(r for r in report["rows"] if r["account_id"] == "cash")
        assert cash["debit"] == "750.00"
        assert cash["credit"] == "0.00"

    def test_render(self):
        text = render_trial_balance(trial_balance_report(build_ledger()))
        assert "TOTAL" in text
        assert "balanced: True" in text
        assert "780.00" in text

    def test_csv(self):
        lines = trial_balance_csv(trial_balance_report(build_ledger())).strip().splitlines()
        assert lines[0] == "account_id,name,type,debit,credit"
        assert len(lines) == 7  # header + 5 accounts + TOTAL
        assert lines[-1].startswith("TOTAL,")


class TestIncomeStatement:
    def test_totals(self):
        report = income_statement(build_ledger())
        assert report["total_revenue"] == "80.00"
        assert report["total_expenses"] == "30.00"
        assert report["net_income"] == "50.00"
        assert report["profit"] is True
        assert report["period"] == {"start": None, "end": None}
        assert len(report["revenue"]) == 1
        assert len(report["expenses"]) == 1

    def test_render(self):
        text = render_income_statement(income_statement(build_ledger()))
        assert "net income" in text
        assert "50.00" in text

    def test_period_filter(self):
        ledger = build_ledger()
        # Move the sale to June and the rent to January.
        for entry in ledger.entries:
            if entry.entry_id == "e3":
                object.__setattr__(entry, "timestamp", "2026-06-01T00:00:00+00:00")
            if entry.entry_id == "e4":
                object.__setattr__(entry, "timestamp", "2026-01-15T00:00:00+00:00")
        january = income_statement(
            ledger, period_start="2026-01-01", period_end="2026-01-31"
        )
        assert january["total_revenue"] == "0.00"
        assert january["total_expenses"] == "30.00"
        assert january["net_income"] == "-30.00"
        assert january["profit"] is False

    def test_inverted_period_rejected(self):
        with pytest.raises(ValidationError, match="period_start"):
            income_statement(
                build_ledger(), period_start="2026-02-01", period_end="2026-01-01"
            )


class TestBalanceSheet:
    def test_equation_holds(self):
        report = balance_sheet(build_ledger())
        assert report["assets"] == "750.00"
        assert report["liabilities"] == "200.00"
        assert report["equity"] == "500.00"
        assert report["retained_earnings"] == "50.00"
        assert report["liabilities_plus_equity"] == "750.00"
        assert report["balanced"] is True

    def test_render(self):
        text = render_balance_sheet(balance_sheet(build_ledger()))
        assert "balanced: True" in text
        assert "liabilities + equity" in text

    def test_only_balance_sheet_types_listed(self):
        report = balance_sheet(build_ledger())
        assert {row["type"] for row in report["rows"]} <= {
            "asset",
            "liability",
            "equity",
        }


class TestAccountStatement:
    def test_running_balance(self):
        report = account_statement(build_ledger(), "cash")
        assert report["closing_balance"] == "750.00"
        assert report["entry_count"] == 4
        assert report["currency"] == "INR"
        balances = [row["running_balance"] for row in report["rows"]]
        assert balances == ["500.00", "700.00", "780.00", "750.00"]
        first = report["rows"][0]
        assert set(first) == {
            "entry_id",
            "timestamp",
            "counterparty",
            "debit",
            "credit",
            "running_balance",
            "memo",
        }
        assert first["counterparty"] == "capital"

    def test_counterparty_on_credit_side(self):
        report = account_statement(build_ledger(), "cash")
        rent_row = next(r for r in report["rows"] if r["entry_id"] == "e4")
        assert rent_row["counterparty"] == "rent"
        assert rent_row["credit"] == "30.00"
        assert rent_row["debit"] == "0.00"

    def test_unknown_account(self):
        with pytest.raises(NotFoundError, match="ghost"):
            account_statement(build_ledger(), "ghost")

    def test_render(self):
        text = render_account_statement(account_statement(build_ledger(), "cash"))
        assert "closing balance: 750.00" in text


class TestToJson:
    def test_sorted_and_newline_terminated(self):
        text = to_json({"b": 1, "a": {"d": 2, "c": 3}})
        assert text.endswith("\n")
        assert text.index('"a"') < text.index('"b"')
        assert json.loads(text) == {"a": {"c": 3, "d": 2}, "b": 1}
