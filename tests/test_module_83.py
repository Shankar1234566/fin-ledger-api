from src.modules.module_83 import ledgerProcessor83, run_ledger_rule_83


def test_module_83_accepts_valid_payload():
    proc = ledgerProcessor83()
    res = proc.evaluate({"value": 11})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_83_rejects_negative_value():
    proc = ledgerProcessor83()
    res = proc.evaluate({"value": -4})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_83_batch_summary():
    out = run_ledger_rule_83([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2