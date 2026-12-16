"""Regression and feature tests for Night Shift P0/P1 upgrades.

Covers:
- Memory recall during fallback-chain morning reports (runtime=None)
- Verifier token/call telemetry extraction from OpenMinion metadata
- SQLite snapshot raw_json pruning (preserving all metrics)
- 7-day window consistency for Portal requests on the status page
- Live tool-enabled /ask operator agent + grounding fallback + rate limiting
- Admin-only Telegram /incidents, /approve, /reject and CLI commands
- Fast Telegram command polling between 15-minute collection intervals
- Optional Takeaway line in morning reports
- deploy/setup-vm.sh morning-card systemd unit coverage
"""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import httpx
from openminion import APIRuntime

from night_shift import cli
from night_shift.agent import (
    answer_operator_question,
    apply_fixed_lines,
    generate_morning_report,
    is_phone_report_format,
    record_memory_summary,
    verify_morning_report_with_subagent,
)
from night_shift.config import NightShiftConfig
from night_shift.endurance import SupervisorConfig, run_supervisor
from night_shift.grounding import verify_report_grounding
from night_shift.incidents import AnomalySignal, draft_incident_note
from night_shift.status_page import collect_status_data
from night_shift.storage import (
    connect_db,
    get_latest_metrics,
    init_db,
    list_incidents,
    prune_old_snapshot_payloads,
    record_snapshot,
)
from night_shift import watch
from night_shift import agent as agent_module
from night_shift.agent import build_night_shift_tools, facts_in_answer, stored_facts
from night_shift.storage import save_incident, save_report
from night_shift.watch import (
    ASK_LIMIT_ALL_CHATS_PER_HOUR,
    _ASK_RATE_TIMESTAMPS,
    _allow_ask_for_chat,
    handle_telegram_command,
    poll_telegram_commands,
)


def _seed_metrics(db_path: Path) -> None:
    init_db(db_path)
    record_snapshot(
        db_path,
        collected_at="2026-12-14T08:45:00+00:00",
        source="explorer_stats",
        endpoint="https://explorer.cortensor.network/api/v2/stats",
        status_code=200,
        latency_ms=110.0,
        ok=True,
        raw_payload={"big": "x" * 1000},
        metrics={
            "explorer.total_blocks": 3340000.0,
            "explorer.transactions_today": 18250.0,
            "explorer.average_block_time_ms": 2150.0,
        },
    )
    record_snapshot(
        db_path,
        collected_at="2026-12-14T08:45:00+00:00",
        source="dashboard_active_nodes",
        endpoint="https://db-be-mainnet1.cortensor.network/active-nodes-count",
        status_code=200,
        latency_ms=90.0,
        ok=True,
        raw_payload={"5": 58},
        metrics={
            "dashboard.active_nodes_5m": 58.0,
            "dashboard.total_nodes_registered": 112.0,
        },
    )


