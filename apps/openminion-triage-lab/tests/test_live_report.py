from __future__ import annotations

import json
from pathlib import Path

import pytest

from openminion_triage.diagnostics import EXERCISED, SKIPPED

LIVE_REPORT = Path(__file__).resolve().parents[1] / "reports" / "diagnostics-live.json"

LIVE_PROBE_STATUS = {
    "agent_creation_instructions": EXERCISED,
    "agent_creation_tools": EXERCISED,
    "agent_creation_forced_tools": EXERCISED,
    "custom_read_only_tool_scope": EXERCISED,
    "tool_idempotency": EXERCISED,
    "plain_turn": EXERCISED,
    "session_id_pinning": EXERCISED,
    "run_state_and_stats": EXERCISED,
    "output_type_validation": EXERCISED,
    "agent_output_validation_error": SKIPPED,
    "forced_tools": EXERCISED,
    "subagent_delegation": EXERCISED,
    "provider_error_path": EXERCISED,
    "turn_timeout_path": EXERCISED,
    "tool_execution": EXERCISED,
    "delegated_memory": SKIPPED,
    "unknown_agent_profile": EXERCISED,
    "error_classification": EXERCISED,
}


@pytest.fixture(scope="module")
def live_report() -> dict:
    if not LIVE_REPORT.exists():
        pytest.skip("no live diagnostics report was recorded")
    return json.loads(LIVE_REPORT.read_text(encoding="utf-8"))


def test_the_live_report_names_the_provider_and_the_mode(live_report: dict) -> None:
    assert live_report["provider"] == "openai"
    assert live_report["model"] == "gpt-6.2-sol"
    assert live_report["mode"] == "live"
    assert live_report["generated_at"]


def test_every_live_probe_status_is_pinned(live_report: dict) -> None:
    recorded = {probe["name"]: probe["status"] for probe in live_report["probes"]}
    assert recorded == LIVE_PROBE_STATUS


def test_the_live_report_has_no_failed_probe(live_report: dict) -> None:
    statuses = [probe["status"] for probe in live_report["probes"]]
    assert "failed" not in statuses


def test_the_live_report_records_a_completed_run(live_report: dict) -> None:
    completed = [run for run in live_report["runs"] if run.get("run_state") == "completed"]
    assert completed
    decision_runs = [run for run in completed if run.get("decision")]
    assert decision_runs
    assert decision_runs[0]["decision"]["issue_id"] == "ISS-101"


def test_the_live_report_records_a_tool_observation(live_report: dict) -> None:
    observations = [
        observation
        for run in live_report["runs"]
        for observation in run.get("observations", [])
    ]
    assert observations
    assert observations[0]["tool"] == "read_issue"
