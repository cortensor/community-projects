"""Local wire-compatible OpenAI & Cortensor completions server for deterministic demos and tests."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from typing import Any

from .grounding import build_deterministic_fallback_report
from .evidence import EvidenceLedger


@dataclass
class MockGatewayState:
    """Thread-safe request capture and scenario flags for the local wire server."""

    requests: list[dict[str, Any]] = field(default_factory=list)
    inject_ungrounded_once: bool = False
    _ungrounded_emitted: bool = False
    _lock: Lock = field(default_factory=Lock)

    def record_request(self, path: str, body: dict[str, Any]) -> None:
        with self._lock:
            self.requests.append({"path": path, "body": body})


def _extract_structured_control_response(request: dict[str, Any]) -> dict[str, Any] | None:
    tool_choice = request.get("tool_choice")
    forced_name = (
        tool_choice.get("function", {}).get("name")
        if isinstance(tool_choice, dict)
        else ""
    )
    submit_tool = next(
        (
            item
            for item in request.get("tools", [])
            if item.get("function", {}).get("name") == "submit_output"
        ),
        None,
    )
    if forced_name != "submit_output" or submit_tool is None:
        return None
    title = str(submit_tool.get("function", {}).get("parameters", {}).get("title") or "")
    if title == "ClosureJudgment":
        return {"satisfied": True, "next_action": "close"}
    if title == "FinalizationStatus":
        return {"status": "final_answer", "reasoning": "verified from tool ledger"}
    return None


def _extract_tool_data_and_id(parsed: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    outputs = parsed.get("outputs")
    if isinstance(outputs, dict) and isinstance(outputs.get("data"), dict):
        return outputs["data"], str(outputs.get("evidence_id") or "")
    if isinstance(parsed.get("data"), dict):
        return parsed["data"], str(parsed.get("evidence_id") or "")
    summary = parsed.get("summary")
    if isinstance(summary, str):
        try:
            loaded = json.loads(summary)
        except json.JSONDecodeError:
            loaded = None
        if isinstance(loaded, dict):
            return loaded, ""
    return parsed, ""


def _classify_tool_name(data: dict[str, Any]) -> str | None:
    if "recent_commits" in data or "is_git_repo" in data:
        return "inspect_git_history"
    if "findings" in data and ("exposure_alerts" in data or "secret_warnings" in data):
        return "triage_ci_log"
    if "commands_checked" in data and "missing_paths" in data:
        return "verify_runbook_commands"
    if "config_path" in data and "warnings" in data:
        return "probe_openminion_config"
    return None


def _build_grounded_json_from_messages(messages: list[dict[str, Any]]) -> str:
    ledger = EvidenceLedger()
    actual_ids_by_tool: dict[str, str] = {}
    actual_ids_ordered: list[str] = []

    # First check if a correction turn supplied the canonical EvidenceLedger JSON in user content
    for msg in reversed(messages):
        if msg.get("role") != "user":
            continue
        text = str(msg.get("content") or "")
        marker = "Rewrite ONLY using facts from this EvidenceLedger:\n"
        if marker in text:
            raw_ledger = text.split(marker, 1)[1].strip()
            try:
                loaded_ledger = json.loads(raw_ledger)
            except json.JSONDecodeError:
                loaded_ledger = None
            if isinstance(loaded_ledger, dict) and isinstance(loaded_ledger.get("entries"), list):
                for item in loaded_ledger["entries"]:
                    if not isinstance(item, dict):
                        continue
                    tname = str(item.get("tool_name") or "")
                    payload = item.get("payload")
                    ev_id = str(item.get("evidence_id") or "")
                    if tname and isinstance(payload, dict):
                        rec = ledger.record(tool_name=tname, arguments={}, payload=payload)
                        if ev_id:
                            actual_ids_by_tool[rec.evidence_id] = ev_id
                            actual_ids_ordered.append(ev_id)
                break

    if not ledger.entries:
        for msg in messages:
            if msg.get("role") != "tool":
                continue
            raw_content = str(msg.get("content") or "")
            try:
                parsed = json.loads(raw_content)
            except json.JSONDecodeError:
                continue
            if not isinstance(parsed, dict):
                continue
            data, ev_id = _extract_tool_data_and_id(parsed)
            if not isinstance(data, dict):
                continue
            tool_name = _classify_tool_name(data)
            if tool_name is None:
                continue
            rec = ledger.record(tool_name=tool_name, arguments={}, payload=data)
            if ev_id:
                actual_ids_by_tool[rec.evidence_id] = ev_id
                actual_ids_ordered.append(ev_id)

    if ledger.entries:
        report = build_deterministic_fallback_report(
            ledger, verified_by_subagent=False, fallback_used=False
        )
        for action in report.remediations:
            mapped = actual_ids_by_tool.get(action.evidence_ref)
            if mapped:
                action.evidence_ref = mapped
            elif actual_ids_ordered:
                action.evidence_ref = actual_ids_ordered[0]
        return report.model_dump_json()

    return json.dumps(
        {
            "verdict": "PASS",
            "summary": "Verified recorded evidence ledger and follow-up query.",
            "root_causes": ["All inspected evidence entries are consistent."],
            "remediations": [],
            "verified_by_subagent": True,
            "grounded": True,
            "fallback_used": False,
        }
    )


class LocalWireMockServer:
    """OpenAI-compatible & Cortensor-completions HTTP test/demo server."""

    def __init__(self, *, inject_ungrounded_once: bool = False) -> None:
        self.state = MockGatewayState(inject_ungrounded_once=inject_ungrounded_once)
        state_ref = self.state

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                req = json.loads(raw)
                state_ref.record_request(self.path, req)

                if self.path.endswith("/api/v2/completions"):
                    payload = {
                        "id": "cortensor-completion-1",
                        "model": req.get("model", "gpt-oss-20b"),
                        "choices": [
                            {
                                "index": 0,
                                "text": "Cortensor completion acknowledgement: OK",
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {
                            "prompt_tokens": 12,
                            "completion_tokens": 6,
                            "total_tokens": 18,
                        },
                    }
                    self._send_json(payload)
                    return

                special = _extract_structured_control_response(req)
                if special is not None:
                    message = {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call-submit-1",
                                "type": "function",
                                "function": {
                                    "name": "submit_output",
                                    "arguments": json.dumps(special),
                                },
                            }
                        ],
                    }
                    self._send_chat_response(req.get("model", "mock-model"), message, "tool_calls")
                    return

                messages = list(req.get("messages", []))
                tools = list(req.get("tools", []))
                available_tool_names = [
                    str(item.get("function", {}).get("name") or "")
                    for item in tools
                    if isinstance(item, dict)
                ]
                called_tool_names = {
                    tc.get("function", {}).get("name")
                    for m in messages
                    if m.get("role") == "assistant"
                    for tc in (m.get("tool_calls") or [])
                }

                # Determine next uncalled tool in priority order
                preferred_order = [
                    "inspect_git_history",
                    "triage_ci_log",
                    "verify_runbook_commands",
                    "probe_openminion_config",
                    "verify_ledger_claims",
                    "write_remediation_report",
                ]
                next_tool = next(
                    (
                        name
                        for name in preferred_order
                        if name in available_tool_names and name not in called_tool_names
                    ),
                    None,
                )

                if next_tool is not None:
                    default_args: dict[str, Any] = {}
                    if next_tool == "inspect_git_history":
                        default_args = {"repo_path": ".", "max_commits": 5}
                    elif next_tool == "triage_ci_log":
                        default_args = {"log_path": "ci.log"}
                    elif next_tool == "verify_runbook_commands":
                        default_args = {"repo_path": ".", "doc_file": "README.md"}
                    elif next_tool == "probe_openminion_config":
                        default_args = {"config_path": ".openminion/agents.json"}
                    elif next_tool == "verify_ledger_claims":
                        default_args = {"focus": "all"}
                    elif next_tool == "write_remediation_report":
                        default_args = _extract_write_args_from_messages(messages)

                    message = {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": f"call-{next_tool}-{len(called_tool_names) + 1}",
                                "type": "function",
                                "function": {
                                    "name": next_tool,
                                    "arguments": json.dumps(default_args),
                                },
                            }
                        ],
                    }
                    self._send_chat_response(req.get("model", "mock-model"), message, "tool_calls")
                    return

                is_final_synthesis = any(
                    m.get("role") == "tool"
                    and '"outputs":' in str(m.get("content", ""))
                    and '"status":' not in str(m.get("content", ""))
                    for m in messages
                )
                is_correction_turn = any(
                    "failed grounding checks" in str(m.get("content", ""))
                    for m in messages
                    if m.get("role") == "user"
                )
                if (
                    state_ref.inject_ungrounded_once
                    and not state_ref._ungrounded_emitted
                    and is_final_synthesis
                    and not is_correction_turn
                ):
                    state_ref._ungrounded_emitted = True
                    content = json.dumps(
                        {
                            "verdict": "WARN",
                            "summary": "Claimed commit deadbeef99 and env FAKE_UNOBSERVED_VAR failed.",
                            "root_causes": ["Fabricated commit deadbeef99"],
                            "remediations": [
                                {
                                    "priority": "P0",
                                    "title": "Fix ungrounded item",
                                    "target": "FAKE_UNOBSERVED_VAR",
                                    "rationale": "Testing grounding guard.",
                                    "evidence_ref": "ev-999-missing",
                                }
                            ],
                            "verified_by_subagent": False,
                            "grounded": False,
                            "fallback_used": False,
                        }
                    )
                elif "write_remediation_report" in called_tool_names:
                    content = "Remediation report write step completed or policy-gated."
                elif any(
                    "verify_ledger_claims" in str(m.get("content", ""))
                    or "evidence_ids" in str(m.get("content", ""))
                    for m in messages
                    if m.get("role") == "tool"
                ):
                    content = json.dumps(
                        {
                            "verified": True,
                            "note": "All findings checked against recorded EvidenceLedger entries.",
                        }
                    )
                else:
                    content = _build_grounded_json_from_messages(messages)

                self._send_chat_response(
                    req.get("model", "mock-model"),
                    {"role": "assistant", "content": content},
                    "stop",
                )

            def _send_chat_response(
                self, model: str, message: dict[str, Any], finish_reason: str
            ) -> None:
                payload = {
                    "id": "mock-chat-1",
                    "object": "chat.completion",
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "message": message,
                            "finish_reason": finish_reason,
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 42,
                        "completion_tokens": 24,
                        "total_tokens": 66,
                    },
                }
                self._send_json(payload)

            def _send_json(self, payload: dict[str, Any]) -> None:
                encoded = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, *_args: Any) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_port}/v1"

    @property
    def cortensor_completion_url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_port}/api/v2/completions"

    def start(self) -> "LocalWireMockServer":
        self._thread.start()
        return self

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)

    def __enter__(self) -> "LocalWireMockServer":
        return self.start()

    def __exit__(self, *_args: Any) -> None:
        self.close()


def _extract_write_args_from_messages(messages: list[dict[str, Any]]) -> dict[str, Any]:
    for msg in reversed(messages):
        if msg.get("role") == "user":
            text = str(msg.get("content") or "")
            if "MARKDOWN_REPORT:" in text and "JSON_SUMMARY:" in text:
                _, rest = text.split("MARKDOWN_REPORT:\n", 1)
                md_part, json_part = rest.split("\nJSON_SUMMARY:\n", 1)
                return {
                    "report_filename": "remediation_report.md",
                    "markdown_content": md_part.strip(),
                    "json_summary": json_part.strip(),
                }
    return {
        "report_filename": "remediation_report.md",
        "markdown_content": "# Runbook Sentinel Report\n\nGenerated via OpenMinion.\n",
        "json_summary": "{}",
    }
