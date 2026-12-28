from src.modules.module_42 import ledgerProcessor42, run_ledger_rule_42


def test_module_42_accepts_valid_payload():
    proc = ledgerProcessor42()
    res = proc.evaluate({"value": 5})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_42_rejects_negative_value():
    proc = ledgerProcessor42()
    res = proc.evaluate({"value": -3})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_42_batch_summary():
    out = run_ledger_rule_42([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2