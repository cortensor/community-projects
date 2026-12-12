"""Reproducible verification tests for genuine OpenMinion 0.1.26 SDK findings.

Every test here verifies an empirical behavior observed directly against
``openminion==0.1.26`` (matching ``SDK_FEEDBACK_AND_TESTS.md`` and ``patches/``).
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel

import openminion
from openminion import Agent, AgentOutputValidationError, Handoff
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.modules.llm.schemas import LLMRequest, Message

from minion_audit.probe import run_sdk_probe


class _VerdictSchema(BaseModel):
    decision: str
    reason: str


def test_openminion_version_pinned_0_1_x() -> None:
    assert str(openminion.__version__).startswith("0.1.")


def test_bug_01a_handoff_whitespace_instructions_raises_index_error() -> None:
    """Reproduces BUG-01A in openminion/api/handoff.py:Handoff.resolved_description."""
    peer = Agent(name="peer", instructions="   \n  ")
    handoff = Handoff(target=peer)
    with pytest.raises(IndexError):
        handoff.resolved_description()


def test_bug_01b_handoff_whitespace_overrides_return_empty_strings() -> None:
    """Reproduces BUG-01B in openminion/api/handoff.py:resolved_name & resolved_description."""
    peer = Agent(name="peer", instructions="Valid instructions")
    assert Handoff(target=peer, description="   ").resolved_description() == ""
    assert Handoff(target=peer, name="   ").resolved_name() == ""

    ws_peer = Agent(name="   ")
    assert Handoff(target=ws_peer).resolved_name() == "transfer_to_   "


def test_bug_02_agent_coerce_output_stops_at_first_non_matching_json_object() -> None:
    """Reproduces BUG-02 in openminion/api/agent.py:_extract_json_object & _coerce_output."""
    agent = Agent(output_type=_VerdictSchema)
    prose = (
        'Tool metadata: {"status": "ok"}. '
        'Final verdict: {"decision": "approve", "reason": "all checks passed"}'
    )
    with pytest.raises(AgentOutputValidationError):
        agent._coerce_output(prose)


def test_bug_03_cortensor_provider_zero_empty_attempts_raises_assertion_error() -> None:
    """Reproduces BUG-03 in CortensorProvider.complete when empty_result_max_attempts <= 0."""
    provider = CortensorProvider()
    req = LLMRequest(messages=[Message(role="user", content="ping")], model="gpt-oss-20b")
    try:
        with pytest.raises(AssertionError):
            provider.complete(
                req,
                {
                    "model": "gpt-oss-20b",
                    "base_url": "http://127.0.0.1:8080/api/v2/completions",
                    "empty_result_max_attempts": 0,
                },
            )
    finally:
        provider.close()


def test_sdk_probe_runs_cleanly_and_reports_findings() -> None:
    report = run_sdk_probe(include_runtime_boot=True)
    by_id = {c.check_id: c for c in report.checks}
    assert by_id["BB-01"].status == "PASS"
    assert by_id["BB-02"].status == "PASS"
    assert by_id["BB-03"].status == "PASS"
    assert by_id["BB-04"].status == "PASS"
    assert by_id["BUG-01A"].status == "BUG_REPRODUCED"
    assert by_id["BUG-01B"].status == "BUG_REPRODUCED"
    assert by_id["BUG-02"].status == "BUG_REPRODUCED"
    assert by_id["KNOWN-949"].status == "BUG_REPRODUCED"
    assert by_id["DX-01"].status == "WARN"
