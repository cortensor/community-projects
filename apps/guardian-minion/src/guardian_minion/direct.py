"""Direct model calls through OpenMinion's provider adapter.

Why this exists (SDK finding #4): the Agent facade's brain loop issues a
second, decide-phase request carrying a ~17k-char task-context system
prompt plus ~26k chars of built-in coding tools (tool_request, respond,
coding, plan, research, decompose, clarify, review_diff). On
Pollinations' free Classic tier (16,000-char prompt cap, counting
messages AND tools) that request always fails with HTTP 413 — even with
no user tools and a 450-char prompt. The provider adapter is the same
SDK layer the Agent uses underneath; calling it directly sends exactly
the messages we give it (~6k chars), which fits the cap.

The plan is still a typed Pydantic object, still reviewed by a second
model call with its own instructions, and still validated by the
deterministic rule planner — only the HTTP-issuing layer changes. The
full Agent facade remains the path for providers with a larger prompt
cap (OpenRouter, Cortensor local, echo) and for --direct mode.

Pollinations free tier is also rate-limited (1 reply / 45s / IP, HTTP
402) and occasionally drops connections, so every call retries with
backoff; the loop still falls back to the rule planner when the model
cannot answer.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from openminion.api.agent import AgentOutputValidationError
from openminion.modules.llm.providers.openai.adapter import OpenAIProvider
from openminion.modules.llm.schemas import LLMRequest, Message

from .agent import INSTRUCTIONS
from .plan_schema import Plan
from .reviewer import REVIEWER_INSTRUCTIONS, ReviewVerdict

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / ".openminion" / "agents.json"
MAX_ATTEMPTS = 3


def load_provider_config(config_path: str | None,
                         agent_id: str) -> dict:
    """Resolve the provider slot for an agent id from agents.json.

    The provider's api_key may come from its api_key_env variable when
    the slot itself is empty (e.g. OpenRouter)."""
    path = Path(config_path) if config_path else DEFAULT_CONFIG
    if not path.exists():
        path = DEFAULT_CONFIG
    data = json.loads(path.read_text())
    provider_name = data["agents"][agent_id]["provider"]
    cfg = dict(data["providers"][provider_name])
    if not cfg.get("api_key") and cfg.get("api_key_env"):
        cfg["api_key"] = os.environ.get(cfg["api_key_env"], "")
    return cfg


def _retry_after_seconds(message: str) -> int | None:
    match = re.search(r"Retry after (\d+)s", message)
    return int(match.group(1)) if match else None


def _debug(message: str) -> None:
    if os.environ.get("GUARDIAN_DEBUG"):
        print(f"[direct] {message}", file=sys.stderr)


def _complete(config: dict, system: str, user: str) -> str | None:
    """One chat completion via the SDK adapter. Returns the model's text
    or None after retries are exhausted."""
    provider = OpenAIProvider()
    try:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                request = LLMRequest(
                    messages=[Message(role="system", content=system),
                              Message(role="user", content=user)],
                    model=config.get("model"),
                )
                response = provider.complete(request, dict(config))
                if response.ok and response.output_text:
                    return response.output_text
                _debug(f"attempt {attempt}: empty response "
                       f"(ok={response.ok})")
                return None
            except Exception as exc:  # noqa: BLE001 — retry, then give up
                message = str(exc)
                wait = _retry_after_seconds(message)
                if wait is None and ("402" in message or "429" in message):
                    wait = 50
                if wait is None:
                    # Transient transport failure (dropped connection,
                    # timeout): short backoff.
                    wait = 5
                _debug(f"attempt {attempt} failed ({message[:120]}); "
                       f"retry in {wait + 2}s")
                if attempt == MAX_ATTEMPTS:
                    return None
                time.sleep(wait + 2)
    finally:
        provider.close()
    return None


def extract_json(text: str) -> str:
    """Pull the JSON object (or bare list) out of a model reply: strip
    markdown fences, then take the span from the first { or [ to the
    matching last } or ]."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        lines = [ln for ln in lines
                 if ln.strip() not in ("```", "```json")]
        cleaned = "\n".join(lines).strip()
    # Extract whichever top-level value starts first: a bare [...] list
    # or a {"steps": [...]} object.
    first_brace = cleaned.find("{")
    first_bracket = cleaned.find("[")
    if first_bracket != -1 and (first_brace == -1
                                or first_bracket < first_brace):
        return cleaned[first_bracket:cleaned.rfind("]") + 1]
    if first_brace != -1:
        return cleaned[first_brace:cleaned.rfind("}") + 1]
    return cleaned


class DirectResult:
    """Minimal stand-in for AgentRunResult: .output and .text."""

    def __init__(self, output, text: str):
        self.output = output
        self.text = text


class DirectAgent:
    """Adapter-backed stand-in for openminion.Agent with the same
    .run(prompt) interface propose_plan/review_plan expect.

    ``output_type`` is a Pydantic model (Plan or ReviewVerdict). A reply
    that fails validation raises AgentOutputValidationError carrying the
    raw text, exactly like the Agent facade does, so the caller's
    recovery path runs unchanged."""

    def __init__(self, config: dict, system_prompt: str, output_type):
        self._config = config
        self._system = system_prompt
        self._output_type = output_type

    def run(self, prompt: str) -> DirectResult:
        text = _complete(self._config, self._system, prompt)
        if text is None:
            raise RuntimeError("provider call failed after retries")
        try:
            data = json.loads(extract_json(text))
            output = self._output_type.model_validate(data)
        except Exception as exc:  # noqa: BLE001
            raise AgentOutputValidationError(
                str(exc), raw_text=text) from exc
        return DirectResult(output, text)


def build_direct_plan_agent(config_path: str | None,
                            agent_id: str) -> DirectAgent:
    """Plan proposer via the provider adapter (typed Plan output)."""
    return DirectAgent(load_provider_config(config_path, agent_id),
                       INSTRUCTIONS, Plan)


def build_direct_reviewer(config_path: str | None,
                          agent_id: str) -> DirectAgent:
    """Safety reviewer via the provider adapter (typed verdict output)."""
    return DirectAgent(load_provider_config(config_path, agent_id),
                       REVIEWER_INSTRUCTIONS, ReviewVerdict)
