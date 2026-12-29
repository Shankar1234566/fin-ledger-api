"""End-to-end CLI tests: every command, exit code and output format.

``main(argv, out=..., err=...)`` runs in-process, so stdout/stderr are plain
strings and no subprocess is needed.
"""

import io
import json
from decimal import Decimal
from pathlib import Path

import pytest

from src.cli import main
from src.serialization import load_ledger

EXIT_OK = 0
EXIT_MISMATCH = 1
EXIT_ERROR = 2


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture()
def demo(tmp_path):
    path = tmp_path / "ledger.json"
    code, _, err = run(["demo", "--output", str(path)])
    assert code == EXIT_OK, err
    return path


@pytest.fixture()
def statement(demo):
    """A statement that matches the demo ledger exactly."""
    ledger = load_ledger(demo)
    return {
        account_id: str(account.balance)
        for account_id, account in ledger.accounts.items()
    }


def write_json(path, payload):
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


class TestBasics:
    def test_version(self):
        code, out, _ = run(["--version"])
        assert code == EXIT_OK
        assert "fin-ledger 1.0.0" in out

    def test_help_lists_commands_and_exit_codes(self):
        code, out, _ = run(["--help"])
        assert code == EXIT_OK
        assert "exit codes" in out
        for command in ("demo", "report", "statement", "reconcile", "audit",
                        "create-account", "post", "void", "serve", "words",
                        "import", "export"):
            assert command in out

    def test_no_arguments_is_usage_error(self):
        code, _, err = run([])
        assert code == EXIT_ERROR
        assert "required" in err

    def test_unknown_command_is_usage_error(self):
        code, _, err = run(["frobnicate"])
        assert code == EXIT_ERROR
        assert "invalid choice" in err


class TestDemo:
    def test_writes_a_valid_ledger(self, demo):
        ledger = load_ledger(demo)
        assert len(ledger.accounts) == 8
        assert len(ledger.entries) == 9
        assert ledger.is_balanced()

    def test_refuses_to_overwrite_without_force(self, demo):
        code, _, err = run(["demo", "--output", str(demo)])
        assert code == EXIT_ERROR
        assert "already exists" in err

    def test_force_overwrites(self, demo):
        code, out, _ = run(["demo", "--output", str(demo), "--force"])
        assert code == EXIT_OK
        assert "8 accounts, 9 entries" in out


