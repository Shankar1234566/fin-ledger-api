from src.modules.module_35 import ledgerProcessor35, run_ledger_rule_35


def test_module_35_accepts_valid_payload():
    proc = ledgerProcessor35()
    res = proc.evaluate({"value": 5})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_35_rejects_negative_value():
    proc = ledgerProcessor35()
    res = proc.evaluate({"value": -4})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_35_batch_summary():
    out = run_ledger_rule_35([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2