from src.modules.module_19 import ledgerProcessor19, run_ledger_rule_19


def test_module_19_accepts_valid_payload():
    proc = ledgerProcessor19()
    res = proc.evaluate({"value": 10})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_19_rejects_negative_value():
    proc = ledgerProcessor19()
    res = proc.evaluate({"value": -4})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_19_batch_summary():
    out = run_ledger_rule_19([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2