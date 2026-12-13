"""Deterministic local Mock Cortensor Router HTTP server for offline testing & demos."""

from __future__ import annotations

from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from typing import Any


@dataclass
class MockRouterState:
    """Configurable server state for simulating Cortensor Router behaviors."""

    mode: str = "healthy"  # healthy | malformed_json | provider_error | slow | urn_pending_then_ok
    urn_pending_remaining: int = 1
    slow_delay_seconds: float = 2.0
    miner_answer: str = '{"status":"ok","network":"cortensor-mainnet-alpha"}'
    divergent_miner: bool = False
    requests: list[dict[str, Any]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)


class MockCortensorRouter:
    """In-process HTTP server speaking Cortensor /api/v2/completions & /v1/chat/completions."""

    def __init__(self, state: MockRouterState | None = None) -> None:
        self.state = state or MockRouterState()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_v1_url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address
        return f"http://{host}:{port}/v1"

    @property
    def chat_completions_url(self) -> str:
        return f"{self.base_v1_url}/chat/completions"

    @property
    def v2_completions_url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address
        return f"http://{host}:{port}/api/v2/completions"

    def __enter__(self) -> "MockCortensorRouter":
        router = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                del format, args

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length).decode("utf-8", errors="replace")
                try:
                    payload = json.loads(raw_body) if raw_body else {}
                except json.JSONDecodeError:
                    payload = {}

                with router.state.lock:
                    router.state.requests.append({"path": self.path, "payload": payload})
                    mode = router.state.mode

                if mode == "slow":
                    time.sleep(router.state.slow_delay_seconds)

                if mode == "provider_error":
                    self._send_json(503, {"error": {"message": "Cortensor miner pool overloaded", "code": "OVERLOADED"}})
                    return

                if self.path.endswith("/api/v2/completions"):
                    self._handle_v2_completion(payload)
                    return

                if self.path.endswith("/v1/chat/completions") or self.path.endswith("/chat/completions"):
                    self._handle_chat_completion(payload)
                    return

                self._send_json(404, {"error": {"message": f"Unknown route: {self.path}"}})

            def _handle_v2_completion(self, payload: dict[str, Any]) -> None:
                with router.state.lock:
                    if router.state.mode == "urn_pending_then_ok" and router.state.urn_pending_remaining > 0:
                        router.state.urn_pending_remaining -= 1
                        self._send_json(
                            200,
                            {
                                "id": "cor-pending-1",
                                "status": "queued",
                                "choices": [{"text": "", "finish_reason": "pending"}],
                                "urn": "urn:blob:pending-offchain-result",
                            },
                        )
                        return
                    answer = router.state.miner_answer
                    if router.state.divergent_miner and int(payload.get("session_id", 1)) % 2 == 0:
                        answer = '{"status":"divergent","network":"cortensor-testnet"}'

                self._send_json(
                    200,
                    {
                        "id": "cor-v2-1",
                        "model": payload.get("model", "gpt-oss-20b"),
                        "choices": [{"text": answer, "finish_reason": "stop"}],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 18, "total_tokens": 30},
                    },
                )

            def _handle_chat_completion(self, payload: dict[str, Any]) -> None:
                with router.state.lock:
                    mode = router.state.mode
                    answer = router.state.miner_answer

                messages = payload.get("messages", [])
                tools = payload.get("tools", [])
                tool_schemas = {
                    t.get("function", {}).get("name"): t.get("function", {}).get("parameters", {})
                    for t in tools
                    if isinstance(t, dict) and isinstance(t.get("function"), dict)
                }
                tool_names = set(tool_schemas.keys())
                model_name = str(payload.get("model", "gpt-oss-20b"))

                # OpenMinion internal BrainRunner structured phases use submit_output.
                if "submit_output" in tool_names:
                    self._handle_submit_output_phase(
                        model_name=model_name,
                        schema=tool_schemas["submit_output"],
                        messages=messages,
                        mode=mode,
                    )
                    return

                if mode == "malformed_json":
                    self._send_chat_text(model_name, "NOT VALID JSON VERDICT")
                    return

                # Direct PoI probe request (no OpenMinion tool loop)
                if not tools:
                    self._send_chat_text(model_name, answer)
                    return

                tool_outputs = [
                    str(m.get("content", ""))
                    for m in messages
                    if isinstance(m, dict) and m.get("role") == "tool"
                ]
                last_content = "\n".join(
                    str(m.get("content", ""))
                    for m in messages
                    if isinstance(m, dict) and m.get("role") == "user"
                )

                # Turn 1 (before any tool output exists in this conversation): call tool once.
                if not tool_outputs:
                    if "write_audit_report" in tool_names and "write" in last_content.lower():
                        self._send_tool_call(
                            model_name,
                            "call_write_1",
                            "write_audit_report",
                            {"filename": "poi-audit-report.md", "content": "# PoI Audit Report\n\nVerdict: PASS\n"},
                        )
                        return
                    if "inspect_workspace_config" in tool_names:
                        self._send_tool_call(
                            model_name,
                            "call_inspect_1",
                            "inspect_workspace_config",
                            {"target_subdir": ""},
                        )
                        return
                    if "verify_evidence_claims" in tool_names:
                        claimed = _extract_claimed_from_prompt(last_content)
                        self._send_tool_call(
                            model_name,
                            "call_verify_1",
                            "verify_evidence_claims",
                            {"claimed_metrics_json": json.dumps(claimed)},
                        )
                        return

                # Turn 2 after tool execution: synthesize strictly from tool output.
                if "verify_evidence_claims" in tool_names:
                    parsed = _unwrap_tool_output(tool_outputs[-1]) if tool_outputs else {}
                    grounded = bool(parsed.get("grounded", False))
                    mismatches = list(parsed.get("mismatches", []))
                    review = {
                        "grounded": grounded,
                        "unverified_claims": mismatches,
                        "notes": (
                            "Verified directly against EvidenceLedger."
                            if grounded
                            else "Found claim mismatch against EvidenceLedger."
                        ),
                    }
                    self._send_chat_text(model_name, json.dumps(review))
                    return

                if "write_audit_report" in tool_names:
                    parsed = _unwrap_tool_output(tool_outputs[-1]) if tool_outputs else {}
                    if parsed.get("ok"):
                        self._send_chat_text(
                            model_name,
                            f"Report written to {parsed.get('path')}",
                        )
                    else:
                        self._send_chat_text(
                            model_name,
                            f"Report write blocked: {parsed.get('error', 'denied by operator policy')}",
                        )
                    return

                parsed = _unwrap_tool_output(tool_outputs[-1]) if tool_outputs else {}
                hygiene_count = int(parsed.get("hygiene_issue_count", 0))
                raw_findings = parsed.get("findings", [])
                finding_msgs = [
                    f"[{f.get('severity')}] {f.get('rule_id')}: {f.get('message')}"
                    for f in raw_findings
                    if isinstance(f, dict)
                ]
                has_critical = any(
                    isinstance(f, dict) and f.get("severity") == "CRITICAL"
                    for f in raw_findings
                )
                verdict_label = "FAIL" if has_critical else ("WARN" if hygiene_count > 0 else "PASS")
                verdict_payload = {
                    "verdict": verdict_label,
                    "consensus_score": 1.0,
                    "agreement_ratio": 1.0,
                    "hygiene_issue_count": hygiene_count,
                    "verified_claims": [
                        f"Observed {hygiene_count} workspace hygiene issue(s).",
                    ],
                    "findings": finding_msgs,
                    "summary": f"Completed workspace & PoI readiness audit with verdict {verdict_label}.",
                    "recommended_actions": [
                        f.get("remediation", "")
                        for f in raw_findings
                        if isinstance(f, dict) and f.get("remediation")
                    ] or ["No remediation required."],
                }
                self._send_chat_text(model_name, json.dumps(verdict_payload))

            def _handle_submit_output_phase(
                self,
                *,
                model_name: str,
                schema: dict[str, Any],
                messages: list[dict[str, Any]],
                mode: str,
            ) -> None:
                title = str(schema.get("title", "")).strip()
                if title == "UserMessageCandidateReport":
                    self._send_tool_call(model_name, "call_sub_1", "submit_output", {"items": []})
                    return
                if title == "FreshnessContract":
                    self._send_tool_call(
                        model_name,
                        "call_sub_2",
                        "submit_output",
                        {
                            "intent": "audit",
                            "domain": "general",
                            "time_sensitive": False,
                            "needs_live_data": False,
                            "needs_sources": False,
                            "needs_exact_date": False,
                            "answer_mode": "local_only",
                            "reason": "Local workspace audit.",
                            "confidence": 0.99,
                        },
                    )
                    return
                if title == "ClosureJudgment":
                    candidate_answer = _extract_action_summary(messages)
                    if mode == "malformed_json":
                        candidate_answer = "NOT VALID JSON VERDICT"
                    elif candidate_answer.startswith("{"):
                        # Avoid OpenMinion double-parsing a raw JSON string into a dict for final_answer: str
                        candidate_answer = f"Structured result: {candidate_answer}"
                    self._send_tool_call(
                        model_name,
                        "call_sub_3",
                        "submit_output",
                        {
                            "satisfied": True,
                            "reason": "Requested tools executed and structured answer produced.",
                            "next_action": "close",
                            "final_answer": candidate_answer,
                            "mutation_claimed": False,
                        },
                    )
                    return
                self._send_tool_call(model_name, "call_sub_0", "submit_output", {})

            def _send_tool_call(
                self, model: str, call_id: str, name: str, arguments: dict[str, Any]
            ) -> None:
                self._send_json(
                    200,
                    {
                        "id": "chatcmpl-tool-1",
                        "object": "chat.completion",
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "message": {
                                    "role": "assistant",
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": call_id,
                                            "type": "function",
                                            "function": {
                                                "name": name,
                                                "arguments": json.dumps(arguments),
                                            },
                                        }
                                    ],
                                },
                                "finish_reason": "tool_calls",
                            }
                        ],
                        "usage": {"prompt_tokens": 20, "completion_tokens": 12, "total_tokens": 32},
                    },
                )

            def _send_chat_text(self, model: str, content: str) -> None:
                self._send_json(
                    200,
                    {
                        "id": "chatcmpl-text-1",
                        "object": "chat.completion",
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": content},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 24, "completion_tokens": 30, "total_tokens": 54},
                    },
                )

            def _send_json(self, code: int, body: dict[str, Any]) -> None:
                encoded = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *args: Any) -> None:
        del args
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)


def _safe_json(raw: str) -> dict[str, Any]:
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _unwrap_tool_output(raw: str) -> dict[str, Any]:
    """Unwrap OpenMinion's {status, summary, outputs: {data: ...}} tool envelope."""
    outer = _safe_json(raw)
    outputs = outer.get("outputs")
    if isinstance(outputs, dict) and isinstance(outputs.get("data"), str):
        inner = _safe_json(outputs["data"])
        if inner:
            return inner
    return outer


def _extract_claimed_from_prompt(prompt: str) -> dict[str, Any]:
    for line in prompt.splitlines():
        if line.startswith("CLAIMED_METRICS="):
            return _safe_json(line.split("=", 1)[1])
    return {}


def _extract_action_summary(messages: list[dict[str, Any]]) -> str:
    for msg in messages:
        content = str(msg.get("content", ""))
        marker = "action_summary:"
        if marker in content:
            after = content.split(marker, 1)[1]
            line = after.split("\nclosure_action_outputs:", 1)[0].strip()
            if line:
                return line
    return "{}"