class TestReport:
    def test_trial_balance_text(self, demo):
        code, out, _ = run(["report", "--ledger", str(demo), "--kind", "trial"])
        assert code == EXIT_OK
        assert "balanced: True" in out
        assert "TOTAL" in out
        assert "225250.00" in out  # both sides of the demo books

    def test_trial_balance_json(self, demo):
        code, out, _ = run(
            ["report", "--ledger", str(demo), "--kind", "trial", "--format", "json"]
        )
        payload = json.loads(out)
        assert code == EXIT_OK
        assert payload["balanced"] is True
        assert payload["total_debits"] == payload["total_credits"] == "225250.00"

    def test_trial_balance_csv(self, demo):
        code, out, _ = run(
            ["report", "--ledger", str(demo), "--kind", "trial", "--format", "csv"]
        )
        assert code == EXIT_OK
        lines = out.strip().splitlines()
        assert lines[0] == "account_id,name,type,debit,credit"
        assert lines[-1].startswith("TOTAL,")
        assert len(lines) == 10  # header + 8 accounts + TOTAL

    def test_summary(self, demo):
        code, out, _ = run(
            ["report", "--ledger", str(demo), "--kind", "summary", "--format", "json"]
        )
        payload = json.loads(out)
        assert code == EXIT_OK
        assert payload["entry_count"] == 9
        assert payload["trial_balance"] == "0.00"
        assert len(payload["accounts"]) == 8

    def test_income_statement(self, demo):
        code, out, _ = run(
            ["report", "--ledger", str(demo), "--kind", "income", "--format", "json"]
        )
        payload = json.loads(out)
        assert code == EXIT_OK
        assert payload["total_revenue"] == "75250.00"
        assert payload["total_expenses"] == "42000.00"
        assert payload["net_income"] == "33250.00"
        assert payload["profit"] is True

    def test_balance_sheet(self, demo):
        code, out, _ = run(
            ["report", "--ledger", str(demo), "--kind", "balance", "--format", "json"]
        )
        payload = json.loads(out)
        assert code == EXIT_OK
        assert payload["balanced"] is True
        assert payload["assets"] == payload["liabilities_plus_equity"] == "183250.00"

    def test_csv_only_for_trial_balance(self, demo):
        code, _, err = run(
            ["report", "--ledger", str(demo), "--kind", "income", "--format", "csv"]
        )
        assert code == EXIT_ERROR
        assert "only available" in err

    def test_output_file(self, demo, tmp_path):
        target = tmp_path / "out" / "trial.txt"
        code, out, _ = run(
            ["report", "--ledger", str(demo), "--kind", "trial", "--output", str(target)]
        )
        assert code == EXIT_OK
        assert "wrote" in out
        assert "balanced: True" in target.read_text(encoding="utf-8")

    def test_missing_ledger_file(self, tmp_path):
        code, _, err = run(["report", "--ledger", str(tmp_path / "nope.json")])
        assert code == EXIT_ERROR
        assert "not found" in err

    def test_invalid_json_ledger(self, tmp_path):
        target = tmp_path / "broken.json"
        target.write_text("{oops", encoding="utf-8")
        code, _, err = run(["report", "--ledger", str(target)])
        assert code == EXIT_ERROR
        assert "invalid JSON" in err

    def test_flags_unbalanced_books(self, monkeypatch, tmp_path):
        from src.ledger import Ledger

        corrupted = Ledger()
        corrupted.create_account("cash", "Cash")
        corrupted.accounts["cash"].balance = Decimal("5.00")  # hand-corrupted
        target = tmp_path / "bad.json"
        target.write_text("{}", encoding="utf-8")
        monkeypatch.setattr("src.cli.load_ledger", lambda _path: corrupted)
        code, _, err = run(["report", "--ledger", str(target), "--kind", "trial"])
        assert code == EXIT_MISMATCH
        assert "not zero" in err

    def test_bad_kind_is_usage_error(self, demo):
        code, _, err = run(["report", "--ledger", str(demo), "--kind", "cashflow"])
        assert code == EXIT_ERROR
        assert "invalid choice" in err


class TestStatement:
    def test_text(self, demo):
        code, out, _ = run(["statement", "--ledger", str(demo), "--account", "cash"])
        assert code == EXIT_OK
        assert "closing balance: 25250.00" in out

    def test_json(self, demo):
        code, out, _ = run(
            ["statement", "--ledger", str(demo), "--account", "cash",
             "--format", "json"]
        )
        payload = json.loads(out)
        assert code == EXIT_OK
        assert payload["closing_balance"] == "25250.00"
        assert payload["entry_count"] == 3  # e04, e06, e09 touch cash
        assert payload["rows"][0]["entry_id"] == "e04"

    def test_unknown_account(self, demo):
        code, _, err = run(["statement", "--ledger", str(demo), "--account", "ghost"])
        assert code == EXIT_ERROR
        assert "does not exist" in err


