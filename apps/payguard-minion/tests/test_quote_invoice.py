"""Deterministic quote + invoice tests — Horizon mocked, no network."""
import datetime
import json
import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["PAYGUARD_ALLOWLIST"] = (
    "GC6OQVDXQTQYBUOKLXS4MBTAAM5GLIMRVYFIES5ZNP3JLDWDHVPWWNMT")
import app  # noqa: E402

GOOD = "GC6OQVDXQTQYBUOKLXS4MBTAAM5GLIMRVYFIES5ZNP3JLDWDHVPWWNMT"
BAD = "GAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAWHF"
TODAY = datetime.date(2026, 12, 13)


def _record(source_amount, path=None):
    return {"source_amount": str(source_amount),
            "source_asset_type": "native", "path": path or []}


# --- quote ---------------------------------------------------------------

def test_quote_same_asset_compares_with_direct():
    q = app.build_quote(GOOD, 1.0, "XLM", "XLM", [_record("1.0000000")])
    assert q["result"] == "quoted"
    assert q["source_amount"] == 1.0
    assert q["direct_payment_total"] == 1.00001
    assert q["savings_vs_direct"] == 0.0
    assert q["route"] == ["XLM", "XLM"]


def test_quote_picks_cheapest_path():
    records = [_record("0.50"), _record("0.42"), _record("0.47")]
    q = app.build_quote(GOOD, 1.0, "USDC", "XLM", records,
                        dest_has_trustline=True)
    assert q["source_amount"] == 0.42
    assert q["paths_considered"] == 3
    assert q["direct_payment_total"] is None  # cross-asset: no direct
    assert "not possible" in q["explanation"]


def test_quote_no_path_is_honest():
    q = app.build_quote(GOOD, 1.0, "USDC", "XLM", [])
    assert q["result"] == "no_path"
    assert "no path" in q["explanation"].lower()
    assert "source_amount" not in q


def test_quote_warns_missing_trustline():
    q = app.build_quote(GOOD, 1.0, "USDC", "XLM", [_record("0.42")],
                        dest_has_trustline=False)
    assert "trustline" in q["warning"]


def test_quote_tool_mocks_horizon():
    fake = MagicMock()
    fake.strict_receive_paths.return_value.call.return_value = {
        "_embedded": {"records": [_record("1.0000000")]}}
    with patch.object(app, "Server", return_value=fake), \
            patch.object(app, "_audit"):
        out = json.loads(app.quote_remittance(GOOD, 1.0))
    assert out["result"] == "quoted"
    fake.strict_receive_paths.assert_called_once()


def test_quote_tool_rejects_unknown_asset_and_bad_address():
    out = json.loads(app.quote_remittance("nope", 1.0, dest_asset="DOGE"))
    assert out["result"] == "blocked"
    assert len(out["reasons"]) == 2


# --- invoice -------------------------------------------------------------

GOOD_INVOICE = json.dumps({
    "invoice_id": "INV-100", "payee": GOOD, "amount": 1.0,
    "asset": "XLM", "due_date": "2099-12-20", "memo": "hosting"})

TEXT_INVOICE = f"""Invoice ID: INV-101
Payee: {GOOD}
Amount: 1.5
Asset: XLM
Due date: 2099-12-20
Memo: design work
"""


def test_good_json_invoice_ready():
    v = app.verify_invoice_logic(GOOD_INVOICE, today=TODAY)
    assert v["verdict"] == "ready"
    assert v["reasons"] == []


def test_good_text_invoice_ready():
    v = app.verify_invoice_logic(TEXT_INVOICE, today=TODAY)
    assert v["verdict"] == "ready"
    assert v["invoice"]["amount"] == 1.5
    assert v["invoice"]["memo"] == "design work"


def test_non_allowlist_invoice_blocked():
    inv = json.loads(GOOD_INVOICE)
    inv["payee"] = BAD
    v = app.verify_invoice_logic(json.dumps(inv), today=TODAY)
    assert v["verdict"] == "blocked"
    assert any("allowlist" in r for r in v["reasons"])


def test_over_limit_invoice_blocked():
    inv = json.loads(GOOD_INVOICE)
    inv["amount"] = 50.0
    v = app.verify_invoice_logic(json.dumps(inv), today=TODAY)
    assert v["verdict"] == "blocked"
    assert any("per-payment" in r for r in v["reasons"])


def test_missing_fields_blocked_not_guessed():
    v = app.verify_invoice_logic('{"amount": 1.0}', today=TODAY)
    assert v["verdict"] == "blocked"
    for field in ("invoice_id", "payee", "asset", "due_date"):
        assert any(field in r for r in v["reasons"])


def test_past_due_and_wrong_asset_blocked():
    inv = json.loads(GOOD_INVOICE)
    inv["due_date"] = "2026-01-01"
    inv["asset"] = "USDC"
    v = app.verify_invoice_logic(json.dumps(inv), today=TODAY)
    assert v["verdict"] == "blocked"
    assert any("passed" in r for r in v["reasons"])
    assert any("USDC" in r for r in v["reasons"])


def test_pay_invoice_refuses_blocked_without_paying():
    inv = json.loads(GOOD_INVOICE)
    inv["payee"] = BAD
    with patch.object(app, "pay") as mock_pay, \
            patch.object(app, "_audit"):
        out = json.loads(app.pay_invoice(json.dumps(inv)))
    assert out["result"] == "blocked"
    mock_pay.assert_not_called()


def test_pay_invoice_pays_ready_via_pay():
    with patch.object(app, "pay", return_value=json.dumps(
            {"result": "paid", "tx_hash": "abc", "ledger": 1})) as mock_pay, \
            patch.object(app, "_audit"):
        out = json.loads(app.pay_invoice(GOOD_INVOICE))
    assert out["result"] == "paid"
    assert out["invoice_id"] == "INV-100"
    mock_pay.assert_called_once_with(GOOD, 1.0, "hosting")
