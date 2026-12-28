from src.modules.module_40 import ledgerProcessor40, run_ledger_rule_40


def test_module_40_accepts_valid_payload():
    proc = ledgerProcessor40()
    res = proc.evaluate({"value": 10})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_40_rejects_negative_value():
    proc = ledgerProcessor40()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_40_batch_summary():
    out = run_ledger_rule_40([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2