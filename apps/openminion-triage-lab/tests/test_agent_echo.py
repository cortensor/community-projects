from __future__ import annotations

from pathlib import Path

import pytest

from openminion_triage.agent import run_triage
from openminion_triage.store import IssueStore

TURN_TIMEOUT_SECONDS = 300.0


def test_offline_plain_turn_completes(store: IssueStore, config_path: Path) -> None:
    run = run_triage(
        store, config_path, "ISS-101", structured=False, timeout_seconds=TURN_TIMEOUT_SECONDS
    )
    assert run.error is None
    assert run.text
    assert run.session_id
    assert run.tools == ["read_issue", "list_issues", "issue_stats"]
    assert run.provider == "echo"


def test_session_id_is_pinned_when_supplied(store: IssueStore, config_path: Path) -> None:
    run = run_triage(
        store,
        config_path,
        "ISS-101",
        session_id="pinned-session",
        structured=False,
        timeout_seconds=TURN_TIMEOUT_SECONDS,
    )
    assert run.session_id == "pinned-session"


def test_structured_output_fails_on_the_echo_provider(
    store: IssueStore, config_path: Path
) -> None:
    run = run_triage(
        store, config_path, "ISS-101", structured=True, timeout_seconds=TURN_TIMEOUT_SECONDS
    )
    assert run.error_kind == "output_validation"
    assert run.error_class == "AgentOutputValidationError"
    assert run.error is not None


def test_the_run_reports_the_state_and_the_stats(
    store: IssueStore, config_path: Path
) -> None:
    run = run_triage(
        store, config_path, "ISS-101", structured=False, timeout_seconds=TURN_TIMEOUT_SECONDS
    )
    assert run.run_state == "completed"
    assert run.stats["llm_calls"] >= 1
    assert "tool_calls" in run.stats
    assert run.metadata["provider"] == "echo"


def test_unknown_issue_is_rejected_before_the_agent_runs(
    store: IssueStore, config_path: Path
) -> None:
    with pytest.raises(KeyError):
        run_triage(store, config_path, "ISS-999", structured=False)
