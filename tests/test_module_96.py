from src.modules.module_96 import ledgerProcessor96, run_ledger_rule_96


def test_module_96_accepts_valid_payload():
    proc = ledgerProcessor96()
    res = proc.evaluate({"value": 10})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_96_rejects_negative_value():
    proc = ledgerProcessor96()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_96_batch_summary():
    out = run_ledger_rule_96([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2