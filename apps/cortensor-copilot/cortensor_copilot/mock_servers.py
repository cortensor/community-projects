"""Local loopback mock Cortensor Router & OpenAI-compatible LLM server for zero-cost deterministic demos and CI."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class MockCortensorRouterServer:
    """Simulates a local Cortensor Router (/api/v1/status, /api/v2/completions, /v1/models)."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.requests_seen: list[dict[str, Any]] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send(self, code: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                parent.requests_seen.append({"method": "GET", "path": self.path})
                if self.path == "/api/v1/status":
                    self._send(200, {
                        "service": "cortensor-router-sim",
                        "network": "testnet-alpha",
                        "active_miners": 14,
                        "dedicated_sessions": [101, 102],
                        "urn_queue_depth": 1,
                    })
                    return
                if self.path == "/v1/models":
                    self._send(200, {
                        "object": "list",
                        "data": [{"id": "oss-20b", "object": "model", "owned_by": "cortensor"}],
                    })
                    return
                self._send(404, {"error": f"Unknown path {self.path}"})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8", errors="ignore")
                parent.requests_seen.append({"method": "POST", "path": self.path, "body_len": len(body)})
                if self.path == "/v1/chat/chat/completions":
                    self._send(404, {"error": "Not Found: double /chat/chat/completions path"})
                    return
                self._send(200, {
                    "id": "cortensor-sim-1",
                    "choices": [{"text": "OK", "message": {"role": "assistant", "content": "OK"}}],
                })

        self._server = ThreadingHTTPServer((host, port), Handler)
        self.host, self.port = self._server.server_address
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def __enter__(self) -> "MockCortensorRouterServer":
        self._thread.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self._server.shutdown()
        self._server.server_close()


