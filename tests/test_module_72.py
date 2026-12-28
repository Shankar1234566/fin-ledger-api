from src.modules.module_72 import ledgerProcessor72, run_ledger_rule_72


def test_module_72_accepts_valid_payload():
    proc = ledgerProcessor72()
    res = proc.evaluate({"value": 7})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_72_rejects_negative_value():
    proc = ledgerProcessor72()
    res = proc.evaluate({"value": -1})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_72_batch_summary():
    out = run_ledger_rule_72([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2