"""REST layer: dispatch routing, error mapping, persistence, live HTTP."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from src.api import ERROR_STATUS, LedgerApp, create_server
from src.errors import (
    BalanceError,
    CurrencyError,
    DuplicateError,
    LedgerError,
    NotFoundError,
    ReconciliationError,
    SerializationError,
    ValidationError,
)
from src.ledger import Ledger
from src.serialization import load_ledger, save_ledger


def build_ledger():
    ledger = Ledger()
    ledger.create_account("cash", "Cash")
    ledger.create_account("sales", "Sales", account_type="revenue")
    ledger.post_entry("e1", "cash", "sales", "100.00", memo="sale")
    return ledger


def statement_of(ledger):
    return {key: str(value.balance) for key, value in ledger.accounts.items()}


@pytest.fixture()
def app():
    return LedgerApp(build_ledger())


class TestStatusFor:
    @pytest.mark.parametrize(
        "error,status",
        [
            (ValidationError("x"), 400),
            (CurrencyError("x"), 400),
            (ReconciliationError("x"), 400),
            (NotFoundError("x"), 404),
            (DuplicateError("x"), 409),
            (BalanceError("x"), 409),
            (SerializationError("x"), 422),
            (LedgerError("x"), 500),
        ],
    )
    def test_mapping(self, error, status):
        assert ERROR_STATUS.get(error.code, 500) == status

    def test_every_mapped_code_is_a_plausible_http_status(self):
        assert set(ERROR_STATUS) <= {
            "validation_error",
            "currency_error",
            "reconciliation_error",
            "not_found",
            "duplicate_error",
            "balance_error",
            "serialization_error",
        }


class TestHealthAndAccounts:
    def test_health(self, app):
        status, payload = app.dispatch("GET", "/health")
        assert status == 200
        assert payload["service"] == "fin-ledger"
        assert payload["accounts"] == 2
        assert payload["entries"] == 1
        assert payload["balanced"] is True

    def test_list_accounts(self, app):
        status, payload = app.dispatch("GET", "/accounts")
        assert status == 200
        ids = [account["account_id"] for account in payload["accounts"]]
        assert ids == ["cash", "sales"]
        cash = payload["accounts"][0]
        assert cash["balance"] == "100.00"
        assert json.dumps(payload)  # JSON-safe payload

    def test_get_one_account(self, app):
        status, payload = app.dispatch("GET", "/accounts/sales")
        assert status == 200
        assert payload["account_type"] == "revenue"

    def test_unknown_account_is_404(self, app):
        status, payload = app.dispatch("GET", "/accounts/ghost")
        assert status == 404
        assert payload["error"] == "not_found"
        assert "ghost" in payload["message"]

    def test_create_account(self, app):
        status, payload = app.dispatch(
            "POST", "/accounts",
            {"account_id": "bank", "name": "Bank", "currency": "INR"},
        )
        assert status == 201
        assert payload["account_id"] == "bank"
        assert "bank" in app.ledger.accounts

    def test_create_account_defaults_to_asset_inr(self, app):
        status, payload = app.dispatch(
            "POST", "/accounts", {"account_id": "bank", "name": "Bank"}
        )
        assert status == 201
        assert payload["account_type"] == "asset"
        assert payload["currency"] == "INR"

    @pytest.mark.parametrize(
        "body,expected_status,expected_code",
        [
            (None, 400, "validation_error"),
            (["nope"], 400, "validation_error"),
            ({"account_id": "a"}, 400, "validation_error"),       # missing name
            ({"account_id": "a", "name": "A", "colour": "red"}, 400,
             "validation_error"),                                  # unknown key
            ({"account_id": "a", "name": "A", "currency": "XYZ"}, 400,
             "currency_error"),
        ],
    )
    def test_create_account_errors(self, app, body, expected_status, expected_code):
        status, payload = app.dispatch("POST", "/accounts", body)
        assert status == expected_status
        assert payload["error"] == expected_code
        assert payload["status"] == expected_status

    def test_duplicate_account_is_409(self, app):
        status, payload = app.dispatch(
            "POST", "/accounts", {"account_id": "cash", "name": "Cash again"}
        )
        assert status == 409
        assert payload["error"] == "duplicate_error"


class TestEntries:
    def test_list_entries(self, app):
        status, payload = app.dispatch("GET", "/entries")
        assert status == 200
        assert [e["entry_id"] for e in payload["entries"]] == ["e1"]
        assert payload["entries"][0]["amount"] == "100.00"

    def test_list_entries_filtered_by_account(self, app):
        status, payload = app.dispatch("GET", "/entries?account=sales")
        assert status == 200
        assert len(payload["entries"]) == 1
        status, payload = app.dispatch("GET", "/entries?account=ghost")
        assert status == 404  # filtering by an unknown account is an error
        assert payload["error"] == "not_found"

    def test_get_one_entry(self, app):
        status, payload = app.dispatch("GET", "/entries/e1")
        assert status == 200
        assert payload["debit_account"] == "cash"

    def test_unknown_entry_is_404(self, app):
        status, payload = app.dispatch("GET", "/entries/ghost")
        assert status == 404
        assert payload["error"] == "not_found"

    def test_post_single_entry(self, app):
        status, payload = app.dispatch(
            "POST", "/entries",
            {"entry_id": "e2", "debit_account": "cash",
             "credit_account": "sales", "amount": "5.00"},
        )
        assert status == 201
        assert payload["entries"][0]["entry_id"] == "e2"
        assert app.ledger.balance_of("cash") is not None

    def test_post_batch(self, app):
        status, payload = app.dispatch(
            "POST", "/entries",
            {"entries": [
                {"entry_id": "e2", "debit_account": "cash",
                 "credit_account": "sales", "amount": "5.00"},
                {"entry_id": "e3", "debit_account": "cash",
                 "credit_account": "sales", "amount": "7.00"},
            ]},
        )
        assert status == 201
        assert len(payload["entries"]) == 2
        assert len(app.ledger.entries) == 3

    def test_batch_is_atomic_over_http(self, app):
        status, payload = app.dispatch(
            "POST", "/entries",
            {"entries": [
                {"entry_id": "e2", "debit_account": "cash",
                 "credit_account": "sales", "amount": "5.00"},
                {"entry_id": "e3", "debit_account": "ghost",
                 "credit_account": "sales", "amount": "7.00"},
            ]},
        )
        assert status == 400
        assert "ghost" in payload["message"]
        assert len(app.ledger.entries) == 1  # nothing committed

    @pytest.mark.parametrize(
        "body,expected_code",
        [
            ({"entries": [], "extra": 1}, "validation_error"),
            ({"entry_id": "x", "debit_account": "cash",
              "credit_account": "cash", "amount": "1"}, "validation_error"),
            ({"entry_id": "x", "debit_account": "cash",
              "credit_account": "sales", "amount": "-1"}, "validation_error"),
            ({"entry_id": "x", "debit_account": "ghost",
              "credit_account": "sales", "amount": "1"}, "validation_error"),
        ],
    )
    def test_post_entry_errors(self, app, body, expected_code):
        status, payload = app.dispatch("POST", "/entries", body)
        assert status == 400
        assert payload["error"] == expected_code

    def test_post_entries_requires_object_body(self, app):
        status, payload = app.dispatch("POST", "/entries", None)
        assert status == 400
        assert payload["field"] == "body"

    def test_void_entry(self, app):
        status, payload = app.dispatch(
            "POST", "/entries/e1/void", {"reason": "mistake"}
        )
        assert status == 200
        assert payload["entry"]["status"] == "void"
        assert payload["entry"]["entry_id"] == "e1"
        assert payload["reversal"]["entry_id"] == "e1-rev"
        assert payload["reversal"]["status"] == "posted"
        assert app.ledger.get_entry("e1").is_void()

    def test_void_entry_without_body(self, app):
        status, payload = app.dispatch("POST", "/entries/e1/void", None)
        assert status == 200
        assert payload["entry"]["status"] == "void"
        assert payload["reversal"]["memo"].startswith("reversal of e1")

    def test_void_twice_is_409(self, app):
        app.dispatch("POST", "/entries/e1/void", {"reason": "x"})
        status, payload = app.dispatch("POST", "/entries/e1/void", {"reason": "y"})
        assert status == 409
        assert payload["error"] == "balance_error"

    def test_void_unknown_entry_is_404(self, app):
        status, payload = app.dispatch("POST", "/entries/ghost/void", {})
        assert status == 404

    def test_void_rejects_unknown_keys(self, app):
        status, payload = app.dispatch(
            "POST", "/entries/e1/void", {"reason": "x", "force": True}
        )
        assert status == 400
        assert "force" in payload["message"]


class TestReports:
    def test_summary(self, app):
        status, payload = app.dispatch("GET", "/reports/summary")
        assert status == 200
        assert payload["entry_count"] == 1
        assert payload["trial_balance"] == "0.00"

    def test_trial_balance(self, app):
        status, payload = app.dispatch("GET", "/reports/trial-balance")
        assert status == 200
        assert payload["balanced"] is True
        assert payload["total_debits"] == payload["total_credits"] == "100.00"

    def test_trial_balance_csv(self, app):
        status, payload = app.dispatch("GET", "/reports/trial-balance?format=csv")
        assert status == 200
        assert payload["format"] == "csv"
        assert payload["content"].startswith("account_id,name,type,debit,credit")

    def test_income_statement(self, app):
        status, payload = app.dispatch("GET", "/reports/income-statement")
        assert status == 200
        assert payload["total_revenue"] == "100.00"
        assert payload["net_income"] == "100.00"
        assert payload["profit"] is True

    def test_income_statement_period(self, app):
        status, _ = app.dispatch(
            "GET", "/reports/income-statement?start=2026-02-01&end=2026-01-01"
        )
        assert status == 400  # inverted period

    def test_balance_sheet(self, app):
        status, payload = app.dispatch("GET", "/reports/balance-sheet")
        assert status == 200
        assert payload["balanced"] is True
        assert payload["assets"] == "100.00"
        assert payload["retained_earnings"] == "100.00"

    def test_account_statement(self, app):
        status, payload = app.dispatch("GET", "/accounts/cash/statement")
        assert status == 200
        assert payload["closing_balance"] == "100.00"
        assert payload["rows"][0]["entry_id"] == "e1"

    def test_unknown_account_statement_is_404(self, app):
        status, payload = app.dispatch("GET", "/accounts/ghost/statement")
        assert status == 404


class TestCloseAccount:
    def test_close_zero_balance_account(self, app):
        status, _ = app.dispatch(
            "POST", "/accounts", {"account_id": "bank", "name": "Bank"}
        )
        assert status == 201
        status, payload = app.dispatch("POST", "/accounts/bank/close", None)
        assert status == 200
        assert payload["active"] is False
        assert app.ledger.accounts["bank"].active is False

    def test_close_nonzero_account_is_409(self, app):
        status, payload = app.dispatch("POST", "/accounts/cash/close", None)
        assert status == 409
        assert payload["error"] == "balance_error"
        assert app.ledger.accounts["cash"].active is True

    def test_close_unknown_account_is_404(self, app):
        status, payload = app.dispatch("POST", "/accounts/ghost/close", None)
        assert status == 404
        assert payload["error"] == "not_found"

    def test_close_is_persisted(self, tmp_path):
        target = tmp_path / "ledger.json"
        save_ledger(build_ledger(), target)
        app = LedgerApp(path=str(target))
        app.dispatch("POST", "/accounts", {"account_id": "bank", "name": "Bank"})
        status, _ = app.dispatch("POST", "/accounts/bank/close", None)
        assert status == 200
        assert load_ledger(target).accounts["bank"].active is False


class TestAuditAndReconcile:
    def test_audit_lists_events(self, app):
        status, payload = app.dispatch("GET", "/audit")
        assert status == 200
        assert payload["count"] == 3  # 2 accounts + 1 batch
        assert payload["events"][0]["action"] == "account_created"

    def test_audit_action_filter(self, app):
        status, payload = app.dispatch("GET", "/audit?action=entry_posted")
        assert status == 200
        assert payload["count"] == 1  # the fixture posts e1 directly
        status, payload = app.dispatch("GET", "/audit?action=account_created")
        assert status == 200
        assert payload["count"] == 2

    def test_reconcile_matching_statement(self, app):
        status, payload = app.dispatch(
            "POST", "/reconcile", {"statement": statement_of(app.ledger)}
        )
        assert status == 200
        assert payload["status"] == "reconciled"

    def test_reconcile_difference(self, app):
        statement = statement_of(app.ledger)
        statement["cash"] = "90.00"
        status, payload = app.dispatch("POST", "/reconcile", {"statement": statement})
        assert status == 200
        assert payload["status"] == "unreconciled"

    @pytest.mark.parametrize(
        "body,expected_code",
        [
            ({"statement": "cash=1"}, "reconciliation_error"),
            ({"statement": {"cash": "1"}, "tolerance": "-5"},
             "reconciliation_error"),
            ({"statement": {"cash": "1"}, "oops": 1}, "validation_error"),
            (None, "validation_error"),
        ],
    )
    def test_reconcile_errors(self, app, body, expected_code):
        status, payload = app.dispatch("POST", "/reconcile", body)
        assert status == 400
        assert payload["error"] == expected_code


class TestRouting:
    @pytest.mark.parametrize("method,target", [("GET", "/nope"),
                                               ("POST", "/nope"),
                                               ("GET", "/accounts/x/y")])
    def test_unknown_route_is_404(self, app, method, target):
        status, payload = app.dispatch(method, target, {})
        assert status == 404
        assert payload["error"] == "not_found"

    @pytest.mark.parametrize(
        "method,target,allowed",
        [
            ("POST", "/health", ["GET"]),
            ("GET", "/reconcile", ["POST"]),
            ("DELETE", "/accounts/cash", ["GET"]),
            ("PUT", "/entries/e1", ["GET"]),
        ],
    )
    def test_wrong_method_is_405(self, app, method, target, allowed):
        status, payload = app.dispatch(method, target, {})
        assert status == 405
        assert payload["error"] == "method_not_allowed"
        assert payload["allowed"] == allowed
        assert payload["status"] == 405

    def test_trailing_slash_is_normalized(self, app):
        status, _ = app.dispatch("GET", "/health/")
        assert status == 200


class TestPersistence:
    def test_mutations_are_saved_when_path_is_set(self, tmp_path):
        target = tmp_path / "ledger.json"
        save_ledger(build_ledger(), target)
        app = LedgerApp(path=str(target))
        status, _ = app.dispatch(
            "POST", "/accounts", {"account_id": "bank", "name": "Bank"}
        )
        assert status == 201
        assert "bank" in load_ledger(target).accounts

    def test_reads_start_from_the_file(self, tmp_path):
        target = tmp_path / "ledger.json"
        save_ledger(build_ledger(), target)
        app = LedgerApp(path=str(target))
        status, payload = app.dispatch("GET", "/accounts/cash")
        assert status == 200
        assert payload["balance"] == "100.00"

    def test_reads_do_not_rewrite_the_file(self, tmp_path):
        target = tmp_path / "ledger.json"
        save_ledger(build_ledger(), target)
        before = target.read_bytes()
        LedgerApp(path=str(target)).dispatch("GET", "/entries")
        assert target.read_bytes() == before

    def test_missing_file_is_a_serialization_error(self, tmp_path):
        with pytest.raises(SerializationError, match="not found"):
            LedgerApp(path=str(tmp_path / "nope.json"))


class TestLiveHttp:
    """One real server, real sockets: the full HTTP contract."""

    @pytest.fixture()
    def base_url(self):
        server = create_server("127.0.0.1", 0, ledger=build_ledger())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{server.server_address[1]}"
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    @staticmethod
    def request(method, url, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            url, data=data, method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_health_over_http(self, base_url):
        status, payload = self.request("GET", f"{base_url}/health")
        assert status == 200
        assert payload["service"] == "fin-ledger"
        assert payload["balanced"] is True

    def test_create_then_read_account(self, base_url):
        status, created = self.request(
            "POST", f"{base_url}/accounts",
            {"account_id": "bank", "name": "Bank"},
        )
        assert status == 201
        status, fetched = self.request("GET", f"{base_url}/accounts/bank")
        assert status == 200
        assert fetched == created

    def test_post_entry_and_trial_balance(self, base_url):
        status, _ = self.request(
            "POST", f"{base_url}/entries",
            {"entry_id": "e9", "debit_account": "cash",
             "credit_account": "sales", "amount": "25.50"},
        )
        assert status == 201
        status, report = self.request("GET", f"{base_url}/reports/trial-balance")
        assert status == 200
        assert report["balanced"] is True
        assert report["total_debits"] == "125.50"

    def test_query_strings_survive_the_server(self, base_url):
        status, payload = self.request(
            "GET", f"{base_url}/audit?action=account_created"
        )
        assert status == 200
        assert payload["count"] == 2

    def test_malformed_json_body_is_400(self, base_url):
        request = urllib.request.Request(
            f"{base_url}/accounts", data=b"{oops", method="POST",
            headers={"Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as info:
            urllib.request.urlopen(request, timeout=10)
        assert info.value.code == 400
        payload = json.loads(info.value.read())
        assert payload["error"] == "validation_error"
        assert "valid JSON" in payload["message"]

    def test_unknown_route_over_http_is_404(self, base_url):
        status, payload = self.request("GET", f"{base_url}/nope")
        assert status == 404
        assert payload["error"] == "not_found"

    def test_wrong_method_over_http_is_405(self, base_url):
        status, payload = self.request("POST", f"{base_url}/health", {})
        assert status == 405
        assert payload["allowed"] == ["GET"]

    def test_void_over_http(self, base_url):
        status, payload = self.request(
            "POST", f"{base_url}/entries/e1/void", {"reason": "typo"}
        )
        assert status == 200
        assert payload["entry"]["status"] == "void"
        assert payload["reversal"]["entry_id"] == "e1-rev"
        status, payload = self.request("GET", f"{base_url}/entries/e1")
        assert payload["status"] == "void"
