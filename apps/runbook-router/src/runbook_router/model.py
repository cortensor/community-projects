"""Model access.

``Model`` is the smallest useful contract: system + user text in, raw text out.
Three implementations ship:

* :class:`ScriptedModel` - deterministic, offline; it answers from the capsule
  exactly like the fixture provider does. Used by ``--no-sdk`` and by tests.
* :class:`HTTPModel` - any OpenAI-compatible endpoint (``RR_BASE_URL``),
  normally pointed at the capture proxy so the request is recorded.
* :class:`SDKAgentModel` - the same turn executed by ``openminion.Agent`` with
  typed output, tools and a session id. Imported lazily so the package works
  without the SDK installed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from typing import Any, Protocol

from . import fixture


class ModelError(RuntimeError):
    """Raised when a model backend cannot produce a reply."""


class Model(Protocol):
    name: str

    def reply(self, *, system: str, user: str) -> str:  # pragma: no cover - protocol
        ...


@dataclass
class ScriptedModel:
    name: str = "fixture"
    threshold: float = 0.12
    calls: list[dict[str, Any]] = field(default_factory=list)

    def reply(self, *, system: str, user: str) -> str:
        self.calls.append({"system": system, "user": user})
        capsules = fixture.extract_capsules(system + "\n" + user)
        question = fixture.question_from(user)
        return fixture.answer_from_capsules(question, capsules, threshold=self.threshold)


@dataclass
class HTTPModel:
    base_url: str
    model: str = "gpt-4.1-mini"
    api_key: str = ""
    temperature: float = 0.0
    timeout: float = 120.0
    name: str = "openai-compatible"
    max_retries: int = 3
    retry_wait: float = 5.0
    calls: int = 0
    retries: int = 0
    last_error: str = ""

    @classmethod
    def from_env(cls, *, base_url: str | None = None, model: str | None = None) -> "HTTPModel":
        resolved_base = base_url or os.environ.get("RR_BASE_URL", "")
        if not resolved_base:
            raise ModelError("RR_BASE_URL is not set; use --provider fixture or set RR_BASE_URL")
        resolved_model = model or os.environ.get("RR_MODEL", "gpt-4.1-mini")
        return cls(
            base_url=resolved_base,
            model=resolved_model,
            api_key=os.environ.get("RR_API_KEY", ""),
            name=f"openai-compatible:{resolved_model}",
        )

    def _wait_for_retry(self, response: Any, attempt: int) -> float:
        header = ""
        try:
            header = str(response.headers.get("retry-after") or "")
        except Exception:  # noqa: BLE001 - headers are best effort
            header = ""
        if header:
            try:
                return float(header)
            except ValueError:
                pass
        return self.retry_wait * (2**attempt)

    def reply(self, *, system: str, user: str) -> str:
        """One chat completion, retried on the transient statuses a free tier returns.

        A 429/500/502/503/504 from a free provider is a rate limit or a cold start, not
        an answer; retrying keeps a 56-turn bench from turning one spike into 20
        recorded refusals. Every retry is counted so the run record can show it.
        """

        import httpx
        import time

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        url = self.base_url.rstrip("/") + "/chat/completions"
        attempt = 0
        while True:
            try:
                response = httpx.post(url, json=payload, headers=headers, timeout=self.timeout)
            except Exception as exc:  # noqa: BLE001 - network surfaces as ModelError
                self.last_error = f"request failed: {exc}"
                if attempt < self.max_retries:
                    time.sleep(self.retry_wait * (2**attempt))
                    attempt += 1
                    self.retries += 1
                    continue
                raise ModelError(f"{self.name} {self.last_error}") from exc
            if response.status_code in {429, 500, 502, 503, 504} and attempt < self.max_retries:
                wait = self._wait_for_retry(response, attempt)
                self.last_error = f"HTTP {response.status_code} (retry {attempt + 1} in {wait:.1f}s)"
                time.sleep(wait)
                attempt += 1
                self.retries += 1
                continue
            break
        if response.status_code >= 400:
            self.last_error = f"HTTP {response.status_code}: {response.text[:200]}"
            raise ModelError(f"{self.name} returned HTTP {response.status_code}: {response.text[:400]}")
        self.calls += 1
        try:
            data = response.json()
            return str(data["choices"][0]["message"].get("content") or "")
        except (KeyError, IndexError, json.JSONDecodeError) as exc:
            raise ModelError(f"{self.name} returned an unexpected payload: {exc}") from exc


class SDKAgentModel:
    """One turn through ``openminion.Agent`` with ``output_type=Answer``.

    The SDK owns provider resolution, the session thread, tool execution and
    the structured output contract; this class only turns a system+user pair
    into a run and hands back the raw text.
    """

    name = "openminion-agent"

    def __init__(
        self,
        *,
        config_path: str,
        session_id: str,
        output_type: Any = None,
        tools: list[Any] | None = None,
        approval_callback: Any = None,
        timeout_seconds: float = 180.0,
    ) -> None:
        self.config_path = config_path
        self.session_id = session_id
        self.output_type = output_type
        self.tools = tools or []
        self.approval_callback = approval_callback
        self.timeout_seconds = timeout_seconds
        self.last_result: Any = None
        self.tool_calls: list[str] = []
        self.calls: list[dict[str, Any]] = []
        self.termination_reason: str = ""
        self.last_error: str = ""

    def reply(self, *, system: str, user: str) -> str:
        from openminion import Agent

        self.calls.append({"system": system, "user": user})
        agent = Agent(
            instructions=system,
            output_type=self.output_type,
            config_path=self.config_path,
            session_id=self.session_id,
            tools=self.tools or None,
        )
        try:
            result = agent.run(
                user,
                timeout_seconds=self.timeout_seconds,
                approval_callback=self.approval_callback,
            )
        except Exception as exc:  # AgentOutputValidationError carries the raw reply
            raw_text = getattr(exc, "raw_text", "")
            self.last_error = f"{type(exc).__name__}: {str(exc)[:300]}"
            if raw_text:
                self.last_result = None
                return str(raw_text)
            raise
        self.last_result = result
        raw = result.raw if isinstance(getattr(result, "raw", None), dict) else {}
        metadata = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
        self.termination_reason = str(metadata.get("tool_loop_termination_reason") or "")
        calls = metadata.get("tool_calls") or metadata.get("tools") or []
        if isinstance(calls, list):
            self.tool_calls = [str(item) for item in calls][:20]
        return str(getattr(result, "text", "") or "")
