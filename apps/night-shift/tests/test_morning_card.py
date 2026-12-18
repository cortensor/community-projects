"""Morning chart card: rendered once per report day, Telegram's answer is read and logged."""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from PIL import Image

from night_shift.config import NightShiftConfig
from night_shift.morning_card import send_morning_card
from night_shift.storage import connect_db, init_db

NOW = datetime(2026, 12, 5, 9, 15, tzinfo=timezone.utc)


def _setup(tmp_path: Path, monkeypatch, *, report_date: str | None = "2026-12-05") -> NightShiftConfig:
    monkeypatch.setenv("NIGHT_SHIFT_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("NIGHT_SHIFT_DB_PATH", str(tmp_path / "night_shift.db"))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:AAtesttoken")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "@test_channel")
    monkeypatch.setenv("PUBLIC_STATUS_URL", "")
    cfg = NightShiftConfig.from_env(root=tmp_path)
    init_db(cfg.db_path)
    with connect_db(cfg.db_path) as conn:
        for i in reversed(range(120)):
            at = (NOW - timedelta(minutes=15 * i)).isoformat()
            conn.execute("INSERT INTO metrics (metric_name, metric_value, collected_at, source) VALUES (?, ?, ?, ?)",
                         ("dashboard.active_nodes_5m", 18 + (i % 2), at, "dashboard"))
            conn.execute("INSERT INTO metrics (metric_name, metric_value, collected_at, source) VALUES (?, ?, ?, ?)",
                         ("explorer.average_block_time_ms", 5000 + 100 * (i % 5), at, "explorer"))
        if report_date:
            conn.execute(
                "INSERT INTO reports (created_at, report_date, body, grounding_ok, grounding_details) VALUES (?, ?, ?, 1, '{}')",
                (NOW.isoformat(), report_date, f"Cortensor Night Shift — {report_date}\n- Chain: 3150413 blocks"),
            )
        conn.commit()
    return cfg


def _telegram(sent: list[httpx.Request], *, ok: bool = True) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if ok:
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})
        return httpx.Response(400, json={"ok": False, "description": "Bad Request: not enough rights"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_card_is_posted_once_per_report_day(tmp_path, monkeypatch) -> None:
    cfg = _setup(tmp_path, monkeypatch)
    sent: list[httpx.Request] = []

    first = send_morning_card(cfg, automatic_restarts=0, client=_telegram(sent), now=NOW)
    second = send_morning_card(cfg, automatic_restarts=0, client=_telegram(sent), now=NOW)

    assert first["ok"] and first["message_id"] == 77
    assert second["status"] == "already_sent"
    assert len(sent) == 1
    req = sent[0]
    assert req.url.path.endswith("/sendPhoto")
    body = req.read()
    png = body[body.index(b"\x89PNG"):]
    image = Image.open(io.BytesIO(png))
    assert image.size == (1200, 675)
    assert b"Cortensor Night Shift \xe2\x80\x94 2026-12-05 \xc2\xb7 last 24 hours" in body


def test_no_card_before_todays_report(tmp_path, monkeypatch) -> None:
    cfg = _setup(tmp_path, monkeypatch, report_date="2026-12-04")
    sent: list[httpx.Request] = []

    result = send_morning_card(cfg, client=_telegram(sent), now=NOW)

    assert result["status"] == "no_report_today"
    assert sent == []


def test_a_refused_card_is_logged_and_retried_next_run(tmp_path, monkeypatch) -> None:
    cfg = _setup(tmp_path, monkeypatch)
    sent: list[httpx.Request] = []

    refused = send_morning_card(cfg, client=_telegram(sent, ok=False), now=NOW)
    retried = send_morning_card(cfg, client=_telegram(sent), now=NOW)

    assert not refused["ok"] and "not enough rights" in refused["error"]
    assert retried["ok"]
    lines = [json.loads(x) for x in (cfg.runs_dir / "morning-cards.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [x["ok"] for x in lines] == [False, True]


def test_axis_labels_never_repeat_when_the_range_is_one_node():
    from night_shift.charts import axis_ticks
    from night_shift.morning_card import _fmt

    labels = [label for _, label in axis_ticks(18.0, 19.0, _fmt)]
    assert labels == ["18.0", "18.5", "19.0"]
    assert [label for _, label in axis_ticks(3.0, 9.0, _fmt)] == ["3.0", "6.0", "9.0"]
    assert [label for _, label in axis_ticks(100.0, 300.0)] == ["100", "200", "300"]
