"""Tests for provider fallback chain, static status page, trust probe, node watch, and certification summary."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import httpx
import pytest

from night_shift.agent import probe_cortensor_trust_layer
from night_shift.cli import build_parser, main
from night_shift.config import NightShiftConfig
from night_shift.endurance import build_certification_evidence, JsonlRunLogger
from night_shift.status_page import collect_status_data, write_status_page
from night_shift.storage import init_db, record_snapshot, save_report
from night_shift.watch import (
    evaluate_node_snapshot,
    format_operator_morning_line,
    handle_telegram_command,
    is_valid_node_identifier,
    run_watch_tick,
)


@pytest.mark.parametrize(
    ("identifier", "expected"),
    [
        ("0x90cc704E943d5f80e0375357B77cfdf9dE27515b", True),
        ("0x93A6eC166EA0c61dc18484724B394fB77Ab00deB", True),
        ("1d1e71ee7c1c4885cd2404bb51a9d0cd732de81e499c7f356a66b22397379ac0", True),
        ("0x1234", False),
        ("not-an-address", False),
        ("", False),
        ("zzzz" * 16, False),
    ],
)
def test_node_identifier_validation(identifier: str, expected: bool) -> None:
    assert is_valid_node_identifier(identifier) is expected


def test_watch_commands_rate_limit_unwatch_and_alerts(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    cfg = NightShiftConfig.from_env(root=tmp_path)
    init_db(db_path)

    for i in range(10):
        addr = f"0x{i:040x}"
        reply = handle_telegram_command(f"/watch {addr}", chat_id="op1", config=cfg, db_path=db_path)
        assert "Watching" in reply

    dup = handle_telegram_command(f"/watch 0x{0:040x}", chat_id="op1", config=cfg, db_path=db_path)
    assert "Already watching" in dup

    over = handle_telegram_command(f"/watch 0x{99:040x}", chat_id="op1", config=cfg, db_path=db_path)
    assert "limit" in over.lower()

    unw = handle_telegram_command(f"/unwatch 0x{9:040x}", chat_id="op1", config=cfg, db_path=db_path)
    assert "Stopped watching" in unw

    bad = handle_telegram_command("/watch bad_addr", chat_id="op1", config=cfg, db_path=db_path)
    assert "Privacy:" in bad


def test_node_snapshot_evaluation_and_telegram_polling(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    cfg = NightShiftConfig.from_env(root=tmp_path).__class__(
        **{**NightShiftConfig.from_env(root=tmp_path).__dict__, "telegram_bot_token": "tok"}
    )
    good_addr = "0x90cc704e943d5f80e0375357b77cfdf9de27515b"
    stale_addr = "0x1111111111111111111111111111111111111111"

    ver_map = {
        good_addr: {"nodeId": "aa" * 32, "latestVersion": "0.0.1-new", "lastReportTime": 10000},
        stale_addr: {"nodeId": "bb" * 32, "latestVersion": "0.0.1-old", "lastReportTime": 1000},
    }
    lb_map = {
        good_addr: {"ping_counter": 500, "precommitCounter": 100, "commitCounter": 99, "last_active": 10000},
        stale_addr: {"ping_counter": 20, "precommitCounter": 100, "commitCounter": 10, "last_active": 1000},
    }
    s_good = evaluate_node_snapshot(good_addr, version_map=ver_map, modal_version="0.0.1-new", leaderboard_map=lb_map, now_unix=10100)
    assert s_good.healthy is True

    s_bad = evaluate_node_snapshot(stale_addr, version_map=ver_map, modal_version="0.0.1-new", leaderboard_map=lb_map, now_unix=10100)
    assert s_bad.healthy is False
    assert any("stale" in a for a in s_bad.alerts)
    assert any("outdated_version" in a for a in s_bad.alerts)
    assert any("low_commit_rate" in a for a in s_bad.alerts)

    line_bad = format_operator_morning_line([s_good, s_bad])
    assert "Your 2 nodes: 1 healthy, 1 needs attention" in line_bad
    # One watched node reads as one node (10 Dec: the bot answered "Your 1 nodes").
    assert format_operator_morning_line([s_good]) == "Your node: healthy, 99 committed tasks recorded."
    assert format_operator_morning_line([s_bad]).startswith("Your node needs attention — 0x11111111..")
    assert "Your 2 nodes: all healthy, 1,099 committed tasks" in format_operator_morning_line([s_good, dataclasses.replace(s_good, commit_counter=1000)])

    sent_msgs: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        if "/getUpdates" in u:
            return httpx.Response(
                200,
                json={"ok": True, "result": [{"update_id": 50, "message": {"chat": {"id": 42}, "text": f"/watch {stale_addr}"}}]},
            )
        if "/sendMessage" in u:
            sent_msgs.append(json.loads(req.content.decode("utf-8"))["text"])
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
        if "/all-node-version-summary" in u:
            return httpx.Response(200, json={"nodes": ver_map})
        if "/leaderboard" in u:
            return httpx.Response(200, json=[{"miner": stale_addr, **lb_map[stale_addr]}])
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        res = run_watch_tick(
            cfg,
            db_path=db_path,
            http_client=c,
            telegram_client=c,
            poll_commands=True,
            now_unix=10100,
        )
    assert res["commands_handled"] == 1
    assert res["alerts_sent"] == 1
    assert any("Node Watch Alert" in m for m in sent_msgs)

    # 15 and 30 minutes later the node is still stale; the alert text now says more minutes
    # but it is the same problem, so nothing new is sent.
    for later in (10100 + 900, 10100 + 1800):
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            again = run_watch_tick(cfg, db_path=db_path, http_client=c, telegram_client=c, now_unix=later)
        assert again["alerts_sent"] == 0
    assert sum("Node Watch Alert" in m for m in sent_msgs) == 1


def test_public_status_page_and_certification_evidence(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    runs_dir = tmp_path / "runs"
    init_db(db_path)
    record_snapshot(
        db_path,
        collected_at="2026-12-02T10:00:00Z",
        source="portal",
        endpoint="/health",
        status_code=200,
        latency_ms=120.5,
        ok=True,
        metrics={"portal.healthy": 1.0, "portal.tracked_sessions": 11.0},
    )
    save_report(
        db_path,
        created_at="2026-12-02T10:05:00Z",
        report_date="2026-12-02",
        body="Cortensor Night Shift — 2026-12-02\n- Portal: ok, 11 sessions.",
        grounding_ok=True,
        grounding_details={},
        delivered=False,
    )
    logger = JsonlRunLogger(runs_dir, run_date="2026-12-02", auto_rotate=False)
    logger.log("collect", {"source": "portal", "ok": True, "latency_ms": 120.5, "metrics": {"portal.healthy": 1.0}})
    logger.log("turn", {"provider": "cortensor-portal", "latency_ms": 950.0, "tokens": 120})
    logger.log("hourly_health", {"process_rss_mb": 142.0, "sqlite_db_bytes": 32768})

    out_dir = tmp_path / "docs" / "status"
    data = write_status_page(db_path=db_path, runs_dir=runs_dir, out_dir=out_dir)
    assert data["uptime_pct"] == 100.0
    assert data["portal_requests_served_this_week"] == 1
    html_text = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "Portal requests this week" in html_text
    assert "portal.healthy" in html_text
    assert (out_dir / "status.json").is_file()

    cert = build_certification_evidence(runs_dir=runs_dir, db_path=db_path)
    assert cert["metrics"]["collections_ok"] == 1
    assert cert["metrics"]["rss_within_budget"] is True
    assert cert["metrics"]["report_drift_count"] == 0


def test_config_priority_fallback_chain_and_trust_probe(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("CORTENSOR_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("NIGHT_SHIFT_PROVIDER", "")

    cfg_ollama = NightShiftConfig.from_env(root=tmp_path)
    assert cfg_ollama.provider == "ollama"

    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "openai/gpt-4.1-mini")
    cfg_or = NightShiftConfig.from_env(root=tmp_path)
    assert cfg_or.provider == "openrouter"
    assert cfg_or.openrouter_model == "openai/gpt-4.1-mini"
    chain = cfg_or.build_provider_fallback_chain()
    assert chain[0] == ("openrouter", "openai/gpt-4.1-mini")
    assert ("ollama", cfg_or.ollama_model) in chain

    monkeypatch.setenv("CORTENSOR_API_KEY", "portal-key")
    cfg_portal = NightShiftConfig.from_env(root=tmp_path)
    assert cfg_portal.provider == "cortensor-portal"
    assert cfg_portal.build_provider_fallback_chain()[0][0] == "cortensor-portal"

    def err_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "Not Found"})

    with httpx.Client(transport=httpx.MockTransport(err_handler)) as c:
        probe_fail = probe_cortensor_trust_layer(cfg_or, http_client=c)
    assert probe_fail["public_validation_available"] is False

    def ok_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"verdict": "VALID"})

    with httpx.Client(transport=httpx.MockTransport(ok_handler)) as c:
        probe_ok = probe_cortensor_trust_layer(cfg_or, http_client=c)
    assert probe_ok["public_validation_available"] is True


@pytest.mark.parametrize(
    "argv",
    [
        ["collect"],
        ["report", "--no-telegram", "--no-model"],
        ["doctor"],
        ["fault-inject", "--date", "test"],
        ["supervise", "--max-cycles", "1"],
        ["replay", "runs/test"],
        ["status-page", "--out", "docs/status"],
        ["watch", "/help"],
        ["trust-probe"],
        ["cert-report"],
    ],
)
def test_cli_parser_supports_all_commands(argv: list[str]) -> None:
    ns = build_parser().parse_args(argv)
    assert ns.command == argv[0]


def test_cli_cert_report_and_status_page(tmp_path: Path) -> None:
    rc = main(["--root", str(tmp_path), "cert-report"])
    assert rc == 0
    rc2 = main(["--root", str(tmp_path), "status-page", "--out", "docs/status"])
    assert rc2 == 0 and (tmp_path / "docs" / "status" / "index.html").is_file()


@pytest.mark.parametrize(
    ("age_s", "node_ver", "commits", "precommits", "expected_healthy", "expected_tag"),
    [
        (10, "0.0.2", 100, 100, True, None),
        (1799, "0.0.2", 80, 100, True, None),
        (1801, "0.0.2", 100, 100, False, "stale"),
        (10, "0.0.1", 100, 100, False, "outdated_version"),
        (10, "0.0.2", 10, 100, False, "low_commit_rate"),
        (10, "0.0.2", 5, 10, True, None),  # below min sample threshold (20 precommits)
        (3600, "0.0.1", 5, 100, False, "stale"),
        (60, "0.0.2", 70, 100, True, None),
    ],
)
def test_node_alert_threshold_matrix(
    age_s: int,
    node_ver: str,
    commits: int,
    precommits: int,
    expected_healthy: bool,
    expected_tag: str | None,
) -> None:
    addr = "0x90cc704e943d5f80e0375357b77cfdf9de27515b"
    now_ts = 100_000
    snap = evaluate_node_snapshot(
        addr,
        version_map={addr: {"nodeId": "aa" * 32, "latestVersion": node_ver, "lastReportTime": now_ts - age_s}},
        modal_version="0.0.2",
        leaderboard_map={addr: {"ping_counter": 50, "precommitCounter": precommits, "commitCounter": commits, "last_active": now_ts - age_s}},
        now_unix=now_ts,
    )
    assert snap.healthy is expected_healthy
    if expected_tag:
        assert any(expected_tag in a for a in snap.alerts)


@pytest.mark.parametrize(
    ("candidate", "metrics", "ok"),
    [
        ("December 2, 2026: 19 nodes active (5m window)", {"dashboard.active_nodes_5m": 19.0}, True),
        ("2026-12-02: Utilization 2.63e-08%", {"explorer.network_utilization_pct": 2.6315611023619567e-08}, True),
        ("Windows 10m=19 60m=20 1440m=25", {"dashboard.active_nodes_10m": 19.0, "dashboard.active_nodes_60m": 20.0, "dashboard.active_nodes_1440m": 25.0}, True),
        ("Hallucinated 42% jump", {"dashboard.active_nodes_5m": 19.0}, False),
        ("Positive +3 delta matched", {"dashboard.active_nodes_5m": 19.0}, False),
        ("Gas price 0.29", {"explorer.gas_price_average": 0.294}, True),
        ("Total blocks 3119512", {"explorer.total_blocks": 3119512.0}, True),
        ("Fabricated 12345 blocks", {"explorer.total_blocks": 3119512.0}, False),
    ],
)
def test_grounding_scientific_window_and_date_matrix(candidate: str, metrics: dict[str, float], ok: bool) -> None:
    from night_shift.grounding import verify_report_grounding
    assert verify_report_grounding(candidate, metrics).ok is ok


@pytest.mark.parametrize(
    ("raw_text", "expected"),
    [
        ("night-shift: Hello world", "Hello world"),
        ('verifier: ```json\n{"response": {"answer": "APPROVED: ok"}}\n```', "APPROVED: ok"),
        ("```text\nCortensor Night Shift — 2026-12-02\n```", "Cortensor Night Shift — 2026-12-02"),
        ("Plain line", "Plain line"),
    ],
)
def test_unwrap_agent_text_matrix(raw_text: str, expected: str) -> None:
    from night_shift.agent import _unwrap_agent_text
    assert _unwrap_agent_text(raw_text) == expected


@pytest.mark.parametrize(
    ("prev", "cur", "expected_substr"),
    [
        ({}, {"dashboard.active_nodes_5m": 19.0}, "Baseline day"),
        ({"dashboard.active_nodes_5m": 18.0}, {"dashboard.active_nodes_5m": 21.0}, "active nodes +3"),
        ({"dashboard.active_nodes_5m": 21.0}, {"dashboard.active_nodes_5m": 18.0}, "active nodes -3"),
        ({"explorer.total_blocks": 100.0}, {"explorer.total_blocks": 150.0}, "blocks +50"),
    ],
)
def test_yesterday_delta_formatting_matrix(prev: dict[str, float], cur: dict[str, float], expected_substr: str) -> None:
    from night_shift.agent import compute_yesterday_deltas
    line, _vals = compute_yesterday_deltas(cur, prev)
    assert expected_substr in line


@pytest.mark.parametrize(
    ("raw_len", "max_len"),
    [(100, 4000), (4500, 4000), (12000, 3500), (8000, 1000)],
)
def test_telegram_splitter_bounds(raw_len: int, max_len: int) -> None:
    from night_shift.telegram import split_telegram_message
    msg = "\n".join(["line " + ("a" * 95)] * (raw_len // 100))
    parts = split_telegram_message(msg, max_len=max_len)
    assert all(len(p) <= max_len for p in parts)
    assert "".join(parts).replace("\n", "") == msg.replace("\n", "")


@pytest.mark.parametrize("rss_mb", [120.0, 699.9, 700.1, 900.0])
def test_certification_rss_budget_flag(tmp_path: Path, rss_mb: float) -> None:
    runs_dir = tmp_path / "runs"
    db_path = tmp_path / "db.sqlite"
    init_db(db_path)
    logger = JsonlRunLogger(runs_dir, run_date="2026-12-02", auto_rotate=False)
    logger.log("hourly_health", {"process_rss_mb": rss_mb, "sqlite_db_bytes": 1024})
    cert = build_certification_evidence(runs_dir=runs_dir, db_path=db_path, memory_limit_mb=700.0)
    assert cert["metrics"]["rss_within_budget"] is (rss_mb <= 700.0)


@pytest.mark.parametrize("bad_node", ["not_hex", "0x123", "0x" + "gg" * 20, "11" * 31])
def test_watch_rejects_malformed_addresses(tmp_path: Path, bad_node: str) -> None:
    cfg = NightShiftConfig.from_env(root=tmp_path)
    reply = handle_telegram_command(f"/watch {bad_node}", chat_id="op1", config=cfg, db_path=tmp_path / "w.db")
    assert "Usage:" in reply


def test_watch_status_empty_and_not_found_and_help(tmp_path: Path) -> None:
    db_path = tmp_path / "w.db"
    cfg = NightShiftConfig.from_env(root=tmp_path)
    init_db(db_path)

    empty_status = handle_telegram_command("/status", chat_id="op1", config=cfg, db_path=db_path)
    assert "No watched nodes yet" in empty_status

    help_reply = handle_telegram_command("/unknown", chat_id="op1", config=cfg, db_path=db_path)
    assert "/watch" in help_reply and "/unwatch" in help_reply

    unwatch_missing = handle_telegram_command(
        f"/unwatch 0x{'1'*40}", chat_id="op1", config=cfg, db_path=db_path
    )
    assert "not on your watch list" in unwatch_missing

    addr = "0x" + "a" * 40
    handle_telegram_command(f"/watch {addr}", chat_id="op1", config=cfg, db_path=db_path)

    def empty_dir(req: httpx.Request) -> httpx.Response:
        if "/leaderboard" in str(req.url):
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={"nodes": {}})

    with httpx.Client(transport=httpx.MockTransport(empty_dir)) as c:
        status_reply = handle_telegram_command(
            "/status", chat_id="op1", config=cfg, db_path=db_path, http_client=c
        )
    assert "not_found_on_public_mainnet_directory" in status_reply

    # A directory that answers 404 is down, not empty: no "not_found" verdict from it.
    def down_dir(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="Not Found")

    with httpx.Client(transport=httpx.MockTransport(down_dir)) as c:
        down_reply = handle_telegram_command(
            "/status", chat_id="op1", config=cfg, db_path=db_path, http_client=c
        )
    assert "did not answer cleanly" in down_reply and "HTTP 404" in down_reply
    assert "not_found" not in down_reply


def test_fetch_public_node_directory_handles_http_errors(tmp_path: Path) -> None:
    """An HTTP error is DirectoryUnavailable, not empty maps that read as not_found."""
    from night_shift.watch import DirectoryUnavailable, fetch_public_node_directory

    cfg = NightShiftConfig.from_env(root=tmp_path)

    def err_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    with httpx.Client(transport=httpx.MockTransport(err_handler)) as c:
        with pytest.raises(DirectoryUnavailable, match="all-node-version-summary: HTTP 503"):
            fetch_public_node_directory(cfg, client=c)


def _broken_directory(sent: list[str]):
    """Field case 11 Dec 2026 04:42 UTC: HTTP 200 with a body that is not JSON."""

    def handler(req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        if "/getUpdates" in u:
            return httpx.Response(200, json={"ok": True, "result": []})
        if "/sendMessage" in u:
            sent.append(json.loads(req.content.decode("utf-8"))["text"])
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
        if "/all-node-version-summary" in u:
            return httpx.Response(200, content=b'{"nodes": {"0xabc": {"latestVersion": "1", }}}')
        if "/leaderboard" in u:
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    return handler


def test_malformed_directory_skips_the_tick_without_false_alerts(tmp_path: Path) -> None:
    from night_shift.storage import add_node_watch, list_node_watches
    from night_shift.watch import DirectoryUnavailable, fetch_public_node_directory

    cfg = dataclasses.replace(NightShiftConfig.from_env(root=tmp_path), telegram_bot_token="t")
    db_path = tmp_path / "w.db"
    init_db(db_path)
    addr = "0x90cc704e943d5f80e0375357b77cfdf9de27515b"
    add_node_watch(db_path, chat_id="42", address=addr)
    sent: list[str] = []

    with httpx.Client(transport=httpx.MockTransport(_broken_directory(sent))) as c:
        with pytest.raises(DirectoryUnavailable, match="JSONDecodeError"):
            fetch_public_node_directory(cfg, client=c)
        res = run_watch_tick(cfg, db_path=db_path, http_client=c, telegram_client=c, now_unix=10100)

    assert res["alerts_sent"] == 0
    assert res["watches_evaluated"] == 0
    assert res["watches_skipped"] == 1
    assert "all-node-version-summary: JSONDecodeError" in res["directory_error"]
    assert sent == []  # no "not_found" alert from a half-read directory
    assert not (list_node_watches(db_path)[0].get("last_state") or {}).get("alerts")

    with httpx.Client(transport=httpx.MockTransport(_broken_directory(sent))) as c:
        reply = handle_telegram_command("/status", chat_id="42", config=cfg, db_path=db_path, http_client=c)
    assert "did not answer cleanly" in reply
    assert "not_found" not in reply


def test_directory_transport_error_is_directory_unavailable(tmp_path: Path) -> None:
    """NIGHT-SHIFT-H (ConnectError) took the same path into a cycle restart."""
    from night_shift.watch import DirectoryUnavailable, fetch_public_node_directory

    cfg = NightShiftConfig.from_env(root=tmp_path)

    def down(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("[Errno 101] Network is unreachable", request=req)

    with httpx.Client(transport=httpx.MockTransport(down)) as c:
        with pytest.raises(DirectoryUnavailable, match="ConnectError"):
            fetch_public_node_directory(cfg, client=c)


def test_memory_continuity_round_trip_on_the_real_memory_service(tmp_path, monkeypatch) -> None:
    """Field case 4 Dec 2026: write_record needs a scope and list() takes ListQueryOptions.

    A fake service with the wrong signature hid this; the test now uses OpenMinion itself.
    """
    from types import SimpleNamespace

    from openminion import APIRuntime

    import night_shift.agent as agent_mod
    from night_shift.agent import read_previous_memory_summary, record_memory_summary
    from night_shift.config import NightShiftConfig

    captured: list[str] = []
    monkeypatch.setattr(agent_mod, "capture_handled", lambda exc, where: captured.append(f"{where}: {exc}"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-not-used")
    cfg = NightShiftConfig.from_env(root=tmp_path)
    rt = APIRuntime.from_config_path(str(cfg.write_openminion_config(home_root=tmp_path)), home_root=tmp_path)
    try:
        assert read_previous_memory_summary(rt) is None
        for day in ("2026-12-03", "2026-12-04"):
            assert record_memory_summary(
                rt,
                key=f"fact:morning_report_{day}",
                title=f"Morning report {day}",
                content={"date": day, "body": "x"},
            ) is True
        assert read_previous_memory_summary(rt) == "Morning report 2026-12-04"
    finally:
        rt.close()
    assert captured == []

    assert read_previous_memory_summary(None) is None

    def broken():
        raise RuntimeError("boom")

    broken_rt = SimpleNamespace(resolve_memory_assembly=broken)
    assert read_previous_memory_summary(broken_rt) is None
    assert record_memory_summary(broken_rt, key="k", title="t", content={}) is False
    assert len(captured) == 2


def test_render_status_html_empty_and_escapes() -> None:
    from night_shift.status_page import render_status_html

    html_out = render_status_html(
        {
            "generated_at": "2026-12-03T00:00:00Z",
            "uptime_pct": 100.0,
            "collections_ok": 0,
            "collections_failed": 0,
            "avg_collector_latency_ms": 0.0,
            "portal_requests_served_this_week": 0,
            "restarts": 0,
            "provider_fallback_switches": 0,
            "daily_timeline": [],
            "signal_history": {},
            "incidents": [],
            "last_report": {"report_date": "2026-12-03", "body": "<script>alert(1)</script>"},
        }
    )
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "No run directories recorded yet." in html_out
    assert "No incidents recorded." in html_out


def test_sample_soak_replay_is_consistent(tmp_path: Path) -> None:
    from night_shift.endurance import replay_run_logs

    sample_dir = Path(__file__).resolve().parent.parent / "runs" / "sample-soak"
    if not (sample_dir / "events.jsonl").is_file():
        pytest.skip("sample-soak log missing")
    # Replay into a temp copy so committed summary.json is untouched
    work = tmp_path / "sample-soak"
    work.mkdir()
    (work / "events.jsonl").write_text(
        (sample_dir / "events.jsonl").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    summary = replay_run_logs(work)
    assert summary["total_events"] == 61
    assert summary["collect"]["ok"] == 53
    assert summary["collect"]["fail"] == 0
    assert summary["resources"]["restarts"] == 0


def test_write_openminion_config_includes_verifier_and_investigator(tmp_path: Path) -> None:
    cfg = NightShiftConfig.from_env(root=tmp_path)
    cfg_path = cfg.write_openminion_config(home_root=tmp_path)
    om_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    agents = om_cfg["agents"]
    assert "night-shift" in agents
    assert "investigator" in agents
    assert "verifier" in agents
    assert om_cfg["runtime"]["process_mode"] == "single-process"


def test_replay_run_logs_missing_events_raises(tmp_path: Path) -> None:
    from night_shift.endurance import replay_run_logs

    with pytest.raises(FileNotFoundError):
        replay_run_logs(tmp_path / "missing-run")


def test_fallback_chain_switches_when_primary_provider_fails(tmp_path: Path, monkeypatch) -> None:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading
    from night_shift.agent import generate_morning_report

    class ErrHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.dumps({"error": {"message": "unauthorized"}}).encode("utf-8")
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: object) -> None:
            return

    srv = ThreadingHTTPServer(("127.0.0.1", 0), ErrHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        db_path = tmp_path / "night_shift.db"
        init_db(db_path)
        record_snapshot(
            db_path,
            collected_at="2026-12-03T01:00:00Z",
            source="portal_health",
            endpoint="/health",
            status_code=200,
            latency_ms=15.0,
            ok=True,
            metrics={"portal.healthy": 1.0, "portal.tracked_sessions": 11.0},
        )
        monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
        monkeypatch.setenv("OPENROUTER_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
        monkeypatch.setenv("OLLAMA_BASE_URL", f"http://127.0.0.1:{srv.server_port}")
        cfg = NightShiftConfig.from_env(root=tmp_path).with_provider("openrouter")
        outcome = generate_morning_report(
            cfg,
            db_path=db_path,
            use_fallback_chain=True,
            allow_fallback_on_provider_error=True,
            send_telegram=False,
            home_root=tmp_path,
        )
        assert outcome.used_model is False
        assert outcome.grounding.ok is True
        assert outcome.fallback_switches >= 1
        assert len(outcome.fallback_chain) >= 2
        assert all(step["ok"] is False for step in outcome.fallback_chain)
    finally:
        srv.shutdown()
        srv.server_close()




def test_fault_drills_never_write_into_the_live_database(tmp_path: Path) -> None:
    import sqlite3

    from night_shift.storage import init_db

    live_db = tmp_path / "data" / "night_shift.db"
    live_db.parent.mkdir(parents=True)
    init_db(live_db)

    main(["--root", str(tmp_path), "fault-inject", "--date", "drill-test"])

    with sqlite3.connect(live_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM metrics").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0] == 0
    drills = tmp_path / "runs" / "drill-test" / "drills.db"
    with sqlite3.connect(drills) as conn:
        fake = conn.execute(
            "SELECT COUNT(*) FROM metrics WHERE metric_name='explorer.total_blocks' AND metric_value=100"
        ).fetchone()[0]
    assert fake >= 1