class TestReconcile:
    def test_matching_statement(self, demo, statement, tmp_path):
        path = write_json(tmp_path / "statement.json", statement)
        code, out, _ = run(
            ["reconcile", "--ledger", str(demo), "--statement", str(path)]
        )
        assert code == EXIT_OK
        assert "reconciliation: reconciled" in out

    def test_mismatch_exits_one(self, demo, statement, tmp_path):
        statement["cash"] = "25000.00"
        path = write_json(tmp_path / "statement.json", statement)
        code, out, _ = run(
            ["reconcile", "--ledger", str(demo), "--statement", str(path)]
        )
        assert code == EXIT_MISMATCH
        assert "unreconciled" in out

    def test_tolerance_absorbs_small_difference(self, demo, statement, tmp_path):
        statement["cash"] = "25000.00"  # 250.00 away
        path = write_json(tmp_path / "statement.json", statement)
        code, out, _ = run(
            ["reconcile", "--ledger", str(demo), "--statement", str(path),
             "--tolerance", "300"]
        )
        assert code == EXIT_OK
        assert "reconciliation: reconciled" in out

    def test_json_output(self, demo, statement, tmp_path):
        path = write_json(tmp_path / "statement.json", statement)
        code, out, _ = run(
            ["reconcile", "--ledger", str(demo), "--statement", str(path),
             "--format", "json"]
        )
        payload = json.loads(out)
        assert code == EXIT_OK
        assert payload["status"] == "reconciled"
        assert len(payload["accounts"]) == 8

    def test_strict_fails_on_missing_accounts(self, demo, statement, tmp_path):
        statement.pop("rent")
        path = write_json(tmp_path / "statement.json", statement)
        code, _, _ = run(
            ["reconcile", "--ledger", str(demo), "--statement", str(path)]
        )
        assert code == EXIT_OK  # lenient by default: missing is only reported
        code, out, _ = run(
            ["reconcile", "--ledger", str(demo), "--statement", str(path),
             "--strict"]
        )
        assert code == EXIT_MISMATCH
        assert "unreconciled" in out

    def test_missing_statement_file(self, demo, tmp_path):
        code, _, err = run(
            ["reconcile", "--ledger", str(demo), "--statement",
             str(tmp_path / "nope.json")]
        )
        assert code == EXIT_ERROR
        assert "not found" in err

    def test_invalid_statement_json(self, demo, tmp_path):
        target = tmp_path / "statement.json"
        target.write_text("{oops", encoding="utf-8")
        code, _, err = run(
            ["reconcile", "--ledger", str(demo), "--statement", str(target)]
        )
        assert code == EXIT_ERROR
        assert "invalid JSON" in err

    def test_bad_tolerance(self, demo, statement, tmp_path):
        path = write_json(tmp_path / "statement.json", statement)
        code, _, err = run(
            ["reconcile", "--ledger", str(demo), "--statement", str(path),
             "--tolerance", "-5"]
        )
        assert code == EXIT_ERROR
        assert "tolerance" in err


class TestAudit:
    def test_json_lists_every_event(self, demo):
        code, out, _ = run(["audit", "--ledger", str(demo), "--format", "json"])
        payload = json.loads(out)
        assert code == EXIT_OK
        assert payload["count"] == 9  # 8 account_created + 1 batch_posted
        actions = {event["action"] for event in payload["events"]}
        assert actions == {"account_created", "batch_posted"}

    def test_text_rendering(self, demo):
        code, out, _ = run(["audit", "--ledger", str(demo)])
        assert code == EXIT_OK
        assert "audit events: 9" in out

    def test_action_filter(self, demo):
        code, out, _ = run(
            ["audit", "--ledger", str(demo), "--action", "entry_posted",
             "--format", "json"]
        )
        payload = json.loads(out)
        assert code == EXIT_OK
        assert payload["count"] == 0  # demo posts in one batch

    def test_output_file(self, demo, tmp_path):
        target = tmp_path / "audit.jsonl"
        code, out, _ = run(
            ["audit", "--ledger", str(demo), "--output", str(target)]
        )
        assert code == EXIT_OK
        assert "wrote 9 audit event(s)" in out
        lines = target.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 9
        assert json.loads(lines[0])["action"] == "account_created"

    def test_invalid_action_choice(self, demo):
        code, _, err = run(["audit", "--ledger", str(demo), "--action", "hacked"])
        assert code == EXIT_ERROR
        assert "invalid choice" in err


