"""Command-line interface for fin-ledger-api.

Commands operate on a JSON ledger document on disk, so the engine can be used
without writing a line of Python::

    python -m src demo --output ledger.json
    python -m src report --ledger ledger.json --kind trial
    python -m src reconcile --ledger ledger.json --statement statement.json

Exit codes: ``0`` success, ``1`` books not reconciled/balanced, ``2``
usage or data error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence, TextIO

from . import __version__
from .audit import AUDIT_ACTIONS, AuditLog
from .errors import LedgerError
from .ledger import Ledger
from .logging_setup import LOG_LEVELS, configure_logging
from .reconciliation import reconcile
from .reporting import (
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
from .importers import export_entries_csv, import_entries_csv
from .serialization import load_ledger, save_ledger
from .words import amount_in_words

EXIT_OK = 0
EXIT_MISMATCH = 1
EXIT_ERROR = 2

USAGE_EPILOGUE = """\
examples:
  python -m src demo --output ledger.json
  python -m src report --ledger ledger.json --kind trial
  python -m src report --ledger ledger.json --kind income --format json
  python -m src statement --ledger ledger.json --account cash
  python -m src reconcile --ledger ledger.json --statement statement.json
  python -m src audit --ledger ledger.json --action entry_posted
  python -m src post --ledger ledger.json --id e9 --debit cash --credit sales --amount 99.50
  python -m src serve --port 8000 --ledger ledger.json
  python -m src words --amount 250.25 --currency INR
  python -m src import --ledger ledger.json --file journal.csv
  python -m src export --ledger ledger.json --output journal.csv

