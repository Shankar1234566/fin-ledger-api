from src.modules.module_2 import ledgerProcessor2, run_ledger_rule_2


def test_module_2_accepts_valid_payload():
    proc = ledgerProcessor2()
    res = proc.evaluate({"value": 7})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_2_rejects_negative_value():
    proc = ledgerProcessor2()
    res = proc.evaluate({"value": -3})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_2_batch_summary():
    out = run_ledger_rule_2([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2