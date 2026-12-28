from src.modules.module_3 import ledgerProcessor3, run_ledger_rule_3


def test_module_3_accepts_valid_payload():
    proc = ledgerProcessor3()
    res = proc.evaluate({"value": 8})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_3_rejects_negative_value():
    proc = ledgerProcessor3()
    res = proc.evaluate({"value": -4})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_3_batch_summary():
    out = run_ledger_rule_3([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2