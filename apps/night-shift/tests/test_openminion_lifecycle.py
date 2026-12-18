"""Tests for OpenMinion session timelines, durable approvals, memctl consolidation, and kill-switch audit."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import httpx
from openminion import APIRuntime

from night_shift.agent import generate_morning_report
from night_shift.config import NightShiftConfig
from night_shift.endurance import (
    SupervisorConfig,
    run_supervisor,
)
from night_shift.incidents import (
    AnomalySignal,
    draft_incident_note,
    request_incident_publication_approval,
)
from night_shift.openminion_ops import (
    capture_and_store_session_timeline,
    extract_timeline_excerpt,
    fetch_session_timeline,
    list_durable_approvals,
    read_kill_switch_audit_records,
    run_daily_memory_consolidation,
)
from night_shift.status_page import write_status_page
from night_shift.storage import (
    init_db,
    list_memory_consolidations,
    list_session_timelines,
    record_snapshot,
)


class _FakeToolCallOpenAIServer:
    """Minimal OpenAI-compatible mock server supporting tool_calls for lifecycle tests."""

    def __init__(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                messages = req.get("messages", [])
                joined = "\n".join(str(m.get("content", "")) for m in messages)
                has_tool = any(m.get("role") == "tool" for m in messages)

                if "Call publish_incident_note" in joined and not has_tool:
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
                elif "Summarise this stored snapshot" in joined:
                    msg = {
                        "role": "assistant",
                        "content": (
                            "2026-12-03\n"
                            "Active nodes: 19\n"
                            "Portal healthy: 1.0\n"
                            "What changed since yesterday: no change.\n"
                            "Incidents: No incidents."
                        ),
                    }
                    finish = "stop"
                else:
                    msg = {"role": "assistant", "content": "APPROVED: Numbers verified."}
                    finish = "stop"

                encoded = json.dumps(
                    {
                        "id": "chatcmpl-lifecycle",
                        "object": "chat.completion",
                        "created": 1764748800,
                        "model": "test-model",
                        "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
                        "usage": {"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
                    }
                ).encode("utf-8")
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


def test_recorded_timeline_fixture_and_status_page(tmp_path: Path) -> None:
    sample_path = FIXTURES_DIR / "session_timeline_sample.json"
    assert sample_path.is_file()
    recorded = json.loads(sample_path.read_text(encoding="utf-8"))
    assert recorded["ok"] is True
    assert recorded["session_id"] == "morning-2026-12-03"
    assert len(recorded["entries"]) >= 5

    db_path = tmp_path / "night_shift.db"
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    init_db(db_path)
    cfg = NightShiftConfig.from_env(root=tmp_path)

    # Verify CLI JSON parser handles leading OpenMinion INFO lines cleanly.
    stdout_with_info = (
        "2026-12-03 07:14:25 INFO openminion.cli: timeline ready\n"
        + json.dumps(recorded)
    )
    parsed = fetch_session_timeline(
        cfg,
        session_id="morning-2026-12-03",
        home_root=tmp_path,
        runner=lambda *a, **kw: SimpleNamespace(
            returncode=0, stdout=stdout_with_info, stderr=""
        ),
    )
    excerpt = extract_timeline_excerpt(
        parsed,
        session_id="morning-2026-12-03",
        workflow="morning_report",
        reference_id="2026-12-03",
    )
    assert excerpt["turn_closure"] == "run.completed"
    assert any(tc["event_type"] == "policy_confirmation_prompt" for tc in excerpt["tool_calls"])
    assert any(out["event_type"] == "turn.outcome" for out in excerpt["outcomes"])

    stored = capture_and_store_session_timeline(
        cfg,
        db_path=db_path,
        session_id="morning-2026-12-03",
        workflow="morning_report",
        home_root=tmp_path,
        reference_id="2026-12-03",
        runner=lambda *a, **kw: SimpleNamespace(
            returncode=0, stdout=stdout_with_info, stderr=""
        ),
    )
    assert stored["session_id"] == "morning-2026-12-03"
    rows = list_session_timelines(db_path, workflow="morning_report")
    assert len(rows) == 1
    assert rows[0]["turn_closure"] == "run.completed"

    out_dir = tmp_path / "status_out"
    status_data = write_status_page(db_path=db_path, runs_dir=runs_dir, out_dir=out_dir)
    assert status_data["last_night_timeline"]["session_id"] == "morning-2026-12-03"
    html_out = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "What the agent did last night" in html_out
    assert "morning-2026-12-03" in html_out
    assert "run.completed" in html_out


def test_morning_report_and_incident_capture_session_timeline(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    record_snapshot(
        db_path,
        collected_at="2026-12-03T06:00:00+00:00",
        source="dashboard_active_nodes",
        endpoint="https://db-be-mainnet1.cortensor.network/active-nodes-count",
        status_code=200,
        latency_ms=110.0,
        ok=True,
        metrics={"dashboard.active_nodes_5m": 19.0, "portal.healthy": 1.0},
    )

    with _FakeToolCallOpenAIServer() as srv:
        monkeypatch.setenv("CORTENSOR_API_KEY", "test-key")
        monkeypatch.setenv("NIGHT_SHIFT_PROVIDER", "cortensor-portal")
        monkeypatch.setenv("CORTENSOR_PORTAL_BASE_URL", f"http://127.0.0.1:{srv.port}/v1")
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot-tok")
        monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100123")
        cfg = NightShiftConfig.from_env(root=tmp_path)
        cfg_path = cfg.write_openminion_config(home_root=tmp_path)
        rt = APIRuntime.from_config_path(str(cfg_path), home_root=tmp_path)
        try:
            rep = generate_morning_report(
                cfg,
                db_path=db_path,
                runtime=rt,
                send_telegram=False,
                home_root=tmp_path,
                now_local=datetime(2026, 12, 3, 9, 5, tzinfo=timezone.utc),
            )
            assert rep.timeline_excerpt is not None
            assert rep.timeline_excerpt["session_id"] == "morning-2026-12-03"

            sig = AnomalySignal(
                metric_name="dashboard.active_nodes_5m",
                severity="high",
                observed_value=5.0,
                baseline_value=19.0,
                summary="Active nodes dropped sharply.",
            )
            draft = draft_incident_note(
                sig,
                db_path=db_path,
                runtime=rt,
                config=cfg,
                home_root=tmp_path,
            )
            with httpx.Client(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json={"ok": True, "result": {"message_id": 9}})
                )
            ) as tg_client:
                res = request_incident_publication_approval(
                    cfg,
                    draft.incident_id,
                    db_path=db_path,
                    runtime=rt,
                    approval_callback=lambda *_: True,
                    telegram_client=tg_client,
                    home_root=tmp_path,
                )
            assert res["published"] is True
        finally:
            rt.close()

    workflows = {row["workflow"] for row in list_session_timelines(db_path, limit=10)}
    assert {"morning_report", "incident_investigation", "incident_approval"} <= workflows


def test_durable_approval_and_kill_switch_audit_survive_restart(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "night_shift.db"
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    init_db(db_path)

    with _FakeToolCallOpenAIServer() as srv:
        monkeypatch.setenv("CORTENSOR_API_KEY", "test-key")
        monkeypatch.setenv("NIGHT_SHIFT_PROVIDER", "cortensor-portal")
        monkeypatch.setenv("CORTENSOR_PORTAL_BASE_URL", f"http://127.0.0.1:{srv.port}/v1")
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot-tok")
        monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100123")
        cfg = NightShiftConfig.from_env(root=tmp_path)
        cfg_path = cfg.write_openminion_config(home_root=tmp_path)

        sig = AnomalySignal(
            metric_name="dashboard.active_nodes_5m",
            severity="high",
            observed_value=5.0,
            baseline_value=19.0,
            summary="Pending approval restart survival test.",
        )
        now = datetime.now(timezone.utc)
        rt1 = APIRuntime.from_config_path(str(cfg_path), home_root=tmp_path)
        try:
            draft = draft_incident_note(
                sig,
                db_path=db_path,
                runtime=rt1,
                config=cfg,
                home_root=tmp_path,
                ttl_minutes=60,
                now_utc=now,
            )
            before = list_durable_approvals(
                cfg,
                home_root=tmp_path,
                session_id=f"approve-{draft.incident_id}",
                runtime=rt1,
            )
            assert before["pending_count"] == 1
            rt1.runtime_manager.kill_switch(grace_s=0.1)
        finally:
            rt1.close()

        # Simulate fresh process boot after forced kill_switch
        rt2 = APIRuntime.from_config_path(str(cfg_path), home_root=tmp_path)
        try:
            after = list_durable_approvals(
                cfg,
                home_root=tmp_path,
                session_id=f"approve-{draft.incident_id}",
                runtime=rt2,
            )
            assert after["pending_count"] == 1
            assert after["pending"][0]["approval_id"] == draft.incident_id

            audits = read_kill_switch_audit_records(runtime=rt2)
            assert len(audits) >= 1
            assert audits[-1]["policy_ref"] == "kill_switch"
            assert audits[-1]["kind"] == "intervention_issued"

            status_out = tmp_path / "status_pending"
            pending_page = write_status_page(
                db_path=db_path, runs_dir=runs_dir, out_dir=status_out
            )
            assert len(pending_page["approvals_history"]["pending"]) == 1
            assert len(pending_page["approvals_history"]["openminion_pending"]) == 1

            with httpx.Client(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})
                )
            ) as tg_client:
                decided = request_incident_publication_approval(
                    cfg,
                    draft.incident_id,
                    db_path=db_path,
                    runtime=rt2,
                    approval_callback=lambda *_: True,
                    telegram_client=tg_client,
                    home_root=tmp_path,
                )
            assert decided["published"] is True

            final_dur = list_durable_approvals(
                cfg,
                home_root=tmp_path,
                session_id=f"approve-{draft.incident_id}",
                runtime=rt2,
            )
            assert final_dur["pending_count"] == 0
            event_types = [e["event_type"] for e in final_dur["events"]]
            assert "approval.requested" in event_types
            assert "approval.resolved" in event_types
        finally:
            rt2.close()

    status_out2 = tmp_path / "status_decided"
    decided_page = write_status_page(
        db_path=db_path, runs_dir=runs_dir, out_dir=status_out2
    )
    assert len(decided_page["approvals_history"]["decided"]) == 1
    html_text = (status_out2 / "index.html").read_text(encoding="utf-8")
    assert "Approval History (Pending &amp; Decided)" in html_text
    assert draft.incident_id in html_text


def test_daily_memory_consolidation_and_supervisor_summary(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("NIGHT_SHIFT_DB_PATH", str(tmp_path / "night_shift.db"))
    monkeypatch.setenv("NIGHT_SHIFT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    cfg = NightShiftConfig.from_env(root=tmp_path).with_provider("ollama")
    init_db(cfg.db_path)

    # Initialize .openminion/memory store so memctl stats --json reads real SQLite DB
    cfg_path = cfg.write_openminion_config(home_root=tmp_path)
    rt = APIRuntime.from_config_path(str(cfg_path), home_root=tmp_path)
    rt.close()

    mem_res = run_daily_memory_consolidation(
        cfg,
        home_root=tmp_path,
        db_path=cfg.db_path,
        session_id="morning-2026-12-03",
    )
    assert mem_res["memory_bytes_before"] > 0
    assert mem_res["memory_bytes_after"] > 0
    assert mem_res["reason_code"] in {
        "OK",
        "NO_RECENT_ROLLOUT",
        "IDLE_GATE_NOT_MET",
        "ALREADY_CONSOLIDATED",
    }
    stored = list_memory_consolidations(cfg.db_path)
    assert len(stored) == 1
    assert stored[0]["memory_bytes_before"] == mem_res["memory_bytes_before"]

    # Verify supervisor runs one daily memory consolidation cycle right after morning report.
    monkeypatch.setattr(
        "night_shift.endurance.run_openminion_doctor",
        lambda *a, **kw: {"ok": True, "counts": {"ok": 23, "warn": 3, "fail": 2}},
    )
    sup_cfg = SupervisorConfig(
        duration_minutes=0.0,
        collect_interval_seconds=0.0,
        diag_interval_seconds=0.0,
        max_cycles=1,
        morning_hour_local=0,
        use_model_for_reports=False,
        consolidate_memory_daily=True,
    )
    with _fixture_client() as client:
        summary = run_supervisor(
            cfg,
            sup_cfg=sup_cfg,
            home_root=tmp_path,
            db_path=cfg.db_path,
            http_client=client,
            sleep_fn=lambda _: None,
        )
    assert summary["event_counts"].get("report", 0) == 1
    assert summary["event_counts"].get("memory_consolidate", 0) == 1
    assert len(summary["memory_consolidations"]) == 1
    mc_summary = summary["memory_consolidations"][0]
    assert mc_summary["memory_bytes_before"] > 0
    assert mc_summary["memory_bytes_after"] > 0


def test_failing_memory_maintenance_does_not_restart_the_loop(tmp_path: Path, monkeypatch) -> None:
    """A missing memctl (or any maintenance failure) is logged, not raised out of the cycle."""
    monkeypatch.setenv("NIGHT_SHIFT_DB_PATH", str(tmp_path / "night_shift.db"))
    monkeypatch.setenv("NIGHT_SHIFT_RUNS_DIR", str(tmp_path / "runs"))
    cfg = NightShiftConfig.from_env(root=tmp_path).with_provider("ollama")
    init_db(cfg.db_path)

    def boom(*_a, **_kw):
        raise FileNotFoundError(2, "No such file or directory", "memctl")

    monkeypatch.setattr("night_shift.endurance.run_daily_memory_consolidation", boom)
    monkeypatch.setattr(
        "night_shift.endurance.run_openminion_doctor",
        lambda *a, **kw: {"ok": True, "counts": {"ok": 23, "warn": 3, "fail": 0}},
    )
    sup_cfg = SupervisorConfig(
        duration_minutes=0.0,
        collect_interval_seconds=0.0,
        diag_interval_seconds=0.0,
        max_cycles=1,
        morning_hour_local=0,
        use_model_for_reports=False,
        consolidate_memory_daily=True,
    )
    with _fixture_client() as client:
        summary = run_supervisor(
            cfg,
            sup_cfg=sup_cfg,
            home_root=tmp_path,
            db_path=cfg.db_path,
            http_client=client,
            sleep_fn=lambda _: None,
        )
    assert summary["event_counts"].get("report", 0) == 1
    assert summary["event_counts"].get("restart", 0) == 0
    assert summary["event_counts"].get("memory_consolidate", 0) == 1
    events = [
        json.loads(line)
        for f in (tmp_path / "runs").rglob("events.jsonl")
        for line in f.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    mem = [e for e in events if e["event_type"] == "memory_consolidate"][0]
    assert mem["ok"] is False
    assert mem["reason_code"].startswith("FileNotFoundError")


def test_timeline_cli_command_is_a_flat_list_of_strings(tmp_path) -> None:
    """11 Dec 2026, VM: `night-shift timeline` failed with "expected str ... not list".

    The executable resolver returns a command prefix; it was nested as one element.
    """
    cfg = NightShiftConfig.from_env(root=tmp_path)
    seen: list[list] = []

    def runner(cmd, **kw):
        seen.append(cmd)
        return SimpleNamespace(returncode=0, stdout=json.dumps({"ok": True, "entries": []}), stderr="")

    fetch_session_timeline(cfg, session_id="morning-2026-12-11", home_root=tmp_path, runner=runner)
    assert seen and all(isinstance(part, str) for part in seen[0]), seen
    assert seen[0][-1] == "morning-2026-12-11"
