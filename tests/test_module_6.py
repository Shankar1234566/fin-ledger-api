from src.modules.module_6 import ledgerProcessor6, run_ledger_rule_6


def test_module_6_accepts_valid_payload():
    proc = ledgerProcessor6()
    res = proc.evaluate({"value": 11})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_6_rejects_negative_value():
    proc = ledgerProcessor6()
    res = proc.evaluate({"value": -3})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_6_batch_summary():
    out = run_ledger_rule_6([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2