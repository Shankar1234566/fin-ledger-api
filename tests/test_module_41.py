from src.modules.module_41 import ledgerProcessor41, run_ledger_rule_41


def test_module_41_accepts_valid_payload():
    proc = ledgerProcessor41()
    res = proc.evaluate({"value": 11})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_41_rejects_negative_value():
    proc = ledgerProcessor41()
    res = proc.evaluate({"value": -2})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_41_batch_summary():
    out = run_ledger_rule_41([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2