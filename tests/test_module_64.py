from src.modules.module_64 import ledgerProcessor64, run_ledger_rule_64


def test_module_64_accepts_valid_payload():
    proc = ledgerProcessor64()
    res = proc.evaluate({"value": 6})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_64_rejects_negative_value():
    proc = ledgerProcessor64()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_64_batch_summary():
    out = run_ledger_rule_64([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2