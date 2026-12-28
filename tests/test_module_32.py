from src.modules.module_32 import ledgerProcessor32, run_ledger_rule_32


def test_module_32_accepts_valid_payload():
    proc = ledgerProcessor32()
    res = proc.evaluate({"value": 9})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_32_rejects_negative_value():
    proc = ledgerProcessor32()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_32_batch_summary():
    out = run_ledger_rule_32([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2