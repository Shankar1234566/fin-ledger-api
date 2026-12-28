from src.modules.module_30 import ledgerProcessor30, run_ledger_rule_30


def test_module_30_accepts_valid_payload():
    proc = ledgerProcessor30()
    res = proc.evaluate({"value": 7})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_30_rejects_negative_value():
    proc = ledgerProcessor30()
    res = proc.evaluate({"value": -3})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_30_batch_summary():
    out = run_ledger_rule_30([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2