"""Financial reports: summary, trial balance, income statement, balance sheet.

``export_summary`` is the original public API and keeps its shape; everything
else renders the same underlying data as text, JSON or CSV for humans and
spreadsheets.
"""

from __future__ import annotations

import csv
import io
import json
from decimal import Decimal
from typing import Any, Mapping

from .errors import ValidationError
from .ledger import Ledger
from .money import ZERO, quantize

#: Account types that make up the balance sheet (everything except P&L).
BALANCE_SHEET_TYPES: tuple[str, ...] = ("asset", "liability", "equity")
#: Account types that make up the income statement.
INCOME_TYPES: tuple[str, ...] = ("revenue", "expense")


def export_summary(ledger: Ledger) -> dict:
    """Original summary API - balances as strings plus bookkeeping totals."""
    return {
        "accounts": {key: str(value.balance) for key, value in ledger.accounts.items()},
        "entry_count": len(ledger.entries),
        "trial_balance": str(ledger.trial_balance()),
    }


def trial_balance_report(ledger: Ledger) -> dict:
    """Debit/credit columns per account plus the totals that must match."""
    rows = []
    total_debits = ZERO
    total_credits = ZERO
    currency = next(iter(ledger.accounts.values()), None)
    currency_code = currency.currency if currency else "INR"
    for account_id in sorted(ledger.accounts):
        account = ledger.accounts[account_id]
        debit = account.balance if account.balance > 0 else ZERO
        credit = -account.balance if account.balance < 0 else ZERO
        total_debits = quantize(total_debits + debit, currency_code)
        total_credits = quantize(total_credits + credit, currency_code)
        rows.append(
            {
                "account_id": account_id,
                "name": account.name,
                "type": account.account_type,
                "debit": str(debit),
                "credit": str(credit),
            }
        )
    return {
        "rows": rows,
        "total_debits": str(total_debits),
        "total_credits": str(total_credits),
        "balanced": total_debits == total_credits,
        "currency": currency_code,
    }


def income_statement(ledger: Ledger, *, period_start: str | None = None,
                     period_end: str | None = None) -> dict:
    """Revenue minus expenses for the selected period (all entries by default).

    ``period_start``/``period_end`` are optional ISO-8601 timestamps compared
    against each entry's ``timestamp`` (inclusive).
    """
    if period_start and period_end and period_start > period_end:
        raise ValidationError(
            f"period_start ({period_start}) must be <= period_end ({period_end})",
            field="period_start",
        )
    revenue = ZERO
    expenses = ZERO
    revenue_rows: list[dict] = []
    expense_rows: list[dict] = []
    currency = next(iter(ledger.accounts.values()), None)
    currency_code = currency.currency if currency else "INR"

    for account_id in sorted(ledger.accounts):
        account = ledger.accounts[account_id]
        if account.account_type not in INCOME_TYPES:
            continue
        amount = account.signed_balance()
        # Signed balance is period-agnostic; recompute from entries when a
        # period is requested so historical filters are honest.
        if period_start or period_end:
            amount = _balance_in_period(ledger, account_id, period_start, period_end)
        row = {
            "account_id": account_id,
            "name": account.name,
            "type": account.account_type,
            "amount": str(quantize(amount, account.currency)),
        }
        if account.account_type == "revenue":
            revenue = quantize(revenue + amount, currency_code)
            revenue_rows.append(row)
        else:
            expenses = quantize(expenses + amount, currency_code)
            expense_rows.append(row)

    net = quantize(revenue - expenses, currency_code)
    return {
        "revenue": revenue_rows,
        "expenses": expense_rows,
        "total_revenue": str(revenue),
        "total_expenses": str(expenses),
        "net_income": str(net),
        "profit": net >= 0,
        "currency": currency_code,
        "period": {"start": period_start, "end": period_end},
    }


def _balance_in_period(ledger: Ledger, account_id: str, start: str | None,
                      end: str | None) -> Decimal:
    """Signed balance of ``account_id`` using only in-period entries."""
    account = ledger.accounts[account_id]
    total = ZERO
    # All entries count: voided ones pair with their reversal and net to zero.
    for entry in ledger.entries:
        if start and entry.timestamp < start:
            continue
        if end and entry.timestamp > end:
            continue
        if entry.debit_account == account_id:
            total += entry.amount
        elif entry.credit_account == account_id:
            total -= entry.amount
    if account.normal_balance == "credit":
        return quantize(-total, account.currency)
    return quantize(total, account.currency)


def balance_sheet(ledger: Ledger) -> dict:
    """Assets = liabilities + equity (+ retained earnings from net income)."""
    totals: dict[str, Decimal] = {kind: ZERO for kind in BALANCE_SHEET_TYPES}
    rows: list[dict] = []
    currency = next(iter(ledger.accounts.values()), None)
    currency_code = currency.currency if currency else "INR"
    for account_id in sorted(ledger.accounts):
        account = ledger.accounts[account_id]
        if account.account_type not in BALANCE_SHEET_TYPES:
            continue
        signed = account.signed_balance()
        totals[account.account_type] = quantize(
            totals[account.account_type] + signed, currency_code
        )
        rows.append(
            {
                "account_id": account_id,
                "name": account.name,
                "type": account.account_type,
                "amount": str(quantize(signed, account.currency)),
            }
        )
    # Net income rolls into equity: assets must still equal liabilities + equity.
    income = income_statement(ledger)
    retained = Decimal(income["net_income"])
    assets = totals["asset"]
    liabilities_plus_equity = quantize(
        totals["liability"] + totals["equity"] + retained, currency_code
    )
    return {
        "assets": str(assets),
        "liabilities": str(totals["liability"]),
        "equity": str(totals["equity"]),
        "retained_earnings": str(retained),
        "liabilities_plus_equity": str(liabilities_plus_equity),
        "balanced": assets == liabilities_plus_equity,
        "rows": rows,
        "currency": currency_code,
    }


