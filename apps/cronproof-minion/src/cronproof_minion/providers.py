"""Provider configuration builders for Cortensor, OpenAI-compatible, Pollinations, and offline mock."""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import uuid4


@dataclass
class ProviderSpec:
    mode: str
    provider_key: str
    model: str
    base_url: str
    config_dict: dict[str, Any]
    live_triage_only: bool = False


class LocalDeterministicOpenAIServer:
    """Deterministic local OpenAI-compatible `/chat/completions` server for offline CI & demos.

    Drives OpenMinion's REAL `OpenAIProvider`, REAL `Agent` tool loop, REAL `Handoff`,
    and REAL Pydantic `output_type=IncidentVerdict` parser with zero external network calls.
    """

    def __init__(self) -> None:
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise RuntimeError("Mock OpenAI server is not started")
        host, port = self._server.server_address
        return f"http://{host}:{port}/v1"

    def __enter__(self) -> "LocalDeterministicOpenAIServer":
        _MockOpenAIHandler.reset_last_verdict()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _MockOpenAIHandler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="cronproof-mock-openai",
            daemon=True,
        )
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None


def _extract_json_objects_from_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    decoder = json.JSONDecoder()

    def _push(obj: Any, depth: int = 0) -> None:
        if depth > 6:
            return
        if isinstance(obj, list):
            for item in obj:
                _push(item, depth + 1)
            return
        if not isinstance(obj, dict):
            return
        found.append(obj)
        for val in obj.values():
            if isinstance(val, (dict, list)):
                _push(val, depth + 1)
            elif isinstance(val, str) and "{" in val:
                _scan_text(val, depth + 1)

    def _scan_text(text: str, depth: int = 0) -> None:
        if depth > 6:
            return
        idx = 0
        n = len(text)
        while idx < n:
            brace = text.find("{", idx)
            if brace < 0:
                break
            try:
                parsed, end = decoder.raw_decode(text, brace)
                _push(parsed, depth + 1)
                idx = max(end, brace + 1)
            except ValueError:
                idx = brace + 1

    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            _scan_text(content, 0)
        elif isinstance(content, (dict, list)):
            _push(content, 0)
    return found


