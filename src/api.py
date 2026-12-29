"""Thin JSON REST layer over :class:`src.ledger.Ledger`.

``LedgerApp.dispatch(method, target, body)`` is a pure request/response
function (no sockets), which makes every route testable in-process. The
module also ships ``create_server``/``serve``: a small threaded HTTP server
built on :mod:`http.server` that maps HTTP requests onto ``dispatch``.

Routes:

===============================  ======  ============================
target                           method  purpose
===============================  ======  ============================
``/health``                      GET     liveness + ledger stats
``/accounts``                    GET     list accounts
``/accounts``                    POST    create an account
``/accounts/{id}``               GET     one account
``/accounts/{id}/statement``     GET     account statement
``/accounts/{id}/close``         POST    close a zero-balance account
``/entries``                     GET     journal
``/entries``                     POST    post one entry or a batch
``/entries/{id}/void``           POST    void an entry
``/entries/{id}``                GET     one entry
``/reports/summary``             GET     export summary
``/reports/trial-balance``       GET     trial balance (text/json/csv)
``/reports/income-statement``    GET     income statement
``/reports/balance-sheet``       GET     balance sheet
``/audit``                       GET     audit trail
``/reconcile``                   POST    reconcile against a statement
===============================  ======  ============================

Error responses are JSON objects shaped like ``LedgerError.to_dict()`` with an
added ``status`` field, so clients can branch on the stable ``error`` code.
"""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Mapping
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .errors import LedgerError, NotFoundError, ValidationError
from .ledger import Ledger
from .reporting import (
    account_statement,
    balance_sheet,
    export_summary,
    income_statement,
    trial_balance_report,
    trial_balance_csv,
)
from .reconciliation import reconcile
from .serialization import load_ledger, save_ledger
from .validation import check_unknown_keys

#: JSON media type used for every response body.
JSON_MEDIA_TYPE = "application/json; charset=utf-8"

#: Error code -> HTTP status. Anything unmapped is a server error.
ERROR_STATUS: dict[str, int] = {
    "validation_error": 400,
    "currency_error": 400,
    "reconciliation_error": 400,
    "not_found": 404,
    "duplicate_error": 409,
    "balance_error": 409,
    "serialization_error": 422,
}


def status_for(error: LedgerError) -> int:
    """Map a :class:`LedgerError` subclass onto an HTTP status code."""
    return ERROR_STATUS.get(getattr(error, "code", ""), 500)


class _Route:
    """One compiled route: method + path pattern + handler."""

    __slots__ = ("method", "pattern", "handler")

    def __init__(self, method: str, pattern: str, handler: Callable[..., Any]):
        self.method = method
        self.pattern = re.compile(f"^{pattern}$")
        self.handler = handler