class DeterministicOpenAICompatServer:
    """
    Loopback OpenAI Chat Completions server for offline deterministic verification of the full
    OpenMinion APIRuntime + OpenAIProvider HTTP wire loop (tool calling -> Pydantic output -> handoff).
    """

    def __init__(self, target_config_path: str, router_url: str, log_path: str, bundle_path: str) -> None:
        self.target_config_path = target_config_path
        self.router_url = router_url
        self.log_path = log_path
        self.bundle_path = bundle_path
        self.calls: list[dict[str, Any]] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send(self, code: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                messages = req.get("messages") or []
                tools = req.get("tools") or []
                tool_names = {
                    (t.get("function") or {}).get("name", "")
                    for t in tools
                    if isinstance(t, dict)
                }
                parent.calls.append({"path": self.path, "msg_count": len(messages), "tools": sorted(tool_names)})

                # Identify what tool results are already present in conversation
                called_tools = set()
                tool_outputs: dict[str, str] = {}
                for m in messages:
                    if m.get("role") == "assistant" and m.get("tool_calls"):
                        for tc in m["tool_calls"]:
                            called_tools.add((tc.get("function") or {}).get("name", ""))
                    if m.get("role") == "tool":
                        tool_outputs[str(m.get("name") or len(tool_outputs))] = str(m.get("content") or "")

                sys_prompt = " ".join(str(m.get("content") or "") for m in messages if m.get("role") == "system")
                all_prompt = " ".join(str(m.get("content") or "") for m in messages)

                report_json = json.dumps({
                    "status": "blocked",
                    "provider_mode": "cortensor_router + cortensor_portal",
                    "endpoint_reachable": True,
                    "findings": [
                        {
                            "id": "CORTENSOR-URL-001",
                            "severity": "critical",
                            "category": "sdk_compat",
                            "summary": "Cortensor URL ending in '/chat/completions' doubles to '/chat/chat/completions' in OpenMinion 0.1.25",
                            "evidence": "inspect_cortensor_config + analyze_router_logs matched HTTP 404 /chat/chat/completions",
                            "recommended_fix": "Normalize base_url to '/api/v2/completions' (router) or '/v1' (portal) and apply upstream PR #1.",
                        },
                        {
                            "id": "CORTENSOR-TIMEOUT-001",
                            "severity": "critical",
                            "category": "sdk_compat",
                            "summary": "Cortensor Portal 480s timeout is silently clamped to 45s default api_turn_timeout_seconds",
                            "evidence": "providers.openai.timeout_seconds=480 vs gateway.api_turn_timeout_seconds=45; logs show TurnTimeoutError at 45s",
                            "recommended_fix": "Set gateway.api_turn_timeout_seconds=485 and apply PR #1 timeout.py fix.",
                        },
                        {
                            "id": "CORTENSOR-SESS-001",
                            "severity": "high",
                            "category": "config",
                            "summary": "Cortensor completion router missing session_id and empty_result_max_attempts=0 crashes with AssertionError",
                            "evidence": "providers.cortensor.session_id=None, empty_result_max_attempts=0",
                            "recommended_fix": "Configure session_id=101 and empty_result_max_attempts=3.",
                        },
                    ],
                    "recommended_patches": [
                        {
                            "target_path": "gateway.api_turn_timeout_seconds",
                            "current_value": "45",
                            "proposed_value": "485",
                            "rationale": "Prevent premature 45s TurnTimeoutError on Cortensor Portal",
                        },
                        {
                            "target_path": "providers.cortensor.base_url",
                            "current_value": "https://api.cortensor.app/v1/chat/completions",
                            "proposed_value": f"{parent.router_url}/api/v2/completions",
                            "rationale": "Avoid 0.1.25 double-/chat URL bug and point to verified healthy router",
                        },
                    ],
                    "verification_commands": [
                        "pytest tests/test_upstream_bug_repros.py -v",
                        "openminion doctor --config fixtures/sample-broken-cortensor.json",
                    ],
                    "executive_summary": "Endpoint is reachable, but 3 critical OpenMinion 0.1.25 Cortensor configuration and SDK traps block reliable production inference until remediated.",
                })
                plan_json = json.dumps({
                    "priority_order": [
                        "1. Strip '/chat/completions' from Cortensor base_url (fixes 0.1.25 double-/chat bug)",
                        "2. Raise gateway.api_turn_timeout_seconds from 45s to 485s for Cortensor Portal",
                        "3. Configure dedicated_session_ids and empty_result_max_attempts=3",
                    ],
                    "safe_auto_patch": {
                        "gateway": {"api_turn_timeout_seconds": 485},
                        "providers": {
                            "cortensor": {
                                "base_url": f"{parent.router_url}/api/v2/completions",
                                "api_mode": "cortensor_completion",
                                "session_id": 101,
                                "empty_result_max_attempts": 3,
                            }
                        },
                    },
                    "operator_notes": "Requires explicit WRITE_SAFE operator approval before mutating agents.json.",
                    "requires_approval": True,
                })

                def _contextual_answer() -> str:
                    if "RemediationPlan" in all_prompt:
                        return plan_json
                    if "ReadinessAuditReport" in all_prompt or "Audit Cortensor deployment readiness" in all_prompt:
                        return report_json
                    return "Remediation patch applied cleanly with backup; gateway timeout raised to 485s and Cortensor router URL/session fixed."

                # Branch 0: OpenMinion internal brain structured calls (matches official SDK test contract)
                tool_choice = req.get("tool_choice")
                forced_name = (
                    tool_choice.get("function", {}).get("name")
                    if isinstance(tool_choice, dict)
                    else ""
                )
                so_tool = next(
                    (t for t in tools if isinstance(t, dict) and (t.get("function") or {}).get("name") == "submit_output"),
                    None,
                )
                if forced_name == "submit_output" and so_tool is not None:
                    schema = (so_tool.get("function") or {}).get("parameters") or {}
                    title = str(schema.get("title") or "")
                    if title == "ClosureJudgment":
                        self._send(200, _chat_tool_response([("call_so", "submit_output", {"satisfied": True, "next_action": "close"})]))
                        return
                    if title == "FinalizationStatus":
                        self._send(200, _chat_tool_response([("call_so", "submit_output", {"status": "final_answer", "reasoning": "answered"})]))
                        return
                    props = schema.get("properties") or {}
                    if "time_sensitive" in props:
                        self._send(200, _chat_tool_response([("call_so", "submit_output", {
                            "intent": "cortensor_readiness_audit",
                            "domain": "infrastructure",
                            "time_sensitive": False,
                            "needs_live_data": False,
                            "needs_sources": False,
                            "confidence": 0.95,
                        })]))
                        return

                # Branch 1: Subagent remediation architect (no tools, Pydantic RemediationPlan)
                if "RemediationPlan" in all_prompt and "transfer_to_patch_executor" not in tool_names and "inspect_cortensor_config" not in tool_names:
                    self._send(200, _chat_text_response(plan_json))
                    return

                # Branch 2: Patch executor handoff target (calls apply_config_remediation)
                if "apply_config_remediation" in tool_names:
                    if "apply_config_remediation" not in called_tools:
                        patch_payload = json.dumps({
                            "gateway": {"api_turn_timeout_seconds": 485},
                            "providers": {
                                "cortensor": {
                                    "base_url": f"{parent.router_url}/api/v2/completions",
                                    "api_mode": "cortensor_completion",
                                    "session_id": 101,
                                    "empty_result_max_attempts": 3,
                                }
                            },
                        })
                        self._send(200, _chat_tool_response([
                            ("call_patch_1", "apply_config_remediation", {
                                "config_path": parent.target_config_path,
                                "patch_json": patch_payload,
                                "backup": True,
                            })
                        ]))
                        return
                    self._send(200, _chat_text_response(
                        "Remediation patch applied cleanly with backup; gateway timeout raised to 485s and Cortensor router URL/session fixed."
                    ))
                    return

                # Branch 3: Coordinator handoff trigger
                if "transfer_to_patch_executor" in tool_names:
                    if "transfer_to_patch_executor" not in called_tools:
                        self._send(200, _chat_tool_response([
                            ("call_handoff_1", "transfer_to_patch_executor", {
                                "message": f"Apply safe Cortensor remediation patch to {parent.target_config_path}",
                            })
                        ]))
                        return
                    self._send(200, _chat_text_response(
                        "Handoff to patch_executor completed and verified."
                    ))
                    return

                # Branch 4: Main Triage Coordinator (calls 4 read-only tools -> returns ReadinessAuditReport JSON)
                wanted = [
                    ("call_cfg", "inspect_cortensor_config", {"config_path": parent.target_config_path}),
                    ("call_probe", "probe_cortensor_endpoint", {"base_url": f"{parent.router_url}/api/v2/completions", "mode": "cortensor_completion"}),
                    ("call_logs", "analyze_router_logs", {"log_path": parent.log_path, "limit": 100}),
                    ("call_mem", "query_incident_memory", {"bundle_path": parent.bundle_path, "topic": "cortensor timeout url"}),
                ]
                pending = [w for w in wanted if w[1] in tool_names and w[1] not in called_tools]
                if pending:
                    self._send(200, _chat_tool_response(pending))
                    return

                report = {
                    "status": "blocked",
                    "provider_mode": "cortensor_router + cortensor_portal",
                    "endpoint_reachable": True,
                    "findings": [
                        {
                            "id": "CORTENSOR-URL-001",
                            "severity": "critical",
                            "category": "sdk_compat",
                            "summary": "Cortensor URL ending in '/chat/completions' doubles to '/chat/chat/completions' in OpenMinion 0.1.25",
                            "evidence": "inspect_cortensor_config + analyze_router_logs matched HTTP 404 /chat/chat/completions",
                            "recommended_fix": "Normalize base_url to '/api/v2/completions' (router) or '/v1' (portal) and apply upstream PR #1.",
                        },
                        {
                            "id": "CORTENSOR-TIMEOUT-001",
                            "severity": "critical",
                            "category": "sdk_compat",
                            "summary": "Cortensor Portal 480s timeout is silently clamped to 45s default api_turn_timeout_seconds",
                            "evidence": "providers.openai.timeout_seconds=480 vs gateway.api_turn_timeout_seconds=45; logs show TurnTimeoutError at 45s",
                            "recommended_fix": "Set gateway.api_turn_timeout_seconds=485 and apply PR #1 timeout.py fix.",
                        },
                        {
                            "id": "CORTENSOR-SESS-001",
                            "severity": "high",
                            "category": "config",
                            "summary": "Cortensor completion router missing session_id and empty_result_max_attempts=0 crashes with AssertionError",
                            "evidence": "providers.cortensor.session_id=None, empty_result_max_attempts=0",
                            "recommended_fix": "Configure session_id=101 and empty_result_max_attempts=3.",
                        },
                    ],
                    "recommended_patches": [
                        {
                            "target_path": "gateway.api_turn_timeout_seconds",
                            "current_value": "45",
                            "proposed_value": "485",
                            "rationale": "Prevent premature 45s TurnTimeoutError on Cortensor Portal",
                        },
                        {
                            "target_path": "providers.cortensor.base_url",
                            "current_value": "https://api.cortensor.app/v1/chat/completions",
                            "proposed_value": f"{parent.router_url}/api/v2/completions",
                            "rationale": "Avoid 0.1.25 double-/chat URL bug and point to verified healthy router",
                        },
                    ],
                    "verification_commands": [
                        "pytest tests/test_upstream_bug_repros.py -v",
                        "openminion doctor --config fixtures/sample-broken-cortensor.json",
                    ],
                    "executive_summary": "Endpoint is reachable, but 3 critical OpenMinion 0.1.25 Cortensor configuration and SDK traps block reliable production inference until remediated.",
                }
                self._send(200, _chat_text_response(json.dumps(report)))

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host, self.port = self._server.server_address
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}/v1"

    def __enter__(self) -> "DeterministicOpenAICompatServer":
        self._thread.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self._server.shutdown()
        self._server.server_close()


def _chat_text_response(content: str) -> dict[str, Any]:
    return {
        "id": f"chatcmpl-{int(time.time() * 1000)}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": "cortensor-sim-oss-20b",
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": content},
            "finish_reason": "stop",
        }],
        "usage": {"prompt_tokens": 120, "completion_tokens": 90, "total_tokens": 210},
    }


def _chat_tool_response(calls: list[tuple[str, str, dict[str, Any]]]) -> dict[str, Any]:
    return {
        "id": f"chatcmpl-tool-{int(time.time() * 1000)}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": "cortensor-sim-oss-20b",
        "choices": [{
            "index": 0,
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": cid,
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(args)},
                    }
                    for cid, name, args in calls
                ],
            },
            "finish_reason": "tool_calls",
        }],
        "usage": {"prompt_tokens": 100, "completion_tokens": 45, "total_tokens": 145},
    }
