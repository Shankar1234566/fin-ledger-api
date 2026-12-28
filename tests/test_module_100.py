from src.modules.module_100 import ledgerProcessor100, run_ledger_rule_100


def test_module_100_accepts_valid_payload():
    proc = ledgerProcessor100()
    res = proc.evaluate({"value": 7})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_100_rejects_negative_value():
    proc = ledgerProcessor100()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_100_batch_summary():
    out = run_ledger_rule_100([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2