class LedgerApp:
    """Dispatch HTTP-shaped requests against a single ledger.

    ``path`` (optional) is a ledger file: when set, successful mutations are
    persisted atomically after each request, and the ledger is (re)loaded from
    disk on construction.
    """

    def __init__(self, ledger: Ledger | None = None, *, path: str | None = None):
        self.path = path
        if path is not None:
            self.ledger = load_ledger(path)
        else:
            self.ledger = ledger if ledger is not None else Ledger()

    # -- persistence -----------------------------------------------------
    def save(self) -> None:
        if self.path is not None:
            save_ledger(self.ledger, self.path)

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def _require_object(body: Any) -> Mapping[str, Any]:
        if not isinstance(body, Mapping):
            raise ValidationError("request body must be a JSON object", field="body")
        return body

    @staticmethod
    def _query(target: str) -> tuple[str, dict[str, list[str]]]:
        parts = urlsplit(target)
        return parts.path.rstrip("/") or "/", parse_qs(parts.query)

    # -- route handlers --------------------------------------------------
    def _health(self, params, _groups, _body, _method):
        return 200, {
            "service": "fin-ledger",
            "version": __version__,
            "accounts": len(self.ledger.accounts),
            "entries": len(self.ledger.entries),
            "balanced": self.ledger.is_balanced(),
        }

    def _list_accounts(self, params, _groups, _body, _method):
        return 200, {
            "accounts": [
                account.to_dict() for account in self.ledger.accounts.values()
            ]
        }

    def _get_account(self, _params, groups, _body, _method):
        account = self.ledger.get_account(groups["account_id"])
        return 200, account.to_dict()

    def _create_account(self, _params, _groups, body, _method):
        payload = self._require_object(body)
        check_unknown_keys(
            dict(payload), {"account_id", "name", "currency", "account_type"}, "body"
        )
        account = self.ledger.create_account(
            payload.get("account_id"),
            payload.get("name"),
            currency=payload.get("currency", "INR"),
            account_type=payload.get("account_type", "asset"),
        )
        self.save()
        return 201, account.to_dict()

    def _statement(self, params, groups, _body, _method):
        report = account_statement(self.ledger, groups["account_id"])
        return 200, report

    def _close_account(self, _params, groups, _body, _method):
        account = self.ledger.close_account(groups["account_id"])
        self.save()
        return 200, account.to_dict()

    def _list_entries(self, params, _groups, _body, _method):
        account_id = (params.get("account") or [None])[0]
        entries = (
            self.ledger.entries_for(account_id) if account_id else self.ledger.entries
        )
        return 200, {"entries": [entry.to_dict() for entry in entries]}

    def _get_entry(self, _params, groups, _body, _method):
        entry = self.ledger.get_entry(groups["entry_id"])
        return 200, entry.to_dict()

    def _post_entries(self, _params, _groups, body, _method):
        payload = self._require_object(body)
        # A single entry object or {"entries": [...]} batch; per-entry keys are
        # validated by post_batch (which also guarantees atomicity).
        if "entries" in payload:
            check_unknown_keys(dict(payload), {"entries"}, "body")
            drafts = payload["entries"]
        else:
            drafts = [payload]
        posted = self.ledger.post_batch(drafts)
        self.save()
        return 201, {"entries": [entry.to_dict() for entry in posted]}

    def _void_entry(self, _params, groups, body, _method):
        payload = self._require_object(body) if body is not None else {}
        check_unknown_keys(dict(payload), {"reason", "reversal_id"}, "body")
        reversal = self.ledger.void_entry(
            groups["entry_id"],
            reason=str(payload.get("reason", "")),
            reversal_id=payload.get("reversal_id"),
        )
        self.save()
        # Report both halves: the now-void original and its posted reversal.
        original = self.ledger.get_entry(groups["entry_id"])
        return 200, {"entry": original.to_dict(), "reversal": reversal.to_dict()}

    def _summary(self, _params, _groups, _body, _method):
        return 200, export_summary(self.ledger)

    def _trial_balance(self, params, _groups, _body, _method):
        report = trial_balance_report(self.ledger)
        fmt = (params.get("format") or ["json"])[0]
        if fmt == "csv":
            return 200, {"content": trial_balance_csv(report), "format": "csv"}
        return 200, report

    def _income(self, params, _groups, _body, _method):
        report = income_statement(
            self.ledger,
            period_start=(params.get("start") or [None])[0],
            period_end=(params.get("end") or [None])[0],
        )
        return 200, report

    def _balance_sheet(self, _params, _groups, _body, _method):
        return 200, balance_sheet(self.ledger)

    def _audit(self, params, _groups, _body, _method):
        action = (params.get("action") or [None])[0]
        events = self.ledger.audit.filter(action=action)
        return 200, {"count": len(events), "events": [e.to_dict() for e in events]}

    def _reconcile(self, _params, _groups, body, _method):
        payload = self._require_object(body)
        check_unknown_keys(
            dict(payload), {"statement", "tolerance", "strict"}, "body"
        )
        report = reconcile(
            self.ledger,
            payload.get("statement"),
            tolerance=payload.get("tolerance", "0.00"),
            strict=bool(payload.get("strict", False)),
        )
        return 200, report.to_dict()

    # -- dispatch --------------------------------------------------------
    def _routes(self) -> list[_Route]:
        return [
            _Route("GET", r"/health", self._health),
            _Route("GET", r"/accounts", self._list_accounts),
            _Route("POST", r"/accounts", self._create_account),
            _Route("GET", r"/accounts/(?P<account_id>[A-Za-z0-9._-]+)", self._get_account),
            _Route(
                "GET",
                r"/accounts/(?P<account_id>[A-Za-z0-9._-]+)/statement",
                self._statement,
            ),
            _Route(
                "POST",
                r"/accounts/(?P<account_id>[A-Za-z0-9._-]+)/close",
                self._close_account,
            ),
            _Route("GET", r"/entries", self._list_entries),
            _Route("POST", r"/entries", self._post_entries),
            _Route("GET", r"/entries/(?P<entry_id>[A-Za-z0-9._-]+)", self._get_entry),
            _Route(
                "POST",
                r"/entries/(?P<entry_id>[A-Za-z0-9._-]+)/void",
                self._void_entry,
            ),
            _Route("GET", r"/reports/summary", self._summary),
            _Route("GET", r"/reports/trial-balance", self._trial_balance),
            _Route("GET", r"/reports/income-statement", self._income),
            _Route("GET", r"/reports/balance-sheet", self._balance_sheet),
            _Route("GET", r"/audit", self._audit),
            _Route("POST", r"/reconcile", self._reconcile),
        ]

    def dispatch(
        self, method: str, target: str, body: Any = None
    ) -> tuple[int, Any]:
        """Route one request; returns ``(http_status, json_payload)``."""
        try:
            return self._dispatch(method.upper(), target, body)
        except LedgerError as error:
            return status_for(error), {
                "error": error.code,
                "message": error.message,
                **({"field": error.field} if error.field else {}),
                "status": status_for(error),
            }
        except Exception as error:  # pragma: no cover - safety net
            return 500, {
                "error": "internal_error",
                "message": str(error),
                "status": 500,
            }

    def _dispatch(self, method: str, target: str, body: Any) -> tuple[int, Any]:
        path, params = self._query(target)
        routes = self._routes()
        path_matched = False
        for route in routes:
            match = route.pattern.match(path)
            if not match:
                continue
            path_matched = True
            if route.method != method:
                continue
            return route.handler(params, match.groupdict(), body, method)
        if path_matched:
            allowed = sorted(r.method for r in routes if r.pattern.match(path))
            return 405, {
                "error": "method_not_allowed",
                "message": (
                    f"method {method} not allowed for {path}; "
                    f"allowed: {', '.join(allowed)}"
                ),
                "allowed": allowed,
                "status": 405,
            }
        raise NotFoundError(f"no route for {path}", field="path")


