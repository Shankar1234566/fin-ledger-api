# Fin Ledger API

A Python double-entry ledger core focused on deterministic accounting invariants.

## Capabilities
- Decimal-based money representation; floating-point amounts are not accepted as the accounting representation.
- Validated account creation and journal posting.
- Duplicate journal-entry protection and cross-currency guardrails.
- Atomic validation before balance mutation, guarded by a re-entrant lock.
- Trial-balance and integrity checks.
- Deterministic account summary and CSV journal export.

## Development
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
```

## Design notes
This repository is an in-memory educational ledger core, not a production banking system. It does not provide persistence, authentication, authorization, external payment rails, or multi-currency conversion. Production use requires durable transactions, database constraints, audit controls, and security review.