def _build_verdict_from_evidence(messages: list[dict[str, Any]]) -> dict[str, Any]:
    objs = _extract_json_objects_from_messages(messages)
    full_text = "\n".join(str(m.get("content") or "") for m in messages)

    probe: dict[str, Any] = {}
    invariants: dict[str, Any] = {}
    receipt: dict[str, Any] = {}

    for obj in objs:
        if "probe" in obj and isinstance(obj["probe"], dict):
            probe = obj["probe"]
        if "invariants" in obj and isinstance(obj["invariants"], dict):
            invariants = obj["invariants"]
        if "receipt" in obj and isinstance(obj["receipt"], dict):
            receipt = obj["receipt"]
        if "get_status" in obj and "body_bytes" in obj:
            probe = obj
        if "all_passed" in obj and "failed_invariants" in obj:
            invariants = obj
        if "receipt_hash" in obj and "signature_hmac_sha256" in obj:
            receipt = obj

    get_status = probe.get("get_status")
    all_passed = bool(invariants.get("all_passed", False))
    silent_failure = bool(invariants.get("silent_failure_detected", False))
    retryable = bool(invariants.get("retryable", False))
    failed = list(invariants.get("failed_invariants") or [])
    hard_failed = [f for f in failed if f != "head_probe_hygiene"]
    receipt_hash = str(receipt.get("receipt_hash") or "")
    prefix = receipt_hash[:12] if len(receipt_hash) >= 12 else "000000000000"
    url = str(probe.get("url") or invariants.get("url") or "target")

    if all_passed:
        return {
            "status": "healthy",
            "severity": "none",
            "root_cause": f"All ProofCron invariants passed on {url} with HTTP {get_status}.",
            "recommended_action": "Continue scheduled monitoring; archive signed receipt.",
            "handoff_summary": (
                f"Verified HTTP {get_status} healthy response from {url}; all ProofCron "
                f"invariants passed and signed receipt {prefix} sealed."
            ),
            "evidence_citations": [
                f"HTTP {get_status}",
                f"receipt:{prefix}",
                "invariants:all_passed=true",
            ],
            "receipt_hash_prefix": prefix,
        }

    if silent_failure:
        failed_csv = ", ".join(hard_failed) or "payload_invariant"
        return {
            "status": "silent_failure",
            "severity": "critical",
            "root_cause": (
                f"Silent failure on {url}: endpoint returned HTTP {get_status} but failed "
                f"ProofCron invariants [{failed_csv}]."
            ),
            "recommended_action": (
                "Page on-call operator, quarantine downstream routing away from this endpoint, "
                "and inspect upstream reverse proxy / stale cache."
            ),
            "handoff_summary": (
                f"SILENT FAILURE detected on {url}: HTTP {get_status} returned, but failed "
                f"invariants [{failed_csv}]. Signed receipt {prefix} recorded for audit."
            ),
            "evidence_citations": [
                f"HTTP {get_status}",
                f"failed_invariants:{failed_csv}",
                f"receipt:{prefix}",
            ],
            "receipt_hash_prefix": prefix,
        }

    if retryable:
        failed_csv = ", ".join(hard_failed) or "http_status_match"
        return {
            "status": "retryable_outage",
            "severity": "high",
            "root_cause": (
                f"Transient retryable HTTP {get_status} outage on {url} "
                f"(failed invariants: {failed_csv})."
            ),
            "recommended_action": "Allow CronScheduler backoff retry and alert if retries exhaust.",
            "handoff_summary": (
                f"Retryable outage on {url} (HTTP {get_status}; failed {failed_csv}). "
                f"Signed receipt {prefix} logged."
            ),
            "evidence_citations": [
                f"HTTP {get_status}",
                f"failed_invariants:{failed_csv}",
                f"receipt:{prefix}",
            ],
            "receipt_hash_prefix": prefix,
        }

    failed_csv = ", ".join(hard_failed) or "http_status_match"
    return {
        "status": "critical",
        "severity": "critical",
        "root_cause": f"Hard failure on {url} (HTTP {get_status}; failed {failed_csv}).",
        "recommended_action": "Investigate service outage immediately.",
        "handoff_summary": (
            f"Critical failure on {url}: HTTP {get_status}, failed [{failed_csv}], "
            f"receipt {prefix}."
        ),
        "evidence_citations": [
            f"HTTP {get_status}",
            f"failed_invariants:{failed_csv}",
            f"receipt:{prefix}",
        ],
        "receipt_hash_prefix": prefix,
    }


def _find_tool_name(tools: list[dict[str, Any]], suffix: str) -> str | None:
    for item in tools:
        fn = item.get("function") if isinstance(item, dict) else None
        if isinstance(fn, dict):
            name = str(fn.get("name") or "")
            if name == suffix or name.endswith(suffix):
                return name
    return None


