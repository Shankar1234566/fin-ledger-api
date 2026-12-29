"""CSV journal import/export: strict headers, aggregated errors, atomic import."""

from decimal import Decimal

import pytest

from src.errors import ValidationError
from src.importers import (
    EXPORT_COLUMNS,
    KNOWN_COLUMNS,
    REQUIRED_COLUMNS,
    export_entries_csv,
    import_entries_csv,
    parse_entries_csv,
)
from src.ledger import Ledger

GOOD_CSV = """\
entry_id,debit_account,credit_account,amount,memo,posted_by
e1,cash,sales,100.00,first sale,alice
e2,bank,cash,50.00,,
"""


def build_ledger():
    ledger = Ledger()
    ledger.create_account("cash", "Cash")
    ledger.create_account("bank", "Bank")
    ledger.create_account("sales", "Sales", account_type="revenue")
    return ledger


class TestParse:
    def test_valid_rows_become_drafts(self):
        drafts = parse_entries_csv(GOOD_CSV)
        assert len(drafts) == 2
        assert drafts[0] == {
            "entry_id": "e1",
            "debit_account": "cash",
            "credit_account": "sales",
            "amount": "100.00",
            "memo": "first sale",
            "posted_by": "alice",
        }
        assert drafts[1]["memo"] == ""
        assert drafts[1]["posted_by"] == ""

    def test_blank_lines_are_skipped(self):
        text = GOOD_CSV.replace("e2,", "\ne2,")
        drafts = parse_entries_csv(text)
        assert [d["entry_id"] for d in drafts] == ["e1", "e2"]

    def test_aux_columns_are_accepted_and_dropped(self):
        text = (
            "entry_id,debit_account,credit_account,amount,status,timestamp\n"
            "e1,cash,sales,10.00,void,2026-01-01T00:00:00+00:00\n"
        )
        drafts = parse_entries_csv(text)
        assert "status" not in drafts[0]
        assert "timestamp" not in drafts[0]
        assert set(drafts[0]) <= set(KNOWN_COLUMNS)

    def test_missing_columns_listed_in_order(self):
        text = "entry_id,amount\ne1,10.00\n"
        with pytest.raises(ValidationError, match="missing column"):
            parse_entries_csv(text)

    def test_unknown_columns_rejected(self):
        text = (
            "entry_id,debit_account,credit_account,amount,colour\n"
            "e1,cash,sales,10.00,red\n"
        )
        with pytest.raises(ValidationError, match="unknown column"):
            parse_entries_csv(text)

    @pytest.mark.parametrize("bad", ["", "   ", "\n"])
    def test_empty_input(self, bad):
        with pytest.raises(ValidationError, match="is empty"):
            parse_entries_csv(bad)

    def test_non_string_input(self):
        with pytest.raises(ValidationError):
            parse_entries_csv(b"entry_id\n")

    def test_header_only_has_no_data_rows(self):
        text = "entry_id,debit_account,credit_account,amount\n"
        with pytest.raises(ValidationError, match="no data rows"):
            parse_entries_csv(text)

    def test_too_many_cells(self):
        text = (
            "entry_id,debit_account,credit_account,amount\n"
            "e1,cash,sales,10.00,extra\n"
        )
        with pytest.raises(ValidationError, match="too many cells"):
            parse_entries_csv(text)

    def test_every_row_problem_reported_at_once(self):
        text = (
            "entry_id,debit_account,credit_account,amount\n"
            "bad id,cash,sales,10.00\n"
            "e2,cash,sales,\n"
        )
        with pytest.raises(ValidationError) as info:
            parse_entries_csv(text)
        message = str(info.value)
        assert "line 2" in message
        assert "line 3" in message

    def test_empty_amount_rejected(self):
        text = "entry_id,debit_account,credit_account,amount\ne1,cash,sales,\n"
        with pytest.raises(ValidationError, match="must not be empty"):
            parse_entries_csv(text)

    def test_same_account_on_both_sides_rejected(self):
        text = "entry_id,debit_account,credit_account,amount\ne1,cash,cash,10.00\n"
        with pytest.raises(ValidationError, match="must differ"):
            parse_entries_csv(text)

    def test_source_name_appears_in_error(self):
        with pytest.raises(ValidationError, match="journal.csv"):
            parse_entries_csv("", source="journal.csv")

    def test_required_columns_constant(self):
        assert REQUIRED_COLUMNS == (
            "entry_id",
            "debit_account",
            "credit_account",
            "amount",
        )


