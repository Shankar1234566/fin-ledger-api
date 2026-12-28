from src.modules.module_85 import ledgerProcessor85, run_ledger_rule_85


def test_module_85_accepts_valid_payload():
    proc = ledgerProcessor85()
    res = proc.evaluate({"value": 6})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_85_rejects_negative_value():
    proc = ledgerProcessor85()
    res = proc.evaluate({"value": -2})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_85_batch_summary():
    out = run_ledger_rule_85([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2