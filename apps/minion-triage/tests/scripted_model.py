"""Scripted OpenAI-compatible model for offline runs.

Behaves like a small, obedient model: it calls `fetch_new_issues` once, then
answers through whatever `submit_output` schema OpenMinion asks for. Every
request is measured, so this doubles as a record of how many provider calls a
single SDK turn costs (docs/BUILDING_BLOCKS.md, F-01).
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG: list[dict] = []
CALL_APPROVAL_TOOL = False

SAMPLE_REPORT = {
    "summary": "Two provider defects arrived overnight; start with the silent turn replay.",
    "top_priority": 1012,
    "issues": [
        {
            "number": 1012,
            "kind": "bug",
            "area": "api",
            "severity": "critical",
            "duplicate_of": None,
            "needs_info": False,
            "suggested_labels": ["bug", "area:api"],
            "one_line": "submit_turn(deliver=False) replays turn 1 on later turns",
            "next_action": "Reproduce with two sequential turns in one session",
        },
        {
            "number": 1011,
            "kind": "bug",
            "area": "plugins",
            "severity": "high",
            "duplicate_of": None,
            "needs_info": False,
            "suggested_labels": ["bug", "area:plugins"],
            "one_line": "Default plugin registry ignores APIRuntime home_root",
            "next_action": "Add a regression test with a custom OPENMINION_HOME",
        },
    ],
}


def _fill(schema: dict, name: str = "") -> object:
    """Produce a value that satisfies any JSON schema OpenMinion asks for."""

    if not isinstance(schema, dict):
        return "ok"
    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    for key in ("anyOf", "oneOf", "allOf"):
        options = schema.get(key)
        if options:
            return _fill(options[0], name)
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = kind[0] if kind else None
    if kind == "object" or "properties" in schema:
        properties = schema.get("properties") or {}
        required = schema.get("required") or list(properties)
        value = {}
        for prop in required:
            value[prop] = _fill(properties.get(prop) or {}, prop)
        return value
    if kind == "array":
        items = schema.get("items") or {}
        return [_fill(items, name)] if items else []
    if kind in ("integer", "number"):
        return 0
    if kind == "boolean":
        return True
    if kind == "null":
        return None
    return "ok"


def _submit_arguments(props: list[str], schema: dict) -> object:
    if "final_answer" in props:
        return {
            "satisfied": True,
            "reason": "Report produced.",
            "next_action": "",
            "final_answer": json.dumps(SAMPLE_REPORT),
            "memory_use_refs": [],
            "mutation_claimed": False,
            "post_completion_critique": "",
        }
    if "issues" in props:
        return SAMPLE_REPORT
    return _fill(schema)


def _completion(body: dict, message: dict, finish: str) -> dict:
    return {
        "id": "chatcmpl-scripted",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": body.get("model") or "scripted",
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }


def _tool_call(name: str, arguments: object) -> dict:
    return {
        "id": f"call_{name}",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        return

    def do_POST(self):  # noqa: N802
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.loads(raw.decode("utf-8"))
        messages = body.get("messages") or []
        tools = body.get("tools") or []
        names = [str((tool.get("function") or {}).get("name")) for tool in tools]
        has_result = any(message.get("role") == "tool" for message in messages)
        entry = {
            "at": time.strftime("%H:%M:%S"),
            "chars": len(raw),
            "system_chars": sum(
                len(str(m.get("content") or "")) for m in messages if m.get("role") == "system"
            ),
            "roles": [m.get("role") for m in messages],
            "tools": names,
            "has_tool_result": has_result,
        }
        if "fetch_new_issues" in names and not has_result:
            reply = _completion(
                body,
                {"role": "assistant", "content": None, "tool_calls": [_tool_call("fetch_new_issues", {"limit": 5})]},
                "tool_calls",
            )
            entry["action"] = "tool_call:fetch_new_issues"
        elif "propose_label_change" in names and has_result and CALL_APPROVAL_TOOL:
            reply = _completion(
                body,
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        _tool_call(
                            "propose_label_change",
                            {"number": 1012, "labels": ["bug", "area:api"], "reason": "critical replay bug"},
                        )
                    ],
                },
                "tool_calls",
            )
            entry["action"] = "tool_call:propose_label_change"
        elif "propose_label_change" in names and has_result:
            reply = _completion(body, {"role": "assistant", "content": json.dumps(SAMPLE_REPORT)}, "stop")
            entry["action"] = "text:report"
        elif "submit_output" in names:
            schema = ((tools[0].get("function") or {}).get("parameters")) or {}
            props = list((schema.get("properties") or {}).keys())
            entry["submit_schema_props"] = props
            entry["schema"] = schema
            reply = _completion(
                body,
                {"role": "assistant", "content": None, "tool_calls": [_tool_call("submit_output", _submit_arguments(props, schema))]},
                "tool_calls",
            )
            entry["action"] = "tool_call:submit_output"
        else:
            reply = _completion(body, {"role": "assistant", "content": json.dumps(SAMPLE_REPORT)}, "stop")
            entry["action"] = "text"
        entry["system_head"] = " ".join(
            str(m.get("content") or "") for m in messages if m.get("role") == "system"
        )[:160].replace("\n", " ")
        LOG.append(entry)
        with open("scripted_log.jsonl", "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        payload = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):  # noqa: N802
        payload = json.dumps({"data": [{"id": "scripted", "object": "model"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def serve(port: int = 8096) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    server = serve()
    print("scripted model on 8096", flush=True)
    while True:
        time.sleep(1)
