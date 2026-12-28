from src.modules.module_78 import ledgerProcessor78, run_ledger_rule_78


def test_module_78_accepts_valid_payload():
    proc = ledgerProcessor78()
    res = proc.evaluate({"value": 6})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_78_rejects_negative_value():
    proc = ledgerProcessor78()
    res = proc.evaluate({"value": -3})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_78_batch_summary():
    out = run_ledger_rule_78([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2