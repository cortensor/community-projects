"""The public status page counts only dated run folders and shows process starts."""

from __future__ import annotations

import json
from pathlib import Path

from night_shift.status_page import collect_status_data
from night_shift.storage import init_db


def _write(path: Path, events: list[dict]) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")


def test_only_dated_run_folders_are_counted(tmp_path: Path) -> None:
    db = tmp_path / "night_shift.db"
    init_db(db)
    runs = tmp_path / "runs"
    _write(runs / "2026-12-03", [
        {"event_type": "supervisor_start"},
        {"event_type": "collect", "ok": True},
        {"event_type": "collect", "ok": False},
        {"event_type": "restart"},
    ])
    _write(runs / "sample-soak", [{"event_type": "collect", "ok": True}] * 5)
    _write(runs / "2026-12-03-faults", [{"event_type": "restart"}])

    data = collect_status_data(db_path=db, runs_dir=runs)

    assert [row["date"] for row in data["daily_timeline"]] == ["2026-12-03"]
    row = data["daily_timeline"][0]
    assert (row["collections_ok"], row["collections_failed"], row["starts"]) == (1, 1, 1)
    assert data["process_starts"] == 1
    assert data["restarts"] == 1


def test_unattended_banner_counts_from_first_and_last_start(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    from night_shift.status_page import render_status_html

    db = tmp_path / "night_shift.db"
    init_db(db)
    runs = tmp_path / "runs"
    _write(runs / "2026-12-03", [
        {"ts": "2026-12-03T06:37:27+00:00", "event_type": "supervisor_start"},
        {"ts": "2026-12-03T08:02:05+00:00", "event_type": "supervisor_start"},
    ])
    _write(runs / "2026-12-04", [
        {"ts": "2026-12-04T23:11:22+00:00", "event_type": "supervisor_start"},
        {"ts": "2026-12-04T23:20:00+00:00", "event_type": "portal_compare", "portal_ok": True},
    ])
    (runs / "heartbeat.json").write_text(json.dumps({"ts": "2026-12-05T07:44:22+00:00", "cycle": 201}), encoding="utf-8")
    (runs / "supervisor_state.json").write_text(json.dumps({"total_cycles": 201, "portal_requests_served": 0}), encoding="utf-8")

    now = datetime(2026, 12, 5, 7, 50, tzinfo=timezone.utc)
    data = collect_status_data(db_path=db, runs_dir=runs, automatic_restarts=0, now=now)
    u = data["unattended"]

    assert u["running_since"].startswith("2026-12-03T06:37")
    assert u["hands_off_since"].startswith("2026-12-04T23:11")
    assert u["running_hours"] == 49.2
    assert u["collection_cycles"] == 201
    assert u["automatic_restarts"] == 0
    assert u["stale"] is False
    # A Portal comparison in the run logs counts even when the saved counter says 0.
    assert data["portal_requests_served_this_week"] == 1

    page = render_status_html(data)
    assert "RUNNING · up 2 d 1 h · 201 collection cycles · 0 crash restarts · last collection 07:44 UTC" in page
    assert "Hands-off for 9 h since the last deploy" in page


def test_unattended_banner_turns_red_without_a_recent_heartbeat(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    from night_shift.status_page import render_status_html

    db = tmp_path / "night_shift.db"
    init_db(db)
    runs = tmp_path / "runs"
    _write(runs / "2026-12-05", [{"ts": "2026-12-05T00:00:00+00:00", "event_type": "supervisor_start"}])
    (runs / "heartbeat.json").write_text(json.dumps({"ts": "2026-12-05T01:00:00+00:00"}), encoding="utf-8")

    now = datetime(2026, 12, 5, 3, 0, tzinfo=timezone.utc)
    data = collect_status_data(db_path=db, runs_dir=runs, now=now)

    assert data["unattended"]["stale"] is True
    assert data["unattended"]["automatic_restarts"] is None
    page = render_status_html(data)
    assert 'class="banner stale"' in page
    assert "NO HEARTBEAT" in page and "n/a crash restarts" in page


def test_charts_plot_seven_days_of_collections_and_mark_deploys(tmp_path: Path) -> None:
    from datetime import datetime, timedelta, timezone

    from night_shift.status_page import render_status_html
    from night_shift.storage import connect_db

    db = tmp_path / "night_shift.db"
    init_db(db)
    now = datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc)
    with connect_db(db) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(metrics)")]
        assert {"metric_name", "metric_value", "collected_at"} <= set(cols)
        for i in reversed(range(10 * 96)):  # oldest first, as the collector writes them
            at = (now - timedelta(minutes=15 * i)).isoformat()
            conn.execute(
                "INSERT INTO metrics (metric_name, metric_value, collected_at, source) VALUES (?, ?, ?, ?)",
                ("dashboard.active_nodes_5m", 60 + (i % 3), at, "dashboard"),
            )
            conn.execute(
                "INSERT INTO metrics (metric_name, metric_value, collected_at, source) VALUES (?, ?, ?, ?)",
                ("explorer.average_block_time_ms", 2100.0, at, "explorer"),
            )
        conn.commit()
    runs = tmp_path / "runs"
    _write(runs / "2026-12-04", [{"ts": "2026-12-04T23:11:22+00:00", "event_type": "supervisor_start"}])

    data = collect_status_data(db_path=db, runs_dir=runs, now=now)
    series = data["chart_series"]

    # Only the last seven days are drawn, one point per collection.
    assert len(series["active_nodes"]) == 7 * 96 + 1
    assert series["block_time_s"][-1][1] == 2.1
    page = render_status_html(data)
    assert "Active Cortensor nodes (5 min)" in page
    assert "latest 2.1 s" in page
    assert "stroke-dasharray" in page  # the 4 Dec 23:11 deploy
    assert "<polyline" in page and "<script" not in page


def test_field_log_from_the_repo_is_shown_newest_first(tmp_path: Path) -> None:
    from night_shift.status_page import render_status_html

    db = tmp_path / "night_shift.db"
    init_db(db)
    runs = tmp_path / "runs"
    runs.mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "field-log.json").write_text(json.dumps({"entries": [
        {"seen_at": "2026-12-04T16:02Z", "source": "run log", "saw": "Explorer slow <15 s>", "did": "Retry once",
         "result": "Next cycle normal", "fixed_at": "2026-12-04T16:30Z", "commit": "30d0160"},
    ]}), encoding="utf-8")

    page = render_status_html(collect_status_data(db_path=db, runs_dir=runs))

    assert "Field log: what went wrong on the live run" in page
    assert "04 Dec 16:02 UTC · run log" in page
    assert "Explorer slow &lt;15 s&gt;" in page
    assert "commit/30d0160" in page


