from src.modules.module_61 import ledgerProcessor61, run_ledger_rule_61


def test_module_61_accepts_valid_payload():
    proc = ledgerProcessor61()
    res = proc.evaluate({"value": 10})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_61_rejects_negative_value():
    proc = ledgerProcessor61()
    res = proc.evaluate({"value": -2})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_61_batch_summary():
    out = run_ledger_rule_61([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2