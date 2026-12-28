from src.modules.module_48 import ledgerProcessor48, run_ledger_rule_48


def test_module_48_accepts_valid_payload():
    proc = ledgerProcessor48()
    res = proc.evaluate({"value": 11})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_48_rejects_negative_value():
    proc = ledgerProcessor48()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_48_batch_summary():
    out = run_ledger_rule_48([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2