class TestMutations:
    def test_create_account(self, demo):
        code, out, _ = run(
            ["create-account", "--ledger", str(demo), "--id", "tax", "--name",
             "Tax Payable", "--type", "liability"]
        )
        assert code == EXIT_OK
        assert "9 accounts" in out
        assert "tax" in load_ledger(demo).accounts

    def test_duplicate_account(self, demo):
        code, _, err = run(
            ["create-account", "--ledger", str(demo), "--id", "cash",
             "--name", "Cash Again"]
        )
        assert code == EXIT_ERROR
        assert "already exists" in err

    def test_post_entry(self, demo):
        code, out, _ = run(
            ["post", "--ledger", str(demo), "--id", "e10", "--debit", "cash",
             "--credit", "sales", "--amount", "42.50", "--memo", "smoke"]
        )
        assert code == EXIT_OK
        assert "e10" in out
        ledger = load_ledger(demo)
        assert ledger.get_entry("e10").amount == Decimal("42.50")
        assert ledger.is_balanced()
        # Audit picked it up: 10 previous events + 1 posted.
        assert ledger.audit.counts()["entry_posted"] == 1

    def test_post_rejects_bad_amount(self, demo):
        code, _, err = run(
            ["post", "--ledger", str(demo), "--id", "e10", "--debit", "cash",
             "--credit", "sales", "--amount", "-5"]
        )
        assert code == EXIT_ERROR
        assert "positive" in err

    def test_post_unknown_account(self, demo):
        code, _, err = run(
            ["post", "--ledger", str(demo), "--id", "e10", "--debit", "cash",
             "--credit", "ghost", "--amount", "1.00"]
        )
        assert code == EXIT_ERROR
        assert "does not exist" in err

    def test_void_entry(self, demo):
        code, out, _ = run(
            ["void", "--ledger", str(demo), "--id", "e01", "--reason", "wrong"]
        )
        assert code == EXIT_OK
        assert "e01-rev" in out
        ledger = load_ledger(demo)
        assert ledger.get_entry("e01").is_void()
        assert ledger.is_balanced()
        assert ledger.audit.counts()["entry_voided"] == 1

    def test_void_twice(self, demo):
        run(["void", "--ledger", str(demo), "--id", "e01"])
        code, _, err = run(["void", "--ledger", str(demo), "--id", "e01"])
        assert code == EXIT_ERROR
        assert "already void" in err

    def test_mutations_are_persisted_atomically(self, demo, tmp_path):
        run(["post", "--ledger", str(demo), "--id", "e10", "--debit", "cash",
             "--credit", "sales", "--amount", "1.00"])
        leftovers = [p.name for p in tmp_path.iterdir() if p.name != "ledger.json"]
        assert leftovers == []  # temp files were replaced away

    def test_json_error_payload_when_format_is_json(self, demo):
        code, _, err = run(
            ["statement", "--ledger", str(demo), "--account", "ghost",
             "--format", "json"]
        )
        payload = json.loads(err)
        assert code == EXIT_ERROR
        assert payload["result"] == "error"
        assert payload["error"] == "not_found"


class TestServe:
    """``serve`` runs the REST API until interrupted (mocked, no sockets)."""

    class FakeServer:
        def __init__(self, address=("127.0.0.1", 8123)):
            self.server_address = address
            self.stopped = False
            self.closed = False

        def serve_forever(self):
            raise KeyboardInterrupt

        def shutdown(self):
            self.stopped = True

        def server_close(self):
            self.closed = True

    def test_serve_prints_the_url_and_stops_cleanly(self, monkeypatch):
        fake = self.FakeServer()
        seen = {}

        def fake_create(host, port, **kwargs):
            seen.update(host=host, port=port, **kwargs)
            return fake

        monkeypatch.setattr("src.api.create_server", fake_create)
        code, out, err = run(["serve", "--port", "8123"])
        assert code == EXIT_OK
        assert "fin-ledger API listening on http://127.0.0.1:8123/health" in out
        assert err == ""
        assert seen["host"] == "127.0.0.1"
        assert seen["port"] == 8123
        assert seen["path"] is None
        assert fake.stopped and fake.closed  # graceful shutdown

    def test_serve_passes_the_ledger_file(self, monkeypatch, demo):
        seen = {}

        def fake_create(host, port, **kwargs):
            seen.update(kwargs)
            return self.FakeServer()

        monkeypatch.setattr("src.api.create_server", fake_create)
        code, _, _ = run(["serve", "--ledger", str(demo), "--host", "0.0.0.0"])
        assert code == EXIT_OK
        assert seen["path"] == str(demo)

    def test_serve_default_port_is_8000(self, monkeypatch):
        seen = {}

        def fake_create(host, port, **kwargs):
            seen.update(host=host, port=port)
            return self.FakeServer()

        monkeypatch.setattr("src.api.create_server", fake_create)
        code, _, _ = run(["serve"])
        assert code == EXIT_OK
        assert seen["port"] == 8000


