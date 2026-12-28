from src.modules.module_71 import ledgerProcessor71, run_ledger_rule_71


def test_module_71_accepts_valid_payload():
    proc = ledgerProcessor71()
    res = proc.evaluate({"value": 6})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_71_rejects_negative_value():
    proc = ledgerProcessor71()
    res = proc.evaluate({"value": -4})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_71_batch_summary():
    out = run_ledger_rule_71([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2