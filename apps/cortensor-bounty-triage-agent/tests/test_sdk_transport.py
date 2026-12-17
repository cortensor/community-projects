"""Offline end-to-end exercise of the installed SDK. No model inference."""

import asyncio
import json

import httpx

import agent
from replay import replay


def test_runtime_recovers_from_clarification_at_http_boundary(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENMINION_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("OPENMINION_MODEL", "fixture-model")
    monkeypatch.setenv("OPENMINION_API_KEY", "fixture")
    requests = []
    report = dict(
        repo="demo/repo",
        issue_number=42,
        verdict="GO",
        competition_level="LOW",
        summary="Reproduce the indexing problem before asking for scope.",
    )

    def send(self, request, **kwargs):
        if request.method == "GET":
            assert (
                str(request.url) == "https://api.github.com/repos/demo/repo/issues/42"
            )
            return httpx.Response(
                200,
                request=request,
                json=dict(title="Indexing problem", state="open", comments=0),
            )
        assert request.method == "POST"
        assert str(request.url) == "http://127.0.0.1:1/v1/chat/completions"
        body = json.loads(request.content)
        assert body["model"] == "fixture-model"
        messages = json.dumps(body["messages"])
        retry = "Classify one GitHub record" in messages
        requests.append(retry)
        text = json.dumps(report) if retry else "Can you clarify the request?"
        return httpx.Response(
            200,
            request=request,
            json={
                "id": "fixture",
                "object": "chat.completion",
                "created": 1800000000,
                "model": "fixture-model",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": text},
                    }
                ],
            },
        )

    monkeypatch.setattr(httpx.Client, "send", send)
    result = asyncio.run(agent.run_triage_with_details("demo/repo", 42))
    assert requests and not requests[0] and any(requests)
    assert result["runtime"]["attempts"] == 2
    turns = result["runtime"]["turns"]
    assert turns[0]["run_id"] != turns[1]["run_id"]
    assert result["verification"]["status"] == "verified"
    assert replay(result).model_dump() == report
