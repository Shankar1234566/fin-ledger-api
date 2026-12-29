"""CSV journal import/export for spreadsheet interchange.

Import is strict (unknown columns, malformed ids and empty amounts are all
rejected, with every problem reported at once) and atomic (``post_batch``:
all rows post or none do). Export writes the full journal including status,
so an export can be re-imported into a ledger that already has the accounts.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from .errors import ValidationError
from .ledger import Ledger
from .models import Entry
from .validation import ErrorCollector, ensure_id, ensure_memo

REQUIRED_COLUMNS = ("entry_id", "debit_account", "credit_account", "amount")
OPTIONAL_COLUMNS = ("memo", "posted_by")
#: Informational columns accepted on import (read, then dropped - status and
#: timestamps are assigned by the ledger itself).
AUX_COLUMNS = ("status", "timestamp")
KNOWN_COLUMNS = REQUIRED_COLUMNS + OPTIONAL_COLUMNS + AUX_COLUMNS
EXPORT_COLUMNS = REQUIRED_COLUMNS + OPTIONAL_COLUMNS + AUX_COLUMNS


def _clean_cells(row: dict, line: int, source: str) -> dict:
    if row.get(None):
        raise ValidationError(
            f"line {line}: too many cells for the header", field=f"{source}:{line}"
        )
    cells: dict[str, Any] = {}
    for key, value in row.items():
        if key is None:
            continue
        text = value.strip() if isinstance(value, str) else value
        cells[str(key).strip()] = text
    return cells


def parse_entries_csv(text: str, *, source: str = "csv") -> list[dict]:
    """Parse journal-entry CSV text into ``post_batch`` drafts.

    Raises :class:`ValidationError` listing *every* problem found (missing
    columns, unknown columns, per-row issues) in a single message.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValidationError(f"{source} is empty", field=source)

    reader = csv.DictReader(io.StringIO(text))
    fields = [str(name).strip() for name in (reader.fieldnames or []) if name]
    if not fields:
        raise ValidationError(f"{source} has no header row", field=source)
    missing = [column for column in REQUIRED_COLUMNS if column not in fields]
    if missing:
        raise ValidationError(
            f"{source} is missing column(s): {', '.join(missing)}; "
            f"required: {', '.join(REQUIRED_COLUMNS)}",
            field=source,
        )
    unknown = sorted(set(fields) - set(KNOWN_COLUMNS))
    if unknown:
        raise ValidationError(
            f"{source} has unknown column(s): {', '.join(unknown)}; "
            f"allowed: {', '.join(KNOWN_COLUMNS)}",
            field=source,
        )

    drafts: list[dict] = []
    errors = ErrorCollector()
    for line, row in enumerate(reader, start=2):
        def build(line=line, row=row):
            cells = _clean_cells(row, line, source)
            if not any(str(value or "").strip() for value in cells.values()):
                return None  # blank line: skip silently
            amount = str(cells.get("amount") or "").strip()
            if not amount:
                raise ValidationError(
                    f"line {line}.amount must not be empty", field=f"line {line}.amount"
                )
            draft = {
                "entry_id": ensure_id(cells.get("entry_id"), f"line {line}.entry_id"),
                "debit_account": ensure_id(
                    cells.get("debit_account"), f"line {line}.debit_account"
                ),
                "credit_account": ensure_id(
                    cells.get("credit_account"), f"line {line}.credit_account"
                ),
                "amount": amount,
                "memo": ensure_memo(cells.get("memo") or None),
                "posted_by": str(cells.get("posted_by") or ""),
            }
            if draft["debit_account"] == draft["credit_account"]:
                raise ValidationError(
                    f"line {line}: debit and credit accounts must differ",
                    field=f"line {line}.credit_account",
                )
            return draft

        draft = errors.catch(f"line {line}", build)
        if draft is not None:
            drafts.append(draft)

    if not errors.ok:
        errors.raise_if_failed(f"invalid CSV ({source})")
    if not drafts:
        raise ValidationError(f"{source} contains no data rows", field=source)
    return drafts


def import_entries_csv(
    ledger: Ledger, text: str, *, source: str = "csv"
) -> list[Entry]:
    """Parse ``text`` and post every row atomically (all-or-nothing)."""
    drafts = parse_entries_csv(text, source=source)
    return ledger.post_batch(drafts)


def export_entries_csv(ledger: Ledger) -> str:
    """Render the whole journal as CSV (header + one row per entry)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(EXPORT_COLUMNS)
    for entry in ledger.entries:
        writer.writerow(
            [
                entry.entry_id,
                entry.debit_account,
                entry.credit_account,
                str(entry.amount),
                entry.memo,
                entry.posted_by,
                entry.status,
                entry.timestamp,
            ]
        )
    return buffer.getvalue()
