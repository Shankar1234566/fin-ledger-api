from src.modules.module_73 import ledgerProcessor73, run_ledger_rule_73


def test_module_73_accepts_valid_payload():
    proc = ledgerProcessor73()
    res = proc.evaluate({"value": 8})
    assert res["valid"] is True
    assert res["status"] == "accepted"


def test_module_73_rejects_negative_value():
    proc = ledgerProcessor73()
    res = proc.evaluate({"value": -2})
    assert res["valid"] is False
    assert res["status"] == "rejected"


def test_module_73_batch_summary():
    out = run_ledger_rule_73([{"value": 10}, {"value": -5}, {"value": 20}])
    assert out["summary"]["total"] == 3
    assert out["summary"]["accepted"] == 2