class LedgerRequestHandler(BaseHTTPRequestHandler):
    """Maps one HTTP request onto :meth:`LedgerApp.dispatch`.

    ``server.app`` carries the :class:`LedgerApp` instance.
    """

    server_version = f"fin-ledger/{__version__}"

    def _respond(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8") + b"\n"
        self.send_response(status)
        self.send_header("Content-Type", JSON_MEDIA_TYPE)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle(self) -> None:
        app: LedgerApp = self.server.app  # type: ignore[attr-defined]
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if raw:
            try:
                body = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                self._respond(400, {
                    "error": "validation_error",
                    "message": "request body is not valid JSON",
                    "field": "body",
                    "status": 400,
                })
                return
        else:
            body = None
        # dispatch() splits the query string itself, so pass the raw target.
        status, payload = app.dispatch(self.command, self.path, body)
        self._respond(status, payload)

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        self._handle()

    def do_POST(self) -> None:  # noqa: N802 (http.server API)
        self._handle()

    def log_message(self, format: str, *args: Any) -> None:
        """Silence the default stderr chatter (tests and library use)."""
        return


def create_server(
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    app: LedgerApp | None = None,
    ledger: Ledger | None = None,
    path: str | None = None,
) -> ThreadingHTTPServer:
    """Build (but do not start) a threaded HTTP server for ``app``."""
    if app is None:
        app = LedgerApp(ledger, path=path)
    server = ThreadingHTTPServer((host, port), LedgerRequestHandler)
    server.app = app  # type: ignore[attr-defined]
    server.daemon_threads = True
    return server


def serve(host: str = "127.0.0.1", port: int = 0, *, path: str | None = None) -> None:
    """Run the REST API until interrupted (Ctrl-C)."""
    server = create_server(host, port, path=path)
    actual_port = server.server_address[1]
    print(f"fin-ledger API listening on http://{host}:{actual_port}/health")
    try:
        server.serve_forever()
    except KeyboardInterrupt:  # pragma: no cover - interactive path
        pass
    finally:
        server.shutdown()
        server.server_close()
