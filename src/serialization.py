"""JSON persistence for a :class:`~src.ledger.Ledger`.

The document format is versioned and self-describing; loading *replays* the
entry log against freshly created accounts and compares the result with the
stored balances, so a hand-edited or truncated file is rejected instead of
silently loading wrong numbers.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Mapping

from .audit import AuditLog
from .errors import SerializationError, ValidationError
from .ledger import Ledger
from .models import Account, Entry
from .money import ZERO, quantize
from .validation import check_unknown_keys, ensure_list

DOCUMENT_VERSION = 1
DOCUMENT_KEYS = ("version", "accounts", "entries", "audit")


def to_document(ledger: Ledger) -> dict:
    """Serialize a ledger to a plain JSON-safe document."""
    return {
        "version": DOCUMENT_VERSION,
        "accounts": [account.to_dict() for account in ledger.accounts.values()],
        "entries": [entry.to_dict() for entry in ledger.entries],
        "audit": ledger.audit.to_list(),
    }


def from_document(document: Any, *, source: str | None = None) -> Ledger:
    """Rebuild a ledger from a document, verifying balances by replay."""
    where = source or "document"
    if not isinstance(document, Mapping):
        raise SerializationError(
            f"{where} must be a JSON object, got {type(document).__name__}", field="version"
        )
    if document.get("version") != DOCUMENT_VERSION:
        raise SerializationError(
            f"{where} has unsupported version {document.get('version')!r}; "
            f"expected {DOCUMENT_VERSION}",
            field="version",
        )
    try:
        check_unknown_keys(dict(document), DOCUMENT_KEYS, where)
        raw_accounts = ensure_list(document.get("accounts", []), "accounts")
        raw_entries = ensure_list(document.get("entries", []), "entries")
    except ValidationError as error:
        raise SerializationError(f"{where}: {error.message}", field=error.field) from None
    raw_audit = document.get("audit", [])
    if not isinstance(raw_audit, list):
        raise SerializationError("audit must be a list", field="audit")

    ledger = Ledger()
    stored_balances: dict[str, Any] = {}
    for index, raw in enumerate(raw_accounts):
        try:
            account = Account.from_dict(raw)
        except ValidationError as error:
            raise SerializationError(
                f"accounts[{index}]: {error.message}", field=error.field
            ) from None
        if account.account_id in ledger.accounts:
            raise SerializationError(
                f"accounts[{index}] duplicates {account.account_id}", field="accounts"
            )
        stored_balances[account.account_id] = account.balance
        # Balances are zeroed and re-derived by the replay below, so the
        # stored values act as an independent checksum of the entry log.
        account.balance = ZERO
        ledger.accounts[account.account_id] = account

    for index, raw in enumerate(raw_entries):
        try:
            entry = Entry.from_dict(raw)
        except ValidationError as error:
            raise SerializationError(
                f"entries[{index}]: {error.message}", field=error.field
            ) from None
        if entry.entry_id in {e.entry_id for e in ledger.entries}:
            raise SerializationError(
                f"entries[{index}] duplicates {entry.entry_id}", field="entries"
            )
        if entry.debit_account not in ledger.accounts or entry.credit_account not in ledger.accounts:
            raise SerializationError(
                f"entries[{index}] references an unknown account", field="entries"
            )
        ledger.entries.append(entry)
        ledger._entry_index[entry.entry_id] = entry

    # Replay: re-derive every balance from the entry log; drift means tampering.
    # All entries count, including voided ones: a voided entry's effect was
    # applied at post time and undone by its posted reversal, so the pair nets
    # to zero here exactly as it does in the live balances.
    for entry in ledger.entries:
        debit = ledger.accounts[entry.debit_account]
        credit = ledger.accounts[entry.credit_account]
        debit.balance = quantize(debit.balance + entry.amount, debit.currency)
        credit.balance = quantize(credit.balance - entry.amount, credit.currency)

    drift = {
        account_id: (str(stored_balances[account_id]), str(account.balance))
        for account_id, account in ledger.accounts.items()
        if stored_balances.get(account_id) != account.balance
    }
    if drift:
        detail = "; ".join(
            f"{key}: stored {stored} vs replayed {replayed}"
            for key, (stored, replayed) in sorted(drift.items())
        )
        raise SerializationError(
            f"{where} failed balance replay ({detail}); the file may be corrupt "
            "or hand-edited",
            field="accounts",
        )

    if raw_audit:
        ledger.audit = _audit_from_list(raw_audit)
    return ledger


def _audit_from_list(raw_audit: list) -> AuditLog:
    from .audit import AuditEvent

    events = []
    for index, item in enumerate(raw_audit):
        try:
            events.append(AuditEvent.from_dict(item))
        except ValidationError as error:
            raise SerializationError(
                f"audit[{index}]: {error.message}", field="audit"
            ) from None
    return AuditLog(events)


def save_ledger(ledger: Ledger, path: str | Path) -> Path:
    """Atomically write the ledger document to ``path`` (JSON, 2-space indent)."""
    target = Path(path)
    payload = json.dumps(to_document(ledger), indent=2, sort_keys=True, default=str)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=str(target.parent),
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        )
        try:
            handle.write(payload + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        finally:
            handle.close()
        os.replace(handle.name, target)
    except OSError as error:
        raise SerializationError(
            f"cannot write ledger to {target}: {error}", field="path"
        ) from None
    return target


def load_ledger(path: str | Path) -> Ledger:
    """Read and verify a ledger document (see :func:`from_document`)."""
    target = Path(path)
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SerializationError(f"ledger file not found: {target}", field="path") from None
    except OSError as error:
        raise SerializationError(
            f"cannot read ledger {target}: {error}", field="path"
        ) from None
    if not text.strip():
        raise SerializationError(f"ledger file {target.name} is empty", field="path")
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise SerializationError(
            f"invalid JSON in {target.name}: {error.msg} (line {error.lineno})",
            field="path",
        ) from None
    return from_document(document, source=str(target))
