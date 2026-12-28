from src.modules.module_66 import ledgerProcessor66, run_ledger_rule_66


def test_module_66_accepts_valid_payload():
    proc = ledgerProcessor66()
    res = proc.evaluate({"value": 8})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_66_rejects_negative_value():
    proc = ledgerProcessor66()
    res = proc.evaluate({"value": -3})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_66_batch_summary():
    out = run_ledger_rule_66([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2