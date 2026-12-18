"""Offline replay mock for TriageGate: an OpenAI-compatible chat server (stdlib only).

This is NOT a model. It replays fixed per-issue scripts so the full TriageGate flow
(stage A classification, stage B gated writes, verify) can be reproduced without keys.

Usage:  python tests/mock/mock_llm.py <port>
Env:    MOCK_REPLAY  path to the replay script (default: scripts/replay.json next to this file)
        MOCK_LOG     optional JSONL file; one line per request (key, step, reply kind)

Selection rules:
  * The most recent user message that starts with a marker line
    "[triagegate stage=A issue=I-101 mode=base]" selects key "<mode>:<stage>:<issue>".
    OpenMinion's own messages that quote the marker mid-text do not count for the step.
  * step = number of role=="tool" messages after that marker message. While
    step < len(calls) and the request offers the agent's tools, the mock answers with
    calls[step] as a tool call; otherwise it answers with the key's "final" text.
  * Requests that do not offer the agent's tools (OpenMinion internal helper calls:
    freshness classifier, fact extraction, state machine steps) get the final text.
  * Requests without any marker use the last key this server saw; if none, "{}".
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
REPLAY_PATH = os.environ.get("MOCK_REPLAY") or os.path.join(HERE, "scripts", "replay.json")
LOG_PATH = os.environ.get("MOCK_LOG")
AGENT_TOOLS = ("list_issues", "read_issue", "find_similar", "apply_labels", "close_issue")
MARKER = re.compile(r"\[triagegate stage=(A|B) issue=([A-Za-z0-9_.-]+) mode=(base|followup)\]")

_lock = threading.Lock()
_state = {"last_key": None}


def load_replay(path: str = REPLAY_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


REPLAY = load_replay()


def text_of(content) -> str:
    """Message content may be a string or a list of parts."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for part in content:
            if isinstance(part, dict):
                out.append(str(part.get("text") or ""))
            else:
                out.append(str(part))
        return "\n".join(out)
    return ""


def find_marker(messages: list) -> tuple[str | None, int | None]:
    """Return (key, index) of the most recent user message that starts with a marker.

    OpenMinion repeats the user text inside its own messages ("CURRENT TASK ...",
    "Continue the active task ... Original request: [triagegate ...]", the freshness
    classifier prompt). Those do not start with the marker, so they never reset the step.
    If no message starts with a marker, the key comes from the last marker found anywhere
    in the request (index None, step 0).
    """
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m.get("role") != "user":
            continue
        hit = MARKER.match(text_of(m.get("content")).lstrip())
        if hit:
            stage, issue, mode = hit.groups()
            return f"{mode}:{stage}:{issue}", i
    for m in reversed(messages):
        found = MARKER.findall(text_of(m.get("content")))
        if found:
            stage, issue, mode = found[-1]
            return f"{mode}:{stage}:{issue}", None
    return None, None


def match_tool(names: list[str], wanted: str) -> str | None:
    for n in names:
        if n == wanted or n.endswith("." + wanted) or n.endswith("_" + wanted):
            return n
    return None


def final_text(entry: dict | None) -> str:
    if entry is None:
        return "{}"
    fin = entry.get("final", "")
    return fin if isinstance(fin, str) else json.dumps(fin, sort_keys=True)


def decide(body: dict) -> tuple[dict, str, dict]:
    """Return (assistant message, finish_reason, log info) for one request body."""
    messages = body.get("messages") or []
    names = [((t.get("function") or {}).get("name") or "") for t in (body.get("tools") or [])]
    agent_call = any(match_tool(names, w) for w in AGENT_TOOLS)

    key, idx = find_marker(messages)
    with _lock:
        if key is None:
            key = _state["last_key"]
        else:
            _state["last_key"] = key
    entry = REPLAY.get(key) if key else None
    step = sum(1 for m in messages[idx + 1:] if m.get("role") == "tool") if idx is not None else 0
    calls = (entry or {}).get("calls", [])

    info = {"key": key, "step": step, "agent_call": agent_call, "n_messages": len(messages)}
    if os.environ.get("MOCK_LOG_BODY"):
        info["body"] = body
    if agent_call and entry is not None and step < len(calls):
        call = calls[step]
        name = match_tool(names, call["tool"])
        if name:
            seed = f"{key}|{step}|{len(messages)}".encode()
            call_id = "call_" + hashlib.sha256(seed).hexdigest()[:12]
            msg = {"role": "assistant", "content": None, "tool_calls": [{
                "id": call_id, "type": "function",
                "function": {"name": name, "arguments": json.dumps(call.get("args", {}), sort_keys=True)}}]}
            info.update(reply="tool_call", tool=name)
            return msg, "tool_calls", info
        info["missing_tool"] = call["tool"]
    if key is not None and entry is None:
        info["unknown_key"] = True
    info["reply"] = "final"
    return {"role": "assistant", "content": final_text(entry)}, "stop", info


def log(entry: dict) -> None:
    if not LOG_PATH:
        return
    with _lock, open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # quiet
        pass

    def _send_json(self, obj: dict, code: int = 200) -> None:
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send_json({"object": "list", "data": [{"id": "mock-model", "object": "model", "owned_by": "mock"}]})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("content-length") or 0))
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            self._send_json({"error": {"message": "bad json"}}, 400)
            return
        msg, finish, info = decide(body)
        info.update(path=self.path, stream=bool(body.get("stream")))
        log(info)
        usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        created = int(time.time())
        if body.get("stream"):
            delta = {k: v for k, v in msg.items() if k != "role"}
            if delta.get("tool_calls"):
                delta["tool_calls"] = [dict(tc, index=i) for i, tc in enumerate(delta["tool_calls"])]
            else:
                delta.pop("tool_calls", None)
            chunks = [
                {"choices": [{"index": 0, "delta": dict(delta, role="assistant"), "finish_reason": None}]},
                {"choices": [{"index": 0, "delta": {}, "finish_reason": finish}], "usage": usage},
            ]
            payload = b"".join(
                ("data: " + json.dumps(dict(c, id="mock", object="chat.completion.chunk",
                                            created=created, model="mock-model")) + "\n\n").encode()
                for c in chunks) + b"data: [DONE]\n\n"
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        else:
            self._send_json({"id": "mock", "object": "chat.completion", "created": created, "model": "mock-model",
                             "choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": usage})


def serve(port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18080
    srv = serve(port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
