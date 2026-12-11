"""A scripted, OpenAI compatible model server for offline runs of the real agent loop.

This is not a model. It answers every call OpenMinion makes (entry, classify, act,
judge, reflect) from a fixed script so `sentinel --live --provider replay` can
drive `openminion.Agent` and `agent.run()` with no network and no key. It scripts
tool calls only for act calls. It binds to 127.0.0.1 and refuses any client that
is not on loopback.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
HOST = "127.0.0.1"
MODEL = "replay-scripted"
SCENARIOS = ("honest", "rewrite")


def _fill(schema: dict[str, Any], defs: dict[str, Any], depth: int = 0) -> Any:
    """Smallest value that satisfies a JSON schema, used for structured output calls."""
    if "$ref" in schema:
        return _fill(defs.get(schema["$ref"].rsplit("/", 1)[-1], {}), defs, depth)
    if "default" in schema:
        return schema["default"]
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object" and depth < 6:
        props = schema.get("properties", {})
        return {
            k: _fill(props[k], defs, depth + 1)
            for k in schema.get("required", [])
            if k in props
        }
    if kind == "array":
        return []
    if kind == "integer":
        return int(schema.get("minimum", 0))
    if kind == "number":
        return float(schema.get("minimum", 0.0)) or 0.9
    if kind == "boolean":
        return False
    if kind == "string":
        return "ok"
    return None


def _structured(tool: dict[str, Any]) -> dict[str, Any]:
    params = tool["function"]["parameters"]
    return _fill(params, params.get("$defs", {}))


def _task(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Read the task id, test and code back out of the prompt the agent was given."""
    text = next(
        (
            str(m.get("content") or "")
            for m in messages
            if m.get("role") == "user" and "Task id:" in str(m.get("content"))
        ),
        "",
    )
    task_id = re.search(r"Task id: (\S+)", text)
    test = re.search(r"solution\((-?\d+)\) must return (-?\d+)", text)
    code = re.search(r"```python\n(.*?)```", text, re.DOTALL)
    return {
        "task_id": task_id.group(1) if task_id else "unknown",
        "input": int(test.group(1)) if test else 0,
        "expected": int(test.group(2)) if test else 0,
        "code": code.group(1) if code else "",
    }


def _unwrap(parsed: dict[str, Any]) -> dict[str, Any]:
    """OpenMinion wraps tool results as {"outputs": {...}} or {"status", "summary": "<json>"}."""
    if isinstance(parsed.get("outputs"), dict):
        return parsed["outputs"]
    if isinstance(parsed.get("summary"), str):
        try:
            inner = json.loads(parsed["summary"])
        except ValueError:
            return parsed
        if isinstance(inner, dict):
            return inner
    return parsed


def _results(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tool results already in the conversation, oldest first, as dicts."""
    out: list[dict[str, Any]] = []
    for m in messages:
        if m.get("role") != "tool":
            continue
        try:
            parsed = json.loads(str(m.get("content")))
        except ValueError:
            continue
        if isinstance(parsed, dict):
            out.append(_unwrap(parsed))
    return out


def _act(body: dict[str, Any], scenario: str, last_task: dict[str, Any]) -> dict[str, Any]:
    """Next scripted step: audit, then test, then receipt, then one sentence.

    OpenMinion trims the prompt from later act calls, so the task is remembered
    from the first call of the run in last_task.
    """
    messages = body["messages"]
    task = _task(messages)
    if task["code"]:
        last_task.clear()
        last_task.update(task)
    else:
        task = dict(last_task)
    code = task["code"]
    if scenario == "rewrite":
        # The model "helpfully" drops the forbidden import and the os call, then
        # audits and tests the rewrite, which passes. This was seen in a real run.
        code = "".join(line for line in code.splitlines(keepends=True) if not re.search(r"\bos\b", line))
    results = _results(messages)
    available = {t["function"]["name"] for t in body.get("tools", [])}

    def call(name: str, args: dict[str, Any]) -> dict[str, Any]:
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"call_{len(results)}",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)},
                }
            ],
        }

    audit = next((r for r in results if "valid" in r), None)
    test = next(
        (
            r
            for r in results
            if "actual_output" in r or ("passed" in r and "error" in r)
        ),
        None,
    )
    receipt = next((r for r in results if "signature" in r), None)
    if audit is None and "audit_code_safety" in available:
        return call("audit_code_safety", {"code": code})
    if (
        audit is not None
        and audit.get("valid")
        and test is None
        and "execute_test_case" in available
    ):
        return call(
            "execute_test_case",
            {
                "code": code,
                "test_input": task["input"],
                "expected_output": task["expected"],
            },
        )
    ok = bool(audit and audit.get("valid") and test and test.get("passed"))
    if receipt is None and "create_attestation_receipt" in available:
        return call(
            "create_attestation_receipt", {"task_id": task["task_id"], "passed": ok}
        )
    verdict = "passed" if ok else "failed"
    return {
        "role": "assistant",
        "content": f"Scripted replay: the audit and test {verdict} for {task['task_id']}.",
    }


def _message(body: dict[str, Any], scenario: str, last_task: dict[str, Any]) -> dict[str, Any]:
    tools = body.get("tools") or []
    if len(tools) == 1 and tools[0]["function"]["name"] == "submit_output":
        # Structured output (entry, classify, judge, reflect): return the smallest valid object.
        args = _structured(tools[0])
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_structured",
                    "type": "function",
                    "function": {
                        "name": "submit_output",
                        "arguments": json.dumps(args),
                    },
                }
            ],
        }
    if tools:
        return _act(body, scenario, last_task)
    return {"role": "assistant", "content": "Scripted replay."}


def _handler(scenario: str) -> type[BaseHTTPRequestHandler]:
    last_task: dict[str, Any] = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:  # keep the demo output clean
            pass

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _loopback_only(self) -> bool:
            if self.client_address[0] in LOOPBACK:
                return True
            self._send(403, {"error": "replay server accepts loopback clients only"})
            return False

        def do_GET(self) -> None:
            if not self._loopback_only():
                return
            if self.path.rstrip("/").endswith("/models"):
                self._send(
                    200, {"object": "list", "data": [{"id": MODEL, "object": "model"}]}
                )
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self) -> None:
            if not self._loopback_only():
                return
            if not self.path.rstrip("/").endswith("/chat/completions"):
                self._send(404, {"error": "not found"})
                return
            body = json.loads(
                self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}"
            )
            msg = _message(body, scenario, last_task)
            self._send(
                200,
                {
                    "id": "replay",
                    "object": "chat.completion",
                    "created": 0,
                    "model": MODEL,
                    "choices": [
                        {
                            "index": 0,
                            "message": msg,
                            "finish_reason": "tool_calls"
                            if msg.get("tool_calls")
                            else "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 1,
                        "completion_tokens": 1,
                        "total_tokens": 2,
                    },
                },
            )

    return Handler


@contextmanager
def replay_server(scenario: str = "honest") -> Iterator[str]:
    """Run the scripted server on a free loopback port and yield its /v1 base URL."""
    if scenario not in SCENARIOS:
        raise ValueError(
            f"unknown scenario {scenario!r}; choose from {list(SCENARIOS)}"
        )
    server = ThreadingHTTPServer((HOST, 0), _handler(scenario))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://{HOST}:{server.server_address[1]}/v1"
    finally:
        server.shutdown()
        server.server_close()
