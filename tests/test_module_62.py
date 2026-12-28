from src.modules.module_62 import ledgerProcessor62, run_ledger_rule_62


def test_module_62_accepts_valid_payload():
    proc = ledgerProcessor62()
    res = proc.evaluate({"value": 11})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_62_rejects_negative_value():
    proc = ledgerProcessor62()
    res = proc.evaluate({"value": -3})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_62_batch_summary():
    out = run_ledger_rule_62([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2