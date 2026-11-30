"""Tolerant structured output for the 1.5B local model.

Observed (run 1, 2026-11-30): the SDK's ``output_type=`` path does not
reliably produce valid JSON from Qwen2.5-1.5B-Instruct via llama.cpp —
three reviewer attempts returned an internal decide payload, a freshness
refusal in prose, and a runtime-stats dump instead of the requested
``FileClusterReview``. The model CAN write JSON when it is shown one exact
shape to copy, so these stages ask for prose with a literal JSON example
and validate the extracted object with Pydantic, retrying with the
concrete validation error. Nothing is accepted unless it validates.
"""

from __future__ import annotations

import json
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


def extract_json_object(text: str) -> dict[str, Any] | None:
    """Return the first balanced JSON object found in ``text``.

    Accepts a bare object, a fenced code block, or prose with the object
    embedded. Returns None when no balanced object parses.
    """
    if not text:
        return None
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    parsed = json.loads(text[start : i + 1])
                except json.JSONDecodeError:
                    return None
                return parsed if isinstance(parsed, dict) else None
    return None


def run_structured(
    agent: Any,
    prompt: str,
    model_cls: type[T],
    *,
    example_json: str,
    label: str,
    log: Any,
    attempts: int = 2,
    timeout_seconds: int = 1800,
) -> T:
    """Run ``agent`` (no ``output_type``) and return a validated model.

    Attempt 1 sends the full prompt. Later attempts send a short prompt
    (the validation error + the JSON example) so the retry does not
    re-trigger the freshness guard by re-sending the whole diff. Raises
    the last :class:`ValidationError` when every attempt fails.
    """
    last_error: Exception | None = None
    current = prompt
    for attempt in (1, 2, 3)[:attempts]:
        result = agent.run(current, timeout_seconds=timeout_seconds)
        raw = (result.text or "").strip()
        parsed = extract_json_object(raw)
        if parsed is None:
            last_error = ValueError(
                f"no JSON object found in reply (first 200 chars: "
                f"{raw[:200]!r})"
            )
        else:
            try:
                return model_cls.model_validate(parsed)
            except ValidationError as exc:
                last_error = exc
        log.error(label, last_error)
        current = (
            f"Your previous reply was not valid. Error: {last_error}\n\n"
            f"Reply with ONLY the JSON object, no other text, exactly in "
            f"this shape:\n{example_json}"
        )
    assert last_error is not None
    raise last_error