class _ScriptedOpenAIServer:
    """Minimal local OpenAI-compatible HTTP server for agent tool/memory/verifier tests."""

    def __init__(self, responder) -> None:
        self.responder = responder
        self.requests: list[dict] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                parent.requests.append(req)
                msg, finish = parent.responder(req, parent.requests)
                body = {
                    "id": f"chatcmpl-{len(parent.requests)}",
                    "object": "chat.completion",
                    "created": 1700000000,
                    "model": "test-model",
                    "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140},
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

    def __enter__(self) -> "_ScriptedOpenAIServer":
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def test_memory_recall_runs_in_fallback_chain(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "data" / "night_shift.db"
    _seed_metrics(db_path)

    seen_prompts: list[str] = []

    def responder(req: dict, all_reqs: list[dict]):
        messages = req.get("messages", [])
        joined = "\n".join(str(m.get("content", "")) for m in messages)
        seen_prompts.append(joined)
        if "Audit the stored report draft" in joined:
            return {"role": "assistant", "content": "APPROVED: All figures match stored metrics."}, "stop"
        report = (
            "Cortensor Night Shift — 2026-12-14\n"
            "- Chain: 3340000 blocks, 18250 tx today.\n"
            "- Block time: 2.15s avg.\n"
            "- Nodes: 58 active / 112 registered.\n"
            "What changed since yesterday: Baseline day (first recorded run).\n"
            "Incidents: None in the last 24 hours.\n"
            "Takeaway: Block time stays at 2.15s across 58 active nodes."
        )
        return {"role": "assistant", "content": report}, "stop"

    with _ScriptedOpenAIServer(responder) as srv:
        monkeypatch.setenv("CORTENSOR_API_KEY", "test-key")
        monkeypatch.setenv("OPENROUTER_API_KEY", "")
        monkeypatch.setenv("NIGHT_SHIFT_PROVIDER", "cortensor-portal")
        monkeypatch.setenv("CORTENSOR_PORTAL_BASE_URL", f"http://127.0.0.1:{srv.port}/v1")

        cfg = NightShiftConfig.from_env(root=tmp_path)
        cfg_path = cfg.write_openminion_config(home_root=tmp_path)
        seed_rt = APIRuntime.from_config_path(str(cfg_path), home_root=tmp_path)
        try:
            ok = record_memory_summary(
                seed_rt,
                key="fact:morning_report_2026-12-13",
                title="Morning report 2026-12-13",
                content={"date": "2026-12-13", "body": "prev"},
            )
            assert ok is True
        finally:
            seed_rt.close()

        outcome = generate_morning_report(
            cfg,
            db_path=db_path,
            runtime=None,
            use_fallback_chain=True,
            send_telegram=False,
            home_root=tmp_path,
            now_local=datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc),
        )
        assert outcome.memory_hint_read == "Morning report 2026-12-13"
        assert any("Memory continuity hint: Morning report 2026-12-13" in p for p in seen_prompts)
        assert "Takeaway: Block time stays at 2.15s across 58 active nodes." in outcome.body
        assert outcome.template_used_because is None


def test_verifier_extracts_metadata_tokens(monkeypatch) -> None:
    class _FakeVerifier:
        def run(self, prompt: str, *, session_id: str, timeout_seconds: float):
            return SimpleNamespace(
                text="APPROVED: Verified all metrics.",
                run_id="run-ver-1",
                stats={},
                metadata={"total_tokens_used": 1420, "llm_calls_count": 2},
            )

    monkeypatch.setattr("night_shift.agent.build_verifier_agent", lambda **_: _FakeVerifier())
    draft = "Cortensor Night Shift — 2026-12-14\n- Nodes: 58 active / 112 registered."
    metrics = {"dashboard.active_nodes_5m": 58.0, "dashboard.total_nodes_registered": 112.0}
    grounding = verify_report_grounding(draft, metrics)
    out = verify_morning_report_with_subagent(
        draft,
        flat_metrics=metrics,
        baselines_summary={},
        extra_values=[],
        runtime=object(),  # type: ignore[arg-type]
        session_id="morning-2026-12-14",
        grounding=grounding,
    )
    assert out.verdict == "approved"
    assert out.tokens == 1420
    assert out.llm_calls_count == 2


def test_prune_old_snapshot_payloads_keeps_metrics(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    record_snapshot(
        db_path,
        collected_at="2026-12-01T08:00:00+00:00",
        source="explorer_stats",
        endpoint="u1",
        status_code=200,
        latency_ms=100.0,
        ok=True,
        raw_payload={"huge": "A" * 5000},
        metrics={"explorer.total_blocks": 3000000.0},
    )
    record_snapshot(
        db_path,
        collected_at="2026-12-13T08:00:00+00:00",
        source="explorer_stats",
        endpoint="u1",
        status_code=200,
        latency_ms=100.0,
        ok=True,
        raw_payload={"recent": "B" * 5000},
        metrics={"explorer.total_blocks": 3340000.0},
    )

    cleared = prune_old_snapshot_payloads(
        db_path,
        retain_days=7,
        now_utc=datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc),
    )
    assert cleared == 1
    with connect_db(db_path) as conn:
        rows = conn.execute("SELECT collected_at, raw_json FROM snapshots ORDER BY id ASC").fetchall()
    assert rows[0]["raw_json"] is None
    assert rows[1]["raw_json"] is not None
    latest = get_latest_metrics(db_path)
    assert latest["explorer.total_blocks"]["value"] == 3340000.0


def test_status_page_portal_requests_7d_window(tmp_path: Path) -> None:
    db = tmp_path / "night_shift.db"
    init_db(db)
    runs = tmp_path / "runs"
    (runs / "2026-12-03").mkdir(parents=True)
    (runs / "2026-12-03" / "events.jsonl").write_text(
        json.dumps({"event_type": "portal_compare", "portal_ok": False}) + "\n"
        + json.dumps({"event_type": "portal_compare", "portal_ok": False}) + "\n",
        encoding="utf-8",
    )
    for day in range(8, 15):
        d = runs / f"2026-12-{day:02d}"
        d.mkdir(parents=True)
        ev = (
            json.dumps({"event_type": "portal_compare", "portal_ok": True}) + "\n"
            if day == 13
            else json.dumps({"event_type": "collect", "ok": True}) + "\n"
        )
        (d / "events.jsonl").write_text(ev, encoding="utf-8")

    data = collect_status_data(
        db_path=db,
        runs_dir=runs,
        now=datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc),
    )
    assert data["portal_requests_served_this_week"] == 1
    assert data["portal_requests_served_total"] == 3


