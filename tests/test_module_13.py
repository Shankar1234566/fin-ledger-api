from src.modules.module_13 import ledgerProcessor13, run_ledger_rule_13


def test_module_13_accepts_valid_payload():
    proc = ledgerProcessor13()
    res = proc.evaluate({"value": 11})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_13_rejects_negative_value():
    proc = ledgerProcessor13()
    res = proc.evaluate({"value": -2})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_13_batch_summary():
    out = run_ledger_rule_13([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2