"""Report layout check, verifier verdict parsing, and console-script lookup inside a venv."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import night_shift.agent as agent_mod
from night_shift.agent import (
    format_grounded_fallback_report,
    is_phone_report_format,
    verify_morning_report_with_subagent,
)
from night_shift.grounding import GroundingResult
from night_shift.observability import classify_event
from night_shift.openminion_ops import resolve_openminion_tool_executable

METRICS = {
    "explorer.total_blocks": 3121054.0,
    "explorer.transactions_today": 37566.0,
    "explorer.average_block_time_ms": 5600.0,
    "dashboard.active_nodes_5m": 19.0,
    "dashboard.total_nodes_registered": 36.0,
    "portal.healthy": 1.0,
    "portal.tracked_sessions": 11.0,
}


def test_template_report_passes_layout_check() -> None:
    body = format_grounded_fallback_report("2026-12-03", METRICS, status_url="https://example.test/status/")
    assert is_phone_report_format(body, "2026-12-03")


def test_raw_label_dump_fails_layout_check() -> None:
    # What the model sent on 2026-12-03: no title, no bullets, raw metric labels.
    body = "\n".join(
        [
            "2026-12-03",
            "Active Nodes (10m): 19",
            "Total Registered Nodes: 36",
            "Average Block Time: 6784ms",
            "Transactions Today: 37380",
            "What changed since yesterday: Baseline day (first recorded run).",
            "Incidents: No incidents.",
        ]
    )
    assert not is_phone_report_format(body, "2026-12-03")
    # wrong date in title also fails
    good = format_grounded_fallback_report("2026-12-03", METRICS)
    assert not is_phone_report_format(good, "2026-12-04")


def _fake_verifier(reply: str):
    def build(**_kw):
        return SimpleNamespace(run=lambda *a, **k: SimpleNamespace(text=reply, stats={"total_tokens": 5}, run_id="r1"))

    return build


def _verify(monkeypatch, reply: str):
    monkeypatch.setattr(agent_mod, "build_verifier_agent", _fake_verifier(reply))
    return verify_morning_report_with_subagent(
        "draft",
        flat_metrics=METRICS,
        baselines_summary={},
        extra_values=[],
        runtime=object(),  # only needs to be non-None
        session_id="morning-2026-12-03",
        grounding=GroundingResult(ok=True, checked_numbers=[], ungrounded_numbers=[], allowed_count=0),
    )


def test_reply_without_verdict_is_unparsed_not_approved(monkeypatch) -> None:
    out = _verify(monkeypatch, "I could not safely update the task conditions. Please restate the current task.")
    assert out.verdict == "unparsed"
    assert out.corrected is False
    assert classify_event("verifier", {"verdict": out.verdict}) == "warning"


def test_explicit_verdicts_still_parse(monkeypatch) -> None:
    assert _verify(monkeypatch, "APPROVED: all numbers match").verdict == "approved"
    assert _verify(monkeypatch, "BLOCKED: 888% is not in metrics").verdict == "blocked"


def test_console_script_found_next_to_venv_python_even_if_python_is_a_symlink(tmp_path: Path, monkeypatch) -> None:
    venv_bin = tmp_path / "venv" / ("Scripts" if sys.platform == "win32" else "bin")
    venv_bin.mkdir(parents=True)
    (venv_bin / "python").write_text("", encoding="utf-8")
    script = venv_bin / ("memctl.exe" if sys.platform == "win32" else "memctl")
    script.write_text("", encoding="utf-8")
    monkeypatch.setattr(sys, "executable", str(venv_bin / "python"))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "venv"))
    # A venv python on Linux resolves to the system interpreter outside the venv.
    real_resolve = Path.resolve
    monkeypatch.setattr(
        Path,
        "resolve",
        lambda self, strict=False: Path("/usr/bin/python3") if self.name == "python" else real_resolve(self, strict),
    )
    monkeypatch.setenv("PATH", "")
    assert resolve_openminion_tool_executable("memctl") == str(script)


def test_verifier_prompt_masks_any_report_date(monkeypatch) -> None:
    prompts: list[str] = []
    drafts: list[str] = []

    def build(**kw):
        drafts.append(kw["draft_text"])

        def run(prompt, **_k):
            prompts.append(prompt)
            return SimpleNamespace(text="APPROVED: ok", stats={}, run_id="r1")

        return SimpleNamespace(run=run)

    monkeypatch.setattr(agent_mod, "build_verifier_agent", build)
    draft = format_grounded_fallback_report("2027-01-15", METRICS)
    verify_morning_report_with_subagent(
        draft,
        flat_metrics=METRICS,
        baselines_summary={},
        extra_values=[],
        runtime=object(),
        session_id="morning-2027-01-15",
        grounding=GroundingResult(ok=True, checked_numbers=[], ungrounded_numbers=[], allowed_count=0),
    )
    assert "2027-01-15" not in drafts[0]
    assert "Cortensor Night Shift — <REPORT_DATE>" in drafts[0]
    # The request the entry step must quote stays one short line; the data comes from tools.
    assert prompts[0] == agent_mod.VERIFIER_REQUEST
    assert len(prompts[0]) < 200 and "{" not in prompts[0]


def test_template_writes_block_time_like_the_model_does() -> None:
    body = format_grounded_fallback_report("2026-12-04", dict(METRICS, **{"explorer.average_block_time_ms": 5000.0}))
    assert "- Block time: 5s avg." in body
    body = format_grounded_fallback_report("2026-12-04", dict(METRICS, **{"explorer.average_block_time_ms": 6784.0}))
    assert "- Block time: 6.78s avg." in body


def _record_nodes(db_path: Path, at: str, nodes: float, tx_today: float, blocks: float) -> None:
    from night_shift.storage import record_snapshot

    record_snapshot(
        db_path,
        collected_at=at,
        source="dashboard_active_nodes",
        endpoint="/active-nodes-count",
        status_code=200,
        latency_ms=10.0,
        ok=True,
        metrics={
            "dashboard.active_nodes_5m": nodes,
            "explorer.transactions_today": tx_today,
            "explorer.total_blocks": blocks,
        },
    )


def test_since_yesterday_compares_with_the_previous_report_not_midnight(tmp_path: Path) -> None:
    """Field case 4 Dec 2026: 19 active nodes at both 09:00 reports, 18 at 23:55 in between."""
    from datetime import datetime, timezone

    from night_shift.agent import compute_yesterday_deltas, previous_report_metrics
    from night_shift.storage import init_db, save_report

    db = tmp_path / "ns.db"
    init_db(db)
    _record_nodes(db, "2026-12-03T09:02:28+00:00", 19.0, 37380.0, 3133000.0)
    save_report(db, created_at="2026-12-03T09:02:42+00:00", report_date="2026-12-03", body="x",
                grounding_ok=True, grounding_details={}, delivered=True)
    _record_nodes(db, "2026-12-03T23:55:54+00:00", 18.0, 36100.0, 3143000.0)
    _record_nodes(db, "2026-12-04T09:14:22+00:00", 19.0, 36996.0, 3150413.0)

    prev = previous_report_metrics(db, report_date="2026-12-04",
                                   now_utc=datetime(2026, 12, 4, 9, 14, 30, tzinfo=timezone.utc))
    line, _ = compute_yesterday_deltas(
        {"dashboard.active_nodes_5m": 19.0, "explorer.transactions_today": 36996.0, "explorer.total_blocks": 3150413.0},
        prev,
    )
    assert prev["dashboard.active_nodes_5m"] == 19.0
    assert "active nodes unchanged" in line
    assert "tx today -384" in line
    assert "blocks +17413" in line


def test_since_yesterday_without_a_previous_report_uses_24_hours_ago(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    from night_shift.agent import compute_yesterday_deltas, previous_report_metrics
    from night_shift.storage import init_db

    db = tmp_path / "ns.db"
    init_db(db)
    _record_nodes(db, "2026-12-03T08:50:00+00:00", 17.0, 30000.0, 3000000.0)
    _record_nodes(db, "2026-12-03T23:55:00+00:00", 25.0, 31000.0, 3010000.0)
    prev = previous_report_metrics(db, report_date="2026-12-04",
                                   now_utc=datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc))
    assert prev["dashboard.active_nodes_5m"] == 17.0
    line, _ = compute_yesterday_deltas({"dashboard.active_nodes_5m": 19.0}, prev)
    assert "active nodes +2" in line


def test_first_day_on_a_fresh_database_says_baseline(tmp_path: Path) -> None:
    """Field case 3 Dec 2026: the VM's first reading was 06:37, so 09:00 had nothing older."""
    from datetime import datetime, timezone

    from night_shift.agent import compute_yesterday_deltas, previous_report_metrics
    from night_shift.storage import init_db

    db = tmp_path / "ns.db"
    init_db(db)
    _record_nodes(db, "2026-12-03T06:37:27+00:00", 19.0, 37000.0, 3130000.0)
    prev = previous_report_metrics(db, report_date="2026-12-03",
                                   now_utc=datetime(2026, 12, 3, 9, 2, tzinfo=timezone.utc))
    assert prev == {}
    line, _ = compute_yesterday_deltas({"dashboard.active_nodes_5m": 19.0}, prev)
    assert line == "What changed since yesterday: Baseline day (first recorded run)."


def test_metrics_as_of_treats_z_and_offset_as_the_same_instant(tmp_path: Path) -> None:
    from night_shift.storage import get_metrics_as_of, init_db

    db = tmp_path / "ns.db"
    init_db(db)
    _record_nodes(db, "2026-12-01T12:00:00Z", 18.0, 1.0, 100.0)
    assert get_metrics_as_of(db, at_iso="2026-12-01T12:00:00+00:00")["dashboard.active_nodes_5m"] == 18.0
    assert get_metrics_as_of(db, at_iso="2026-12-01T11:59:59+00:00") == {}
