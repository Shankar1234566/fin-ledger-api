"""Append-only audit trail of every ledger mutation.

Financial systems need to answer "who changed what, when, and why?" - this
log records account creation/closure, postings and voids as an ordered,
exportable JSONL stream that can be replayed or shipped to a SIEM.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from .errors import ValidationError

AUDIT_ACTIONS: tuple[str, ...] = (
    "account_created",
    "account_closed",
    "entry_posted",
    "entry_voided",
    "batch_posted",
)

MAX_REASON_LENGTH = 500


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class AuditEvent:
    """One immutable audit record."""

    seq: int
    action: str
    timestamp: str
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "action": self.action,
            "timestamp": self.timestamp,
            "details": dict(self.details),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AuditEvent":
        if not isinstance(data, Mapping):
            raise ValidationError("audit event must be an object", field="audit")
        missing = [key for key in ("seq", "action", "timestamp") if key not in data]
        if missing:
            raise ValidationError(
                f"audit event is missing: {', '.join(missing)}", field="audit"
            )
        details = data.get("details", {})
        if not isinstance(details, dict):
            raise ValidationError("audit event details must be an object", field="audit.details")
        return cls(
            seq=int(data["seq"]),
            action=str(data["action"]),
            timestamp=str(data["timestamp"]),
            details=dict(details),
        )


class AuditLog:
    """Ordered collection of :class:`AuditEvent` with export helpers."""

    def __init__(self, events: Iterable[AuditEvent] = ()) -> None:
        self.events: list[AuditEvent] = list(events)

    def __len__(self) -> int:
        return len(self.events)

    def __iter__(self):
        return iter(self.events)

    @property
    def next_seq(self) -> int:
        return self.events[-1].seq + 1 if self.events else 1

    def record(self, action: str, **details: Any) -> AuditEvent:
        """Append one event (validating the action name)."""
        if action not in AUDIT_ACTIONS:
            raise ValidationError(
                f"unknown audit action {action!r}; expected one of: "
                f"{', '.join(AUDIT_ACTIONS)}",
                field="action",
            )
        for key, value in details.items():
            # Free-text fields are bounded; structured fields (id lists, ...) are not.
            if key in ("reason", "memo", "note") and isinstance(value, str) and len(value) > MAX_REASON_LENGTH:
                raise ValidationError(
                    f"audit detail {key!r} must be at most {MAX_REASON_LENGTH} characters",
                    field=f"details.{key}",
                )
        event = AuditEvent(
            seq=self.next_seq, action=action, timestamp=_utc_now(), details=dict(details)
        )
        self.events.append(event)
        return event

    def filter(
        self,
        *,
        action: str | None = None,
        entry_id: str | None = None,
        account_id: str | None = None,
    ) -> list[AuditEvent]:
        """Events matching any supplied criterion (all events when none)."""
        results = []
        for event in self.events:
            if action is not None and event.action != action:
                continue
            if entry_id is not None and event.details.get("entry_id") != entry_id:
                continue
            if account_id is not None and event.details.get("account_id") != account_id:
                continue
            results.append(event)
        return results

    def counts(self) -> dict[str, int]:
        """``{action: count}`` over the whole log."""
        counts: dict[str, int] = {}
        for event in self.events:
            counts[event.action] = counts.get(event.action, 0) + 1
        return dict(sorted(counts.items()))

    def to_list(self) -> list[dict]:
        return [event.to_dict() for event in self.events]

    def to_jsonl(self) -> str:
        return "".join(
            json.dumps(event.to_dict(), sort_keys=True, default=str) + "\n"
            for event in self.events
        )

    def save(self, path: str | Path) -> Path:
        """Write the log as JSONL (atomic: temp file + replace)."""
        import os
        import tempfile

        target = Path(path)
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
                handle.write(self.to_jsonl())
                handle.flush()
                os.fsync(handle.fileno())
            finally:
                handle.close()
            os.replace(handle.name, target)
        except OSError as error:
            raise ValidationError(
                f"cannot write audit log {target}: {error}", field="path"
            ) from None
        return target

    @classmethod
    def load(cls, path: str | Path) -> "AuditLog":
        """Read a JSONL audit log back (strict: bad lines are errors)."""
        target = Path(path)
        try:
            text = target.read_text(encoding="utf-8")
        except OSError as error:
            raise ValidationError(
                f"cannot read audit log {target}: {error}", field="path"
            ) from None
        events: list[AuditEvent] = []
        for number, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                payload = json.loads(stripped)
            except json.JSONDecodeError as error:
                raise ValidationError(
                    f"{target.name} line {number} is not valid JSON: {error.msg}",
                    field="path",
                ) from None
            try:
                events.append(AuditEvent.from_dict(payload))
            except ValidationError as error:
                raise ValidationError(
                    f"{target.name} line {number}: {error.message}", field="path"
                ) from None
        return cls(events)

    def render_text(self) -> str:
        lines = [f"audit events: {len(self.events)}"]
        for event in self.events:
            detail = ", ".join(f"{k}={v}" for k, v in sorted(event.details.items()))
            lines.append(
                f"  #{event.seq:<4} {event.timestamp}  {event.action:<16} {detail}"
            )
        return "\n".join(lines) + "\n"
