from src.modules.module_4 import ledgerProcessor4, run_ledger_rule_4


def test_module_4_accepts_valid_payload():
    proc = ledgerProcessor4()
    res = proc.evaluate({"value": 9})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_4_rejects_negative_value():
    proc = ledgerProcessor4()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_4_batch_summary():
    out = run_ledger_rule_4([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2