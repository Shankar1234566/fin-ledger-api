from src.modules.module_82 import ledgerProcessor82, run_ledger_rule_82


def test_module_82_accepts_valid_payload():
    proc = ledgerProcessor82()
    res = proc.evaluate({"value": 10})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_82_rejects_negative_value():
    proc = ledgerProcessor82()
    res = proc.evaluate({"value": -3})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_82_batch_summary():
    out = run_ledger_rule_82([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2