def _find_tool_schema(tools: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    for item in tools:
        fn = item.get("function") if isinstance(item, dict) else None
        if isinstance(fn, dict) and str(fn.get("name") or "") == name:
            params = fn.get("parameters")
            return params if isinstance(params, dict) else {}
    return None


def _synthesize_submit_output_args(schema: dict[str, Any], messages: list[dict[str, Any]]) -> dict[str, Any]:
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    title = str(schema.get("title") or "")
    if "root_cause" in props and "handoff_summary" in props:
        verdict = _build_verdict_from_evidence(messages)
        _MockOpenAIHandler.remember_verdict(verdict)
        return verdict
    if title == "ClosureJudgment":
        verdict = _MockOpenAIHandler.get_last_verdict() or _build_verdict_from_evidence(messages)
        return {
            "satisfied": True,
            "next_action": "close",
            "reason": "All monitoring tools, signed receipt, and triage handoff completed.",
            "final_answer": "IncidentVerdict:\n" + json.dumps(verdict, ensure_ascii=True),
            "memory_use_refs": [],
            "mutation_claimed": False,
        }
    if title == "_ClosureFinalAnswerRepair":
        verdict = _MockOpenAIHandler.get_last_verdict() or _build_verdict_from_evidence(messages)
        return {
            "final_answer": "IncidentVerdict:\n" + json.dumps(verdict, ensure_ascii=True),
        }
    if title == "FinalizationStatus":
        return {
            "status": "final_answer",
            "reasoning": "Monitoring and triage handoff completed.",
            "remaining_work": "",
            "blocking_reason": "",
        }
    if title == "FreshnessContract":
        return {
            "intent": "monitor_endpoint",
            "domain": "general",
            "time_sensitive": False,
            "needs_live_data": False,
            "needs_sources": False,
            "needs_exact_date": False,
            "answer_mode": "local_only",
            "reason": "Handled by CronProof tools",
            "confidence": 0.95,
        }

    required = set(schema.get("required") or [])
    result: dict[str, Any] = {}
    preferred_enums = (
        "complete",
        "completed",
        "satisfied",
        "done",
        "fresh",
        "act",
        "pass",
        "passed",
        "verified",
        "accept",
        "ok",
    )
    for key, spec in props.items():
        if not isinstance(spec, dict):
            continue
        if "default" in spec and key not in required:
            result[key] = spec["default"]
            continue
        if "$ref" in spec and key not in required:
            continue
        enum_vals = spec.get("enum")
        if isinstance(enum_vals, list) and enum_vals:
            chosen = enum_vals[0]
            for pref in preferred_enums:
                for val in enum_vals:
                    if str(val).lower() == pref:
                        chosen = val
                        break
                else:
                    continue
                break
            result[key] = chosen
            continue
        prop_type = spec.get("type")
        if isinstance(prop_type, list):
            prop_type = next((t for t in prop_type if t != "null"), "string")
        k_low = key.lower()
        if prop_type == "boolean":
            if any(neg in k_low for neg in ("incomplete", "missing", "retry", "needs_more", "continue", "followup", "stale", "error", "blocked")):
                result[key] = False
            else:
                result[key] = True
        elif prop_type == "integer":
            result[key] = 1
        elif prop_type == "number":
            result[key] = 1.0
        elif prop_type == "array":
            result[key] = []
        elif prop_type == "object":
            result[key] = {}
        else:
            result[key] = "verified"
    return result


class _MockOpenAIHandler(BaseHTTPRequestHandler):
    _verdict_lock = threading.Lock()
    _last_verdict: dict[str, Any] | None = None

    @classmethod
    def reset_last_verdict(cls) -> None:
        with cls._verdict_lock:
            cls._last_verdict = None

    @classmethod
    def remember_verdict(cls, verdict: dict[str, Any]) -> None:
        with cls._verdict_lock:
            cls._last_verdict = dict(verdict)

    @classmethod
    def get_last_verdict(cls) -> dict[str, Any] | None:
        with cls._verdict_lock:
            return dict(cls._last_verdict) if cls._last_verdict is not None else None

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        req = json.loads(raw.decode("utf-8"))
        messages: list[dict[str, Any]] = list(req.get("messages") or [])
        tools: list[dict[str, Any]] = list(req.get("tools") or [])
        model = str(req.get("model") or "cronproof-deterministic-v1")

        # Determine which tools have already been called in this conversation
        called_names: set[str] = set()
        for msg in messages:
            if msg.get("role") == "assistant" and isinstance(msg.get("tool_calls"), list):
                for tc in msg["tool_calls"]:
                    fn = tc.get("function") if isinstance(tc, dict) else None
                    if isinstance(fn, dict) and fn.get("name"):
                        called_names.add(str(fn["name"]))
            if msg.get("role") == "tool" and msg.get("name"):
                called_names.add(str(msg["name"]))

        probe_tool = _find_tool_name(tools, "probe_endpoint_http")
        inv_tool = _find_tool_name(tools, "evaluate_proofcron_invariants")
        rcpt_tool = _find_tool_name(tools, "seal_signed_receipt")
        handoff_tool = _find_tool_name(tools, "transfer_to_triage")
        submit_tool = _find_tool_name(tools, "submit_output")

        # Handle OpenMinion structured submit_output calls (internal judges & TriageAgent output_type)
        if submit_tool and not probe_tool and not handoff_tool:
            schema = _find_tool_schema(tools, submit_tool) or {}
            args = _synthesize_submit_output_args(schema, messages)
            resp_msg = self._tool_call_msg(submit_tool, args)
        # Drive MonitorAgent step-by-step through tools -> Handoff -> TriageAgent
        elif probe_tool and probe_tool not in called_names:
            resp_msg = self._tool_call_msg(probe_tool, {})
        elif inv_tool and inv_tool not in called_names:
            resp_msg = self._tool_call_msg(inv_tool, {})
        elif rcpt_tool and rcpt_tool not in called_names:
            resp_msg = self._tool_call_msg(rcpt_tool, {})
        elif handoff_tool and handoff_tool not in called_names:
            verdict = _build_verdict_from_evidence(messages)
            _MockOpenAIHandler.remember_verdict(verdict)
            objs = _extract_json_objects_from_messages(messages)
            bundle: dict[str, Any] = {}
            for obj in objs:
                if "get_status" in obj and "body_bytes" in obj:
                    bundle["probe"] = obj
                elif "all_passed" in obj and "failed_invariants" in obj:
                    bundle["invariants"] = obj
                elif "receipt_hash" in obj and "signature_hmac_sha256" in obj:
                    bundle["receipt"] = obj
            handoff_note = (
                f"Evidence sealed ({verdict['receipt_hash_prefix']}). "
                f"Observed status={verdict['status']}; {verdict['handoff_summary']}\n"
                + json.dumps(bundle, ensure_ascii=True)
            )
            resp_msg = self._tool_call_msg(handoff_tool, {"message": handoff_note})
        else:
            # TriageAgent (or final MonitorAgent turn) returns strict IncidentVerdict JSON
            verdict = _build_verdict_from_evidence(messages)
            if verdict.get("receipt_hash_prefix") == "000000000000":
                cached = _MockOpenAIHandler.get_last_verdict()
                if cached is not None:
                    verdict = cached
            else:
                _MockOpenAIHandler.remember_verdict(verdict)
            resp_msg = {
                "role": "assistant",
                "content": json.dumps(verdict, ensure_ascii=True),
            }

        payload = {
            "id": f"chatcmpl_{uuid4().hex[:12]}",
            "object": "chat.completion",
            "created": 1765094400,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": resp_msg,
                    "finish_reason": "tool_calls" if "tool_calls" in resp_msg else "stop",
                }
            ],
            "usage": {"prompt_tokens": 128, "completion_tokens": 64, "total_tokens": 192},
        }
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    @staticmethod
    def _tool_call_msg(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"call_{uuid4().hex[:10]}",
                    "type": "function",
                    "function": {
                        "name": name,
                        "arguments": json.dumps(arguments, ensure_ascii=True),
                    },
                }
            ],
        }


