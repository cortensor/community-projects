"""Provider base URLs and the HTTP model's retry: no network.

The capture proxy forwards the app's fixed ``/v1/chat/completions`` to whatever
``RR_BASE_URL`` names. Providers put their OpenAI-compatible root in different
places, so the join is a measurement bug when it is wrong: a doubled ``/v1`` is a
404, and a 404 would be recorded as an honest refusal of every question.
"""

from __future__ import annotations

import httpx

from runbook_router.capture_proxy import _upstream_url
from runbook_router.model import HTTPModel, ModelError


def test_upstream_url_keeps_v1_for_a_bare_host():
    assert _upstream_url("https://api.example.com", "/v1/chat/completions") == (
        "https://api.example.com/v1/chat/completions"
    )


def test_upstream_url_does_not_double_v1():
    assert _upstream_url("https://api.openai.com/v1", "/v1/chat/completions") == (
        "https://api.openai.com/v1/chat/completions"
    )
    assert _upstream_url("https://api.groq.com/openai/v1", "/v1/chat/completions") == (
        "https://api.groq.com/openai/v1/chat/completions"
    )


def test_upstream_url_handles_gemini_openai_root():
    assert _upstream_url(
        "https://generativelanguage.googleapis.com/v1beta/openai", "/v1/chat/completions"
    ) == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


class _Reply:
    def __init__(self, status: int, payload: dict, headers: dict | None = None):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}
        self.text = str(payload)

    def json(self):
        return self._payload


def test_http_model_retries_rate_limit_then_succeeds(monkeypatch):
    replies = [
        _Reply(429, {"error": "slow down"}, {"retry-after": "0"}),
        _Reply(200, {"choices": [{"message": {"content": "{\"ok\": true}"}}]}),
    ]
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None):  # noqa: A002 - httpx signature
        calls.append(url)
        return replies[min(len(calls) - 1, len(replies) - 1)]

    monkeypatch.setattr(httpx, "post", fake_post)
    model = HTTPModel(base_url="http://127.0.0.1:9/v1", model="m", retry_wait=0)
    assert model.reply(system="s", user="u") == "{\"ok\": true}"
    assert len(calls) == 2
    assert model.retries == 1
    assert model.calls == 1


def test_http_model_gives_up_and_names_the_status(monkeypatch):
    def fake_post(url, json=None, headers=None, timeout=None):  # noqa: A002 - httpx signature
        return _Reply(503, {"error": "unavailable"}, {"retry-after": "0"})

    monkeypatch.setattr(httpx, "post", fake_post)
    model = HTTPModel(base_url="http://127.0.0.1:9/v1", model="m", retry_wait=0, max_retries=1)
    try:
        model.reply(system="s", user="u")
    except ModelError as exc:
        assert "503" in str(exc)
    else:  # pragma: no cover - the call must fail
        raise AssertionError("expected ModelError")
    assert model.retries == 1
