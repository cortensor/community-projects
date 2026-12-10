"""Morning-report incident line and repeat suppression for lasting anomalies."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from night_shift.agent import generate_morning_report
from night_shift.config import NightShiftConfig
from night_shift.grounding import numbers_in
from night_shift.incidents import AnomalySignal, draft_incident_note, drop_recently_reported
from night_shift.storage import init_db, list_incidents, record_snapshot

REPORT_TIME = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def _seed_metrics(db_path: Path) -> None:
    init_db(db_path)
    for i, (source, metrics) in enumerate(
        [
            ("explorer_stats", {"explorer.total_blocks": 3121054.0, "explorer.transactions_today": 37566.0}),
            ("explorer_stats", {"explorer.average_block_time_ms": 16000.0}),
            ("dashboard_active_nodes", {"dashboard.active_nodes_5m": 19.0, "dashboard.total_nodes_registered": 36.0}),
            ("portal_health", {"portal.healthy": 1.0, "portal.tracked_sessions": 11.0}),
        ]
    ):
        record_snapshot(
            db_path,
            collected_at=(REPORT_TIME - timedelta(minutes=10 - i)).isoformat(),
            source=source,
            endpoint=f"https://example.test/{source}",
            status_code=200,
            latency_ms=100.0,
            ok=True,
            metrics=metrics,
        )


def _block_time_signal() -> AnomalySignal:
    return AnomalySignal(
        metric_name="explorer.average_block_time_ms",
        severity="medium",
        observed_value=16000.0,
        baseline_value=5600.0,
        summary="Explorer average block time spiked to 16000.0 ms (threshold 15000.0 ms).",
    )


def test_numbers_in_ignores_dates_times_and_windows() -> None:
    assert numbers_in("2026-12-05 09:00 nodes (5m) fell to 12 vs 18.5, 3% lower") == [12.0, 18.5, 3.0]


def test_report_with_an_overnight_incident_is_grounded_and_sent(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    _seed_metrics(db_path)
    # Drafted at 03:00 and long expired from the approval queue by 09:00.
    draft_incident_note(_block_time_signal(), db_path=db_path, now_utc=REPORT_TIME - timedelta(hours=6))
    sent: list[dict] = []

    def tg(req: httpx.Request) -> httpx.Response:
        sent.append(json.loads(req.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    config = replace(NightShiftConfig.from_env(root=tmp_path), telegram_bot_token="tok", telegram_chat_id="-100")
    with httpx.Client(transport=httpx.MockTransport(tg)) as client:
        outcome = generate_morning_report(
            config, db_path=db_path, telegram_client=client, now_local=REPORT_TIME
        )

    assert outcome.grounding.ok, outcome.grounding.ungrounded_numbers
    assert (
        "Incidents: 1 in the last 24 hours (latest: explorer.average_block_time_ms — "
        "Explorer average block time spiked to 16000.0 ms (threshold 15000.0 ms))." in outcome.body
    )
    assert len(sent) == 1


def test_report_without_recent_incidents_says_none(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    _seed_metrics(db_path)
    draft_incident_note(_block_time_signal(), db_path=db_path, now_utc=REPORT_TIME - timedelta(hours=30))
    outcome = generate_morning_report(
        NightShiftConfig.from_env(root=tmp_path), db_path=db_path, send_telegram=False, now_local=REPORT_TIME
    )
    assert "Incidents: None in the last 24 hours." in outcome.body


def test_lasting_anomaly_drafts_one_incident_per_window(tmp_path: Path) -> None:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    signal = _block_time_signal()
    other = AnomalySignal("portal.healthy", "high", 0.0, 1.0, "Portal unhealthy.")
    t0 = REPORT_TIME
    for minutes in range(0, 6 * 60, 15):
        now = t0 + timedelta(minutes=minutes)
        for sig in drop_recently_reported([signal], db_path=db_path, now_utc=now):
            draft_incident_note(sig, db_path=db_path, now_utc=now)
    assert len(list_incidents(db_path)) == 1
    # A different metric is still reported, and the same one again after the window.
    assert drop_recently_reported([signal, other], db_path=db_path, now_utc=t0 + timedelta(hours=1)) == [other]
    assert drop_recently_reported([signal], db_path=db_path, now_utc=t0 + timedelta(hours=6, minutes=1)) == [signal]
