"""Tests for OpenMinion agent core, grounding check, memory, and Telegram delivery."""

from __future__ import annotations

import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from openminion import APIRuntime

import night_shift.agent as agent_mod

from night_shift.agent import (
    build_night_shift_agent,
    build_night_shift_tools,
    generate_morning_report,
    register_openminion_collection_task,
)
from night_shift.collectors import run_all_collectors
from night_shift.config import NightShiftConfig
from night_shift.grounding import verify_report_grounding
from night_shift.storage import get_last_report, init_db
from night_shift.telegram import send_telegram_message


FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

URL_TO_FIXTURE = {
    "https://explorer.cortensor.network/api/v2/stats": "explorer_stats.json",
    "https://explorer.cortensor.network/api/v2/blocks": "explorer_blocks.json",
    "https://db-be-mainnet1.cortensor.network/active-nodes-count": "dashboard_active_nodes_count.json",
    "https://db-be-mainnet1.cortensor.network/active-nodes-stats": "dashboard_active_nodes_stats.json",
    "https://db-be-mainnet1.cortensor.network/all-node-version-summary": "dashboard_node_versions.json",
    "https://api.cortensor.app/health": "portal_health.json",
}


def _fixture_client() -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        fname = URL_TO_FIXTURE.get(str(request.url))
        if not fname:
            return httpx.Response(404, json={"error": "not found"})
        env = json.loads((FIXTURES_DIR / fname).read_text(encoding="utf-8"))
        return httpx.Response(env["status_code"], json=env["body"])

    return httpx.Client(transport=httpx.MockTransport(handler))


class _FakeOpenAIServer:
    def __init__(self, handler_fn) -> None:
        self.handler_fn = handler_fn
        self.requests: list[dict] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8")
                req_json = json.loads(raw)
                parent.requests.append(req_json)
                text = parent.handler_fn(req_json)
                body = {
                    "id": "chatcmpl-test",
                    "object": "chat.completion",
                    "created": 1700000000,
                    "model": "test-model",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": text},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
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

    def __enter__(self) -> "_FakeOpenAIServer":
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def test_grounding_accepts_metrics_and_rejects_invented_numbers() -> None:
    metrics = {
        "explorer.total_blocks": 3119512.0,
        "explorer.average_block_time_ms": 5936.0,
        "dashboard.active_nodes_5m": 19.0,
        "portal.tracked_sessions": 11.0,
    }
    good = (
        "Cortensor Night Shift 2026-12-02 09:00:\n"
        "- Total blocks reached 3,119,512 with 5.94s average block time.\n"
        "- Active nodes: 19 online, 11 Portal router sessions tracked."
    )
    res_good = verify_report_grounding(good, metrics)
    assert res_good.ok is True
    assert res_good.ungrounded_numbers == []

    bad = (
        "Cortensor Night Shift 2026-12-02 09:00:\n"
        "- Active nodes: 19 online, uptime 99.9% and 42 pending incidents."
    )
    res_bad = verify_report_grounding(bad, metrics)
    assert res_bad.ok is False
    assert "99.9%" in res_bad.ungrounded_numbers
    assert "42" in res_bad.ungrounded_numbers


def test_telegram_sender_states() -> None:
    skipped = send_telegram_message("hello", bot_token="", chat_id="")
    assert skipped.ok is False
    assert skipped.status == "skipped_unconfigured"

    def ok_handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/botabc/sendMessage"
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})

    with httpx.Client(transport=httpx.MockTransport(ok_handler)) as c:
        sent = send_telegram_message("hello", bot_token="abc", chat_id="123", client=c)
    assert sent.ok is True
    assert sent.status == "sent"
    assert sent.message_id == 77

    def err_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="bad gateway")

    with httpx.Client(transport=httpx.MockTransport(err_handler)) as c:
        failed = send_telegram_message("hello", bot_token="abc", chat_id="123", client=c)
    assert failed.ok is False
    assert failed.status == "http_error"
    assert failed.status_code == 502


