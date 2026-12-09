"""An OpenMinion LLM provider backed by the Gemini API connector.

Why this exists: OpenMinion speaks to providers through a small plugin
interface (``LLMProvider.generate``), and providers can be registered via
``llmctl.providers`` entry points. This provider adapts that interface to a
local Gemini API helper (``gemini_api.py``), so an OpenMinion agent can run
on Gemini 2.5 Flash without any API key in the project: the helper holds the
credential through the connector's vault machinery and only ever talks to
``generativelanguage.googleapis.com``.

The helper is a one-shot text API, so tool calling is done the "hybrid" way:
the provider renders the tool specs into the prompt with a strict JSON
response protocol, and parses the model's reply back into
``ProviderToolCall`` objects. Structured-output requests work the same way —
the runtime validates the returned text against the requested schema.

Every call is appended to ``usage_log.jsonl`` next to the project root so
API usage stays auditable (the Gemini API is metered; see the connector's
usage policy).
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

from openminion.modules.llm.providers.base import (
    LLMProvider,
    ProviderRequest,
    ProviderResponse,
)
from openminion.modules.llm.providers.contracts import ProviderToolCall

HELPER = os.environ.get(
    "GEMINI_API_HELPER",
    str(
        Path.home()
        / "workspace/custom-connectors/custom.gemini-api/bin/gemini_api.py"
    ),
)
MODEL = os.environ.get("GEMINI_CONNECTOR_MODEL", "gemini-2.5-flash")
_USAGE_LOG = Path(__file__).resolve().parents[2] / "usage_log.jsonl"


def _call_helper(prompt: str) -> str:
    # The helper needs a Python with a complete stdlib (the system python3
    # may be damaged); prefer an override, then this process's interpreter.
    import sys

    interpreter = os.environ.get("GEMINI_HELPER_PYTHON") or sys.executable or "python3"
    proc = subprocess.run(
        [interpreter, HELPER, "generate", prompt, MODEL],
        capture_output=True,
        text=True,
        timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"gemini helper failed (rc={proc.returncode}): {proc.stderr.strip()[:300]}"
        )
    payload = json.loads(proc.stdout)
    text = payload.get("text") or payload.get("response") or ""
    if not text and isinstance(payload, dict):
        # tolerate alternate helper output shapes
        text = str(payload.get("output", ""))
    _log_usage(prompt, text)
    return text


def _log_usage(prompt: str, text: str) -> None:
    try:
        with _USAGE_LOG.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                        "model": MODEL,
                        "prompt_chars": len(prompt),
                        "response_chars": len(text),
                    }
                )
                + "\n"
            )
    except OSError:
        pass


def _render_history(request: ProviderRequest) -> str:
    parts: list[str] = []
    if request.system_prompt:
        parts.append(f"System: {request.system_prompt}")
    for msg in request.history:
        if msg.tool_calls:
            for call in msg.tool_calls:
                parts.append(
                    f"Assistant called tool {call.name} with arguments "
                    f"{json.dumps(call.arguments, ensure_ascii=False)}"
                )
            if msg.content:
                parts.append(f"Assistant: {msg.content}")
        elif msg.tool_output is not None or msg.role == "tool":
            output = msg.tool_output if msg.tool_output is not None else msg.content
            parts.append(f"Tool result: {output}")
        else:
            parts.append(f"{msg.role.capitalize()}: {msg.content}")
    parts.append(f"User: {request.user_message}")
    return "\n\n".join(parts)


def _tool_protocol(request: ProviderRequest) -> str:
    lines = [
        "You can call tools. To call exactly one tool, reply with ONLY this JSON "
        "object and no other text:",
        '{"tool_call": {"name": "<tool name>", "arguments": {<arguments>}}}',
        "",
        "Available tools:",
    ]
    for spec in request.tools:
        lines.append(
            f"- {spec.name}: {spec.description} "
            f"Parameters (JSON schema): {json.dumps(spec.parameters, ensure_ascii=False)}"
        )
    lines.append("")
    lines.append(
        "If a tool result is provided above, use it. When you can answer, reply "
        "with plain text only (no JSON)."
    )
    return "\n".join(lines)


def _parse_tool_call(text: str, allowed: set[str]) -> ProviderToolCall | None:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        if candidate.startswith("json"):
            candidate = candidate[4:]
        candidate = candidate.strip()
    spans = [candidate]
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start != -1 and end > start:
        spans.append(candidate[start : end + 1])
    for span in spans:
        try:
            parsed = json.loads(span)
        except (ValueError, TypeError):
            continue
        if not isinstance(parsed, dict):
            continue
        call = parsed.get("tool_call") or parsed.get("toolCall")
        if isinstance(call, dict) and call.get("name") in allowed:
            return ProviderToolCall(
                name=str(call["name"]),
                arguments=dict(call.get("arguments") or {}),
                id=uuid.uuid4().hex,
                source="hybrid",
            )
    return None


class GeminiConnectorProvider(LLMProvider):
    """LLMProvider that forwards prompts to the Gemini API connector helper."""

    name = "gemini-connector"

    def healthcheck(self, config: dict[str, Any]) -> dict[str, Any]:
        return {"ok": Path(HELPER).exists(), "model": MODEL}

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        prompt = _render_history(request)
        if request.tools:
            prompt = f"{prompt}\n\n{_tool_protocol(request)}"
        text = await asyncio.to_thread(_call_helper, prompt)
        tool_calls: list[ProviderToolCall] = []
        if request.tools:
            allowed = {spec.name for spec in request.tools}
            parsed = _parse_tool_call(text, allowed)
            if parsed is not None:
                tool_calls = [parsed]
                text = ""
        return ProviderResponse(
            text=text,
            model=MODEL,
            usage={},
            tool_calls=tool_calls,
        )
