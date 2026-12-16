"""Dashboard + path payment + trustline tests — Horizon mocked."""
import json
import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["PAYGUARD_ALLOWLIST"] = (
    "GC6OQVDXQTQYBUOKLXS4MBTAAM5GLIMRVYFIES5ZNP3JLDWDHVPWWNMT")
import app  # noqa: E402
import dashboard  # noqa: E402

GOOD = "GC6OQVDXQTQYBUOKLXS4MBTAAM5GLIMRVYFIES5ZNP3JLDWDHVPWWNMT"
BAD = "GAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAWHF"
USDC_ISSUER = app.KNOWN_ASSETS["USDC"].issuer


def _record(source_amount, path=None):
    return {"source_amount": str(source_amount),
            "source_asset_type": "native", "path": path or []}


def _mock_server(records):
    server = MagicMock()
    server.strict_receive_paths.return_value.call.return_value = {
        "_embedded": {"records": records}}
    server.load_account.return_value = MagicMock()
    server.submit_transaction.return_value = {
        "hash": "ab" * 32, "ledger": 999}
    return server


# --- trustline helpers ---------------------------------------------------

def test_trustline_detection_normalised_and_raw():
    normalised = [{"asset": "XLM", "issuer": None, "balance": "10"},
                  {"asset": "USDC", "issuer": USDC_ISSUER,
                   "balance": "0.1"}]
    raw = [{"asset_type": "credit_alphanum4", "asset_code": "USDC",
            "asset_issuer": USDC_ISSUER, "balance": "0.1"}]
    assert app.balances_have_trustline(normalised, "USDC") is True
    assert app.balances_have_trustline(raw, "USDC") is True
    assert app.balances_have_trustline(normalised[:1], "USDC") is False
    assert app.balances_have_trustline([], "XLM") is True
    wrong_issuer = [{"asset": "USDC", "issuer": GOOD, "balance": "5"}]
    assert app.balances_have_trustline(wrong_issuer, "USDC") is False


def test_send_max_slippage_cap():
    assert app.send_max_for(0.042) == round(0.042 * 1.02, 7)
    assert app.send_max_for(1.0, 0) == 1.0


# --- path payment --------------------------------------------------------

def test_path_payment_blocked_without_trustline():
    server = _mock_server([_record("0.042")])
    with patch.object(app, "Server", return_value=server), \
            patch.object(app, "trustline_status",
                         return_value={"has_trustline": False}), \
            patch.object(app, "_audit"):
        result = app.pay_via_path_logic(GOOD, 0.1, "USDC")
    assert result["result"] == "blocked"
    assert any("trustline" in r for r in result["reasons"])
    server.submit_transaction.assert_not_called()


def test_path_payment_no_path_is_honest():
    server = _mock_server([])
    with patch.object(app, "Server", return_value=server), \
            patch.object(app, "_audit"):
        result = app.pay_via_path_logic(GOOD, 0.1, "USDC")
    assert result["result"] == "blocked"
    assert "no path" in result["reasons"][0]
    server.submit_transaction.assert_not_called()


def test_path_payment_policy_bites_on_source_amount():
    # Delivering 0.1 USDC but quoted source 50 XLM -> over limit.
    server = _mock_server([_record("50")])
    with patch.object(app, "Server", return_value=server), \
            patch.object(app, "trustline_status",
                         return_value={"has_trustline": True}), \
            patch.object(app, "_audit"):
        result = app.pay_via_path_logic(GOOD, 0.1, "USDC")
    assert result["result"] == "blocked"
    assert any("per-payment" in r for r in result["reasons"])


def test_path_payment_non_allowlist_blocked():
    server = _mock_server([_record("0.042")])
    with patch.object(app, "Server", return_value=server), \
            patch.object(app, "trustline_status",
                         return_value={"has_trustline": True}), \
            patch.object(app, "_audit"):
        result = app.pay_via_path_logic(BAD, 0.1, "USDC")
    assert result["result"] == "blocked"
    assert any("allowlist" in r for r in result["reasons"])


def test_path_payment_executes_and_audits(tmp_path, monkeypatch):
    server = _mock_server([_record("0.05"), _record("0.042")])
    kp = MagicMock()
    kp.public_key = GOOD
    audits = []
    monkeypatch.setattr(app, "_spent_today", lambda: 0.0)
    with patch.object(app, "Server", return_value=server), \
            patch.object(app, "trustline_status",
                         return_value={"has_trustline": True}), \
            patch.object(app, "_sender_keypair", return_value=kp), \
            patch.object(app, "TransactionBuilder") as builder, \
            patch.object(app, "_audit", side_effect=audits.append):
        builder.return_value.append_path_payment_strict_receive_op \
            .return_value.set_timeout.return_value.build.return_value \
            = MagicMock()
        result = app.pay_via_path_logic(GOOD, 0.1, "USDC")
    assert result["result"] == "paid"
    assert result["quoted_source_amount"] == 0.042  # cheapest path
    assert result["tx_hash"] == "ab" * 32
    assert audits[0]["action"] == "pay_via_path"
    assert audits[0]["result"] == "paid"
    assert audits[0]["amount_xlm"] == 0.042  # counts toward daily limit


# --- dashboard -----------------------------------------------------------

def test_dashboard_payment_requires_confirmation():
    for path in ("/api/pay", "/api/pay-path", "/api/pay-invoice",
                 "/api/trustline"):
        status, result = dashboard.handle_api(path, {"amount": 1})
        assert status == 400
        assert "not confirmed" in result["reasons"][0]


def test_dashboard_quote_and_verify_are_read_only():
    with patch.object(app, "quote_remittance",
                      return_value=json.dumps({"result": "quoted"})):
        status, result = dashboard.handle_api(
            "/api/quote", {"destination": GOOD, "amount": 1})
    assert status == 200 and result["result"] == "quoted"
    status, result = dashboard.handle_api(
        "/api/verify-invoice",
        {"invoice_text": json.dumps(
            {"invoice_id": "I1", "payee": BAD, "amount": 50,
             "asset": "XLM", "due_date": "2026-12-20"})})
    assert status == 200 and result["verdict"] == "blocked"


def test_dashboard_page_has_all_sections_and_no_secret():
    page = dashboard.PAGE
    for text in ("Sender balance", "Policy cage", "Remittance quote",
                 "Path payment", "Invoice verification", "Audit log",
                 "I confirm"):
        assert text in page
    assert "SENDER_SECRET" not in page
    assert dashboard.HOST == "127.0.0.1"  # localhost only