def build_provider_spec(
    *,
    mode: str,
    model: str | None = None,
    base_url: str | None = None,
    mock_base_url: str | None = None,
) -> ProviderSpec:
    """Build an OpenMinion agents.json configuration for the selected provider mode."""
    normalized = mode.strip().lower()

    if normalized == "mock":
        if not mock_base_url:
            raise ValueError("mock_base_url is required when mode='mock'")
        chosen_model = model or "cronproof-deterministic-v1"
        cfg = {
            "default_agent": "monitor",
            "providers": {
                "openai": {
                    "base_url": mock_base_url,
                    "api_key": "local-deterministic-mock",
                    "model": chosen_model,
                    "timeout_seconds": 20,
                }
            },
            "agents": {
                "monitor": {"provider": "openai", "model": chosen_model},
                "triage": {"provider": "openai", "model": chosen_model},
            },
        }
        return ProviderSpec(
            mode="mock",
            provider_key="openai",
            model=chosen_model,
            base_url=mock_base_url,
            config_dict=cfg,
            live_triage_only=False,
        )

    if normalized == "pollinations":
        chosen_base = base_url or "https://text.pollinations.ai/openai"
        chosen_model = model or "openai"
        cfg = {
            "default_agent": "triage",
            "providers": {
                "openai": {
                    "base_url": chosen_base,
                    "api_key": "public-free",
                    "model": chosen_model,
                    "timeout_seconds": 30,
                }
            },
            "agents": {
                "monitor": {"provider": "openai", "model": chosen_model},
                "triage": {"provider": "openai", "model": chosen_model},
            },
        }
        return ProviderSpec(
            mode="pollinations",
            provider_key="openai",
            model=chosen_model,
            base_url=chosen_base,
            config_dict=cfg,
            # Single LLM call respects Pollinations free-tier rate limit cleanly
            live_triage_only=True,
        )

    if normalized == "github-models":
        chosen_base = base_url or "https://models.github.ai/inference"
        chosen_model = model or "openai/gpt-4o-mini"
        api_key_env = "GITHUB_TOKEN" if os.environ.get("GITHUB_TOKEN") else "OPENAI_API_KEY"
        cfg = {
            "default_agent": "monitor",
            "providers": {
                "openai": {
                    "base_url": chosen_base,
                    "api_key_env": api_key_env,
                    "model": chosen_model,
                    "timeout_seconds": 30,
                }
            },
            "agents": {
                "monitor": {"provider": "openai", "model": chosen_model},
                "triage": {"provider": "openai", "model": chosen_model},
            },
        }
        return ProviderSpec(
            mode="github-models",
            provider_key="openai",
            model=chosen_model,
            base_url=chosen_base,
            config_dict=cfg,
            live_triage_only=False,
        )

    if normalized == "cortensor":
        chosen_base = base_url or os.environ.get("CORTENSOR_API_URL") or "http://127.0.0.1:5010"
        chosen_model = model or "gpt-oss-20b"
        session_id = int(os.environ.get("CORTENSOR_SESSION_ID", "1") or "1")
        cfg = {
            "default_agent": "monitor",
            "providers": {
                "cortensor": {
                    "base_url": chosen_base,
                    "api_key_env": "CORTENSOR_API_KEY",
                    "model": chosen_model,
                    "api_mode": os.environ.get("CORTENSOR_API_MODE", "completions"),
                    "session_id": session_id,
                    "timeout_seconds": 45,
                }
            },
            "agents": {
                "monitor": {"provider": "cortensor", "model": chosen_model},
                "triage": {"provider": "cortensor", "model": chosen_model},
            },
        }
        return ProviderSpec(
            mode="cortensor",
            provider_key="cortensor",
            model=chosen_model,
            base_url=chosen_base,
            config_dict=cfg,
            live_triage_only=False,
        )

    if normalized in {"openai", "cortensor-portal"}:
        chosen_base = base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        chosen_model = model or ("oss-20b" if normalized == "cortensor-portal" else "gpt-4o-mini")
        cfg = {
            "default_agent": "monitor",
            "providers": {
                "openai": {
                    "base_url": chosen_base,
                    "api_key_env": "OPENAI_API_KEY",
                    "model": chosen_model,
                    "timeout_seconds": 30,
                }
            },
            "agents": {
                "monitor": {"provider": "openai", "model": chosen_model},
                "triage": {"provider": "openai", "model": chosen_model},
            },
        }
        return ProviderSpec(
            mode=normalized,
            provider_key="openai",
            model=chosen_model,
            base_url=chosen_base,
            config_dict=cfg,
            live_triage_only=False,
        )

    raise ValueError(
        f"Unsupported provider mode {mode!r}. "
        "Choose one of: mock, pollinations, github-models, cortensor, cortensor-portal, openai"
    )


def write_agents_config(spec: ProviderSpec, directory: Path) -> Path:
    cfg_path = directory / "agents.json"
    cfg_path.write_text(json.dumps(spec.config_dict, indent=2), encoding="utf-8")
    return cfg_path
