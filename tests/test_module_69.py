from src.modules.module_69 import ledgerProcessor69, run_ledger_rule_69


def test_module_69_accepts_valid_payload():
    proc = ledgerProcessor69()
    res = proc.evaluate({"value": 11})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_69_rejects_negative_value():
    proc = ledgerProcessor69()
    res = proc.evaluate({"value": -2})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_69_batch_summary():
    out = run_ledger_rule_69([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2