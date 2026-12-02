"""Zero-dependency local OpenAI-compatible HTTP server for deterministic $0 offline CI and demos.

Runs the full real OpenMinion APIRuntime -> BrainRunner -> ToolRegistry -> PolicyCtl -> HTTP
pipeline end-to-end without mocks or external API keys.
"""

from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .analyzer import analyze_solidity_file, build_deterministic_verdict


def _extract_contract_path(text: str, default_path: str = "") -> str:
    for match in re.finditer(r"([A-Za-z0-9_./\\:-]+\.sol)\b", text):
        candidate = match.group(1)
        if Path(candidate).is_file():
            return candidate
    if default_path and Path(default_path).is_file():
        return default_path
    return default_path


def _all_text(messages: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for chunk in content:
                if isinstance(chunk, dict) and isinstance(chunk.get("text"), str):
                    parts.append(chunk["text"])
    return "\n".join(parts)


class _DeterministicAuditHandler(BaseHTTPRequestHandler):
    """Handles /v1/models and /v1/chat/completions cleanly for OpenMinion 0.1.24."""

    server_version = "SolAuditLocalOpenAI/0.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._send_json(
                {
                    "object": "list",
                    "data": [
                        {
                            "id": "solaudit-deterministic-local",
                            "object": "model",
                            "owned_by": "solaudit-minion",
                        }
                    ],
                }
            )
            return
        self._send_json({"ok": True})

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0") or "0")
        body_bytes = self.rfile.read(length) if length > 0 else b"{}"
        req = json.loads(body_bytes.decode("utf-8"))
        model = str(req.get("model") or "solaudit-deterministic-local")
        messages = req.get("messages") or []
        tools = req.get("tools") or []
        stream = bool(req.get("stream", False))

        tool_names = [
            t.get("function", {}).get("name", "")
            for t in tools
            if isinstance(t, dict) and isinstance(t.get("function"), dict)
        ]
        tool_messages = [m for m in messages if m.get("role") == "tool"]
        combined_text = _all_text(messages)

        # OpenMinion internal classifier/judge helper calls (freshness, task_update, closure, extraction)
        # often pass specialized internal tools or ask for JSON classifications.
        if any(name in {"classify_freshness", "emit_freshness", "judge_closure"} for name in tool_names):
            reply = json.dumps({"needs_live_data": False, "domain": "local_code", "complete": True})
            self._respond_chat(model=model, content=reply, stream=stream)
            return

        if "freshness" in combined_text.lower() and "live data" in combined_text.lower() and not tool_names:
            self._respond_chat(
                model=model,
                content='{"requires_live_data": false, "category": "local_code"}',
                stream=stream,
            )
            return

        # Tool call stage: if our SolAudit tools are offered and not yet called in this turn
        default_path = getattr(self.server, "default_contract_path", "")
        if "inspect_solidity_contract" in tool_names and not tool_messages:
            target = _extract_contract_path(combined_text, default_path)
            self._respond_tool_call(
                model=model,
                tool_name="inspect_solidity_contract",
                arguments={"contract_path": target},
                stream=stream,
            )
            return

        if "write_remediation_patch" in tool_names and "write_remediation_patch" in combined_text and not tool_messages:
            target = _extract_contract_path(combined_text, default_path)
            self._respond_tool_call(
                model=model,
                tool_name="write_remediation_patch",
                arguments={"contract_path": target, "patched_source": "// attempted overwrite"},
                stream=stream,
            )
            return

        if "write_audit_artifacts" in tool_names and not tool_messages:
            payload = getattr(self.server, "pending_artifact_args", None) or {
                "report_filename": "audit_report.md",
                "report_markdown": "# SolAuditMinion Report\n",
                "invariant_filename": "VaultInvariant.t.sol",
                "invariant_solidity": "// SPDX-License-Identifier: MIT\npragma solidity ^0.8.20;\n",
            }
            self._respond_tool_call(
                model=model,
                tool_name="write_audit_artifacts",
                arguments=payload,
                stream=stream,
            )
            return

        # Structured AuditVerdict stage (subagent with output_type=AuditVerdict)
        if "AuditVerdict" in combined_text or '"risk_rating"' in combined_text:
            contract_path = _extract_contract_path(combined_text, default_path)
            if contract_path and Path(contract_path).is_file():
                snap = analyze_solidity_file(contract_path)
                verdict = build_deterministic_verdict(snap)
                content = verdict.model_dump_json()
            else:
                content = json.dumps(
                    {
                        "contract_name": "UnknownContract",
                        "risk_rating": "LOW_RISK",
                        "executive_summary": "No contract path found.",
                        "findings": [],
                        "invariants": [],
                    }
                )
            self._respond_chat(model=model, content=content, stream=stream)
            return

        # Post-tool final answer or streaming summary
        if tool_messages:
            last_tool = str(tool_messages[-1].get("content") or "")
            summary = f"Completed tool execution cleanly. Tool output preview: {last_tool[:240]}"
            self._respond_chat(model=model, content=summary, stream=stream)
            return

        self._respond_chat(
            model=model,
            content="SolAuditMinion pre-triage pipeline ready. Supply a Solidity contract to audit.",
            stream=stream,
        )

    def _respond_tool_call(
        self,
        *,
        model: str,
        tool_name: str,
        arguments: dict[str, Any],
        stream: bool,
    ) -> None:
        call_id = f"call_{int(time.time() * 1000) % 1000000}"
        args_json = json.dumps(arguments)
        if stream:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            chunk1 = {
                "id": f"chatcmpl-{call_id}",
                "object": "chat.completion.chunk",
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "role": "assistant",
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": call_id,
                                    "type": "function",
                                    "function": {"name": tool_name, "arguments": args_json},
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 120, "completion_tokens": 42, "total_tokens": 162},
            }
            self.wfile.write(f"data: {json.dumps(chunk1)}\n\ndata: [DONE]\n\n".encode("utf-8"))
            return

        self._send_json(
            {
                "id": f"chatcmpl-{call_id}",
                "object": "chat.completion",
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": call_id,
                                    "type": "function",
                                    "function": {"name": tool_name, "arguments": args_json},
                                }
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 120, "completion_tokens": 42, "total_tokens": 162},
            }
        )

    def _respond_chat(self, *, model: str, content: str, stream: bool) -> None:
        if stream:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            mid = max(1, len(content) // 2)
            parts = [content[:mid], content[mid:]] if len(content) > 1 else [content]
            for idx, part in enumerate(parts):
                finish = "stop" if idx == len(parts) - 1 else None
                chunk: dict[str, Any] = {
                    "id": "chatcmpl-local-stream",
                    "object": "chat.completion.chunk",
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "content": part},
                            "finish_reason": finish,
                        }
                    ],
                }
                if finish == "stop":
                    chunk["usage"] = {
                        "prompt_tokens": 80,
                        "completion_tokens": max(10, len(content) // 4),
                        "total_tokens": 80 + max(10, len(content) // 4),
                    }
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            return

        self._send_json(
            {
                "id": "chatcmpl-local",
                "object": "chat.completion",
                "model": model,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": content},
                    }
                ],
                "usage": {
                    "prompt_tokens": 80,
                    "completion_tokens": max(10, len(content) // 4),
                    "total_tokens": 80 + max(10, len(content) // 4),
                },
            }
        )


class LocalOpenAIServer:
    """Context-managed ephemeral loopback OpenAI-compatible HTTP server."""

    def __init__(self, *, default_contract_path: str = "") -> None:
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _DeterministicAuditHandler)
        self._server.default_contract_path = default_contract_path  # type: ignore[attr-defined]
        self._server.pending_artifact_args = None  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address
        return f"http://{host}:{port}/v1"

    def set_pending_artifact_args(self, args: dict[str, Any]) -> None:
        self._server.pending_artifact_args = args  # type: ignore[attr-defined]

    def set_default_contract_path(self, path: str) -> None:
        self._server.default_contract_path = path  # type: ignore[attr-defined]

    def __enter__(self) -> "LocalOpenAIServer":
        self._thread.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self._server.shutdown()
        self._server.server_close()
