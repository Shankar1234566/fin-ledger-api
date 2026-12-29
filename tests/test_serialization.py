"""Ledger persistence: versioned documents, balance-replay verification, atomic IO."""

import json
from decimal import Decimal

import pytest

from src.errors import SerializationError
from src.ledger import Ledger
from src.serialization import (
    DOCUMENT_KEYS,
    DOCUMENT_VERSION,
    from_document,
    load_ledger,
    save_ledger,
    to_document,
)


def build_ledger():
    ledger = Ledger()
    ledger.create_account("cash", "Cash")
    ledger.create_account("sales", "Sales", account_type="revenue")
    ledger.post_entry("e1", "cash", "sales", "100.00", memo="sale")
    ledger.void_entry("e1", reason="mistake")
    ledger.post_entry("e2", "cash", "sales", "40.00")
    return ledger


class TestDocumentShape:
    def test_to_document_keys(self):
        document = to_document(build_ledger())
        assert set(document) == set(DOCUMENT_KEYS)
        assert document["version"] == DOCUMENT_VERSION
        assert len(document["accounts"]) == 2
        assert len(document["entries"]) == 3  # voided original + reversal + new
        assert document["audit"], "mutations must be audited"

    def test_round_trip_preserves_everything(self):
        ledger = build_ledger()
        clone = from_document(to_document(ledger))
        assert set(clone.accounts) == set(ledger.accounts)
        assert clone.trial_balance() == ledger.trial_balance()
        assert clone.balance_of("cash") == Decimal("40.00")
        statuses = {e.entry_id: e.status for e in clone.entries}
        assert statuses == {e.entry_id: e.status for e in ledger.entries}
        assert statuses["e1"] == "void"
        assert clone.audit.counts() == ledger.audit.counts()

    def test_round_trip_is_idempotent(self):
        ledger = build_ledger()
        once = from_document(to_document(ledger))
        twice = from_document(to_document(once))
        assert to_document(once) == to_document(twice)


class TestDocumentValidation:
    def test_not_a_mapping(self):
        with pytest.raises(SerializationError, match="JSON object"):
            from_document(["nope"])

    def test_unsupported_version(self):
        document = to_document(build_ledger())
        document["version"] = 99
        with pytest.raises(SerializationError, match="unsupported version"):
            from_document(document)

    def test_unknown_top_level_key(self):
        with pytest.raises(SerializationError, match="unknown key"):
            from_document({"version": DOCUMENT_VERSION, "extra": True})

    def test_accounts_must_be_a_list(self):
        with pytest.raises(SerializationError, match="must be a list"):
            from_document({"version": DOCUMENT_VERSION, "accounts": {}})

    def test_duplicate_account(self):
        document = to_document(build_ledger())
        document["accounts"].append(dict(document["accounts"][0]))
        with pytest.raises(SerializationError, match="duplicates"):
            from_document(document)

    def test_entry_referencing_unknown_account(self):
        document = to_document(build_ledger())
        document["entries"].append({
            "entry_id": "ghost-post",
            "debit_account": "ghost",
            "credit_account": "cash",
            "amount": "1.00",
        })
        with pytest.raises(SerializationError, match="unknown account"):
            from_document(document)

    def test_duplicate_entry_id(self):
        document = to_document(build_ledger())
        document["entries"].append(dict(document["entries"][0]))
        with pytest.raises(SerializationError, match="duplicates"):
            from_document(document)

    def test_bad_entry_shape(self):
        document = to_document(build_ledger())
        document["entries"].append(42)
        with pytest.raises(SerializationError, match=r"entries\[3\]"):
            from_document(document)

    def test_audit_must_be_a_list(self):
        document = to_document(build_ledger())
        document["audit"] = "nope"
        with pytest.raises(SerializationError, match="audit"):
            from_document(document)

    def test_bad_audit_event(self):
        document = to_document(build_ledger())
        document["audit"] = [{"seq": 1}]
        with pytest.raises(SerializationError, match="audit"):
            from_document(document)


class TestBalanceReplay:
    def test_tampered_balance_is_rejected(self):
        document = to_document(build_ledger())
        for account in document["accounts"]:
            if account["account_id"] == "cash":
                account["balance"] = "999.00"
        with pytest.raises(SerializationError, match="balance replay"):
            from_document(document)

    def test_replay_error_names_the_account(self):
        document = to_document(build_ledger())
        for account in document["accounts"]:
            if account["account_id"] == "cash":
                account["balance"] = "999.00"
        with pytest.raises(SerializationError, match="cash"):
            from_document(document)

    def test_deleted_entry_fails_replay(self):
        document = to_document(build_ledger())
        document["entries"] = [e for e in document["entries"] if e["entry_id"] != "e2"]
        with pytest.raises(SerializationError, match="balance replay"):
            from_document(document)


class TestFileIO:
    def test_save_and_load(self, tmp_path):
        target = tmp_path / "ledger.json"
        ledger = build_ledger()
        save_ledger(ledger, target)
        assert target.exists()
        clone = load_ledger(target)
        assert clone.balance_of("cash") == ledger.balance_of("cash")
        assert clone.trial_balance() == Decimal("0.00")

    def test_saved_file_is_valid_json(self, tmp_path):
        target = tmp_path / "ledger.json"
        save_ledger(build_ledger(), target)
        document = json.loads(target.read_text(encoding="utf-8"))
        assert document["version"] == DOCUMENT_VERSION

    def test_no_temp_files_left_behind(self, tmp_path):
        save_ledger(build_ledger(), tmp_path / "ledger.json")
        assert [p.name for p in tmp_path.iterdir()] == ["ledger.json"]

    def test_load_missing(self, tmp_path):
        with pytest.raises(SerializationError, match="not found"):
            load_ledger(tmp_path / "missing.json")

    def test_load_empty(self, tmp_path):
        target = tmp_path / "empty.json"
        target.write_text("", encoding="utf-8")
        with pytest.raises(SerializationError, match="empty"):
            load_ledger(target)

    def test_load_invalid_json(self, tmp_path):
        target = tmp_path / "broken.json"
        target.write_text("{not json", encoding="utf-8")
        with pytest.raises(SerializationError, match="invalid JSON"):
            load_ledger(target)

    def test_save_creates_parent_dirs(self, tmp_path):
        target = tmp_path / "deep" / "ledger.json"
        save_ledger(build_ledger(), target)
        assert target.exists()

    def test_load_unwritable_target(self, tmp_path):
        blocker = tmp_path / "blocker"
        blocker.mkdir()
        with pytest.raises(SerializationError, match="cannot write"):
            save_ledger(build_ledger(), blocker)
