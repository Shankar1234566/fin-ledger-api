from src.modules.module_36 import ledgerProcessor36, run_ledger_rule_36


def test_module_36_accepts_valid_payload():
    proc = ledgerProcessor36()
    res = proc.evaluate({"value": 6})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_36_rejects_negative_value():
    proc = ledgerProcessor36()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_36_batch_summary():
    out = run_ledger_rule_36([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2