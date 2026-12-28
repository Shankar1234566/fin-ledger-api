from src.modules.module_67 import ledgerProcessor67, run_ledger_rule_67


def test_module_67_accepts_valid_payload():
    proc = ledgerProcessor67()
    res = proc.evaluate({"value": 9})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_67_rejects_negative_value():
    proc = ledgerProcessor67()
    res = proc.evaluate({"value": -4})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_67_batch_summary():
    out = run_ledger_rule_67([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2