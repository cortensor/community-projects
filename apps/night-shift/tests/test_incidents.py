"""Tests for anomaly rules, investigator handoff, OpenMinion approval gate, and expiry."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
from openminion import APIRuntime

from night_shift.collectors import CollectorResult
from night_shift.config import NightShiftConfig
from night_shift.incidents import (
    build_coordinator_with_handoff,
    detect_anomalies,
    draft_incident_note,
    request_incident_publication_approval,
)
from night_shift.storage import init_db, list_incidents, record_snapshot


class _FakeToolCallOpenAIServer:
    """Minimal OpenAI-compatible test server that supports tool_calls for approval tests."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                parent.calls.append(req)
                messages = req.get("messages", [])
                joined = "\n".join(str(m.get("content", "")) for m in messages)
                has_tool_result = any(m.get("role") == "tool" for m in messages)

                if "Call publish_incident_note" in joined and not has_tool_result:
                    # Extract incident id from prompt
                    inc_id = "inc-unknown"
                    for word in joined.split():
                        if word.startswith("inc-"):
                            inc_id = word.strip(".,:")
                            break
                    note_text = joined.split("with text:\n", 1)[-1]
                    msg = {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_pub_1",
                                "type": "function",
                                "function": {
                                    "name": "publish_incident_note",
                                    "arguments": json.dumps(
                                        {
                                            "target_incident_id": inc_id,
                                            "note_text": note_text,
                                        }
                                    ),
                                },
                            }
                        ],
                    }
                    finish = "tool_calls"
                elif "Anomaly detected on" in joined:
                    msg = {
                        "role": "assistant",
                        "content": "[HIGH] Active Cortensor nodes dropped to 5 vs baseline 19.0.",
                    }
                    finish = "stop"
                else:
                    msg = {"role": "assistant", "content": "Published."}
                    finish = "stop"

                body = {
                    "id": "chatcmpl-m3",
                    "object": "chat.completion",
                    "created": 1700000000,
                    "model": "test-model",
                    "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 15, "total_tokens": 45},
                }
                encoded = json.dumps(body).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format: str, *args: object) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> "_FakeToolCallOpenAIServer":
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def _seed_baseline(db_path: Path) -> None:
    init_db(db_path)
    for i in range(4):
        record_snapshot(
            db_path,
            collected_at=f"2026-12-02T10:0{i}:00+00:00",
            source="dashboard_active_nodes",
            endpoint="https://db-be-mainnet1.cortensor.network/active-nodes-count",
            status_code=200,
            latency_ms=120.0,
            ok=True,
            metrics={"dashboard.active_nodes_5m": 19.0},
        )
        record_snapshot(
            db_path,
            collected_at=f"2026-12-02T10:0{i}:00+00:00",
            source="portal_health",
            endpoint="https://api.cortensor.app/health",
            status_code=200,
            latency_ms=100.0,
            ok=True,
            metrics={"portal.healthy": 1.0},
        )


