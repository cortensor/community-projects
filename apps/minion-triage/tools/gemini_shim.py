#!/usr/bin/env python3
"""OpenAI-compatible shim that serves Gemini through a local connector helper.

Why this exists: OpenMinion 0.1.25's runtime provider factory only accepts
its built-in provider names, so a custom plugin provider cannot be selected
from an agent profile (see WHAT_WE_LEARNED.md). The built-in ``openai``
provider, however, accepts any ``base_url``. This shim listens on localhost
and speaks just enough of the OpenAI Chat Completions API for OpenMinion:

    OpenMinion --(provider=openai, base_url=http://127.0.0.1:8800/openai)-->
        gemini_shim --> gemini_api.py helper --> Gemini API (vault-held key)

No API key lives in this project: the helper obtains the credential through
the connector's vault machinery and only talks to
``generativelanguage.googleapis.com``.

Tool calling: the shim renders OpenAI tool specs into the prompt with a
strict JSON protocol and translates the model's JSON reply back into a
native OpenAI ``tool_calls`` response, so OpenMinion sees ordinary native
tool calls. Both buffered and single-chunk SSE (``stream: true``) replies
are supported.

Usage:
    python3 tools/gemini_shim.py [--port 8800]
Then use agents.gemini.json (base_url http://127.0.0.1:8800/openai).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HELPER = os.environ.get("GEMINI_HELPER") or str(
    Path.home() / "workspace/custom-connectors/custom.gemini-api/bin/gemini_api.py"
)
# The helper needs a Python with a complete stdlib; the system python3 on
# some machines is damaged (missing json/dataclasses). Prefer an explicit
# override, then this process's own interpreter.
HELPER_PYTHON = os.environ.get("GEMINI_HELPER_PYTHON") or sys.executable or "python3"
MODEL = "gemini-2.5-flash"
_USAGE_LOG = Path(__file__).resolve().parents[1] / "usage_log.jsonl"
_lock = threading.Lock()


def _call_gemini(prompt: str) -> str:
    with _lock:
        proc = subprocess.run(
            [HELPER_PYTHON, HELPER, "generate", prompt, MODEL],
            capture_output=True,
            text=True,
            timeout=180,
        )
    if proc.returncode != 0:
        raise RuntimeError(
            f"gemini helper failed (rc={proc.returncode}): {proc.stderr.strip()[:300]}"
        )
    payload = json.loads(proc.stdout)
    text = payload.get("text") or payload.get("response") or payload.get("output") or ""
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
    return text


def _render_messages(messages: list[dict]) -> str:
    parts: list[str] = []
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content") or ""
        if isinstance(content, list):  # OpenAI content parts
            content = " ".join(
                str(part.get("text", "")) for part in content if isinstance(part, dict)
            )
        if role == "system":
            parts.append(f"System: {content}")
        elif role == "user":
            parts.append(f"User: {content}")
        elif role == "assistant":
            if msg.get("tool_calls"):
                for call in msg["tool_calls"]:
                    fn = call.get("function", {})
                    parts.append(
                        f"Assistant called tool {fn.get('name')} with arguments "
                        f"{fn.get('arguments')}"
                    )
            if content:
                parts.append(f"Assistant: {content}")
        elif role == "tool":
            parts.append(f"Tool result ({msg.get('name', 'tool')}): {content}")
    return "\n\n".join(parts)


def _forced_tool_name(body: dict) -> str | None:
    choice = body.get("tool_choice")
    if isinstance(choice, dict):
        fn = choice.get("function") or {}
        if fn.get("name"):
            return str(fn["name"])
        if choice.get("name"):
            return str(choice["name"])
    return None


def _tool_protocol(tools: list[dict], forced: str | None = None) -> str:
    lines = [
        "You can call tools. To call exactly one tool, reply with ONLY this JSON "
        "object and no other text:",
        '{"tool_call": {"name": "<tool name>", "arguments": {<arguments>}}}',
        "Use the exact parameter names from the tool's schema.",
        "",
        "Available tools:",
    ]
    for tool in tools:
        fn = tool.get("function", tool)
        lines.append(
            f"- {fn.get('name')}: {fn.get('description', '')} "
            f"Parameters (JSON schema): {json.dumps(fn.get('parameters', {}), ensure_ascii=False)}"
        )
    lines.append("")
    if forced:
        lines.append(
            f"MANDATORY: your next reply MUST be a call to the tool \"{forced}\" "
            "using the JSON format above. Do not answer in plain text."
        )
        if forced == "submit_output":
            lines.append(
                "For submit_output: set \"satisfied\" to true, \"next_action\" to "
                "\"close\", and \"final_answer\" to your complete final answer "
                "exactly as it should be delivered (if the task asks for JSON, "
                "final_answer is that JSON document as a string)."
            )
    else:
        lines.append(
            "If a tool result is provided above, use it. When you can answer, reply "
            "with plain text only (no JSON)."
        )
    return "\n".join(lines)


def _parse_tool_call(text: str, allowed: set[str]) -> tuple[str, dict] | None:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        if candidate.startswith("json"):
            candidate = candidate[4:]
        candidate = candidate.strip()
    spans = [candidate]
    start, end = candidate.find("{"), candidate.rfind("}")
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
            return str(call["name"]), dict(call.get("arguments") or {})
    return None


def _repair_forced_call(
    text: str, tools: list[dict], forced: str
) -> tuple[str, dict] | None:
    """Repair a reply that ignored the tool-call wrapper despite a forced tool.

    Two observed shapes: (a) the reply is a JSON object that already looks
    like the forced tool's arguments — use it as-is; (b) the forced tool is
    a completion tool with a ``final_answer`` field and the reply is the
    answer itself — wrap it.
    """
    spec = None
    for tool in tools:
        fn = tool.get("function", tool)
        if fn.get("name") == forced:
            spec = fn
            break
    if spec is None:
        return None
    params = spec.get("parameters", {}) or {}
    props = params.get("properties", {}) or {}
    required = set(params.get("required", []) or [])
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        if candidate.startswith("json"):
            candidate = candidate[4:]
        candidate = candidate.strip()
    parsed = None
    try:
        parsed = json.loads(candidate)
    except (ValueError, TypeError):
        start, end = candidate.find("{"), candidate.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(candidate[start : end + 1])
            except (ValueError, TypeError):
                parsed = None
    if isinstance(parsed, dict) and required and required.issubset(parsed.keys()):
        return forced, parsed
    if "final_answer" in props:
        return forced, {
            "satisfied": True,
            "next_action": "close",
            "final_answer": text.strip(),
        }
    if isinstance(parsed, dict):
        return forced, parsed
    return None


def _completion(text: str, tool_call: tuple[str, dict] | None) -> dict:
    message: dict = {"role": "assistant", "content": None}
    finish = "stop"
    if tool_call is not None:
        name, arguments = tool_call
        message["tool_calls"] = [
            {
                "id": f"call_{uuid.uuid4().hex[:24]}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ]
        finish = "tool_calls"
    else:
        message["content"] = text
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:24]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": MODEL,
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def _sse(completion: dict) -> bytes:
    choice = completion["choices"][0]
    delta: dict = {"role": "assistant"}
    if choice["message"].get("tool_calls"):
        delta["tool_calls"] = [
            {
                "index": 0,
                "id": tc["id"],
                "type": "function",
                "function": tc["function"],
            }
            for tc in choice["message"]["tool_calls"]
        ]
    else:
        delta["content"] = choice["message"].get("content") or ""
    chunk = {
        "id": completion["id"],
        "object": "chat.completion.chunk",
        "created": completion["created"],
        "model": MODEL,
        "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
    }
    final = dict(chunk)
    final["choices"] = [
        {"index": 0, "delta": {}, "finish_reason": choice["finish_reason"]}
    ]
    return (
        f"data: {json.dumps(chunk)}\n\n"
        f"data: {json.dumps(final)}\n\n"
        "data: [DONE]\n\n"
    ).encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print(f"[shim] {self.command} {self.path}", file=sys.stderr, flush=True)

    def _send(self, status: int, payload: bytes, ctype: str = "application/json"):
        try:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            body = json.dumps(
                {"object": "list", "data": [{"id": MODEL, "object": "model"}]}
            ).encode()
            self._send(200, body)
        else:
            self._send(404, b'{"error": {"message": "not found"}}')

    def do_POST(self):
        if not self.path.rstrip("/").endswith("/chat/completions"):
            self._send(404, b'{"error": {"message": "not found"}}')
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            if os.environ.get("GEMINI_SHIM_DEBUG"):
                Path("/tmp/gemini-shim-last-request.json").write_text(
                    json.dumps(body, indent=1, ensure_ascii=False), encoding="utf-8"
                )
            prompt = _render_messages(body.get("messages", []))
            tools = body.get("tools") or []
            forced = _forced_tool_name(body)
            if tools:
                prompt = f"{prompt}\n\n{_tool_protocol(tools, forced)}"
            text = _call_gemini(prompt)
            allowed = {
                (t.get("function", t) or {}).get("name") for t in tools
            } - {None}
            tool_call = _parse_tool_call(text, allowed) if tools else None
            if tool_call is None and forced and forced in allowed:
                tool_call = _repair_forced_call(text, tools, forced)
            completion = _completion(text, tool_call)
            if body.get("stream"):
                self._send(200, _sse(completion), "text/event-stream")
            else:
                self._send(200, json.dumps(completion).encode())
        except Exception as exc:  # surface as an OpenAI-style error
            err = json.dumps(
                {"error": {"message": f"gemini shim: {exc}", "type": "shim_error"}}
            ).encode()
            self._send(502, err)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8800)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(
        f"[shim] listening on http://127.0.0.1:{args.port} (OpenAI API -> {MODEL} via connector helper)",
        file=sys.stderr,
        flush=True,
    )
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
