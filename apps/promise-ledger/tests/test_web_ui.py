"""Tests for the stdlib editorial Web UI server, security guards, and API routes."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from promise_ledger.web import WebAppContext, create_server


@pytest.fixture
def live_ui_server(spaced_tmp_dir: Path) -> Iterator[tuple[str, WebAppContext]]:
    corpus_dir = Path(__file__).resolve().parents[1] / "examples" / "corpus"
    ctx = WebAppContext(
        data_dir=spaced_tmp_dir / ".pl-data",
        outbox_dir=spaced_tmp_dir / "outbox",
        corpus_dir=corpus_dir,
        ledger_name="default",
        default_as_of=date(2026, 12, 16),
    )
    server = create_server(ctx, host="127.0.0.1", port=0)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}", ctx
    finally:
        server.shutdown()
        server.server_close()


def _get(url: str) -> tuple[int, str, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            return int(resp.status), str(resp.headers.get("Content-Type", "")), resp.read()
    except urllib.error.HTTPError as exc:
        return int(exc.code), str(exc.headers.get("Content-Type", "")), exc.read()


def _post_json(url: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return int(resp.status), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return int(exc.code), json.loads(exc.read().decode("utf-8"))


def test_ui_serves_html_css_js_and_blocks_path_traversal(
    live_ui_server: tuple[str, WebAppContext],
) -> None:
    base_url, _ctx = live_ui_server

    status, ctype, html = _get(f"{base_url}/")
    assert status == 200
    assert "text/html" in ctype
    html_txt = html.decode("utf-8")
    assert "Promise Ledger" in html_txt

    for asset, expected_ct in (("styles.css", "text/css"), ("app.js", "javascript")):
        st, ct, body = _get(f"{base_url}/static/{asset}")
        assert st == 200
        assert expected_ct in ct
        assert len(body) > 200

    st_bad, _ct_bad, _body_bad = _get(f"{base_url}/static/../web.py")
    assert st_bad == 404


def test_api_state_and_ask_offline_do_not_expose_secrets(
    live_ui_server: tuple[str, WebAppContext],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sentinel_secret = "AIza" + "TestFakeSecretValue9999999"
    monkeypatch.setenv("GEMINI_API_KEY", sentinel_secret)
    base_url, _ctx = live_ui_server

    status, _ct, raw = _get(f"{base_url}/api/state?as_of=2026-12-16")
    assert status == 200
    text = raw.decode("utf-8")
    assert sentinel_secret not in text
    payload = json.loads(text)
    assert payload["has_gemini_key"] is True
    flags = [(i["commitment_id"], i["flag"]) for i in payload["board"]["items"]]
    assert flags == [
        ("c-01", "CONFLICT"),
        ("c-03", "OVERDUE"),
        ("c-05", "MOVED"),
        ("c-02", "SILENT"),
    ]

    ask_st, ask_res = _post_json(
        f"{base_url}/api/ask",
        {"question": "What is the due date for c-01?", "mode": "offline"},
    )
    assert ask_st == 200
    assert ask_res["mode"] == "offline-ledger-lookup"
    assert "2026-12-18" in ask_res["final_text"]


def test_api_nudge_deny_and_allow_respects_outbox_boundary(
    live_ui_server: tuple[str, WebAppContext],
) -> None:
    base_url, ctx = live_ui_server

    st_deny, res_deny = _post_json(
        f"{base_url}/api/nudge",
        {"commitment_id": "c-01", "as_of": "2026-12-16", "allow": False, "mode": "offline"},
    )
    assert st_deny == 200
    assert res_deny["outbox_files"] == []
    assert res_deny["approval_events"][0]["allowed"] is False
    assert not list(ctx.outbox_dir.glob("*.md"))

    st_allow, res_allow = _post_json(
        f"{base_url}/api/nudge",
        {"commitment_id": "c-01", "as_of": "2026-12-16", "allow": True, "mode": "offline"},
    )
    assert st_allow == 200
    assert res_allow["outbox_files"] == ["c-01.md"]
    assert res_allow["approval_events"][0]["allowed"] is True
    assert (ctx.outbox_dir / "c-01.md").is_file()


def test_api_handover_and_attribute_fault_injection(
    live_ui_server: tuple[str, WebAppContext],
) -> None:
    base_url, _ctx = live_ui_server

    st_hand, hand_res = _post_json(f"{base_url}/api/handover", {})
    assert st_hand == 200
    assert hand_res["upstream_import_succeeded"] is False
    assert "FOREIGN KEY constraint failed" in (hand_res["upstream_error"] or "")
    assert hand_res["rebuilt_from_ledger"] is True
    assert hand_res["target_active_count"] >= 4

    st_ok, attr_ok = _post_json(
        f"{base_url}/api/attribute",
        {"mode": "offline", "inject": None},
    )
    assert st_ok == 200
    assert all(r["verdict"] == "consistent" for r in attr_ok["rows"])

    st_fault, attr_fault = _post_json(
        f"{base_url}/api/attribute",
        {"mode": "offline", "inject": "skip-supersede"},
    )
    assert st_fault == 200
    by_cid = {r["commitment_id"]: r for r in attr_fault["rows"]}
    assert by_cid["c-01"]["verdict"] == "store_divergent"
    assert by_cid["c-05"]["verdict"] == "store_divergent"
    assert by_cid["c-02"]["verdict"] == "consistent"
