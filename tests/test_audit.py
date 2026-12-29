"""Append-only audit trail: events, filtering, counts, JSONL persistence."""

import json

import pytest

from src.audit import AUDIT_ACTIONS, AuditEvent, AuditLog
from src.errors import ValidationError


def sample_log():
    log = AuditLog()
    log.record("account_created", account_id="cash", name="Cash")
    log.record("entry_posted", entry_id="e1", amount="10.00", memo="sale")
    log.record("entry_voided", entry_id="e1", reason="mistake")
    return log


class TestAuditEvent:
    def test_to_dict_round_trip(self):
        event = AuditEvent(seq=1, action="entry_posted", timestamp="2026-01-01T00:00:00+00:00",
                           details={"entry_id": "e1"})
        clone = AuditEvent.from_dict(event.to_dict())
        assert clone == event

    @pytest.mark.parametrize("bad", ["nope", [], 42])
    def test_non_object_rejected(self, bad):
        with pytest.raises(ValidationError, match="must be an object"):
            AuditEvent.from_dict(bad)

    def test_missing_keys(self):
        with pytest.raises(ValidationError, match="missing"):
            AuditEvent.from_dict({"seq": 1})

    def test_details_must_be_object(self):
        with pytest.raises(ValidationError, match="details"):
            AuditEvent.from_dict({"seq": 1, "action": "a", "timestamp": "t",
                                  "details": "nope"})


class TestAuditLog:
    def test_record_assigns_monotonic_sequence(self):
        log = sample_log()
        assert [e.seq for e in log] == [1, 2, 3]
        assert log.next_seq == 4
        assert len(log) == 3

    def test_unknown_action_rejected(self):
        with pytest.raises(ValidationError, match="unknown audit action"):
            AuditLog().record("account_deleted")

    def test_known_actions(self):
        log = AuditLog()
        for action in AUDIT_ACTIONS:
            log.record(action)
        assert log.counts() == {action: 1 for action in sorted(AUDIT_ACTIONS)}

    def test_long_free_text_rejected_but_structured_detail_allowed(self):
        log = AuditLog()
        with pytest.raises(ValidationError, match="at most 500"):
            log.record("entry_voided", reason="x" * 501)
        log.record("batch_posted", entry_ids=",".join(f"e{i}" for i in range(600)))
        assert len(log) == 1

    def test_filter(self):
        log = sample_log()
        assert len(log.filter(action="entry_posted")) == 1
        assert len(log.filter(entry_id="e1")) == 2
        assert len(log.filter(account_id="cash")) == 1
        assert len(log.filter(action="account_created", entry_id="e1")) == 0
        assert len(log.filter()) == 3

    def test_counts(self):
        counts = sample_log().counts()
        assert counts == {
            "account_created": 1,
            "entry_posted": 1,
            "entry_voided": 1,
        }

    def test_to_jsonl_lines_parse(self):
        text = sample_log().to_jsonl()
        lines = text.strip().splitlines()
        assert len(lines) == 3
        assert json.loads(lines[0])["action"] == "account_created"

    def test_render_text(self):
        text = sample_log().render_text()
        assert "audit events: 3" in text
        assert "entry_posted" in text
        assert "entry_id=e1" in text

    def test_save_and_load_round_trip(self, tmp_path):
        target = tmp_path / "audit.jsonl"
        original = sample_log()
        original.save(target)
        loaded = AuditLog.load(target)
        assert loaded.to_list() == original.to_list()
        assert loaded.counts() == original.counts()

    def test_load_missing_file(self, tmp_path):
        with pytest.raises(ValidationError, match="cannot read"):
            AuditLog.load(tmp_path / "missing.jsonl")

    def test_load_bad_json_line(self, tmp_path):
        target = tmp_path / "bad.jsonl"
        target.write_text('{"seq": 1, "action": "a", "timestamp": "t"}\n{oops\n',
                          encoding="utf-8")
        with pytest.raises(ValidationError, match="line 2"):
            AuditLog.load(target)

    def test_load_non_object_line(self, tmp_path):
        target = tmp_path / "bad.jsonl"
        target.write_text('"just a string"\n', encoding="utf-8")
        with pytest.raises(ValidationError, match="must be an object"):
            AuditLog.load(target)

    def test_load_incomplete_event(self, tmp_path):
        target = tmp_path / "bad.jsonl"
        target.write_text('{"seq": 1}\n', encoding="utf-8")
        with pytest.raises(ValidationError, match="missing"):
            AuditLog.load(target)

    def test_load_skips_blank_lines(self, tmp_path):
        target = tmp_path / "audit.jsonl"
        target.write_text("\n\n" + sample_log().to_jsonl(), encoding="utf-8")
        assert len(AuditLog.load(target)) == 3

    def test_save_creates_parent_dirs(self, tmp_path):
        target = tmp_path / "nested" / "dir" / "audit.jsonl"
        sample_log().save(target)
        assert target.exists()

    def test_iterating_empty_log(self):
        empty = AuditLog()
        assert len(empty) == 0
        assert empty.next_seq == 1
        assert empty.counts() == {}
        assert empty.to_jsonl() == ""
