from src.modules.module_12 import ledgerProcessor12, run_ledger_rule_12


def test_module_12_accepts_valid_payload():
    proc = ledgerProcessor12()
    res = proc.evaluate({"value": 10})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_12_rejects_negative_value():
    proc = ledgerProcessor12()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_12_batch_summary():
    out = run_ledger_rule_12([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2