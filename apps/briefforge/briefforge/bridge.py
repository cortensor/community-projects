"""Local OpenAI-compatible bridge to the Gemini native API.

Why this exists: the Gemini API key for this project is held in the Secure
Vault and only reaches the process as an ``hsurr:`` surrogate. The vault
swaps the surrogate for the real key only when it is sent in the
``x-goog-api-key`` header to ``generativelanguage.googleapis.com`` (the
connector's registered placement). The OpenAI-compatible endpoint instead
requires an ``Authorization: Bearer`` header, which is *not* swapped, so a
direct OpenAI-adapter call fails with "Please pass a valid API key".

The bridge accepts OpenAI-compatible ``/chat/completions`` requests on
localhost and forwards them to the Gemini native ``generateContent``
endpoint with the surrogate in ``x-goog-api-key``. It never logs headers,
keys, or request bodies. It binds to 127.0.0.1 only.

This is an environment-specific workaround, not the submission's default:
with a real API key, BriefForge talks to Gemini's OpenAI-compatible
endpoint directly (see ``agents.json``). The bridge is used only when the
launcher detects a surrogate key.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-flash-lite-latest"
UPSTREAM_TIMEOUT = 120

_ALLOWED_SCHEMA_KEYS = {"type", "properties", "required", "items", "enum", "description"}


def _clean_schema(schema: object) -> dict:
    """Strip JSON-schema keywords Gemini rejects; keep the core shape."""
    if not isinstance(schema, dict):
        return {"type": "object", "properties": {}}
    cleaned: dict = {}
    for key, value in schema.items():
        if key not in _ALLOWED_SCHEMA_KEYS:
            continue
        if key == "properties" and isinstance(value, dict):
            cleaned[key] = {k: _clean_schema(v) for k, v in value.items()}
        elif key == "items":
            cleaned[key] = _clean_schema(value)
        else:
            cleaned[key] = value
    cleaned.setdefault("type", "object")
    return cleaned


def openai_to_gemini(payload: dict) -> tuple[str, dict]:
    """Translate an OpenAI chat-completions payload to a Gemini request.

    Returns (model, gemini_payload). Raises ValueError on bad input.
    """
    model = str(payload.get("model") or DEFAULT_MODEL)
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("messages must be a non-empty list")

    system_parts: list[dict] = []
    contents: list[dict] = []
    call_id_to_name: dict[str, str] = {}

    for message in messages:
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        content = message.get("content")
        text = ""
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text = "\n".join(
                str(p.get("text", ""))
                for p in content
                if isinstance(p, dict) and p.get("type") == "text"
            )
        if role == "system":
            if text:
                system_parts.append({"text": text})
            continue
        if role == "assistant":
            parts: list[dict] = []
            if text:
                parts.append({"text": text})
            for call in message.get("tool_calls") or []:
                fn = call.get("function", {}) if isinstance(call, dict) else {}
                name = str(fn.get("name", ""))
                call_id = str(call.get("id", ""))
                if name and call_id:
                    call_id_to_name[call_id] = name
                raw_args = fn.get("arguments", "{}")
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                except json.JSONDecodeError:
                    args = {}
                if not isinstance(args, dict):
                    args = {}
                if name:
                    parts.append({"functionCall": {"name": name, "args": args}})
            if parts:
                contents.append({"role": "model", "parts": parts})
            continue
        if role == "tool":
            name = call_id_to_name.get(str(message.get("tool_call_id", "")), "")
            result_text = text if text else ""
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": name or "unknown_tool",
                                "response": {"result": result_text},
                            }
                        }
                    ],
                }
            )
            continue
        # user and anything else
        if text:
            contents.append({"role": "user", "parts": [{"text": text}]})

    if not contents:
        raise ValueError("no usable messages")

    gemini: dict = {"contents": contents}
    if system_parts:
        gemini["systemInstruction"] = {"parts": system_parts}

    tools = payload.get("tools")
    if isinstance(tools, list) and tools:
        declarations = []
        for tool in tools:
            fn = tool.get("function", {}) if isinstance(tool, dict) else {}
            name = str(fn.get("name", ""))
            if not name:
                continue
            declarations.append(
                {
                    "name": name,
                    "description": str(fn.get("description", "")),
                    "parameters": _clean_schema(fn.get("parameters", {})),
                }
            )
        if declarations:
            gemini["tools"] = [{"functionDeclarations": declarations}]

    choice = payload.get("tool_choice")
    if isinstance(choice, dict) and choice.get("type") == "function":
        fn_name = str((choice.get("function") or {}).get("name", ""))
        mode = "ANY" if fn_name else "AUTO"
        config: dict = {"mode": mode}
        if fn_name:
            config["allowedFunctionNames"] = [fn_name]
        gemini["toolConfig"] = {"functionCallingConfig": config}
    elif choice == "none":
        gemini["toolConfig"] = {"functionCallingConfig": {"mode": "NONE"}}
    elif choice == "auto":
        gemini["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}

    generation_config: dict = {}
    if payload.get("temperature") is not None:
        try:
            generation_config["temperature"] = float(payload["temperature"])
        except (TypeError, ValueError):
            pass
    if payload.get("max_tokens") is not None:
        try:
            generation_config["maxOutputTokens"] = int(payload["max_tokens"])
        except (TypeError, ValueError):
            pass
    if generation_config:
        gemini["generationConfig"] = generation_config
    return model, gemini


_FINISH_MAP = {
    "STOP": "stop",
    "MAX_TOKENS": "length",
    "SAFETY": "content_filter",
    "RECITATION": "content_filter",
    "OTHER": "stop",
}


def gemini_to_openai(model: str, data: dict, request_id: str) -> dict:
    """Translate a Gemini generateContent response to OpenAI format."""
    candidates = data.get("candidates") or []
    content = ""
    tool_calls: list[dict] = []
    finish_reason = "stop"
    if candidates:
        candidate = candidates[0] if isinstance(candidates[0], dict) else {}
        finish_reason = _FINISH_MAP.get(
            str(candidate.get("finishReason", "STOP")), "stop"
        )
        for part in (candidate.get("content") or {}).get("parts", []):
            if not isinstance(part, dict):
                continue
            if "text" in part:
                content += str(part["text"])
            call = part.get("functionCall")
            if isinstance(call, dict) and call.get("name"):
                tool_calls.append(
                    {
                        "id": "call_" + secrets.token_hex(6),
                        "type": "function",
                        "function": {
                            "name": str(call["name"]),
                            "arguments": json.dumps(
                                call.get("args", {}), ensure_ascii=False
                            ),
                        },
                    }
                )
    elif (data.get("promptFeedback") or {}).get("blockReason"):
        finish_reason = "content_filter"
        content = "The model declined to answer this request."
    if tool_calls:
        finish_reason = "tool_calls"
    usage = data.get("usageMetadata") or {}
    return {
        "id": request_id,
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": content or None,
                    "tool_calls": tool_calls or None,
                },
                "finish_reason": finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": int(usage.get("promptTokenCount") or 0),
            "completion_tokens": int(usage.get("candidatesTokenCount") or 0),
            "total_tokens": int(usage.get("totalTokenCount") or 0),
        },
    }


def _sse_chunks(openai_response: dict) -> list[str]:
    """Render an OpenAI response as SSE chunks (for stream=true clients)."""
    request_id = openai_response["id"]
    model = openai_response["model"]
    choice = openai_response["choices"][0]
    message = choice["message"]
    created = openai_response["created"]
    chunks: list[str] = []
    delta: dict = {"role": "assistant"}
    if message.get("content"):
        delta["content"] = message["content"]
    if message.get("tool_calls"):
        delta["tool_calls"] = [
            {
                "index": i,
                "id": call["id"],
                "type": "function",
                "function": call["function"],
            }
            for i, call in enumerate(message["tool_calls"])
        ]
    chunks.append(
        "data: "
        + json.dumps(
            {
                "id": request_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [
                    {"index": 0, "delta": delta, "finish_reason": None}
                ],
            }
        )
    )
    chunks.append(
        "data: "
        + json.dumps(
            {
                "id": request_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [
                    {"index": 0, "delta": {}, "finish_reason": choice["finish_reason"]}
                ],
            }
        )
    )
    chunks.append("data: [DONE]")
    return chunks


class BridgeHandler(BaseHTTPRequestHandler):
    """Minimal OpenAI-compatible endpoint. Logs method/path/status only."""

    server_version = "BriefForgeBridge/0.1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:  # keep logs key-free
        sys.stderr.write(
            f"bridge {self.command} {self.path.split('?')[0]} -> {args[0] if args else ''}\n"
        )

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - stdlib name
        path = urllib.parse.urlparse(self.path).path
        if path.rstrip("/").endswith("/models"):
            self._send_json(
                200,
                {
                    "object": "list",
                    "data": [
                        {
                            "id": DEFAULT_MODEL,
                            "object": "model",
                            "created": int(time.time()),
                            "owned_by": "google",
                        }
                    ],
                },
            )
        elif path.rstrip("/") in ("/health", "/v1/health"):
            self._send_json(200, {"status": "ok"})
        else:
            self._send_json(404, {"error": {"message": "not found", "type": "not_found"}})

    def do_POST(self) -> None:  # noqa: N802 - stdlib name
        path = urllib.parse.urlparse(self.path).path
        if not path.rstrip("/").endswith("/chat/completions"):
            self._send_json(
                404, {"error": {"message": "not found", "type": "not_found"}}
            )
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(
                400, {"error": {"message": "invalid JSON body", "type": "invalid_request"}}
            )
            return
        try:
            model, gemini_payload = openai_to_gemini(payload)
        except ValueError as exc:
            self._send_json(
                400, {"error": {"message": str(exc), "type": "invalid_request"}}
            )
            return
        api_key = os.environ.get("BRIEFFORGE_GEMINI_KEY", "")
        if not api_key:
            self._send_json(
                500,
                {
                    "error": {
                        "message": "bridge has no Gemini key configured",
                        "type": "server_error",
                    }
                },
            )
            return
        url = f"{GEMINI_BASE}/models/{urllib.parse.quote(model, safe='')}:generateContent"
        request = urllib.request.Request(
            url,
            data=json.dumps(gemini_payload).encode("utf-8"),
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=UPSTREAM_TIMEOUT) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = json.loads(exc.read().decode("utf-8"))["error"]["message"]
            except Exception:
                detail = f"Gemini HTTP {exc.code}"
            self._send_json(
                502,
                {
                    "error": {
                        "message": f"upstream error: {detail}",
                        "type": "upstream_error",
                    }
                },
            )
            return
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            self._send_json(
                502,
                {
                    "error": {
                        "message": f"upstream unreachable: {exc}",
                        "type": "upstream_error",
                    }
                },
            )
            return
        request_id = "chatcmpl-" + secrets.token_hex(8)
        try:
            openai_response = gemini_to_openai(model, data, request_id)
        except Exception as exc:  # malformed upstream payload
            self._send_json(
                502,
                {
                    "error": {
                        "message": f"bad upstream payload: {exc}",
                        "type": "upstream_error",
                    }
                },
            )
            return
        if payload.get("stream"):
            chunks = _sse_chunks(openai_response)
            body = ("\n\n".join(chunks) + "\n\n").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._send_json(200, openai_response)


def serve(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    """Start the bridge on localhost. Returns the server (caller serves it)."""
    server = ThreadingHTTPServer((host, port), BridgeHandler)
    return server
