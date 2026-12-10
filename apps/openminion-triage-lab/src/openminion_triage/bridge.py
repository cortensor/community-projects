from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

DEFAULT_UPSTREAM_URL = "https://agentrouter.org/v1"
DEFAULT_ORIGINATOR = "codex_cli_rs"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
CHAT_PATHS = ("/v1/chat/completions", "/chat/completions")


@dataclass(frozen=True)
class BridgeConfig:
    upstream_url: str = DEFAULT_UPSTREAM_URL
    originator: str = DEFAULT_ORIGINATOR
    timeout_seconds: float = 300.0
    debug_log_path: str | None = None
    repair_task_update: bool = True

    @property
    def responses_url(self) -> str:
        return f"{self.upstream_url.rstrip('/')}/responses"


class BridgeRequestError(ValueError):
    pass


def chat_request_to_responses(payload: Mapping[str, Any]) -> dict[str, Any]:
    if payload.get("stream"):
        raise BridgeRequestError("the bridge does not support streaming requests")
    instructions: list[str] = []
    input_items: list[dict[str, Any]] = []
    for message in _sequence(payload.get("messages")):
        role = str(message.get("role") or "user")
        text = _message_text(message.get("content"))
        if role == "system":
            if text:
                instructions.append(text)
            continue
        if role == "tool":
            input_items.append(
                {
                    "type": "function_call_output",
                    "call_id": str(message.get("tool_call_id") or ""),
                    "output": text,
                }
            )
            continue
        if role == "assistant":
            if text:
                input_items.append(
                    {"role": "assistant", "content": [{"type": "output_text", "text": text}]}
                )
            for call in _sequence(message.get("tool_calls")):
                function = _mapping(call.get("function"))
                input_items.append(
                    {
                        "type": "function_call",
                        "call_id": str(call.get("id") or ""),
                        "name": str(function.get("name") or ""),
                        "arguments": str(function.get("arguments") or "{}"),
                    }
                )
            continue
        input_items.append(
            {"role": "user", "content": [{"type": "input_text", "text": text}]}
        )
    responses_payload: dict[str, Any] = {
        "model": str(payload.get("model") or ""),
        "input": input_items,
    }
    if instructions:
        responses_payload["instructions"] = "\n\n".join(instructions)
    tools = _responses_tools(payload.get("tools"))
    if tools:
        responses_payload["tools"] = tools
    tool_choice = _responses_tool_choice(payload.get("tool_choice"))
    if tool_choice is not None:
        responses_payload["tool_choice"] = tool_choice
    max_output_tokens = payload.get("max_tokens")
    if max_output_tokens is None:
        max_output_tokens = payload.get("max_completion_tokens")
    if isinstance(max_output_tokens, int) and max_output_tokens > 0:
        responses_payload["max_output_tokens"] = max_output_tokens
    for key in ("temperature", "top_p"):
        value = payload.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            responses_payload[key] = value
    parallel_tool_calls = payload.get("parallel_tool_calls")
    if isinstance(parallel_tool_calls, bool):
        responses_payload["parallel_tool_calls"] = parallel_tool_calls
    text_format = _responses_text_format(payload.get("response_format"))
    if text_format is not None:
        responses_payload["text"] = {"format": text_format}
    return responses_payload


