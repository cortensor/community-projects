"""Deterministic local HTTP fault simulator for Cortensor Portal and Router."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from typing import Any, Literal, Self

ScenarioName = Literal[
    "healthy_portal",
    "urn_pending_recovery",
    "benign_message_envelope",
    "session_failover",
    "sse_non_streaming",
    "approval_tool_call",
]


def _chat_completion(message: dict[str, Any], finish_reason: str = "stop") -> dict[str, Any]:
    return {
        "id": "sim-chat-1",
        "object": "chat.completion",
        "model": "sim-oss-20b",
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
    }


def _tool_call_completion(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return _chat_completion(
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"call-{name}",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(arguments)},
                }
            ],
        },
        finish_reason="tool_calls",
    )


class CortensorFaultSimulator:
    """Thread-safe local HTTP simulator reproducing real Cortensor transport edge cases."""

    def __init__(
        self,
        scenario: ScenarioName = "healthy_portal",
        *,
        approval_tool_name: str = "plugin.cortensor_bridge.write_cutover_profile",
        approval_tool_args: dict[str, Any] | None = None,
    ) -> None:
        self.scenario: ScenarioName = scenario
        self.approval_tool_name = approval_tool_name
        self.approval_tool_args = approval_tool_args or {}
        self._lock = Lock()
        self.requests: list[dict[str, Any]] = []
        self._attempt_counts: dict[str, int] = {}
        self._server: ThreadingHTTPServer | None = None
        self._thread: Thread | None = None

    @property
    def port(self) -> int:
        if self._server is None:
            raise RuntimeError("Simulator is not running")
        return int(self._server.server_port)

    @property
    def openai_base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    @property
    def router_base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/api/v2/completions"

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()

    def start(self) -> None:
        sim = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args: object) -> None:
                return

            def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _send_sse(self, text: str) -> None:
                chunk = json.dumps({"choices": [{"delta": {"content": text}}]})
                body = f"data: {chunk}\n\ndata: [DONE]\n\n".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path.rstrip("/").endswith("/models"):
                    self._send_json(
                        {
                            "object": "list",
                            "data": [{"id": "oss-20b", "object": "model"}],
                        }
                    )
                    return
                self._send_json({"ok": True, "scenario": sim.scenario})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                payload = json.loads(raw) if raw.strip() else {}
                with sim._lock:
                    sim.requests.append({"path": self.path, "payload": payload})
                    count = sim._attempt_counts.get(self.path, 0) + 1
                    sim._attempt_counts[self.path] = count

                if sim.scenario == "sse_non_streaming":
                    self._send_sse("sse-stream-envelope")
                    return

                if sim.scenario == "urn_pending_recovery":
                    if count == 1:
                        self._send_json(
                            {
                                "id": "cmpl-urn-1",
                                "status": "pending",
                                "urn": "urn:blob:cortensor-pending-1",
                                "choices": [{"index": 0, "text": ""}],
                            }
                        )
                        return
                    self._send_json(
                        _chat_completion({"role": "assistant", "content": "urn-recovered"})
                    )
                    return

                if sim.scenario == "benign_message_envelope":
                    self._send_json(
                        {
                            "id": "cmpl-msg-1",
                            "status": "ok",
                            "message": "completed",
                            "choices": [
                                {
                                    "index": 0,
                                    "message": {"role": "assistant", "content": "pong"},
                                    "finish_reason": "stop",
                                }
                            ],
                        }
                    )
                    return

                if sim.scenario == "session_failover":
                    sid = payload.get("session_id")
                    if sid == 101:
                        self._send_json(
                            {"error": {"message": "session temporarily unavailable, try again"}}
                        )
                        return
                    self._send_json(
                        _chat_completion(
                            {"role": "assistant", "content": f"served-by-session-{sid}"}
                        )
                    )
                    return

                # OpenAI-compatible paths (healthy_portal and approval_tool_call)
                tool_choice = payload.get("tool_choice")
                forced = (
                    tool_choice.get("function", {}).get("name")
                    if isinstance(tool_choice, dict)
                    else ""
                )
                submit_tool = next(
                    (
                        item
                        for item in (payload.get("tools") or [])
                        if item.get("function", {}).get("name") == "submit_output"
                    ),
                    None,
                )
                if forced == "submit_output" and submit_tool is not None:
                    title = submit_tool["function"].get("parameters", {}).get("title")
                    if title == "ClosureJudgment":
                        self._send_json(
                            _tool_call_completion(
                                "submit_output",
                                {
                                    "satisfied": True,
                                    "next_action": "close",
                                    "final_answer": "CUTOVER_SIM_COMPLETE",
                                },
                            )
                        )
                        return
                    if title == "FinalizationStatus":
                        self._send_json(
                            _tool_call_completion(
                                "submit_output",
                                {"status": "final_answer", "reasoning": "verified"},
                            )
                        )
                        return

                if sim.scenario == "approval_tool_call":
                    offered = {
                        item.get("function", {}).get("name")
                        for item in (payload.get("tools") or [])
                    }
                    wire_name = sim.approval_tool_name.replace(".", "_")
                    matched_name = (
                        sim.approval_tool_name
                        if sim.approval_tool_name in offered
                        else (wire_name if wire_name in offered else None)
                    )
                    messages = payload.get("messages") or []
                    tool_seen = any(m.get("role") == "tool" for m in messages)
                    if matched_name and not tool_seen:
                        self._send_json(
                            _tool_call_completion(
                                matched_name,
                                sim.approval_tool_args,
                            )
                        )
                        return

                user_text = ""
                for msg in reversed(payload.get("messages") or []):
                    if msg.get("role") == "user":
                        user_text = str(msg.get("content") or "")
                        break
                if "JSON" in user_text:
                    self._send_json(
                        _chat_completion(
                            {"role": "assistant", "content": '{"status":"ready","sum":42}'}
                        )
                    )
                    return
                self._send_json(
                    _chat_completion({"role": "assistant", "content": "CUTOVER_SIM_COMPLETE"})
                )

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