def test_openminion_agent_tools_and_morning_report(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    config = NightShiftConfig.from_env(root=tmp_path)
    with _fixture_client() as fc:
        run_all_collectors(config, db_path=db_path, client=fc)

    # Verify @tool wrappers execute directly and return recorded data
    with _fixture_client() as fc:
        tools = build_night_shift_tools(config, db_path=db_path, http_client=fc)
        by_name = {t.tool_decl.name: t for t in tools}
        latest_json = json.loads(by_name["query_latest_metrics"]())
        assert latest_json["dashboard.active_nodes_5m"]["value"] == 19.0
        baseline_json = json.loads(
            by_name["query_metric_baseline"](metric_name="dashboard.active_nodes_5m")
        )
        assert baseline_json["mean"] == 19.0

    grounded_reply = (
        "Cortensor Night Shift (2026-12-03 09:00):\n"
        "- Explorer blocks: 3119512 total, 37566 transactions today.\n"
        "- Average block time: 5.94s across latest window.\n"
        "- Active nodes: 19 online of 36 registered.\n"
        "- Portal gateway: healthy with 11 tracked sessions."
    )
    ungrounded_reply = (
        "Cortensor Night Shift (2026-12-03 09:00):\n"
        "- Active nodes: 19 online, throughput jumped 888%."
    )

    def route_llm(req_json: dict) -> str:
        joined = "\n".join(str(m.get("content", "")) for m in req_json.get("messages", []))
        if "dated 2026-12-03 09:00" in joined:
            return grounded_reply
        if "dated 2026-12-04 09:00" in joined or "ungrounded numbers" in joined:
            return ungrounded_reply
        return "ok"

    with _FakeOpenAIServer(route_llm) as srv:
        monkeypatch.setenv("CORTENSOR_API_KEY", "test-key")
        monkeypatch.setenv("NIGHT_SHIFT_PROVIDER", "cortensor-portal")
        monkeypatch.setenv("CORTENSOR_PORTAL_BASE_URL", f"http://127.0.0.1:{srv.port}/v1")
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot-tok")
        monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100123")

        cfg = NightShiftConfig.from_env(root=tmp_path)
        cfg_path = cfg.write_openminion_config(home_root=tmp_path)
        runtime = APIRuntime.from_config_path(str(cfg_path), home_root=tmp_path)
        try:
            agent = build_night_shift_agent(cfg, runtime=runtime, db_path=db_path)
            assert "collect_cortensor_signals" in agent.tools
            sched_info = register_openminion_collection_task(runtime)
            assert sched_info["task_id"] == "night-shift-collect-15m"

            sent_payloads: list[dict] = []

            def tg_handler(req: httpx.Request) -> httpx.Response:
                sent_payloads.append(json.loads(req.content.decode("utf-8")))
                return httpx.Response(200, json={"ok": True, "result": {"message_id": 91}})

            with httpx.Client(transport=httpx.MockTransport(tg_handler)) as tg_client:
                outcome = generate_morning_report(
                    cfg,
                    db_path=db_path,
                    runtime=runtime,
                    telegram_client=tg_client,
                    now_local=datetime(2026, 12, 3, 9, 0, tzinfo=ZoneInfo("UTC")),
                )
            assert outcome.used_model is True
            assert outcome.grounding.ok is True
            assert outcome.delivery is not None and outcome.delivery.ok is True
            assert len(sent_payloads) == 1
            assert get_last_report(db_path)["delivered"] == 1

            # Second run returns hallucinated 888% twice -> the model text never reaches Telegram;
            # the deterministic report built from the stored numbers is sent instead.
            with httpx.Client(transport=httpx.MockTransport(tg_handler)) as tg_client:
                bad_outcome = generate_morning_report(
                    cfg,
                    db_path=db_path,
                    runtime=runtime,
                    telegram_client=tg_client,
                    now_local=datetime(2026, 12, 4, 9, 0, tzinfo=ZoneInfo("UTC")),
                )
            assert bad_outcome.grounding.ok is True
            assert "888" not in bad_outcome.body
            assert bad_outcome.body.startswith("Cortensor Night Shift — 2026-12-04")
            assert len(sent_payloads) == 2
            assert "888" not in sent_payloads[1]["text"]
            details = json.loads(get_last_report(db_path)["grounding_details"])
            assert details["template_used_because"].startswith("ungrounded numbers")

            # Third run: the verifier blocks the model draft. The draft is replaced by the
            # deterministic report, which is still sent instead of leaving the channel empty.
            def blocking_verifier(draft_text, **_kwargs):
                return agent_mod.VerifierOutcome(
                    ran=True,
                    verdict="blocked",
                    reason="5.94s does not match the stored block time",
                    corrected=False,
                    original_body=draft_text,
                    final_body=draft_text,
                )

            monkeypatch.setattr(agent_mod, "verify_morning_report_with_subagent", blocking_verifier)
            with httpx.Client(transport=httpx.MockTransport(tg_handler)) as tg_client:
                blocked_outcome = generate_morning_report(
                    cfg,
                    db_path=db_path,
                    runtime=runtime,
                    telegram_client=tg_client,
                    now_local=datetime(2026, 12, 3, 9, 0, tzinfo=ZoneInfo("UTC")),
                )
            assert blocked_outcome.verifier is not None
            assert blocked_outcome.verifier.verdict == "blocked"
            assert blocked_outcome.body.startswith("Cortensor Night Shift — 2026-12-03")
            assert blocked_outcome.delivery is not None and blocked_outcome.delivery.ok is True
            assert len(sent_payloads) == 3
            details = json.loads(get_last_report(db_path)["grounding_details"])
            assert details["template_used_because"] == "verifier verdict blocked"
        finally:
            runtime.close()