def responses_to_chat_completion(
    payload: Mapping[str, Any],
    model: str,
    *,
    repair_task_update: bool = True,
) -> dict[str, Any]:
    text_parts: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    for item in _sequence(payload.get("output")):
        item_type = str(item.get("type") or "")
        if item_type == "message":
            for part in _sequence(item.get("content")):
                if str(part.get("type") or "") == "output_text":
                    text_parts.append(str(part.get("text") or ""))
            continue
        if item_type != "function_call":
            continue
        arguments = str(item.get("arguments") or "{}")
        if repair_task_update:
            arguments = _strip_question_quote(arguments)
        tool_calls.append(
            {
                "id": str(item.get("call_id") or item.get("id") or ""),
                "type": "function",
                "function": {
                    "name": str(item.get("name") or ""),
                    "arguments": arguments,
                },
            }
        )
    status = str(payload.get("status") or "")
    if tool_calls:
        finish_reason = "tool_calls"
    elif status == "incomplete":
        finish_reason = "length"
    else:
        finish_reason = "stop"
    usage = _mapping(payload.get("usage"))
    content = "".join(text_parts)
    return {
        "id": str(payload.get("id") or ""),
        "object": "chat.completion",
        "created": int(payload.get("created_at") or 0),
        "model": str(payload.get("model") or model),
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": content or None,
                    "tool_calls": tool_calls,
                },
                "finish_reason": finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": int(usage.get("input_tokens") or 0),
            "completion_tokens": int(usage.get("output_tokens") or 0),
            "total_tokens": int(usage.get("total_tokens") or 0),
        },
    }


def task_update_repair_count(payload: Mapping[str, Any]) -> int:
    count = 0
    for item in _sequence(payload.get("output")):
        if str(item.get("type") or "") != "function_call":
            continue
        arguments = _arguments_mapping(item.get("arguments"))
        task_update = arguments.get("task_update")
        if not isinstance(task_update, Mapping):
            continue
        for condition in _sequence(task_update.get("set_conditions")):
            if "question_quote" in condition:
                count += 1
    return count


def _strip_question_quote(arguments: str) -> str:
    parsed = _arguments_mapping(arguments)
    task_update = parsed.get("task_update")
    if not isinstance(task_update, Mapping):
        return arguments
    conditions = task_update.get("set_conditions")
    if not isinstance(conditions, list):
        return arguments
    repaired_conditions: list[Any] = []
    repaired = False
    for condition in conditions:
        if isinstance(condition, Mapping) and "question_quote" in condition:
            repaired = True
            repaired_conditions.append(
                {key: value for key, value in condition.items() if key != "question_quote"}
            )
            continue
        repaired_conditions.append(condition)
    if not repaired:
        return arguments
    repaired_task_update = {
        key: value for key, value in task_update.items() if key != "set_conditions"
    }
    repaired_task_update["set_conditions"] = repaired_conditions
    repaired_arguments = {key: value for key, value in parsed.items() if key != "task_update"}
    repaired_arguments["task_update"] = repaired_task_update
    return json.dumps(repaired_arguments)


def _arguments_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if not isinstance(value, str):
        return {}
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return dict(decoded) if isinstance(decoded, dict) else {}


def upstream_headers(client_headers: Mapping[str, str], config: BridgeConfig) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "originator": config.originator}
    authorization = client_headers.get("authorization") or client_headers.get("Authorization")
    if authorization:
        headers["Authorization"] = authorization
    return headers


def forward_chat_request(
    payload: Mapping[str, Any],
    client_headers: Mapping[str, str],
    config: BridgeConfig,
) -> tuple[int, bytes]:
    responses_payload = chat_request_to_responses(payload)
    _append_debug(config, {"direction": "request", "payload": responses_payload})
    request = urllib.request.Request(
        url=config.responses_url,
        data=json.dumps(responses_payload).encode("utf-8"),
        method="POST",
        headers=upstream_headers(client_headers, config),
    )
    try:
        with urllib.request.urlopen(request, timeout=config.timeout_seconds) as response:
            raw = response.read()
            status = int(response.status)
    except urllib.error.HTTPError as error:
        raw = error.read()
        status = int(error.code)
    except urllib.error.URLError as error:
        body = {
            "error": {
                "message": f"bridge upstream request failed: {error.reason}",
                "type": "bridge_upstream_error",
            }
        }
        return 502, json.dumps(body).encode("utf-8")
    _append_debug(
        config,
        {
            "direction": "response",
            "status": status,
            "body": raw.decode("utf-8", "replace"),
        },
    )
    if status >= 400:
        return status, raw
    try:
        decoded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return 502, raw
    model = str(payload.get("model") or "")
    if config.repair_task_update:
        repairs = task_update_repair_count(decoded)
        if repairs:
            sys.stderr.write(
                f"bridge dropped {repairs} question_quote field(s) from task_update sidecars\n"
            )
    completion = responses_to_chat_completion(
        decoded, model, repair_task_update=config.repair_task_update
    )
    return 200, json.dumps(completion).encode("utf-8")


