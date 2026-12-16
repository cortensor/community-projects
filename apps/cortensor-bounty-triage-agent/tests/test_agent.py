"""Unit and regression tests for Cortensor Bounty & PR Triage Agent."""

import pytest

from agent import (
    TriageReport,
    _extract_json_verdict,
    build_config,
    create_triage_agent,
    fetch_github_issue,
)


def test_agent_creation():
    agent = create_triage_agent()
    assert agent.name == "bounty-triage-agent"
    assert agent.output_type is TriageReport
    assert len(agent.tools) == 1


def test_triage_report_schema():
    report = TriageReport(
        repo="Feel-ix-343/markdown-oxide",
        issue_number=541,
        verdict="GO",
        competition_level="LOW",
        summary="Open issue with zero comments and zero competition signals.",
    )
    assert report.verdict == "GO"
    assert report.competition_level == "LOW"


def test_fetch_github_issue_tool_metadata():
    assert callable(fetch_github_issue)


def test_build_config_sets_provider_level_model():
    """Regression test for OpenMinion 0.1.27 silent drop of agents.default.model."""
    cfg = build_config(
        workspace=".",
        model="custom-test-model",
        base_url="http://127.0.0.1:7863/v1",
        api_key="test-key",
    )
    assert cfg.providers.openai.model == "custom-test-model"
    assert cfg.providers.openai.base_url == "http://127.0.0.1:7863/v1"


def test_extract_json_verdict_nested_dict():
    payload = {
        "status": "completed",
        "messages": [
            {
                "role": "assistant",
                "text": (
                    '{"repo":"Feel-ix-343/markdown-oxide","issue_number":274,'
                    '"verdict":"SKIP","competition_level":"HIGH",'
                    '"summary":"High competition with 16 signals."}'
                ),
            }
        ],
    }
    parsed, raw = _extract_json_verdict(payload)
    assert parsed is not None
    assert parsed.verdict == "SKIP"
    assert parsed.competition_level == "HIGH"
    assert '"verdict":"SKIP"' in raw


def test_extract_json_verdict_returns_none_on_refusal():
    payload = {"reply": "I could not safely update the task conditions."}
    parsed, raw = _extract_json_verdict(payload)
    assert parsed is None
    assert raw == ""
