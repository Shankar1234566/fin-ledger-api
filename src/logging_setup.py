"""Logging configuration for fin-ledger-api.

The library itself only *emits* (via the ``finledger`` logger); this module
configures it for applications - text or JSON lines, optional file sink, and
validated levels so a typo fails loudly instead of silently defaulting.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

from .errors import ValidationError

LOG_LEVELS: dict[str, int] = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}

LOGGER_NAME = "finledger"


class JsonFormatter(logging.Formatter):
    """Format records as one JSON object per line (log-shipper friendly)."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(record.created))
            + f".{int(record.msecs):03d}",
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
        }
        extra = getattr(record, "context", None)
        if isinstance(extra, dict):
            payload.update(extra)
        if record.exc_info and record.exc_info[1] is not None:
            payload["exception"] = record.exc_info[0].__name__
        return json.dumps(payload, sort_keys=True, default=str)


def resolve_level(level: str | int) -> int:
    """Map a level name to its numeric value (rejects unknown names)."""
    if isinstance(level, int) and not isinstance(level, bool):
        return level
    name = str(level).strip().lower()
    if name in LOG_LEVELS:
        return LOG_LEVELS[name]
    raise ValidationError(
        f"log level must be one of: {', '.join(LOG_LEVELS)}; got {level!r}", field="log_level"
    )


def configure_logging(
    level: str | int = "warning",
    *,
    json_logs: bool = False,
    file: str | Path | None = None,
    stream: Any = None,
    reset: bool = True,
) -> logging.Logger:
    """Configure and return the ``finledger`` logger.

    Handlers are replaced (not stacked) by default so repeated configuration -
    typical in tests - stays deterministic.
    """
    resolved = resolve_level(level)
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(resolved)
    logger.propagate = False
    if reset:
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()

    formatter: logging.Formatter = (
        JsonFormatter()
        if json_logs
        else logging.Formatter("%(levelname)-7s %(name)s: %(message)s")
    )
    handler: logging.Handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    if file is not None:
        path = Path(file)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(path, encoding="utf-8")
        except OSError as error:
            raise ValidationError(
                f"cannot open log file {path}: {error}", field="log_file"
            ) from None
        file_handler.setFormatter(JsonFormatter() if json_logs else formatter)
        logger.addHandler(file_handler)

    return logger


def get_logger() -> logging.Logger:
    """Return the shared ``finledger`` logger (configured or not)."""
    return logging.getLogger(LOGGER_NAME)