def test_ask_answers_from_stored_facts_and_enforces_grounding(tmp_path: Path, monkeypatch) -> None:
    from night_shift.agent import build_night_shift_agent, build_night_shift_tools

    db_path = tmp_path / "data" / "night_shift.db"
    _seed_metrics(db_path)

    cfg_local = NightShiftConfig.from_env(root=tmp_path)
    tools = build_night_shift_tools(cfg_local, db_path=db_path)
    tool_map = {getattr(t, "__name__", str(t)): t for t in tools}
    assert {
        "collect_cortensor_signals",
        "query_latest_metrics",
        "query_metric_baseline",
        "query_last_morning_report",
        "query_portal_probe_history",
        "query_recent_incidents",
    } <= set(tool_map)
    latest_payload = json.loads(tool_map["query_latest_metrics"]())
    assert latest_payload["dashboard.active_nodes_5m"]["value"] == 58.0
    assert json.loads(tool_map["query_recent_incidents"]()) == []

    def responder_good(req: dict, all_reqs: list[dict]):
        tool_params = [t["function"]["parameters"].get("properties", {}) for t in req.get("tools") or []]
        if any("satisfied" in props for props in tool_params):
            # OpenMinion's closure judge, asked after the answer.
            call = {"name": "submit_output", "arguments": json.dumps({"satisfied": True, "next_action": "close"})}
            return {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": call}]}, "tool_calls"
        return (
            {
                "role": "assistant",
                "content": "Active nodes now: 58 of 112 registered.\nAverage block time now: 2.15 s.",
            },
            "stop",
        )

    with _ScriptedOpenAIServer(responder_good) as srv:
        monkeypatch.setenv("CORTENSOR_API_KEY", "test-key")
        monkeypatch.setenv("NIGHT_SHIFT_PROVIDER", "cortensor-portal")
        monkeypatch.setenv("CORTENSOR_PORTAL_BASE_URL", f"http://127.0.0.1:{srv.port}/v1")
        cfg = NightShiftConfig.from_env(root=tmp_path)
        cfg_path = cfg.write_openminion_config(home_root=tmp_path)
        rt = APIRuntime.from_config_path(str(cfg_path), home_root=tmp_path)
        try:
            agent = build_night_shift_agent(cfg, runtime=rt, db_path=db_path)
            assert "query_portal_probe_history" in agent.tools
            assert "query_recent_incidents" in agent.tools
            out = answer_operator_question(
                "How many nodes are active?",
                config=cfg,
                db_path=db_path,
                runtime=rt,
                home_root=tmp_path,
            )
        finally:
            rt.close()
        assert out.used_model is True, out.error
        assert out.grounding.ok is True
        assert "58 of 112" in out.answer
        assert out.timeline_excerpt is not None

    def responder_hallucinated(req: dict, all_reqs: list[dict]):
        return {"role": "assistant", "content": "There are 999999 active nodes right now."}, "stop"

    with _ScriptedOpenAIServer(responder_hallucinated) as srv:
        monkeypatch.setenv("CORTENSOR_PORTAL_BASE_URL", f"http://127.0.0.1:{srv.port}/v1")
        cfg = NightShiftConfig.from_env(root=tmp_path)
        cfg_path = cfg.write_openminion_config(home_root=tmp_path)
        rt = APIRuntime.from_config_path(str(cfg_path), home_root=tmp_path)
        try:
            out = answer_operator_question(
                "How many nodes are active?",
                config=cfg,
                db_path=db_path,
                runtime=rt,
                home_root=tmp_path,
            )
        finally:
            rt.close()
        assert out.used_model is False
        assert out.grounding.ok is True
        assert "999999" not in out.answer
        assert "58 of 112" in out.answer


def test_telegram_ask_rate_limit_and_admin_incident_commands(tmp_path: Path, monkeypatch) -> None:
    _ASK_RATE_TIMESTAMPS.clear()
    db_path = tmp_path / "data" / "night_shift.db"
    _seed_metrics(db_path)
    sig = AnomalySignal("portal.healthy", "high", 0.0, 1.0, "Portal unhealthy test")
    draft = draft_incident_note(sig, db_path=db_path, ttl_minutes=60)

    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "admin-99")
    cfg = NightShiftConfig.from_env(root=tmp_path)

    r1 = handle_telegram_command(
        "/ask what is block time?",
        chat_id="user-1",
        config=cfg,
        db_path=db_path,
        now_unix=1700000000,
        max_ask_per_hour=2,
    )
    assert "2.15 s" in r1
    r2 = handle_telegram_command(
        "/ask nodes?",
        chat_id="user-1",
        config=cfg,
        db_path=db_path,
        now_unix=1700000010,
        max_ask_per_hour=2,
    )
    assert "58 of 112" in r2
    r3 = handle_telegram_command(
        "/ask third?",
        chat_id="user-1",
        config=cfg,
        db_path=db_path,
        now_unix=1700000020,
        max_ask_per_hour=2,
    )
    assert "Rate limit reached" in r3

    # Non-admin denied
    denied_inc = handle_telegram_command("/incidents", chat_id="user-1", config=cfg, db_path=db_path)
    assert "restricted" in denied_inc.lower()

    # Admin can list and reject
    listed = handle_telegram_command("/incidents", chat_id="admin-99", config=cfg, db_path=db_path)
    assert draft.incident_id in listed
    rejected = handle_telegram_command(
        f"/reject {draft.incident_id}", chat_id="admin-99", config=cfg, db_path=db_path
    )
    assert "status=rejected" in rejected
    assert list_incidents(db_path)[0]["status"] == "rejected"