def test_anomaly_detection_rules(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    _seed_baseline(db_path)

    # Inject active node drop + unhealthy portal + 2 collector failures
    record_snapshot(
        db_path,
        collected_at="2026-12-02T10:15:00+00:00",
        source="dashboard_active_nodes",
        endpoint="https://db-be-mainnet1.cortensor.network/active-nodes-count",
        status_code=200,
        latency_ms=150.0,
        ok=True,
        metrics={"dashboard.active_nodes_5m": 5.0},
    )
    record_snapshot(
        db_path,
        collected_at="2026-12-02T10:15:00+00:00",
        source="portal_health",
        endpoint="https://api.cortensor.app/health",
        status_code=200,
        latency_ms=200.0,
        ok=True,
        metrics={"portal.healthy": 0.0},
    )
    failures = [
        CollectorResult("explorer_stats", "u1", "t", 502, 50.0, False, "http_502", {}, {}),
        CollectorResult("explorer_blocks", "u2", "t", 502, 50.0, False, "http_502", {}, {}),
    ]
    anomalies = detect_anomalies(db_path, collector_results=failures)
    names = {a.metric_name for a in anomalies}
    assert "portal.healthy" in names
    assert "dashboard.active_nodes_5m" in names
    assert "collectors.failed_count" in names


def test_incident_expiry_blocks_publication(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    _seed_baseline(db_path)
    record_snapshot(
        db_path,
        collected_at="2026-12-02T10:15:00+00:00",
        source="portal_health",
        endpoint="https://api.cortensor.app/health",
        status_code=200,
        latency_ms=120.0,
        ok=True,
        metrics={"portal.healthy": 0.0},
    )
    sig = detect_anomalies(db_path)[0]
    t0 = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    draft = draft_incident_note(sig, db_path=db_path, ttl_minutes=30, now_utc=t0)
    assert draft.status == "pending_approval"

    cfg = NightShiftConfig.from_env(root=tmp_path)
    later = t0 + timedelta(minutes=31)
    res = request_incident_publication_approval(
        cfg,
        draft.incident_id,
        db_path=db_path,
        approval_callback=lambda *_: True,
        now_utc=later,
    )
    assert res["ok"] is False
    assert res["status"] == "expired"
    assert res["published"] is False


def test_openminion_handoff_and_approval_gate(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "night_shift.db"
    _seed_baseline(db_path)
    record_snapshot(
        db_path,
        collected_at="2026-12-02T10:15:00+00:00",
        source="dashboard_active_nodes",
        endpoint="https://db-be-mainnet1.cortensor.network/active-nodes-count",
        status_code=200,
        latency_ms=150.0,
        ok=True,
        metrics={"dashboard.active_nodes_5m": 5.0},
    )
    sig = detect_anomalies(db_path)[0]

    with _FakeToolCallOpenAIServer() as srv:
        monkeypatch.setenv("CORTENSOR_API_KEY", "test-key")
        monkeypatch.setenv("NIGHT_SHIFT_PROVIDER", "cortensor-portal")
        monkeypatch.setenv("CORTENSOR_PORTAL_BASE_URL", f"http://127.0.0.1:{srv.port}/v1")
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot-tok")
        monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100123")

        cfg = NightShiftConfig.from_env(root=tmp_path)
        cfg_path = cfg.write_openminion_config(home_root=tmp_path)
        runtime = APIRuntime.from_config_path(str(cfg_path), home_root=tmp_path)
        try:
            coord = build_coordinator_with_handoff(db_path, runtime=runtime)
            assert "delegate_incident_investigation" in coord.tools

            t0 = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
            draft1 = draft_incident_note(sig, db_path=db_path, runtime=runtime, now_utc=t0)
            draft2 = draft_incident_note(sig, db_path=db_path, runtime=runtime, now_utc=t0)

            sent_messages: list[str] = []

            def tg_handler(req: httpx.Request) -> httpx.Response:
                sent_messages.append(json.loads(req.content.decode("utf-8"))["text"])
                return httpx.Response(200, json={"ok": True, "result": {"message_id": 55}})

            # Case 1: Human denies approval -> never sent
            seen_approvals: list[str] = []

            def deny_cb(tool_name: str, args: dict, approval_id: str) -> bool:
                seen_approvals.append(tool_name)
                return False

            with httpx.Client(transport=httpx.MockTransport(tg_handler)) as tg_client:
                denied = request_incident_publication_approval(
                    cfg,
                    draft1.incident_id,
                    db_path=db_path,
                    runtime=runtime,
                    approval_callback=deny_cb,
                    telegram_client=tg_client,
                    now_utc=t0 + timedelta(minutes=1),
                )
            assert denied["published"] is False
            assert denied["status"] == "rejected"
            assert len(sent_messages) == 0
            assert "publish_incident_note" in seen_approvals

            # Case 2: Human approves -> sent to Telegram
            def allow_cb(tool_name: str, args: dict, approval_id: str) -> bool:
                seen_approvals.append(f"allow:{tool_name}")
                return True

            with httpx.Client(transport=httpx.MockTransport(tg_handler)) as tg_client:
                approved = request_incident_publication_approval(
                    cfg,
                    draft2.incident_id,
                    db_path=db_path,
                    runtime=runtime,
                    approval_callback=allow_cb,
                    telegram_client=tg_client,
                    now_utc=t0 + timedelta(minutes=2),
                )
            assert approved["ok"] is True
            assert approved["published"] is True
            assert len(sent_messages) == 1
            by_id = {inc["id"]: inc for inc in list_incidents(db_path)}
            assert by_id[draft2.incident_id]["status"] == "approved_sent"
        finally:
            runtime.close()
