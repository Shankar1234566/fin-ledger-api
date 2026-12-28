from src.modules.module_97 import ledgerProcessor97, run_ledger_rule_97


def test_module_97_accepts_valid_payload():
    proc = ledgerProcessor97()
    res = proc.evaluate({"value": 11})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_97_rejects_negative_value():
    proc = ledgerProcessor97()
    res = proc.evaluate({"value": -2})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_97_batch_summary():
    out = run_ledger_rule_97([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2