class TestWords:
    def test_default_is_inr_indian(self):
        code, out, _ = run(["words", "--amount", "250.25"])
        assert code == EXIT_OK
        assert out == "INR Two Hundred Fifty and Twenty-Five Paise Only\n"

    def test_currency_switches_to_international(self):
        code, out, _ = run(["words", "-a", "100000", "-c", "USD"])
        assert code == EXIT_OK
        assert out.strip() == "USD One Hundred Thousand Only"

    def test_system_override(self):
        code, out, _ = run(
            ["words", "-a", "100000", "-c", "INR", "--system", "international"]
        )
        assert code == EXIT_OK
        assert out.strip() == "INR One Hundred Thousand Only"

    def test_bad_amount_is_a_data_error(self):
        code, _, err = run(["words", "-a", "abc"])
        assert code == EXIT_ERROR
        assert "error:" in err

    def test_bad_currency_is_a_data_error(self):
        code, _, err = run(["words", "-a", "1", "-c", "XYZ"])
        assert code == EXIT_ERROR
        assert "unsupported" in err


class TestCsvCommands:
    def test_export_to_stdout(self, demo):
        code, out, _ = run(["export", "--ledger", str(demo)])
        assert code == EXIT_OK
        lines = out.strip().splitlines()
        assert lines[0] == (
            "entry_id,debit_account,credit_account,amount,memo,posted_by,"
            "status,timestamp"
        )
        assert len(lines) == 10  # header + 9 demo entries
        assert lines[1].startswith("e01,")

    def test_export_to_file(self, demo, tmp_path):
        target = tmp_path / "out" / "journal.csv"
        code, out, _ = run(["export", "--ledger", str(demo), "--output", str(target)])
        assert code == EXIT_OK
        assert "wrote" in out
        assert len(target.read_text(encoding="utf-8").strip().splitlines()) == 10

    def test_import_posts_rows(self, demo, tmp_path):
        source = tmp_path / "add.csv"
        source.write_text(
            "entry_id,debit_account,credit_account,amount,memo\n"
            "e10,cash,sales,5.00,rounding\n",
            encoding="utf-8",
        )
        code, out, _ = run(["import", "--ledger", str(demo), "--file", str(source)])
        assert code == EXIT_OK
        assert "posted 1 entry from add.csv" in out
        ledger = load_ledger(demo)
        assert ledger.get_entry("e10").amount == Decimal("5.00")
        assert ledger.is_balanced()

    def test_import_is_atomic_on_bad_rows(self, demo, tmp_path):
        source = tmp_path / "bad.csv"
        source.write_text(
            "entry_id,debit_account,credit_account,amount\n"
            "e10,cash,sales,5.00\n"
            "e11,ghost,sales,5.00\n",
            encoding="utf-8",
        )
        code, _, err = run(["import", "--ledger", str(demo), "--file", str(source)])
        assert code == EXIT_ERROR
        assert "ghost" in err
        assert not any(e.entry_id == "e10" for e in load_ledger(demo).entries)

    def test_import_missing_file(self, demo, tmp_path):
        code, _, err = run(
            ["import", "--ledger", str(demo), "--file", str(tmp_path / "nope.csv")]
        )
        assert code == EXIT_ERROR
        assert "cannot read" in err

    def test_import_invalid_csv(self, demo, tmp_path):
        source = tmp_path / "bad.csv"
        source.write_text("entry_id,amount\ne1,5\n", encoding="utf-8")
        code, _, err = run(["import", "--ledger", str(demo), "--file", str(source)])
        assert code == EXIT_ERROR
        assert "missing column" in err

    def test_export_missing_ledger(self, tmp_path):
        code, _, err = run(["export", "--ledger", str(tmp_path / "nope.json")])
        assert code == EXIT_ERROR
        assert "not found" in err