exit codes: 0 = ok, 1 = books unbalanced/unreconciled, 2 = usage or data error
"""


class _Parser(argparse.ArgumentParser):
    """Argument parser that exits with the CLI's code-2 convention."""

    def error(self, message: str) -> Any:
        self.exit(EXIT_ERROR, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="fin-ledger",
        description="Double-entry financial ledger: post, report, reconcile.",
        epilog=USAGE_EPILOGUE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"fin-ledger {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    demo = subparsers.add_parser("demo", help="write a deterministic demo ledger")
    demo.add_argument("--output", "-o", metavar="FILE", default="ledger.json")
    demo.add_argument("--force", action="store_true", help="overwrite an existing file")
    demo.set_defaults(handler=_cmd_demo)

    report = subparsers.add_parser("report", help="render a report from a ledger file")
    report.add_argument("--ledger", "-l", metavar="FILE", required=True)
    report.add_argument(
        "--kind", "-k", choices=("summary", "trial", "income", "balance"), default="trial"
    )
    report.add_argument("--format", "-f", choices=("text", "json", "csv"), default="text")
    report.add_argument("--output", "-o", metavar="FILE", help="write the report to this file")
    report.set_defaults(handler=_cmd_report)

    statement = subparsers.add_parser("statement", help="running-balance journal for one account")
    statement.add_argument("--ledger", "-l", metavar="FILE", required=True)
    statement.add_argument("--account", "-a", metavar="ID", required=True)
    statement.add_argument("--format", "-f", choices=("text", "json"), default="text")
    statement.set_defaults(handler=_cmd_statement)

    rec = subparsers.add_parser("reconcile", help="compare the ledger with a statement file")
    rec.add_argument("--ledger", "-l", metavar="FILE", required=True)
    rec.add_argument("--statement", "-s", metavar="FILE", required=True)
    rec.add_argument("--tolerance", type=str, default="0.00")
    rec.add_argument("--strict", action="store_true", help="accounts missing from the statement fail")
    rec.add_argument("--format", "-f", choices=("text", "json"), default="text")
    rec.set_defaults(handler=_cmd_reconcile)

    audit = subparsers.add_parser("audit", help="show the ledger's audit trail")
    audit.add_argument("--ledger", "-l", metavar="FILE", required=True)
    audit.add_argument("--action", choices=AUDIT_ACTIONS, help="filter by action")
    audit.add_argument("--format", "-f", choices=("text", "json"), default="text")
    audit.add_argument("--output", "-o", metavar="FILE", help="write the log to this file")
    audit.set_defaults(handler=_cmd_audit)

    create = subparsers.add_parser("create-account", help="add an account and save")
    create.add_argument("--ledger", "-l", metavar="FILE", required=True)
    create.add_argument("--id", dest="account_id", metavar="ID", required=True)
    create.add_argument("--name", metavar="NAME", required=True)
    create.add_argument("--type", dest="account_type", default="asset",
                        choices=("asset", "liability", "equity", "revenue", "expense"))
    create.add_argument("--currency", default="INR")
    create.set_defaults(handler=_cmd_create_account)

    post = subparsers.add_parser("post", help="post one entry and save")
    post.add_argument("--ledger", "-l", metavar="FILE", required=True)
    post.add_argument("--id", dest="entry_id", metavar="ID", required=True)
    post.add_argument("--debit", metavar="ACCOUNT", required=True)
    post.add_argument("--credit", metavar="ACCOUNT", required=True)
    post.add_argument("--amount", metavar="AMOUNT", required=True)
    post.add_argument("--memo", default="")
    post.add_argument("--posted-by", default="")
    post.set_defaults(handler=_cmd_post)

    void = subparsers.add_parser("void", help="void an entry (posts a reversal) and save")
    void.add_argument("--ledger", "-l", metavar="FILE", required=True)
    void.add_argument("--id", dest="entry_id", metavar="ID", required=True)
    void.add_argument("--reason", default="")
    void.set_defaults(handler=_cmd_void)

    serve_cmd = subparsers.add_parser("serve", help="run the JSON REST API")
    serve_cmd.add_argument("--host", default="127.0.0.1")
    serve_cmd.add_argument("--port", type=int, default=8000)
    serve_cmd.add_argument("--ledger", "-l", metavar="FILE",
                           help="serve this ledger file (mutations are saved back)")
    serve_cmd.set_defaults(handler=_cmd_serve)

    words_cmd = subparsers.add_parser(
        "words", help="spell an amount in words (cheques, invoices)"
    )
    words_cmd.add_argument("--amount", "-a", metavar="AMOUNT", required=True)
    words_cmd.add_argument("--currency", "-c", default="INR")
    words_cmd.add_argument("--system", choices=("indian", "international"),
                           default=None,
                           help="override the per-currency numbering system")
    words_cmd.set_defaults(handler=_cmd_words)

    imp = subparsers.add_parser(
        "import", help="post journal entries from a CSV file (atomic)"
    )
    imp.add_argument("--ledger", "-l", metavar="FILE", required=True)
    imp.add_argument("--file", "-f", metavar="CSV", required=True)
    imp.set_defaults(handler=_cmd_import)

    exp = subparsers.add_parser("export", help="write the journal to CSV")
    exp.add_argument("--ledger", "-l", metavar="FILE", required=True)
    exp.add_argument("--output", "-o", metavar="CSV",
                     help="write to this file (default: stdout)")
    exp.set_defaults(handler=_cmd_export)

    return parser


# -- helpers ---------------------------------------------------------------


def _fail(error: LedgerError, *, as_json: bool, err: TextIO) -> int:
    if as_json:
        err.write(json.dumps({"result": "error", **error.to_dict()}, sort_keys=True) + "\n")
    else:
        err.write(f"error: {error}\n")
    return EXIT_ERROR


def _write(text: str, target: str | None, out: TextIO) -> None:
    if target:
        path = Path(target)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        except OSError as error:
            raise LedgerError(f"cannot write {path}: {error}", field="output") from None
        out.write(f"wrote {path}\n")
    else:
        out.write(text)


def _build_demo_ledger() -> Ledger:
    """A small but complete set of books: retail shop, deterministic."""
    ledger = Ledger()
    ledger.create_account("cash", "Cash", account_type="asset")
    ledger.create_account("inventory", "Inventory", account_type="asset")
    ledger.create_account("bank", "Bank", account_type="asset")
    ledger.create_account("loan", "Bank Loan", account_type="liability")
    ledger.create_account("capital", "Owner Capital", account_type="equity")
    ledger.create_account("sales", "Sales Revenue", account_type="revenue")
    ledger.create_account("rent", "Rent Expense", account_type="expense")
    ledger.create_account("cogs", "Cost of Goods Sold", account_type="expense")
    drafts = [
        {"entry_id": "e01", "debit_account": "bank", "credit_account": "capital",
         "amount": "100000.00", "memo": "owner capital injection"},
        {"entry_id": "e02", "debit_account": "bank", "credit_account": "loan",
         "amount": "50000.00", "memo": "term loan"},
        {"entry_id": "e03", "debit_account": "inventory", "credit_account": "bank",
         "amount": "40000.00", "memo": "initial stock purchase"},
        {"entry_id": "e04", "debit_account": "cash", "credit_account": "bank",
         "amount": "10000.00", "memo": "cash withdrawal"},
        {"entry_id": "e05", "debit_account": "bank", "credit_account": "sales",
         "amount": "60000.00", "memo": "card sales"},
        {"entry_id": "e06", "debit_account": "cash", "credit_account": "sales",
         "amount": "15000.00", "memo": "counter sales"},
        {"entry_id": "e07", "debit_account": "cogs", "credit_account": "inventory",
         "amount": "30000.00", "memo": "cost of stock sold"},
        {"entry_id": "e08", "debit_account": "rent", "credit_account": "bank",
         "amount": "12000.00", "memo": "monthly rent"},
        {"entry_id": "e09", "debit_account": "cash", "credit_account": "sales",
         "amount": "250.00", "memo": "small sale"},
    ]
    ledger.post_batch(drafts)
    return ledger


# -- commands --------------------------------------------------------------


def _cmd_demo(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    target = Path(args.output)
    if target.exists() and not args.force:
        raise LedgerError(
            f"{target} already exists (use --force to overwrite)", field="output"
        )
    ledger = _build_demo_ledger()
    save_ledger(ledger, target)
    out.write(
        f"demo ledger written: {target} "
        f"({len(ledger.accounts)} accounts, {len(ledger.entries)} entries, "
        f"trial balance {ledger.trial_balance()})\n"
    )
    return EXIT_OK


def _cmd_report(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    ledger = load_ledger(args.ledger)
    kind, fmt = args.kind, args.format
    if fmt == "csv":
        if kind != "trial":
            raise LedgerError(
                "CSV output is only available for --kind trial", field="format"
            )
        text = trial_balance_csv(trial_balance_report(ledger))
    elif kind == "summary":
        text = to_json(export_summary(ledger)) if fmt == "json" else _render_summary(ledger)
    elif kind == "trial":
        report = trial_balance_report(ledger)
        text = to_json(report) if fmt == "json" else render_trial_balance(report)
    elif kind == "income":
        report = income_statement(ledger)
        text = to_json(report) if fmt == "json" else render_income_statement(report)
    else:
        report = balance_sheet(ledger)
        text = to_json(report) if fmt == "json" else render_balance_sheet(report)
    _write(text, args.output, out)
    # Unbalanced books are a data problem worth flagging to scripts.
    if not ledger.is_balanced():
        err.write("warning: trial balance is not zero\n")
        return EXIT_MISMATCH
    return EXIT_OK


def _render_summary(ledger: Ledger) -> str:
    summary = export_summary(ledger)
    lines = ["ledger summary"]
    lines.append(f"entries: {summary['entry_count']}")
    lines.append(f"trial balance: {summary['trial_balance']}")
    lines.append("")
    lines.append(f"{'account':<20} {'balance':>16}")
    lines.append("-" * 38)
    for account_id, balance in sorted(summary["accounts"].items()):
        lines.append(f"{account_id:<20} {balance:>16}")
    return "\n".join(lines) + "\n"


def _cmd_statement(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    ledger = load_ledger(args.ledger)
    report = account_statement(ledger, args.account)
    text = to_json(report) if args.format == "json" else render_account_statement(report)
    out.write(text)
    return EXIT_OK


def _cmd_reconcile(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    ledger = load_ledger(args.ledger)
    try:
        statement = json.loads(Path(args.statement).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LedgerError(f"statement file not found: {args.statement}", field="statement") from None
    except json.JSONDecodeError as error:
        raise LedgerError(
            f"invalid JSON in statement: {error.msg} (line {error.lineno})", field="statement"
        ) from None
    except OSError as error:
        raise LedgerError(f"cannot read statement: {error}", field="statement") from None

    report = reconcile(ledger, statement, tolerance=args.tolerance, strict=args.strict)
    out.write(to_json(report.to_dict()) if args.format == "json" else report.render_text())
    return EXIT_OK if report.is_reconciled else EXIT_MISMATCH


def _cmd_audit(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    ledger = load_ledger(args.ledger)
    events = ledger.audit.filter(action=args.action) if args.action else list(ledger.audit)
    view = AuditLog(events)
    if args.output:
        target = view.save(args.output)
        out.write(f"wrote {len(view)} audit event(s) to {target}\n")
        return EXIT_OK
    out.write(to_json({"count": len(view), "events": view.to_list()})
              if args.format == "json" else view.render_text())
    return EXIT_OK


def _cmd_create_account(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    ledger = load_ledger(args.ledger)
    ledger.create_account(
        args.account_id, args.name, currency=args.currency, account_type=args.account_type
    )
    save_ledger(ledger, args.ledger)
    out.write(
        f"account {args.account_id} created in {args.ledger} "
        f"({len(ledger.accounts)} accounts)\n"
    )
    return EXIT_OK


def _cmd_post(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    ledger = load_ledger(args.ledger)
    entry = ledger.post_entry(
        args.entry_id, args.debit, args.credit, args.amount,
        memo=args.memo, posted_by=args.posted_by,
    )
    save_ledger(ledger, args.ledger)
    out.write(
        f"posted {entry.entry_id}: {entry.debit_account} -> {entry.credit_account} "
        f"{entry.amount}\n"
    )
    return EXIT_OK


def _cmd_void(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    ledger = load_ledger(args.ledger)
    reversal = ledger.void_entry(args.entry_id, reason=args.reason)
    save_ledger(ledger, args.ledger)
    out.write(f"voided {args.entry_id} via reversal {reversal.entry_id}\n")
    return EXIT_OK


def _cmd_serve(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    from .api import create_server  # local import keeps CLI startup light

    server = create_server(args.host, args.port, path=args.ledger)
    host, port = server.server_address[0], server.server_address[1]
    out.write(f"fin-ledger API listening on http://{host}:{port}/health\n")
    out.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return EXIT_OK


def _cmd_words(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    out.write(amount_in_words(args.amount, args.currency, system=args.system) + "\n")
    return EXIT_OK


def _cmd_import(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    ledger = load_ledger(args.ledger)
    path = Path(args.file)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise LedgerError(f"cannot read {path}: {error}", field="file") from None
    entries = import_entries_csv(ledger, text, source=path.name)
    save_ledger(ledger, args.ledger)
    noun = "entry" if len(entries) == 1 else "entries"
    out.write(f"posted {len(entries)} {noun} from {path.name}\n")
    return EXIT_OK


def _cmd_export(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    ledger = load_ledger(args.ledger)
    _write(export_entries_csv(ledger), args.output, out)
    return EXIT_OK


# -- entry points ----------------------------------------------------------


def main(argv: Sequence[str] | None = None, *, out: TextIO | None = None,
         err: TextIO | None = None) -> int:
    """Run the CLI; returns an exit code (never raises ``SystemExit``)."""
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    parser = build_parser()
    import contextlib

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            args = parser.parse_args(list(argv) if argv is not None else None)
        except SystemExit as error:  # --help / --version / usage errors
            return EXIT_OK if error.code in (None, 0) else EXIT_ERROR

    try:
        configure_logging("warning")
        return args.handler(args, out, err)
    except LedgerError as error:
        return _fail(error, as_json=getattr(args, "format", "text") == "json", err=err)
    except KeyboardInterrupt:
        err.write("\ninterrupted\n")
        return 130


def run() -> None:
    """Console-script entry point."""
    sys.exit(main())


if __name__ == "__main__":  # pragma: no cover
    run()