def test_the_real_field_log_parses_and_every_entry_is_complete() -> None:
    path = Path(__file__).resolve().parents[1] / "docs" / "field-log.json"
    entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
    assert len(entries) >= 9
    for e in entries:
        assert all(e.get(k) for k in ("seen_at", "source", "saw", "did", "result", "fixed_at", "commit"))


def test_day_table_links_each_morning_report(tmp_path: Path) -> None:
    from night_shift.status_page import render_status_html

    db = tmp_path / "night_shift.db"
    init_db(db)
    runs = tmp_path / "runs"
    _write(runs / "2026-12-08", [{"event_type": "collect", "ok": True}])
    _write(runs / "2026-12-09", [{"event_type": "collect", "ok": True}])
    (runs / "morning-cards.jsonl").write_text(
        json.dumps({"at": "2026-12-09T09:10:28+00:00", "report_date": "2026-12-09", "ok": True, "message_id": 14}) + "\n"
        + json.dumps({"at": "2026-12-08T09:10:11+00:00", "report_date": "2026-12-08", "ok": False, "message_id": None}) + "\n",
        encoding="utf-8",
    )
    data = collect_status_data(db_path=db, runs_dir=runs)
    rows = {r["date"]: r for r in data["daily_timeline"]}
    assert rows["2026-12-09"]["report_url"] == "https://t.me/cortensor_night_shift/14"
    assert "report_url" not in rows["2026-12-08"]
    page = render_status_html(data)
    assert 'href="https://t.me/cortensor_night_shift/14"' in page
    assert "posted 09:10 UTC" in page
