from src.modules.module_43 import ledgerProcessor43, run_ledger_rule_43


def test_module_43_accepts_valid_payload():
    proc = ledgerProcessor43()
    res = proc.evaluate({"value": 6})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_43_rejects_negative_value():
    proc = ledgerProcessor43()
    res = proc.evaluate({"value": -4})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_43_batch_summary():
    out = run_ledger_rule_43([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2