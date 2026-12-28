from src.modules.module_56 import ledgerProcessor56, run_ledger_rule_56


def test_module_56_accepts_valid_payload():
    proc = ledgerProcessor56()
    res = proc.evaluate({"value": 5})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_56_rejects_negative_value():
    proc = ledgerProcessor56()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_56_batch_summary():
    out = run_ledger_rule_56([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2