def test_fast_telegram_polling_during_collect_interval(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "data" / "night_shift.db"
    init_db(db_path)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot-tok")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    cfg = NightShiftConfig.from_env(root=tmp_path)

    sent_replies: list[tuple[str, str]] = []
    poll_count = {"n": 0}
    sleep_chunks: list[float] = []

    def mock_handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "getUpdates" in url:
            poll_count["n"] += 1
            if poll_count["n"] == 2:
                return httpx.Response(
                    200,
                    json={
                        "ok": True,
                        "result": [
                            {"update_id": 501, "message": {"chat": {"id": 77}, "text": "/ask status?"}}
                        ],
                    },
                )
            return httpx.Response(200, json={"ok": True, "result": []})
        if "sendMessage" in url:
            body = json.loads(req.content.decode("utf-8"))
            sent_replies.append((str(body["chat_id"]), str(body["text"])))
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
        if url.endswith("/api/v2/stats"):
            return httpx.Response(200, json={"total_blocks": "10", "transactions_today": "5", "average_block_time": 2000})
        if url.endswith("/api/v2/blocks"):
            return httpx.Response(200, json={"items": [{"height": 10, "tx_count": 1}]})
        if url.endswith("/active-nodes-count"):
            return httpx.Response(200, json={"5": 19})
        if url.endswith("/active-nodes-stats"):
            return httpx.Response(200, json={"1": 19})
        if url.endswith("/all-node-version-summary"):
            return httpx.Response(200, json={"metadata": {"totalNodes": 36}, "nodes": {}})
        return httpx.Response(200, json={"status": "ok", "maintenance_mode": "off"})

    with httpx.Client(transport=httpx.MockTransport(mock_handler)) as client:
        sup_cfg = SupervisorConfig(
            duration_minutes=0,
            collect_interval_seconds=30.0,
            watch_poll_interval_seconds=10.0,
            max_cycles=2,
            poll_watch_commands=True,
            use_model_for_reports=False,
        )
        run_supervisor(
            cfg,
            sup_cfg=sup_cfg,
            home_root=tmp_path,
            db_path=db_path,
            http_client=client,
            sleep_fn=lambda s: sleep_chunks.append(s),
        )

    # 30s interval was sliced into 3 x 10s fast-poll slices instead of one 30s sleep
    assert sleep_chunks == [10.0, 10.0, 10.0]
    assert len(sent_replies) == 1
    assert sent_replies[0][0] == "77"
    assert "Stored readings" in sent_replies[0][1]


def test_takeaway_line_preserved_by_apply_fixed_lines_and_layout() -> None:
    draft = (
        "Cortensor Night Shift — 2026-12-14\n"
        "- Chain: 3340000 blocks, 18250 tx today.\n"
        "- Block time: 2.15s avg.\n"
        "- Nodes: 58 active / 112 registered.\n"
        "- Portal: probe 2/4 models grounded.\n"
        "What changed since yesterday: stale.\n"
        "Incidents: stale.\n"
        "Takeaway: Active nodes held steady at 58 with 2.15s blocks.\n"
        "Status: https://example.com"
    )
    fixed = apply_fixed_lines(
        draft,
        "- Portal: probe 2/4 models grounded.",
        "What changed since yesterday: Baseline day.",
        "Incidents: None in the last 24 hours.",
    )
    assert "Takeaway: Active nodes held steady at 58 with 2.15s blocks." in fixed
    assert is_phone_report_format(fixed, "2026-12-14") is True


def test_cli_ask_incidents_approve_reject(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "data" / "night_shift.db"
    _seed_metrics(db_path)
    sig = AnomalySignal("portal.healthy", "high", 0.0, 1.0, "Portal unhealthy CLI test")
    draft = draft_incident_note(sig, db_path=db_path, ttl_minutes=60)

    rc_ask = cli.main(["--root", str(tmp_path), "ask", "--no-model", "What", "is", "block", "time?"])
    assert rc_ask == 0
    ask_out = json.loads(capsys.readouterr().out)
    assert ask_out["grounding_ok"] is True
    assert "2.15 s" in ask_out["answer"]

    rc_inc = cli.main(["--root", str(tmp_path), "incidents"])
    assert rc_inc == 0
    inc_out = json.loads(capsys.readouterr().out)
    assert any(i["id"] == draft.incident_id for i in inc_out)

    rc_rej = cli.main(["--root", str(tmp_path), "reject", draft.incident_id])
    assert rc_rej == 0
    rej_out = json.loads(capsys.readouterr().out)
    assert rej_out["status"] == "rejected"


def test_setup_vm_installs_morning_card_timer() -> None:
    script = (Path(__file__).resolve().parents[1] / "deploy" / "setup-vm.sh").read_text(encoding="utf-8")
    assert "night-shift-morning-card.service" in script
    assert "night-shift-morning-card.timer" in script
    assert "enable --now night-shift-morning-card.timer" in script


def test_ask_limit_covers_all_chats_together() -> None:
    _ASK_RATE_TIMESTAMPS.clear()
    for i in range(ASK_LIMIT_ALL_CHATS_PER_HOUR):
        assert _allow_ask_for_chat(f"chat-{i}", now_ts=1000.0)
    assert not _allow_ask_for_chat("one-more-chat", now_ts=1001.0)
    # An hour later the window is empty again and old chats are not kept in memory.
    assert _allow_ask_for_chat("one-more-chat", now_ts=1000.0 + 3601)
    assert list(_ASK_RATE_TIMESTAMPS) == ["one-more-chat"]
    _ASK_RATE_TIMESTAMPS.clear()


def test_failing_command_is_answered_once_and_the_offset_moves_on(tmp_path: Path, monkeypatch) -> None:
    cfg = replace(NightShiftConfig.from_env(root=tmp_path), telegram_bot_token="1:test")
    sent: list[str] = []
    updates = [
        {"update_id": 41, "message": {"chat": {"id": 7}, "text": "/ask boom"}},
        {"update_id": 42, "message": {"chat": {"id": 7}, "text": "/status"}},
    ]

    def handle(text: str, **_kw) -> str:
        if text.startswith("/ask"):
            raise RuntimeError("provider exploded")
        return "status ok"

    monkeypatch.setattr(watch, "fetch_telegram_updates", lambda **_kw: updates)
    monkeypatch.setattr(watch, "handle_telegram_command", handle)
    monkeypatch.setattr(watch, "send_telegram_message", lambda text, **_kw: sent.append(text))
    out = poll_telegram_commands(cfg, db_path=tmp_path / "ns.db", last_update_offset=41)
    assert out == {"commands_handled": 2, "next_update_offset": 43}
    assert len(sent) == 2 and "failed on my side" in sent[0] and sent[1] == "status ok"


def test_report_tool_leaves_out_the_delivery_chat(tmp_path: Path) -> None:
    cfg = NightShiftConfig.from_env(root=tmp_path)
    db = tmp_path / "ns.db"
    init_db(db)
    save_report(
        db,
        created_at="2026-12-15T05:00:00+00:00",
        report_date="2026-12-15",
        body="Cortensor Night Shift",
        grounding_ok=True,
        grounding_details={"ok": True},
        delivered=True,
        delivery_target="-100123456",
    )
    tool = next(
        t for t in build_night_shift_tools(cfg, db_path=db)
        if "last_morning_report" in str(getattr(t, "name", getattr(t, "__name__", "")))
    )
    raw = (getattr(tool, "func", None) or getattr(tool, "fn", None) or tool)()
    assert "-100123456" not in str(raw) and "Cortensor Night Shift" in str(raw)


def test_public_facts_keep_unapproved_incident_text_behind_the_approval_gate(tmp_path: Path) -> None:
    db = tmp_path / "ns.db"
    _seed_metrics(db)
    for incident_id, status, summary in (
        ("inc-1", "pending_approval", "unreviewed draft text"),
        ("inc-2", "rejected", "rejected draft text"),
        ("inc-3", "approved_sent", "Active nodes fell to 12"),
    ):
        save_incident(
            db,
            incident_id=incident_id,
            created_at="2026-12-15T05:00:00+00:00",
            expires_at="2026-12-15T06:00:00+00:00",
            metric_name="dashboard.active_nodes_5m",
            severity="high",
            observed_value=12.0,
            baseline_value=19.0,
            summary=summary,
            draft_note=summary,
            status=status,
        )
    facts = stored_facts(NightShiftConfig.from_env(root=tmp_path), db_path=db)
    assert "(3 since the start); waiting for approval: 1." in facts["incidents"]
    assert facts["incident-note-1"] == "Published incident note: Active nodes fell to 12"
    assert "draft text" not in "\n".join(facts.values())


def test_an_answer_is_made_of_stored_facts_only() -> None:
    nodes = "Active nodes now: 19 of 36 registered; over the last 96 readings the mean was 18.93."
    probe = "Last daily Portal probe, 2026-12-15: 2 of 4 models answered. Answered: gemma4 (48.9 s), oss-20b (21.3 s)."
    qwen = "Portal model qwen answered on 0 of the last 7 probe days; failures: timeout."
    oss = "Portal model oss-20b answered on 6 of the last 7 probe days; failures: empty answer."
    incidents = "Network incidents recorded in the last 7 days: 0 (0 since the start); waiting for approval: 0."
    facts = {
        "active-nodes": nodes,
        "portal-probe-latest": probe,
        "model-qwen-this-week": qwen,
        "model-oss-20b-this-week": oss,
        "incidents": incidents,
    }
    assert facts_in_answer("[portal-probe-latest], active-nodes", facts) == [probe, nodes]
    # Real replies from the VM on 16 Dec. The second sentence of the first one was wrong (2 of 4 had answered) and the
    # second one gave oss-20b the wrong failure: what goes out is the stored record, not the sentence.
    reply = "19 nodes are active.\n4 Portal models answered the last daily probe."
    assert facts_in_answer(reply, facts) == [nodes, probe]
    assert facts_in_answer("qwen failed due to timeouts. oss-20b also had timeouts.", facts) == [qwen, oss]
    assert facts_in_answer("No incidents were recorded in the last 7 days.", facts) == [incidents]
    assert facts_in_answer("Hello there!", facts) == []


def test_ask_gives_the_model_no_tools_and_retries_an_openminion_non_answer_once(tmp_path: Path, monkeypatch) -> None:
    db = tmp_path / "ns.db"
    _seed_metrics(db)
    clarify = "I could not safely update the task conditions. Please restate the current task and its required conditions."
    replies = [clarify, "Active nodes now: 58 of 112 registered."]
    seen: list[tuple[str, int]] = []

    def build(_config, *, session_id: str, tools: list, **_kw):
        seen.append((session_id, len(tools)))
        return SimpleNamespace(run=lambda *_a, **_k: SimpleNamespace(text=replies.pop(0), run_id="r", stats=None))

    monkeypatch.setattr(agent_module, "build_night_shift_agent", build)
    monkeypatch.setattr(agent_module, "capture_and_store_session_timeline", lambda *_a, **_k: None)
    cfg = NightShiftConfig.from_env(root=tmp_path)
    out = answer_operator_question("How many nodes?", config=cfg, db_path=db, runtime=object(), home_root=tmp_path)
    assert out.used_model and out.answer == "Active nodes now: 58 of 112 registered."
    assert len(seen) == 2 and seen[0][0] != seen[1][0] and {n for _s, n in seen} == {0}

    # Two non-answers in a row: the stored summary goes out, with the reason kept.
    replies.extend([clarify, clarify])
    out = answer_operator_question("How many nodes?", config=cfg, db_path=db, runtime=object(), home_root=tmp_path)
    assert not out.used_model and "58 of 112" in out.answer
    assert out.error and out.error.startswith("openminion_non_answer")


def test_openminion_backup_copies_keep_the_newest_of_every_schema(tmp_path) -> None:
    from night_shift.endurance import prune_openminion_snapshots

    backups = tmp_path / ".openminion" / "policy" / "policy.db.bak"
    backups.mkdir(parents=True)
    old_schema = "20261203T063736273707Z-0-none.sqlite"
    current = [f"202612{day:02d}T090000000000Z-0-0002_blockchain_confirmations.sqlite" for day in range(4, 12)]
    for name in [old_schema, *current]:
        (backups / name).write_bytes(b"db")
    (backups / f"{current[0]}-shm").write_bytes(b"x")
    (backups.parent / "policy.db").write_bytes(b"live")

    assert prune_openminion_snapshots(tmp_path) == 5
    assert sorted(p.name for p in backups.iterdir()) == sorted([old_schema, *current[-3:]])
    assert (backups.parent / "policy.db").read_bytes() == b"live"
    assert prune_openminion_snapshots(tmp_path) == 0
