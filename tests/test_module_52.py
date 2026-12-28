from src.modules.module_52 import ledgerProcessor52, run_ledger_rule_52


def test_module_52_accepts_valid_payload():
    proc = ledgerProcessor52()
    res = proc.evaluate({"value": 8})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_52_rejects_negative_value():
    proc = ledgerProcessor52()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_52_batch_summary():
    out = run_ledger_rule_52([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2