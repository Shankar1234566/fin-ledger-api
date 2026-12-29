# Fin Ledger API

A double-entry financial ledger engine with atomic postings, reconciliation,
financial reporting, an append-only audit trail, CSV journal import/export,
amount-to-words, and a stdlib JSON REST API — no runtime dependencies.

[![CI](https://github.com/Shankar1234566/fin-ledger-api/actions/workflows/ci.yml/badge.svg)](https://github.com/Shankar1234566/fin-ledger-api/actions/workflows/ci.yml)

## Overview

Fin Ledger API implements double-entry accounting where every transaction
debits one account and credits another, so the books always balance by
construction. It ships three interfaces over the same engine:

- **Python library** — `Ledger`, reports, reconciliation, persistence
- **CLI** (`fin-ledger` / `python -m src`) — 12 commands operating on a JSON ledger file
- **REST API** — JSON over HTTP, stdlib only (`http.server`)

### Key features

- **Double-entry engine** — accounts, postings, atomic batches, closing accounts
- **Void with reversal** — voiding posts a reversing entry; the audit trail keeps both
- **Reports** — summary, trial balance (text/JSON/CSV), income statement, balance sheet, per-account statements with running balances
- **Reconciliation** — compare ledger balances with an external statement, with tolerance and strict modes
- **Independent verification** — replay every entry and detect balance drift (tamper/corruption check)
- **CSV journal** — strict, atomic import; full export (round-trips)
- **Amount-to-words** — Indian (lakh/crore) and international numbering for cheques/invoices
- **Append-only audit** — every mutation recorded, filterable, JSONL export
- **Logging** — text or JSON logs, configurable level, optional file sink
- **Validation** — every input checked; aggregated error reporting; stable error codes
- **Exit-code contract** — `0` ok, `1` books unbalanced/unreconciled, `2` usage/data error, `130` interrupt

### By the numbers

| Metric | Value |
| --- | --- |
| Production code | 16 modules, **2,468** code lines |
| Tests | 14 files, **442** tests, **2,552** code lines |
| Coverage | **99%** of 3,617 statements |
| Runtime dependencies | none (Python ≥ 3.11 standard library) |
| CI | GitHub Actions, Python 3.11 + 3.12 |

## Architecture

```
src/
├── __init__.py        public API re-exports (__version__, Ledger, reports, ...)
├── errors.py          LedgerError hierarchy with stable codes + JSON payloads
├── validation.py      id/name/memo rules, ErrorCollector (aggregate errors)
├── money.py           currencies, Decimal parsing, quantization, formatting
├── models.py          Account and Entry dataclasses with invariants
├── ledger.py          the engine: create/close accounts, post/void, balances
├── reconciliation.py  statement normalization, reconcile(), verify_trial_balance()
├── reporting.py       summary/trial/income/balance/statement + renderers
├── audit.py           AuditLog/AuditEvent: append-only, filterable, JSONL
├── serialization.py   versioned document save/load + balance-replay check
├── importers.py       strict CSV journal import/export (atomic via post_batch)
├── words.py           amount-to-words (indian / international systems)
├── api.py             LedgerApp.dispatch() + threaded HTTP server
├── logging_setup.py   text/JSON formatters, level, file sink
├── cli.py             argparse CLI (12 commands)
└── __main__.py        `python -m src` entry point
tests/                 442 tests across 14 files
```

Dependency direction is one-way: `errors → validation/money → models →
ledger → (reconciliation | reporting | audit | serialization | importers |
words) → api → cli`. Nothing imports the CLI or the HTTP layer.

## Setup

Requires Python 3.11 or newer.

```bash
git clone https://github.com/Shankar1234566/fin-ledger-api
cd fin-ledger-api
python -m pip install -r requirements.txt   # test dependencies (pytest)
python -m pip install -e .                  # optional: installs the `fin-ledger` script
```

The runtime has **zero third-party dependencies**; `requirements.txt` only
carries pytest for the test suite.

## Library quickstart

```python
from src import Ledger

ledger = Ledger()
ledger.create_account("cash", "Cash", account_type="asset")
ledger.create_account("sales", "Sales", account_type="revenue")
ledger.post_entry("e1", "cash", "sales", "250.00", memo="Sale")

print(ledger.balance_of("cash"))   # 250.00
print(ledger.trial_balance())      # 0.00  (debits == credits)
print(ledger.is_balanced())        # True
```

Batch postings are atomic — all entries post or none do:

```python
ledger.post_batch([
    {"entry_id": "e2", "debit_account": "cash", "credit_account": "sales",
     "amount": "10.00"},
    {"entry_id": "e3", "debit_account": "cash", "credit_account": "ghost",
     "amount": "10.00"},          # unknown account: whole batch is rejected
])
```

Persistence verifies itself — every account balance is re-derived from the
entry log on load, and drift raises `SerializationError`:

```python
from src import save_ledger, load_ledger

save_ledger(ledger, "ledger.json")
same = load_ledger("ledger.json")   # replay-checked, tamper-evident
```

## CLI usage

Every command works on a JSON ledger file. Use `python -m src ...` or the
installed `fin-ledger ...` script.

```bash
# 1. Create a deterministic demo ledger (8 accounts, 9 entries)
python -m src demo --output ledger.json
# demo ledger written: ledger.json (8 accounts, 9 entries, trial balance 0.00)

# 2. Reports
python -m src report --ledger ledger.json --kind trial      # text trial balance
python -m src report --ledger ledger.json --kind income --format json
python -m src report --ledger ledger.json --kind balance    # balance sheet
python -m src report --ledger ledger.json --kind trial --format csv

# 3. Account statement with running balances
python -m src statement --ledger ledger.json --account cash

# 4. Reconcile against an external statement
python -c "import json; json.dump({'cash': '25250.00'}, open('statement.json', 'w'))"
python -m src reconcile --ledger ledger.json --statement statement.json
# reconciliation: reconciled

# 5. Audit trail
python -m src audit --ledger ledger.json --format json
# {"count": 9, ...}   8 account_created + 1 batch_posted

# 6. Mutations (persisted atomically after each command)
python -m src create-account --ledger ledger.json --id tax --name "Tax Payable" --type liability
python -m src post --ledger ledger.json --id e10 --debit cash --credit sales --amount 42.50
python -m src void --ledger ledger.json --id e01 --reason "wrong invoice"
# voided e01 via reversal e01-rev

# 7. CSV journal: export writes the whole journal; import posts rows atomically
python -m src export --ledger ledger.json --output journal.csv
python -c "open('topup.csv','w').write('entry_id,debit_account,credit_account,amount,memo\ntop1,cash,sales,1.25,rounding\n')"
python -m src import --ledger ledger.json --file topup.csv
# posted 1 entry from topup.csv

# 8. Amount in words (cheques, invoices)
python -m src words --amount 250.25
# INR Two Hundred Fifty and Twenty-Five Paise Only
python -m src words --amount 100000 --currency USD
# USD One Hundred Thousand Only

# 9. Serve the REST API
python -m src serve --port 8000 --ledger ledger.json
# fin-ledger API listening on http://127.0.0.1:8000/health
```

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | success |
| `1` | books unbalanced or unreconciled (data mismatch) |
| `2` | usage or data error (bad arguments, invalid ledger, validation failure) |
| `130` | interrupted (Ctrl-C) |

With `--format json`, errors are emitted as JSON on stderr:
`{"result": "error", "error": "not_found", "message": "...", ...}`.

## REST API

`python -m src serve --ledger ledger.json` starts a threaded JSON server.
Every response is a JSON object; errors carry a stable `error` code and the
HTTP status:

| Status | Error codes |
| --- | --- |
| 400 | `validation_error`, `currency_error`, `reconciliation_error` |
| 404 | `not_found` |
| 405 | `method_not_allowed` (includes `allowed` methods) |
| 409 | `duplicate_error`, `balance_error` |
| 422 | `serialization_error` |
| 500 | `internal_error` |

### Routes

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | service version, account/entry counts, balanced flag |
| GET | `/accounts` | list accounts |
| POST | `/accounts` | create account `{account_id, name, currency?, account_type?}` |
| GET | `/accounts/{id}` | one account |
| GET | `/accounts/{id}/statement` | running-balance statement |
| POST | `/accounts/{id}/close` | close a zero-balance account (409 if nonzero) |
| GET | `/entries` | journal (`?account=` filter) |
| POST | `/entries` | post one entry, or `{"entries": [...]}` atomically |
| GET | `/entries/{id}` | one entry |
| POST | `/entries/{id}/void` | void an entry → `{entry, reversal}` |
| GET | `/reports/summary` | account balances + entry count + trial balance |
| GET | `/reports/trial-balance` | trial balance (`?format=csv` for CSV) |
| GET | `/reports/income-statement` | `?start=` / `?end=` period filter |
| GET | `/reports/balance-sheet` | assets vs liabilities + equity |
| GET | `/audit` | audit trail (`?action=` filter) |
| POST | `/reconcile` | `{statement, tolerance?, strict?}` |

### Example session

```python
import json, threading, urllib.request
from src.api import create_server

server = create_server("127.0.0.1", 0)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_address[1]}"

def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method)
    with urllib.request.urlopen(request) as response:
        return response.status, json.loads(response.read())

print(call("GET", "/health"))
# (200, {'service': 'fin-ledger', 'version': '1.0.0', 'accounts': 0, ...})
call("POST", "/accounts", {"account_id": "cash", "name": "Cash"})
call("POST", "/accounts", {"account_id": "sales", "name": "Sales",
                           "account_type": "revenue"})
status, body = call("POST", "/entries",
                    {"entry_id": "e1", "debit_account": "cash",
                     "credit_account": "sales", "amount": "10.00"})
print(status, body["entries"][0]["entry_id"])        # 201 e1
status, report = call("GET", "/reports/trial-balance")
print(status, report["balanced"])                    # 200 True

server.shutdown()
server.server_close()
```

## CSV journal format

Header row is required; `memo` and `posted_by` are optional; `status` and
`timestamp` are accepted on import (informational — the ledger assigns its
own) and always written on export.

```csv
entry_id,debit_account,credit_account,amount,memo,posted_by
e1,cash,sales,100.00,first sale,alice
e2,bank,cash,50.00,,
```

- Missing/unknown columns, malformed ids, empty amounts and same-account
  rows are rejected with **every problem reported at once** (line numbers).
- Import posts through `post_batch`: **all rows succeed or none do**.
- Export writes the full journal including `status` and `timestamp`, so an
  export re-imports cleanly into a ledger that already has the accounts.

## Ledger document format

The JSON file is versioned and self-verifying:

```json
{
  "version": 1,
  "accounts": [
    {"account_id": "cash", "name": "Cash", "currency": "INR",
     "account_type": "asset", "balance": "25250.00",
     "created_at": "2026-01-01T00:00:00+00:00", "active": true}
  ],
  "entries": [
    {"entry_id": "e01", "debit_account": "bank", "credit_account": "capital",
     "amount": "100000.00", "memo": "owner capital injection",
     "timestamp": "2026-01-01T00:00:00+00:00", "status": "posted",
     "posted_by": ""}
  ],
  "audit": [{"seq": 1, "action": "account_created",
             "timestamp": "...", "details": {"account_id": "cash"}}]
}
```

Loading replays every entry and compares the re-derived balances with the
stored ones; any drift (hand-editing, truncation) raises `SerializationError`.
Amounts are stored as strings — never floats.

**Void semantics:** a voided entry keeps its original effect (it was applied
when posted) and a posted reversal counteracts it, so the pair nets to zero
everywhere — trial balance, statements, and replay all treat them equally;
`status` is metadata, not a balance filter.

## Testing

```bash
python -m pytest            # 442 tests
coverage run -m pytest && coverage report   # 99% coverage
python -m compileall -q src tests           # syntax check
```

The suite covers every module end to end: money/Decimal edge cases, error
codes, model invariants, atomic batches, void/reversal consistency,
reconciliation tolerance, report math, JSONL audit persistence, tamper
detection, CLI exit codes for all 12 commands, CSV round-trips, and the REST
layer both at `dispatch()` level and over real HTTP sockets.

## Continuous integration

`.github/workflows/ci.yml` runs on push and pull request against Python 3.11
and 3.12: syntax check → full test suite → CLI smoke test (demo, reports,
statement, audit, post, void).

## Repository

https://github.com/Shankar1234566/fin-ledger-api

---

Developed by [Dasari Bhavani Shankar](https://github.com/Shankar1234566)
