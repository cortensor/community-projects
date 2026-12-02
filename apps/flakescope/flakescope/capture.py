"""Run a target script and record structural facts about the model's tool calls.

Usage: python -m flakescope.capture path/to/agent_script.py

Only facts are written to $FLAKESCOPE_FACTS: which OpenMinion contract a tool
call carried, whether it validated, and each error's field path, type and input
length. Prompts, replies and argument values are never stored.
"""

from __future__ import annotations

import json
import os
import runpy
import sys
from typing import Any

import httpx
from pydantic import ValidationError

FACTS_PATH = os.environ.get("FLAKESCOPE_FACTS", "llm_facts.jsonl")


def _schemas() -> tuple[Any, Any]:
    # Internal OpenMinion schemas: the contracts the runtime validates model output against.
    from openminion.modules.brain.schemas.closure import ClosureJudgment
    from openminion.modules.brain.schemas.task_context import TaskContextUpdate

    return ClosureJudgment, TaskContextUpdate


def _check(kind: str, schema: Any, value: Any) -> dict[str, Any]:
    fact: dict[str, Any] = {"kind": kind, "valid": True, "errors": []}
    try:
        schema.model_validate(value)
    except ValidationError as exc:
        fact["valid"] = False
        fact["errors"] = [
            {
                "loc": ".".join(str(part) for part in error["loc"]),
                "type": error["type"],
                "length": len(error["input"])
                if isinstance(error.get("input"), str)
                else None,
            }
            for error in exc.errors()
        ]
    return fact


def facts_for(tool_name: str, arguments: Any) -> list[dict[str, Any]]:
    """Validate one tool call against the OpenMinion contracts it carries."""
    if not isinstance(arguments, dict):
        return [{"tool": tool_name, "kind": "unparsed_arguments", "valid": False}]
    closure_schema, task_schema = _schemas()
    facts = []
    if "satisfied" in arguments and "next_action" in arguments:
        facts.append(_check("closure_judgment", closure_schema, arguments))
    update = arguments.get("task_update")
    if isinstance(update, dict):
        fact = _check("task_update", task_schema, update)
        fact["question_quote"] = any(
            isinstance(item, dict) and item.get("question_quote")
            for item in update.get("set_conditions") or []
        )
        fact["operation"] = update.get("operation")
        facts.append(fact)
    return [{"tool": tool_name, **fact} for fact in facts]


def _tool_calls(message: dict[str, Any]) -> list[tuple[str, Any]]:
    calls = [
        (call["function"]["name"], call["function"].get("arguments"))
        for call in message.get("tool_calls") or []
    ]
    content = (message.get("content") or "").strip()
    if not calls and content.startswith('{"tool_calls"'):
        # Some OpenAI-compatible providers return the call as JSON text.
        try:
            calls = [
                (call.get("name", ""), call.get("arguments"))
                for call in json.loads(content).get("tool_calls", [])
            ]
        except (ValueError, AttributeError):
            pass
    parsed = []
    for name, arguments in calls:
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                pass
        parsed.append((name, arguments))
    return parsed


def record_response(body: dict[str, Any], path: str = FACTS_PATH) -> None:
    lines = []
    for choice in body.get("choices") or []:
        for name, arguments in _tool_calls(choice.get("message") or {}):
            lines.extend(facts_for(name, arguments))
    if lines:
        with open(path, "a", encoding="utf-8") as handle:
            for line in lines:
                handle.write(json.dumps(line) + "\n")


def _install() -> None:
    original = httpx.Client.send

    def send(self: httpx.Client, request: httpx.Request, *args: Any, **kwargs: Any) -> httpx.Response:
        response = original(self, request, *args, **kwargs)
        if request.url.path.endswith("/chat/completions"):
            try:
                response.read()
                record_response(response.json())
            except Exception:  # noqa: BLE001 - capture must never break the probed run
                pass
        return response

    httpx.Client.send = send  # type: ignore[method-assign]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m flakescope.capture path/to/agent_script.py")
    _install()
    sys.argv = sys.argv[1:]
    runpy.run_path(sys.argv[0], run_name="__main__")
