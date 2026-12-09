from __future__ import annotations

from openminion_triage.diagnostics import EXERCISED, FAILED, SKIPPED, DiagnosticsReport


def test_report_counts_probe_statuses() -> None:
    report = DiagnosticsReport(provider="echo", model="echo")
    report.record("a", EXERCISED, "ok")
    report.record("b", FAILED, "boom")
    report.record("c", SKIPPED, "needs a real provider")
    assert report.exercised_count == 1
    assert report.failed_count == 1
    assert len(report.probes) == 3


def test_rough_edges_are_deduplicated() -> None:
    report = DiagnosticsReport()
    report.add_rough_edge("same")
    report.add_rough_edge("same")
    report.add_rough_edge("other")
    assert report.rough_edges == ["same", "other"]


def test_markdown_contains_the_probe_table() -> None:
    report = DiagnosticsReport(provider="echo", model="echo")
    report.record("plain_turn", EXERCISED, "session abc")
    report.add_rough_edge("edge one")
    markdown = report.to_markdown()
    assert "| plain_turn | exercised | session abc |" in markdown
    assert "edge one" in markdown
    assert "provider: `echo`" in markdown


def test_a_saved_report_loads_back_with_its_runs_and_rough_edges() -> None:
    report = DiagnosticsReport(provider="openai", model="m", mode="live", sdk_version="0.1.24")
    report.record("a", EXERCISED, "ok")
    report.record("b", SKIPPED, "not reachable")
    report.add_run({"issue_id": "ISS-101", "run_state": "completed"})
    report.add_run({"issue_id": "ISS-102", "run_state": "completed"})
    report.add_rough_edge("an edge")
    loaded = DiagnosticsReport.from_dict(report.to_dict())
    assert loaded.to_dict() == report.to_dict()
    assert "- agent runs: 2" in loaded.to_markdown()


def test_json_payload_round_trips_the_summary() -> None:
    report = DiagnosticsReport()
    report.record("a", EXERCISED, "ok")
    payload = report.to_dict()
    assert payload["summary"]["probes"] == 1
    assert payload["summary"]["exercised"] == 1
    assert payload["probes"][0]["name"] == "a"
