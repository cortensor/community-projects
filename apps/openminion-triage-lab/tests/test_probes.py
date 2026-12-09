from __future__ import annotations

from pathlib import Path

import pytest

from openminion_triage.diagnostics import EXERCISED, FAILED, SKIPPED
from openminion_triage.probes import run_probes
from openminion_triage.store import IssueStore

OFFLINE_PROBE_STATUS = {
    "agent_creation_instructions": EXERCISED,
    "agent_creation_tools": EXERCISED,
    "agent_creation_forced_tools": EXERCISED,
    "custom_read_only_tool_scope": EXERCISED,
    "tool_idempotency": EXERCISED,
    "plain_turn": EXERCISED,
    "session_id_pinning": EXERCISED,
    "run_state_and_stats": EXERCISED,
    "output_type_validation": FAILED,
    "agent_output_validation_error": EXERCISED,
    "forced_tools": EXERCISED,
    "subagent_delegation": EXERCISED,
    "provider_error_path": EXERCISED,
    "turn_timeout_path": EXERCISED,
    "tool_execution": SKIPPED,
    "delegated_memory": SKIPPED,
    "unknown_agent_profile": EXERCISED,
    "error_classification": EXERCISED,
}


@pytest.fixture(scope="module")
def report(store: IssueStore, config_path: Path):
    return run_probes(store, config_path)


def test_every_probe_claim_is_pinned_by_a_test(report) -> None:
    recorded = {probe.name: probe.status for probe in report.probes}
    assert recorded == OFFLINE_PROBE_STATUS


def test_every_probe_records_a_detail(report) -> None:
    for probe in report.probes:
        assert probe.detail.strip(), probe.name


def test_the_probe_report_names_the_provider_and_the_mode(report) -> None:
    assert report.provider == "echo"
    assert report.model == "echo"
    assert report.mode == "offline"
    assert report.generated_at


def test_the_offline_report_counts_the_statuses(report) -> None:
    assert report.exercised_count == 15
    assert report.failed_count == 1
    assert report.skipped_count == 2


def test_the_structured_probe_stays_failed_on_the_echo_provider(report) -> None:
    probe = next(p for p in report.probes if p.name == "output_type_validation")
    assert probe.status == FAILED
    assert "TriageDecision" in probe.detail


def test_the_error_paths_were_really_exercised(report) -> None:
    provider = next(p for p in report.probes if p.name == "provider_error_path")
    timeout = next(p for p in report.probes if p.name == "turn_timeout_path")
    validation = next(p for p in report.probes if p.name == "agent_output_validation_error")
    assert provider.status == EXERCISED
    assert "ProviderError" in provider.detail
    assert timeout.status == EXERCISED
    assert "TurnTimeoutError" in timeout.detail
    assert validation.status == EXERCISED
    assert "AgentOutputValidationError" in validation.detail


def test_the_skipped_probes_explain_why(report) -> None:
    tool_execution = next(p for p in report.probes if p.name == "tool_execution")
    delegated_memory = next(p for p in report.probes if p.name == "delegated_memory")
    assert tool_execution.status == SKIPPED
    assert "echo provider" in tool_execution.detail
    assert delegated_memory.status == SKIPPED
    assert "not bindable" in delegated_memory.detail


def test_the_probe_report_records_the_rough_edges(report) -> None:
    assert report.rough_edges
    joined = " ".join(report.rough_edges)
    assert "echo provider" in joined
    assert "configuration from a file" in joined


def test_the_probe_markdown_renders_the_table(report) -> None:
    markdown = report.to_markdown()
    assert "| plain_turn | exercised |" in markdown
    assert "skipped" in markdown
