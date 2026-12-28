from src.modules.module_91 import ledgerProcessor91, run_ledger_rule_91


def test_module_91_accepts_valid_payload():
    proc = ledgerProcessor91()
    res = proc.evaluate({"value": 5})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_91_rejects_negative_value():
    proc = ledgerProcessor91()
    res = proc.evaluate({"value": -4})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_91_batch_summary():
    out = run_ledger_rule_91([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2