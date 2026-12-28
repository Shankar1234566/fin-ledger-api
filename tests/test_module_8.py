from src.modules.module_8 import ledgerProcessor8, run_ledger_rule_8


def test_module_8_accepts_valid_payload():
    proc = ledgerProcessor8()
    res = proc.evaluate({"value": 6})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_8_rejects_negative_value():
    proc = ledgerProcessor8()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_8_batch_summary():
    out = run_ledger_rule_8([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2