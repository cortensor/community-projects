"""Deep reliability tests: collectors, grounding, anomalies, approvals, supervisor, verifier, fallback."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
from zoneinfo import ZoneInfo

import httpx
import pytest
from openminion import APIRuntime

from night_shift.agent import (
    compute_yesterday_deltas,
    format_grounded_fallback_report,
    generate_morning_report,
    run_portal_side_by_side_comparison,
    verify_morning_report_with_subagent,
)
from night_shift.collectors import (
    parse_dashboard_active_nodes,
    parse_dashboard_active_nodes_stats,
    parse_dashboard_node_versions,
    parse_explorer_blocks,
    parse_explorer_stats,
    parse_portal_health,
    run_all_collectors,
)
from night_shift.config import NightShiftConfig
from night_shift.endurance import (
    JsonlRunLogger,
    SupervisorConfig,
    compute_backoff_seconds,
    load_supervisor_state,
    prune_runs_dir,
    replay_run_logs,
    run_supervisor,
    save_supervisor_state,
    write_heartbeat,
)
from night_shift.grounding import verify_report_grounding
from night_shift.incidents import (
    AnomalySignal,
    detect_anomalies,
    draft_incident_note,
    request_incident_publication_approval,
)
from night_shift.storage import get_metrics_as_of, init_db, record_snapshot
from night_shift.telegram import split_telegram_message


class _MultiRouteFakeLLM:
    def __init__(self, handler_fn) -> None:
        self.handler_fn = handler_fn
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                req_json = json.loads(self.rfile.read(length).decode("utf-8"))
                status, payload = parent.handler_fn(self.path, req_json)
                encoded = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format: str, *args: object) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> "_MultiRouteFakeLLM":
        self.thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.mark.parametrize(
    ("parser", "bad_payload"),
    [
        (parse_explorer_stats, []),
        (parse_explorer_stats, {}),
        (parse_explorer_blocks, {}),
        (parse_explorer_blocks, {"items": []}),
        (parse_explorer_blocks, {"items": [{"transactions_count": 1}]}),
        (parse_dashboard_active_nodes, "not_dict"),
        (parse_dashboard_active_nodes, {"5": None}),
        (parse_dashboard_active_nodes_stats, {}),
        (parse_dashboard_active_nodes_stats, {"bad_ts": "nan"}),
        (parse_dashboard_node_versions, []),
        (parse_dashboard_node_versions, "bad"),
        (parse_portal_health, []),
        (parse_portal_health, {"maintenance_mode": "off"}),
    ],
)
def test_collector_parsers_reject_schema_drift(parser, bad_payload) -> None:
    with pytest.raises((ValueError, TypeError)):
        parser(bad_payload)


@pytest.mark.parametrize("status_code", [404, 429, 500, 502, 503])
def test_collectors_record_http_failures_cleanly(tmp_path: Path, status_code: int) -> None:
    cfg = NightShiftConfig.from_env(root=tmp_path)
    init_db(tmp_path / "night_shift.db")

    def err_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"error": "upstream down"})

    with httpx.Client(transport=httpx.MockTransport(err_handler)) as c:
        res = run_all_collectors(cfg, db_path=tmp_path / "night_shift.db", client=c)
    assert len(res) == 6
    assert all(not r.ok and r.status_code == status_code for r in res)


@pytest.mark.parametrize(
    ("text", "metrics", "expected_ok"),
    [
        ("2026-12-03 09:00: blocks 3119512", {"explorer.total_blocks": 3119512.0}, True),
        ("Cadence 5.94s avg", {"explorer.average_block_time_ms": 5940.0}, True),
        ("Active nodes 19 -> +2 delta", {"dashboard.active_nodes_5m": 19.0}, False),
        ("Portal 1.0 healthy", {"portal.healthy": 1.0}, True),
        ("Zero online 0 nodes", {"dashboard.active_nodes_5m": 0.0}, True),
        ("Invented 777 tasks", {"dashboard.active_nodes_5m": 19.0}, False),
        ("NaN tolerance", {"dashboard.active_nodes_5m": 19.0, "bad": math.nan}, True),
        ("Comma formatted 3,119,512", {"explorer.total_blocks": 3119512.0}, True),
        ("Time masked 14:35:22 only 19 nodes", {"dashboard.active_nodes_5m": 19.0}, True),
        ("Drifted 25 vs 19", {"dashboard.active_nodes_5m": 19.0}, False),
    ],
)
def test_grounding_cases(text: str, metrics: dict[str, float], expected_ok: bool) -> None:
    res = verify_report_grounding(text, metrics)
    assert res.ok is expected_ok


def test_grounding_allows_extra_delta_values() -> None:
    res = verify_report_grounding(
        "What changed since yesterday: active nodes +3, tx today -150.",
        {"dashboard.active_nodes_5m": 22.0},
        extra_values=[3.0, -150.0, 150.0],
    )
    assert res.ok is True


def test_anomaly_rules_thresholds(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    for i in range(4):
        record_snapshot(
            db_path,
            collected_at=f"2026-12-02T0{i}:00:00Z",
            source="dashboard",
            endpoint="/active",
            status_code=200,
            latency_ms=10.0,
            ok=True,
            metrics={"dashboard.active_nodes_5m": 20.0, "explorer.average_block_time_ms": 5000.0},
        )
    record_snapshot(
        db_path,
        collected_at="2026-12-02T05:00:00Z",
        source="dashboard",
        endpoint="/active",
        status_code=200,
        latency_ms=10.0,
        ok=True,
        metrics={
            "dashboard.active_nodes_5m": 10.0,
            "explorer.average_block_time_ms": 20000.0,
            "portal.healthy": 0.0,
        },
    )
    sigs = detect_anomalies(db_path)
    names = {s.metric_name for s in sigs}
    assert {"dashboard.active_nodes_5m", "explorer.average_block_time_ms", "portal.healthy"}.issubset(names)


@pytest.mark.parametrize("decision", ["approve", "deny", "exception", "expired"])
def test_approval_gate_outcomes(tmp_path: Path, decision: str) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    cfg = NightShiftConfig.from_env(root=tmp_path)
    t0 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    draft = draft_incident_note(
        AnomalySignal("portal.healthy", "high", 0.0, 1.0, "Down"),
        db_path=db_path,
        ttl_minutes=15,
        now_utc=t0,
    )

    if decision == "approve":
        res = request_incident_publication_approval(cfg, draft.incident_id, db_path=db_path, approval_callback=lambda *_: True, now_utc=t0)
        assert res["status"] in {"approved_published", "approved_skipped_unconfigured"}
    elif decision == "deny":
        res = request_incident_publication_approval(cfg, draft.incident_id, db_path=db_path, approval_callback=lambda *_: False, now_utc=t0)
        assert res["status"] == "rejected"
    elif decision == "exception":
        def boom(*_a):
            raise RuntimeError("stdin closed")
        res = request_incident_publication_approval(cfg, draft.incident_id, db_path=db_path, approval_callback=boom, now_utc=t0)
        assert res["status"] == "rejected" and res["published"] is False
    else:
        res = request_incident_publication_approval(cfg, draft.incident_id, db_path=db_path, approval_callback=lambda *_: True, now_utc=t0 + timedelta(minutes=20))
        assert res["status"] == "expired"


@pytest.mark.parametrize(
    ("failures", "expected"),
    [(0, 0.0), (1, 5.0), (2, 10.0), (3, 20.0), (4, 40.0), (5, 80.0), (6, 160.0), (7, 300.0), (10, 300.0)],
)
def test_supervisor_exponential_backoff_bounds(failures: int, expected: float) -> None:
    assert compute_backoff_seconds(failures) == expected


def test_jsonl_daily_rotation_disk_pruning_and_resume(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    logger = JsonlRunLogger(runs_dir, run_date=None, auto_rotate=True)
    day1 = datetime(2026, 12, 2, 23, 59, tzinfo=timezone.utc)
    day2 = datetime(2026, 12, 3, 0, 1, tzinfo=timezone.utc)
    assert logger.rotate_if_needed(now_utc=day1) in (True, False)
    logger.run_date = "2026-12-02"
    logger.run_dir = runs_dir / "2026-12-02"
    logger.run_dir.mkdir(parents=True, exist_ok=True)
    assert logger.rotate_if_needed(now_utc=day2) is True
    assert logger.run_date == "2026-12-03"

    old_dir = runs_dir / "2026-11-01"
    old_dir.mkdir(parents=True, exist_ok=True)
    (old_dir / "events.jsonl").write_text("x" * 200_000, encoding="utf-8")
    (runs_dir / "sample-soak").mkdir(parents=True, exist_ok=True)
    (runs_dir / "sample-soak" / "events.jsonl").write_text("keep", encoding="utf-8")
    (runs_dir / "openrouter-20-turns").mkdir(parents=True, exist_ok=True)
    (runs_dir / "openrouter-20-turns" / "turns_20.jsonl").write_text("keep", encoding="utf-8")
    prune_res = prune_runs_dir(runs_dir, max_mb=0.01, protected_dir_names={"2026-12-03"})
    assert "2026-11-01" in prune_res["pruned"]
    assert (runs_dir / "sample-soak" / "events.jsonl").exists()
    assert (runs_dir / "openrouter-20-turns" / "turns_20.jsonl").exists()

    hb = write_heartbeat(runs_dir, {"cycle": 4, "collect_ok": True})
    assert json.loads(hb.read_text(encoding="utf-8"))["cycle"] == 4
    save_supervisor_state(runs_dir, {"total_cycles": 4, "last_report_date": "2026-12-02"})
    assert load_supervisor_state(runs_dir)["total_cycles"] == 4


def test_supervisor_recovers_after_simulated_network_drop(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("night_shift.collectors.TRANSIENT_RETRY_DELAY_SECONDS", 0.0)
    db_path = tmp_path / "night_shift.db"
    cfg = NightShiftConfig.from_env(root=tmp_path)
    cycle_num = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        # Stats GET #1 and its one transient retry (#2) both fall in cycle 1:
        # the outage lasts the whole cycle, so every source fails even after retrying.
        if cycle_num["n"] in (1, 2):
            raise httpx.ConnectError("simulated outage", request=req)
        u = str(req.url)
        if u.endswith("/api/v2/stats"):
            return httpx.Response(200, json={"average_block_time": 5000.0, "total_blocks": "200"})
        if u.endswith("/api/v2/blocks"):
            return httpx.Response(200, json={"items": [{"height": 200, "transactions_count": 2}]})
        if u.endswith("/active-nodes-count"):
            return httpx.Response(200, json={"5": 19})
        if u.endswith("/active-nodes-stats"):
            return httpx.Response(200, json={"1796233000": 19})
        if u.endswith("/all-node-version-summary"):
            return httpx.Response(200, json={"metadata": {"totalNodes": 36}, "nodes": {}})
        return httpx.Response(200, json={"status": "ok", "maintenance_mode": "off"})

    orig = run_supervisor

    class CountingClient(httpx.Client):
        def get(self, url, **kwargs):
            if str(url).endswith("/api/v2/stats"):
                cycle_num["n"] += 1
            return super().get(url, **kwargs)

    with CountingClient(transport=httpx.MockTransport(handler)) as c:
        summary = orig(
            cfg,
            sup_cfg=SupervisorConfig(max_cycles=2, collect_interval_seconds=0.0, diag_interval_seconds=9999.0),
            home_root=tmp_path,
            db_path=db_path,
            http_client=c,
            sleep_fn=lambda _s: None,
        )
    assert summary["collect"]["ok"] == 6
    assert summary["collect"]["fail"] == 6
    replayed = replay_run_logs(Path(summary["run_dir"]), db_path=db_path)
    assert replayed["collect"] == summary["collect"]


def test_verifier_subagent_corrects_and_blocks_and_portal_compares(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    record_snapshot(
        db_path,
        collected_at="2026-12-01T12:00:00Z",
        source="dashboard",
        endpoint="/active",
        status_code=200,
        latency_ms=10.0,
        ok=True,
        metrics={"dashboard.active_nodes_5m": 18.0, "explorer.total_blocks": 100.0},
    )
    record_snapshot(
        db_path,
        collected_at="2026-12-02T12:00:00Z",
        source="dashboard",
        endpoint="/active",
        status_code=200,
        latency_ms=10.0,
        ok=True,
        metrics={"dashboard.active_nodes_5m": 20.0, "explorer.total_blocks": 120.0, "portal.healthy": 1.0},
    )

    def handle_llm(_path: str, req_json: dict) -> tuple[int, dict]:
        msgs = "\n".join(str(m.get("content", "")) for m in req_json.get("messages", []))
        if "starting with APPROVED:, CORRECTED:, or BLOCKED:" in msgs:
            text = "CORRECTED: Cortensor Night Shift — 2026-12-02\n- Chain: 120 blocks.\n- Nodes: 20 active.\n- Portal: ok.\nWhat changed since yesterday: active nodes +2.\nIncidents: No incidents."
        else:
            text = "Cortensor Night Shift — 2026-12-02\n- Chain: 120 blocks, fake 999% surge."
        return 200, {
            "id": "chatcmpl-ver",
            "object": "chat.completion",
            "created": 1700000000,
            "model": "test-model",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50},
        }

    with _MultiRouteFakeLLM(handle_llm) as srv:
        monkeypatch.setenv("CORTENSOR_API_KEY", "portal-secret")
        monkeypatch.setenv("NIGHT_SHIFT_PROVIDER", "cortensor-portal")
        monkeypatch.setenv("CORTENSOR_PORTAL_BASE_URL", f"http://127.0.0.1:{srv.port}/v1")
        cfg = NightShiftConfig.from_env(root=tmp_path)
        cfg_path = cfg.write_openminion_config(home_root=tmp_path)
        rt = APIRuntime.from_config_path(str(cfg_path), home_root=tmp_path)
        try:
            outcome = generate_morning_report(
                cfg,
                db_path=db_path,
                runtime=rt,
                send_telegram=False,
                now_local=datetime(2026, 12, 2, 12, 0, tzinfo=ZoneInfo("UTC")),
                home_root=tmp_path,
                compare_portal_runtime=rt,
            )
            assert outcome.verifier is not None and outcome.verifier.verdict == "corrected"
            assert outcome.grounding.ok is True
            assert "What changed since yesterday:" in outcome.body
            assert outcome.portal_comparison is not None and outcome.portal_comparison.portal_ok is True
        finally:
            rt.close()

    skipped = run_portal_side_by_side_comparison(
        cfg.with_provider("openrouter").__class__(**{**cfg.__dict__, "cortensor_api_key": ""}),
        prompt="hi",
        flat_metrics={},
        extra_values=[],
        primary_latency_ms=10.0,
        home_root=tmp_path,
        session_id="s1",
    )
    assert skipped.enabled is False and skipped.ran is False


def test_phone_report_format_and_telegram_splitting(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    record_snapshot(
        db_path,
        collected_at="2026-12-01T10:00:00Z",
        source="explorer",
        endpoint="/stats",
        status_code=200,
        latency_ms=10.0,
        ok=True,
        metrics={"explorer.total_blocks": 100.0, "dashboard.active_nodes_5m": 18.0},
    )
    prev = get_metrics_as_of(db_path, at_iso="2026-12-02T00:00:00")
    y_line, vals = compute_yesterday_deltas(
        {"explorer.total_blocks": 150.0, "dashboard.active_nodes_5m": 20.0},
        prev,
    )
    assert "+2" in y_line and "+50" in y_line and 50.0 in vals

    rep = format_grounded_fallback_report(
        "2026-12-02",
        {"explorer.total_blocks": 150.0, "explorer.transactions_today": 10.0, "portal.healthy": 1.0},
        yesterday_line=y_line,
        incidents_line="Incidents: No incidents.",
        status_url="https://example.github.io/night-shift/",
    )
    assert "What changed since yesterday:" in rep
    assert "Incidents: No incidents." in rep
    assert "Status: https://example.github.io/night-shift/" in rep

    long_text = "\n".join(f"line-{i:04d} " + ("x" * 60) for i in range(120))
    chunks = split_telegram_message(long_text, max_len=1000)
    assert len(chunks) > 5 and all(len(c) <= 1000 for c in chunks)


def test_portal_side_by_side_turn_runs_after_the_report_is_sent(tmp_path: Path, monkeypatch) -> None:
    """A slow Portal turn must never delay the morning report: send first, then compare."""
    import night_shift.agent as agent_mod
    from night_shift.telegram import TelegramDeliveryResult

    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    record_snapshot(
        db_path,
        collected_at="2026-12-02T12:00:00Z",
        source="dashboard",
        endpoint="/active",
        status_code=200,
        latency_ms=10.0,
        ok=True,
        metrics={"dashboard.active_nodes_5m": 20.0, "explorer.total_blocks": 120.0},
    )
    order: list[str] = []
    real_compare = agent_mod.run_portal_side_by_side_comparison

    def fake_send(text: str, **_kw) -> TelegramDeliveryResult:
        order.append("send")
        return TelegramDeliveryResult(ok=True, status="sent", status_code=200, message_id=1, error=None)

    def tracking_compare(*args, **kwargs):
        order.append("portal")
        return real_compare(*args, **kwargs)

    monkeypatch.setattr(agent_mod, "send_telegram_message", fake_send)
    monkeypatch.setattr(agent_mod, "run_portal_side_by_side_comparison", tracking_compare)
    monkeypatch.setenv("CORTENSOR_API_KEY", "")
    cfg = NightShiftConfig.from_env(root=tmp_path)
    outcome = generate_morning_report(
        cfg,
        db_path=db_path,
        runtime=None,
        send_telegram=True,
        now_local=datetime(2026, 12, 2, 12, 0, tzinfo=ZoneInfo("UTC")),
        home_root=tmp_path,
        force_portal_compare=True,
    )
    assert order == ["send", "portal"]
    assert outcome.delivery is not None and outcome.delivery.ok
