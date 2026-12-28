from src.modules.module_44 import ledgerProcessor44, run_ledger_rule_44


def test_module_44_accepts_valid_payload():
    proc = ledgerProcessor44()
    res = proc.evaluate({"value": 7})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_44_rejects_negative_value():
    proc = ledgerProcessor44()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_44_batch_summary():
    out = run_ledger_rule_44([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2