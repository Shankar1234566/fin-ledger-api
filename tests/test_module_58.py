from src.modules.module_58 import ledgerProcessor58, run_ledger_rule_58


def test_module_58_accepts_valid_payload():
    proc = ledgerProcessor58()
    res = proc.evaluate({"value": 7})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_58_rejects_negative_value():
    proc = ledgerProcessor58()
    res = proc.evaluate({"value": -3})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_58_batch_summary():
    out = run_ledger_rule_58([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2