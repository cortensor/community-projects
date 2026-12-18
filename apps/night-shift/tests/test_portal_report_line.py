"""The report's Portal line states both the portal's own health check and the daily model probe.

On 7 Dec the report said "Portal: ok, 11 sessions" while the same morning's probe got no answer
from three of four models. The health check and the probe measure different things; the report
now prints both, from stored values only.
"""

from __future__ import annotations

import json
from pathlib import Path

from night_shift.agent import (
    PROBE_ANSWERED_KEY,
    PROBE_TRIED_KEY,
    add_probe_metrics,
    apply_portal_line,
    format_grounded_fallback_report,
    is_phone_report_format,
    portal_report_line,
)
from night_shift.grounding import verify_report_grounding

METRICS = {
    "explorer.total_blocks": 3205681.0,
    "explorer.transactions_today": 38379.0,
    "explorer.average_block_time_ms": 5580.0,
    "dashboard.active_nodes_5m": 19.0,
    "dashboard.total_nodes_registered": 36.0,
    "portal.healthy": 1.0,
    "portal.tracked_sessions": 11.0,
}

# The real probe of 7 Dec 2026 08:30 UTC (runs/portal-probes.jsonl on the VM), trimmed.
PROBE_7_DEC = [
    {"at": "2026-12-07T08:30:04+00:00", "model": "gemma4", "ok": False, "timed_out": True},
    {"at": "2026-12-07T08:31:34+00:00", "model": "oss-120b", "ok": False, "timed_out": False, "error": "HTTP 502"},
    {"at": "2026-12-07T08:31:40+00:00", "model": "oss-20b", "ok": True, "timed_out": False, "latency_ms": 34000},
    {"at": "2026-12-07T08:32:14+00:00", "model": "qwen", "ok": False, "timed_out": True},
]


def _runs(tmp_path: Path, records: list[dict]) -> Path:
    (tmp_path / "portal-probes.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return tmp_path


def test_probe_of_the_report_day_joins_the_metrics(tmp_path: Path) -> None:
    flat = dict(METRICS)
    add_probe_metrics(flat, _runs(tmp_path, PROBE_7_DEC), "2026-12-07")
    assert flat[PROBE_TRIED_KEY] == 4.0
    assert flat[PROBE_ANSWERED_KEY] == 1.0
    assert portal_report_line(flat) == "- Portal: health check ok, 11 sessions; model probe today: 1 of 4 models answered."


def test_yesterdays_probe_is_not_reported_as_today(tmp_path: Path) -> None:
    flat = dict(METRICS)
    add_probe_metrics(flat, _runs(tmp_path, PROBE_7_DEC), "2026-12-08")
    assert PROBE_TRIED_KEY not in flat
    assert portal_report_line(flat) == "- Portal: health check ok, 11 sessions."


def test_no_probe_file_keeps_the_health_line(tmp_path: Path) -> None:
    flat = dict(METRICS)
    add_probe_metrics(flat, tmp_path, "2026-12-07")
    assert portal_report_line(flat) == "- Portal: health check ok, 11 sessions."


def test_model_draft_gets_the_stored_line_and_stays_grounded(tmp_path: Path) -> None:
    flat = dict(METRICS)
    add_probe_metrics(flat, _runs(tmp_path, PROBE_7_DEC), "2026-12-07")
    line = portal_report_line(flat)
    draft = "\n".join(
        [
            "Cortensor Night Shift — 2026-12-07",
            "- Chain: 3205681 blocks, 38379 tx today.",
            "- Block time: 5.58s avg.",
            "- Nodes: 19 active / 36 registered.",
            "- Portal: ok, 11 sessions.",
            "What changed since yesterday: active nodes unchanged.",
            "Incidents: None in the last 24 hours.",
        ]
    )
    fixed = apply_portal_line(draft, line)
    assert line in fixed and "- Portal: ok, 11 sessions." not in fixed
    assert is_phone_report_format(fixed, "2026-12-07")
    assert verify_report_grounding(fixed, flat, extra_values=[24.0]).ok
    # A draft that dropped the Portal line gets it back before "What changed".
    dropped = "\n".join(r for r in draft.splitlines() if not r.startswith("- Portal:"))
    restored = apply_portal_line(dropped, line).splitlines()
    assert restored[4] == line and restored[5].startswith("What changed")


def test_fallback_report_carries_the_probe(tmp_path: Path) -> None:
    flat = dict(METRICS)
    add_probe_metrics(flat, _runs(tmp_path, PROBE_7_DEC), "2026-12-07")
    body = format_grounded_fallback_report("2026-12-07", flat)
    assert "- Portal: health check ok, 11 sessions; model probe today: 1 of 4 models answered." in body
    assert is_phone_report_format(body, "2026-12-07")
    degraded = dict(flat, **{"portal.healthy": 0.0})
    assert "- Portal: health check degraded, 11 sessions; model probe today: 1 of 4" in format_grounded_fallback_report("2026-12-07", degraded)
