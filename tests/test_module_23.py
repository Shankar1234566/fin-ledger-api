from src.modules.module_23 import ledgerProcessor23, run_ledger_rule_23


def test_module_23_accepts_valid_payload():
    proc = ledgerProcessor23()
    res = proc.evaluate({"value": 7})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_23_rejects_negative_value():
    proc = ledgerProcessor23()
    res = proc.evaluate({"value": -4})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_23_batch_summary():
    out = run_ledger_rule_23([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2