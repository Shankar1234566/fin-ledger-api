"""Reconciliation: compare ledger balances against external statements.

Reconciliation is the control that proves the books still match reality: you
feed it the balances your bank or sub-ledger reports, and it tells you which
accounts agree, which differ and by how much.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Iterable, Mapping

from .errors import LedgerError, ReconciliationError, ValidationError
from .ledger import Ledger
from .money import ZERO, format_amount, parse_amount, quantize
from .validation import ensure_id

#: Report statuses, ordered best to worst.
RECONCILIATION_STATUSES: tuple[str, ...] = (
    "reconciled",
    "reconciled_with_differences",
    "unreconciled",
)

#: Differences at or below this (in currency units) count as reconciled.
DEFAULT_TOLERANCE = Decimal("0.00")


@dataclass
class AccountReconciliation:
    """Outcome for a single account."""

    account_id: str
    ledger_balance: Decimal
    statement_balance: Decimal
    difference: Decimal
    currency: str
    status: str
    note: str = ""

    @property
    def matched(self) -> bool:
        return self.status == "reconciled"

    def to_dict(self) -> dict:
        return {
            "account_id": self.account_id,
            "ledger_balance": str(self.ledger_balance),
            "statement_balance": str(self.statement_balance),
            "difference": str(self.difference),
            "currency": self.currency,
            "status": self.status,
            "note": self.note,
        }


@dataclass
class ReconciliationReport:
    """Aggregate result of one reconciliation run."""

    account_results: list[AccountReconciliation] = field(default_factory=list)
    tolerance: Decimal = DEFAULT_TOLERANCE
    unmatched_accounts: list[str] = field(default_factory=list)
    missing_from_statement: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if not self.account_results:
            return "unreconciled"
        if any(result.status != "reconciled" for result in self.account_results):
            if any(result.status == "reconciled_with_differences" for result in self.account_results):
                return "reconciled_with_differences"
            return "unreconciled"
        return "reconciled"

    @property
    def is_reconciled(self) -> bool:
        return self.status == "reconciled"

    @property
    def total_difference(self) -> Decimal:
        return quantize(sum((r.difference for r in self.account_results), ZERO))

    @property
    def differences(self) -> list[AccountReconciliation]:
        return [r for r in self.account_results if r.status != "reconciled"]

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "tolerance": str(self.tolerance),
            "total_difference": str(self.total_difference),
            "accounts": [result.to_dict() for result in self.account_results],
            "unmatched_accounts": list(self.unmatched_accounts),
            "missing_from_statement": list(self.missing_from_statement),
        }

    def render_text(self) -> str:
        """Human-readable table of the reconciliation."""
        lines = [f"reconciliation: {self.status}"]
        lines.append(f"tolerance: {self.tolerance}")
        def fmt(amount: Decimal, currency: str) -> str:
            # Unknown statement accounts carry no currency; never crash rendering.
            try:
                return format_amount(amount, currency)
            except LedgerError:
                return str(amount)

        if self.account_results:
            header = f"{'account':<20} {'ledger':>14} {'statement':>14} {'difference':>12}  status"
            lines.append(header)
            lines.append("-" * len(header))
            for result in self.account_results:
                lines.append(
                    f"{result.account_id:<20} "
                    f"{fmt(result.ledger_balance, result.currency):>14} "
                    f"{fmt(result.statement_balance, result.currency):>14} "
                    f"{fmt(result.difference, result.currency):>12}  {result.status}"
                )
        if self.missing_from_statement:
            lines.append(
                "missing from statement: " + ", ".join(sorted(self.missing_from_statement))
            )
        if self.unmatched_accounts:
            lines.append("unknown in statement: " + ", ".join(sorted(self.unmatched_accounts)))
        lines.append(f"total difference: {self.total_difference}")
        return "\n".join(lines) + "\n"


def normalize_statement(statement: Mapping[str, Any], *, path: str = "statement") -> dict[str, Decimal]:
    """Validate a ``{account_id: balance}`` statement mapping."""
    if not isinstance(statement, Mapping):
        raise ReconciliationError(
            f"{path} must be an object of {{account_id: balance}}", field=path
        )
    normalized: dict[str, Decimal] = {}
    for raw_id, raw_balance in statement.items():
        try:
            account_id = ensure_id(raw_id, f"{path}.{raw_id}")
        except ValidationError as error:
            raise ReconciliationError(str(error), field=error.field) from None
        if account_id in normalized:
            raise ReconciliationError(
                f"{path} lists {account_id} twice", field=f"{path}.{account_id}"
            )
        try:
            normalized[account_id] = parse_amount(raw_balance, "USD", f"{path}.{account_id}")
        except ValidationError as error:
            raise ReconciliationError(str(error), field=error.field) from None
    return normalized


def reconcile(
    ledger: Ledger,
    statement: Mapping[str, Any],
    *,
    tolerance: Any = DEFAULT_TOLERANCE,
    strict: bool = False,
) -> ReconciliationReport:
    """Compare ``ledger`` balances with an external ``statement``.

    Parameters
    ----------
    statement:
        ``{account_id: balance}`` as reported by the external source.
    tolerance:
        Absolute difference (in currency units) that still counts as matched.
    strict:
        When true, accounts present in the ledger but absent from the
        statement make the whole run ``unreconciled``; otherwise they are
        listed as ``missing_from_statement`` only.
    """
    if not isinstance(statement, Mapping):
        raise ReconciliationError(
            "statement must be an object of {account_id: balance}", field="statement"
        )
    try:
        tol = parse_amount(tolerance, "USD", "tolerance")
    except ValidationError as error:
        raise ReconciliationError(str(error), field="tolerance") from None
    if tol < 0:
        raise ReconciliationError("tolerance must be >= 0", field="tolerance")
    normalized = normalize_statement(statement)

    report = ReconciliationReport(tolerance=tol)
    seen: set[str] = set()

    for account_id, ledger_balance in sorted(ledger.accounts.items()):
        currency = ledger.accounts[account_id].currency
        if account_id not in normalized:
            report.missing_from_statement.append(account_id)
            if strict:
                report.account_results.append(
                    AccountReconciliation(
                        account_id=account_id,
                        ledger_balance=ledger_balance.balance,
                        statement_balance=ZERO,
                        difference=ledger_balance.balance,
                        currency=currency,
                        status="unreconciled",
                        note="missing from statement",
                    )
                )
            continue
        seen.add(account_id)
        raw_statement = normalized[account_id]
        statement_balance = quantize(raw_statement, currency)
        difference = quantize(ledger_balance.balance - statement_balance, currency)
        if difference == 0:
            status, note = "reconciled", ""
        elif abs(difference) <= tol:
            status, note = "reconciled", f"within tolerance {tol}"
        else:
            status, note = "unreconciled", "balance differs"
        report.account_results.append(
            AccountReconciliation(
                account_id=account_id,
                ledger_balance=ledger_balance.balance,
                statement_balance=statement_balance,
                difference=difference,
                currency=currency,
                status=status,
                note=note,
            )
        )

    for account_id in sorted(set(normalized) - set(ledger.accounts)):
        report.unmatched_accounts.append(account_id)
        report.account_results.append(
            AccountReconciliation(
                account_id=account_id,
                ledger_balance=ZERO,
                statement_balance=normalized[account_id],
                difference=-normalized[account_id],
                currency="?",
                status="unreconciled",
                note="unknown account",
            )
        )

    # Statement entries for accounts the ledger does not have are already
    # reported; a totally empty statement against a non-empty ledger is an
    # error rather than a silent "everything missing".
    if not statement and ledger.accounts and not report.account_results:
        raise ReconciliationError(
            "statement is empty but the ledger has accounts", field="statement"
        )
    return report


def verify_trial_balance(ledger: Ledger) -> dict:
    """Independent check: recompute debits/credits from the entry log.

    Returns a dict with the recomputed totals and whether they agree with the
    live account balances - catching drift even if a balance were corrupted.
    """
    debits: dict[str, Decimal] = {}
    credits: dict[str, Decimal] = {}
    # Every entry counts: a voided entry and its reversal net to zero, exactly
    # like the live balances they were both derived from.
    for entry in ledger.entries:
        account_debit = ledger.accounts[entry.debit_account]
        account_credit = ledger.accounts[entry.credit_account]
        debits[entry.debit_account] = quantize(
            debits.get(entry.debit_account, ZERO) + entry.amount, account_debit.currency
        )
        credits[entry.credit_account] = quantize(
            credits.get(entry.credit_account, ZERO) + entry.amount, account_credit.currency
        )
    recomputed = {
        account_id: quantize(
            debits.get(account_id, ZERO) - credits.get(account_id, ZERO), account.currency
        )
        for account_id, account in ledger.accounts.items()
    }
    drift = {
        account_id: quantize(recomputed[account_id] - account.balance, account.currency)
        for account_id, account in ledger.accounts.items()
        if recomputed[account_id] != account.balance
    }
    total_debits = quantize(sum(debits.values(), ZERO))
    total_credits = quantize(sum(credits.values(), ZERO))
    return {
        "balanced": not drift and total_debits == total_credits,
        "total_debits": str(total_debits),
        "total_credits": str(total_credits),
        "drift": {account_id: str(value) for account_id, value in sorted(drift.items())},
        "recomputed": {key: str(value) for key, value in sorted(recomputed.items())},
    }
