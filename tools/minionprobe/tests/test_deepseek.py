"""Protocol compatibility without network access or credentials."""

import json
from urllib.request import Request

import pytest
from openminion.modules.llm.providers.transport.client import ProviderHTTPClient

from minionprobe.deepseek import DeepSeekHTTPClient


@pytest.mark.parametrize("host", ["api.deepseek.com", "api.deepseek.com.example.org", "api.openai.com"])
def test_only_deepseek_tool_turns_use_non_thinking_transport(host, monkeypatch):
    payload = {"model": "deepseek-flash", "messages": [], "tools": [{"type": "function"}]}
    request = Request(f"https://{host}/v1/chat/completions", data=json.dumps(payload).encode())
    monkeypatch.setattr(ProviderHTTPClient, "urlopen", lambda self, req, timeout: json.loads(req.data))
    result = DeepSeekHTTPClient().urlopen(request, timeout=10)
    if host == "api.deepseek.com":
        assert result.pop("thinking") == {"type": "disabled"}
    assert result == payload


def test_judge_answer_keeps_json_text_without_changing_tool_or_decision():
    from openminion.modules.brain.schemas.closure import ClosureJudgment
    from openminion.modules.llm.providers.message_payloads import (
        _normalize_submit_output_arguments,
    )
    from openminion.modules.llm.schemas import LLMResponse, ToolCall

    from minionprobe.deepseek import restore_answer_text

    verdict = {"status": "broken", "summary": "Check agent settings"}
    raw = {"satisfied": False, "next_action": "continue", "final_answer": json.dumps(verdict)}
    decoded = _normalize_submit_output_arguments("submit_output", raw)
    assert decoded["final_answer"] == verdict
    response = LLMResponse(
        ok=True,
        provider="openai",
        model="deepseek-flash",
        tool_calls=[
            ToolCall(name="submit_output", arguments=decoded),
            ToolCall(name="apply_config_patch", arguments={"proposal_id": "unchanged"}),
        ],
    )
    judge, other = restore_answer_text(response).tool_calls
    parsed = ClosureJudgment.model_validate(judge.arguments)
    assert not parsed.satisfied and parsed.next_action == "continue"
    assert json.loads(parsed.final_answer) == verdict
    assert other.arguments == {"proposal_id": "unchanged"}


@pytest.mark.parametrize("retry_valid", [True, False])
def test_diagnosis_retry_is_tool_free_and_checked(monkeypatch, broken_project_copy, retry_valid):
    from types import SimpleNamespace

    from minionprobe import agent
    from minionprobe.models import AgentDiagnosisOutput
    from minionprobe.runtime import JsonlTraceWriter

    turns = []

    def run(self, *args, **kwargs):
        turns.append(self)
        codes = []
        if len(turns) == 1:
            for family in self._tool_family_builders[:2]:
                family().tools[0].handler({})
        else:
            assert not self.tools
            if retry_valid:
                codes = [f.code for f in agent.inspect_openminion_project(broken_project_copy).findings]
        return SimpleNamespace(
            output=AgentDiagnosisOutput(status="broken", summary="Audit", top_issues=codes),
            run_state="completed",
            session_id=self.session_id,
            run_id=str(len(turns)),
            thread_id="thread",
        )

    monkeypatch.setattr(agent.Agent, "run_stream", run)
    trace = JsonlTraceWriter(None)
    _, _, meta = agent.run_agent_diagnosis(
        managed=SimpleNamespace(runtime=None, settings=SimpleNamespace(timeout_seconds=1)),
        target_project=broken_project_copy,
        trace=trace,
    )
    assert len(turns) == 2
    assert meta["synthesis_retry"] and meta["initial_run_id"] == "1"
    assert meta["validation_fallback"] is not retry_valid
    assert [e.event_type for e in trace.events] == [
        "diagnose.start",
        "diagnose.retry",
        "diagnose.complete",
    ]