def render_trial_balance(report: Mapping[str, Any]) -> str:
    """Fixed-width text rendering of :func:`trial_balance_report`."""
    lines = []
    header = f"{'account':<20} {'name':<24} {'type':<10} {'debit':>12} {'credit':>12}"
    lines.append(header)
    lines.append("-" * len(header))
    for row in report["rows"]:
        lines.append(
            f"{row['account_id']:<20} {row['name'][:24]:<24} {row['type']:<10} "
            f"{row['debit']:>12} {row['credit']:>12}"
        )
    lines.append("-" * len(header))
    lines.append(
        f"{'TOTAL':<20} {'':<24} {'':<10} {report['total_debits']:>12} "
        f"{report['total_credits']:>12}"
    )
    lines.append(f"balanced: {report['balanced']}  currency: {report['currency']}")
    return "\n".join(lines) + "\n"


def render_income_statement(report: Mapping[str, Any]) -> str:
    lines = ["income statement"]
    period = report.get("period") or {}
    if period.get("start") or period.get("end"):
        lines.append(f"period: {period.get('start') or '...'} -> {period.get('end') or '...'}")
    lines.append("")
    lines.append(f"{'revenue':<32} {'amount':>14}")
    for row in report["revenue"]:
        lines.append(f"  {row['name'][:30]:<30} {row['amount']:>14}")
    lines.append(f"  {'total revenue':<30} {report['total_revenue']:>14}")
    lines.append("")
    lines.append(f"{'expenses':<32} {'amount':>14}")
    for row in report["expenses"]:
        lines.append(f"  {row['name'][:30]:<30} {row['amount']:>14}")
    lines.append(f"  {'total expenses':<30} {report['total_expenses']:>14}")
    lines.append("")
    lines.append(f"{'net income':<30} {report['net_income']:>14}")
    return "\n".join(lines) + "\n"


def render_balance_sheet(report: Mapping[str, Any]) -> str:
    lines = ["balance sheet"]
    lines.append("")
    lines.append(f"  {'assets':<30} {report['assets']:>14}")
    lines.append(f"  {'liabilities':<30} {report['liabilities']:>14}")
    lines.append(f"  {'equity':<30} {report['equity']:>14}")
    lines.append(f"  {'retained earnings':<30} {report['retained_earnings']:>14}")
    lines.append("-" * 46)
    lines.append(f"  {'liabilities + equity':<30} {report['liabilities_plus_equity']:>14}")
    lines.append(f"balanced: {report['balanced']}  currency: {report['currency']}")
    return "\n".join(lines) + "\n"


def to_json(payload: Mapping[str, Any], *, indent: int = 2) -> str:
    """Stable JSON rendering (sorted keys) for any report dict."""
    return json.dumps(payload, indent=indent, sort_keys=True, default=str) + "\n"


def trial_balance_csv(report: Mapping[str, Any]) -> str:
    """CSV rendering of the trial balance for spreadsheets."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["account_id", "name", "type", "debit", "credit"])
    for row in report["rows"]:
        writer.writerow([row["account_id"], row["name"], row["type"], row["debit"], row["credit"]])
    writer.writerow(["TOTAL", "", "", report["total_debits"], report["total_credits"]])
    return buffer.getvalue()


def account_statement(ledger: Ledger, account_id: str) -> dict:
    """Running-balance journal for one account (audit trail)."""
    from .errors import NotFoundError

    if account_id not in ledger.accounts:
        raise NotFoundError(f"Account {account_id} does not exist", field="account_id")
    account = ledger.accounts[account_id]
    running = ZERO
    rows: list[dict] = []
    # All entries appear: the voided original and its reversal net to zero,
    # which is exactly what the running balance must show.
    for entry in ledger.entries:
        if entry.debit_account == account_id:
            delta = entry.amount
        elif entry.credit_account == account_id:
            delta = -entry.amount
        else:
            continue
        running = quantize(running + delta, account.currency)
        rows.append(
            {
                "entry_id": entry.entry_id,
                "timestamp": entry.timestamp,
                "counterparty": (
                    entry.credit_account if entry.debit_account == account_id else entry.debit_account
                ),
                "debit": str(delta if delta > 0 else ZERO),
                "credit": str(-delta if delta < 0 else ZERO),
                "running_balance": str(running),
                "memo": entry.memo,
            }
        )
    return {
        "account_id": account_id,
        "name": account.name,
        "currency": account.currency,
        "rows": rows,
        "closing_balance": str(running),
        "entry_count": len(rows),
    }


def render_account_statement(report: Mapping[str, Any]) -> str:
    lines = [f"statement: {report['account_id']} ({report['name']})"]
    header = f"{'entry':<24} {'counterparty':<16} {'debit':>12} {'credit':>12} {'balance':>12}"
    lines.append(header)
    lines.append("-" * len(header))
    for row in report["rows"]:
        lines.append(
            f"{row['entry_id'][:24]:<24} {row['counterparty'][:16]:<16} "
            f"{row['debit']:>12} {row['credit']:>12} {row['running_balance']:>12}"
        )
    lines.append(f"closing balance: {report['closing_balance']} ({report['currency']})")
    return "\n".join(lines) + "\n"