class TestImport:
    def test_posts_all_rows(self):
        ledger = build_ledger()
        entries = import_entries_csv(ledger, GOOD_CSV)
        assert [e.entry_id for e in entries] == ["e1", "e2"]
        assert ledger.balance_of("cash") == Decimal("50.00")
        assert ledger.balance_of("bank") == Decimal("50.00")
        assert ledger.balance_of("sales") == Decimal("-100.00")
        assert ledger.is_balanced()
        assert ledger.trial_balance() == Decimal("0.00")

    def test_failed_parse_imports_nothing(self):
        ledger = build_ledger()
        with pytest.raises(ValidationError):
            import_entries_csv(ledger, "entry_id,amount\ne1,10\n")
        assert ledger.entries == []

    def test_atomic_when_a_row_references_an_unknown_account(self):
        ledger = build_ledger()
        text = (
            "entry_id,debit_account,credit_account,amount\n"
            "e1,cash,sales,10.00\n"
            "e2,ghost,sales,10.00\n"
        )
        with pytest.raises(ValidationError, match="ghost"):
            import_entries_csv(ledger, text)
        assert ledger.entries == []  # row 1 was not committed
        assert ledger.balance_of("cash") == Decimal("0.00")

    def test_atomic_when_ids_collide(self):
        ledger = build_ledger()
        text = (
            "entry_id,debit_account,credit_account,amount\n"
            "e1,cash,sales,10.00\n"
            "e1,bank,sales,10.00\n"
        )
        with pytest.raises(ValidationError, match="already exists"):
            import_entries_csv(ledger, text)
        assert ledger.entries == []

    def test_audit_records_the_batch(self):
        ledger = build_ledger()
        import_entries_csv(ledger, GOOD_CSV)
        assert ledger.audit.counts()["batch_posted"] == 1


class TestExport:
    def test_header_and_row_count(self):
        ledger = build_ledger()
        import_entries_csv(ledger, GOOD_CSV)
        lines = export_entries_csv(ledger).strip().splitlines()
        assert lines[0] == ",".join(EXPORT_COLUMNS)
        assert len(lines) == 3  # header + 2 entries

    def test_empty_ledger_is_header_only(self):
        lines = export_entries_csv(build_ledger()).strip().splitlines()
        assert lines == [",".join(EXPORT_COLUMNS)]

    def test_round_trip_through_parse(self):
        ledger = build_ledger()
        import_entries_csv(ledger, GOOD_CSV)
        again = build_ledger()
        import_entries_csv(again, export_entries_csv(ledger))
        assert [e.entry_id for e in again.entries] == ["e1", "e2"]
        assert again.trial_balance() == ledger.trial_balance()

    def test_memo_with_comma_is_quoted_and_survives(self):
        ledger = build_ledger()
        text = (
            "entry_id,debit_account,credit_account,amount,memo\n"
            'e1,cash,sales,10.00,"sale, first"\n'
        )
        import_entries_csv(ledger, text)
        exported = export_entries_csv(ledger)
        assert '"sale, first"' in exported
        again = build_ledger()
        import_entries_csv(again, exported)
        assert again.get_entry("e1").memo == "sale, first"

    def test_status_and_timestamp_are_exported(self):
        ledger = build_ledger()
        import_entries_csv(ledger, GOOD_CSV)
        ledger.void_entry("e1", reason="mistake")
        lines = export_entries_csv(ledger).strip().splitlines()
        assert ",void," in lines[1]
        assert ",posted," in lines[2]
        assert "T" in lines[1].split(",")[-1]  # ISO-8601 timestamp column

    def test_exported_csv_is_one_line_per_entry(self):
        ledger = build_ledger()
        import_entries_csv(ledger, GOOD_CSV)
        exported = export_entries_csv(ledger)
        assert exported.endswith("\n")
        assert "\r" not in exported