def _append_debug(config: BridgeConfig, entry: Mapping[str, Any]) -> None:
    if not config.debug_log_path:
        return
    with Path(config.debug_log_path).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


class _BridgeServer(ThreadingHTTPServer):
    daemon_threads = True
    bridge_config: BridgeConfig


class _BridgeHandler(BaseHTTPRequestHandler):
    server_version = "openminion-triage-bridge/0.1"
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:
        if self.path.split("?")[0] not in CHAT_PATHS:
            self._send_json(404, {"error": {"message": f"unknown path {self.path}"}})
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": {"message": "request body is not valid JSON"}})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"error": {"message": "request body must be a JSON object"}})
            return
        server = cast(_BridgeServer, self.server)
        try:
            status, response_body = forward_chat_request(
                payload, dict(self.headers), server.bridge_config
            )
        except BridgeRequestError as error:
            self._send_json(400, {"error": {"message": str(error), "type": "bridge_request_error"}})
            return
        self._send_raw(status, response_body)

    def do_GET(self) -> None:
        if self.path.split("?")[0] == "/health":
            self._send_json(200, {"status": "ok"})
            return
        self._send_json(404, {"error": {"message": f"unknown path {self.path}"}})

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write(f"bridge {self.address_string()} {format % args}\n")

    def _send_json(self, status: int, payload: Mapping[str, Any]) -> None:
        self._send_raw(status, json.dumps(payload).encode("utf-8"))

    def _send_raw(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve_bridge(
    config: BridgeConfig,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
) -> None:
    server = _BridgeServer((host, port), _BridgeHandler)
    server.bridge_config = config
    print(f"bridge listening on http://{host}:{port}/v1 -> {config.responses_url}")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _sequence(value: Any) -> list[Mapping[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, Mapping)]


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if not isinstance(part, Mapping):
                continue
            part_type = str(part.get("type") or "")
            if part_type in ("text", "input_text", "output_text"):
                parts.append(str(part.get("text") or ""))
        return "".join(parts)
    return ""


def _responses_tools(value: Any) -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = []
    for tool in _sequence(value):
        function = _mapping(tool.get("function"))
        name = str(function.get("name") or "").strip()
        if not name:
            continue
        parameters = function.get("parameters")
        tools.append(
            {
                "type": "function",
                "name": name,
                "description": str(function.get("description") or ""),
                "parameters": _mapping(parameters)
                or {"type": "object", "properties": {}, "additionalProperties": False},
            }
        )
    return tools


def _responses_tool_choice(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in ("auto", "none", "required"):
            return normalized
        return None
    if isinstance(value, Mapping):
        function = _mapping(value.get("function"))
        name = str(function.get("name") or value.get("name") or "").strip()
        if not name:
            return None
        return "required"
    return None


def _responses_text_format(value: Any) -> Any:
    if not isinstance(value, Mapping):
        return None
    format_type = str(value.get("type") or "").strip()
    if format_type == "json_object":
        return {"type": "json_object"}
    if format_type != "json_schema":
        return None
    schema = _mapping(value.get("json_schema"))
    name = str(schema.get("name") or "structured_output").strip() or "structured_output"
    parameters = _mapping(schema.get("schema"))
    strict = schema.get("strict")
    text_format: dict[str, Any] = {"type": "json_schema", "name": name, "schema": parameters}
    if isinstance(strict, bool):
        text_format["strict"] = strict
    return text_format
