"""In-process OpenAI-compatible HTTP server for deterministic offline OpenMinion 0.1 runs.

This server speaks standard OpenAI ``/v1/chat/completions`` (including native ``tool_calls``)
so OpenMinion's REAL ``OpenAIProvider``, ``APIRuntime``, ``BrainRunner``, ``ToolRegistry``,
``ActionPolicy``, ``subagent()``, ``Handoff``, SQLite sessions, and Pydantic output validation
all execute end-to-end without requiring external API keys during CI or offline verification.
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Thread
from typing import Any
from uuid import uuid4

from .models import IssuePayload


class LocalReplayServer:
    """Context-managed local HTTP server implementing ``POST /v1/chat/completions``."""

    def __init__(self, issue: IssuePayload) -> None:
        self.issue = issue
        self.requests_seen: list[dict[str, Any]] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: Thread | None = None

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise RuntimeError("LocalReplayServer has not been started")
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/v1"

    def start(self) -> str:
        parent = self

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(raw_body.decode("utf-8"))
                except json.JSONDecodeError:
                    payload = {}
                parent.requests_seen.append(payload)
                response_payload = parent._build_completion(payload)
                encoded = json.dumps(response_payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.send_header("x-request-id", f"replay-{uuid4().hex[:10]}")
                self.end_headers()
                self.wfile.write(encoded)

            def do_GET(self) -> None:  # noqa: N802
                body = json.dumps(
                    {
                        "object": "list",
                        "data": [{"id": "minion-triage-replay-v1", "object": "model"}],
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                del format, args

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.base_url

    def close(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> LocalReplayServer:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _build_completion(self, payload: dict[str, Any]) -> dict[str, Any]:
        model = str(payload.get("model") or "minion-triage-replay-v1")
        messages = payload.get("messages") or []
        tools = payload.get("tools") or []
        tool_names = [
            str(item.get("function", {}).get("name", ""))
            for item in tools
            if isinstance(item, dict) and isinstance(item.get("function"), dict)
        ]

        system_text = "\n".join(
            str(msg.get("content") or "")
            for msg in messages
            if isinstance(msg, dict) and msg.get("role") == "system"
        )
        user_text = "\n".join(
            str(msg.get("content") or "")
            for msg in messages
            if isinstance(msg, dict) and msg.get("role") == "user"
        )
        tool_messages = [
            msg
            for msg in messages
            if isinstance(msg, dict) and msg.get("role") == "tool"
        ]

        # Stage: Coordinator Handoff -> transfer_to_stub_writer
        if "transfer_to_stub_writer" in tool_names:
            if not tool_messages:
                return self._tool_call_response(
                    model,
                    [
                        (
                            "transfer_to_stub_writer",
                            {"message": user_text},
                        )
                    ],
                )
            last_tool = str(tool_messages[-1].get("content") or "")
            return self._text_response(
                model,
                f"Handoff to stub_writer completed: {last_tool[:400]}",
            )

        # Stage: Stub writer peer agent -> write_test_stub (WRITE_SAFE policy-gated)
        if "write_test_stub" in tool_names:
            if not tool_messages:
                target_path, stub_code = self._extract_stub_write_request(user_text)
                return self._tool_call_response(
                    model,
                    [
                        (
                            "write_test_stub",
                            {"relative_path": target_path, "code": stub_code},
                        )
                    ],
                )
            last_tool = str(tool_messages[-1].get("content") or "")
            return self._text_response(
                model,
                f"Stub writer finished: {last_tool[:400]}",
            )

        # Stage: Primary Triage Classification Agent
        if "MINION_STAGE:CLASSIFY" in system_text:
            if not tool_messages and "verify_file_reference" in tool_names:
                calls: list[tuple[str, dict[str, Any]]] = []
                candidates = self.issue.candidate_files or ["src/billing/proration.py"]
                symbol_csv = ",".join(self.issue.candidate_symbols[:4])
                for path in candidates[:4]:
                    calls.append(
                        (
                            "verify_file_reference",
                            {"relative_path": path, "symbol": symbol_csv},
                        )
                    )
                if "read_code_excerpt" in tool_names and candidates:
                    calls.append(
                        (
                            "read_code_excerpt",
                            {
                                "relative_path": candidates[0],
                                "start_line": 1,
                                "end_line": 60,
                            },
                        )
                    )
                return self._tool_call_response(model, calls)

            classification = self._synthesize_classification(tool_messages)
            return self._text_response(model, json.dumps(classification, indent=2))

        # Stage: Bounded Subagent ReproPlan Generator
        if "MINION_STAGE:REPRO_PLAN" in system_text:
            if not tool_messages and "read_code_excerpt" in tool_names:
                first_file = (
                    self.issue.candidate_files[0]
                    if self.issue.candidate_files
                    else "src/billing/proration.py"
                )
                return self._tool_call_response(
                    model,
                    [
                        (
                            "read_code_excerpt",
                            {
                                "relative_path": first_file,
                                "start_line": 1,
                                "end_line": 60,
                            },
                        )
                    ],
                )
            plan = self._synthesize_repro_plan(tool_messages)
            return self._text_response(model, json.dumps(plan, indent=2))

        # Stage: Submitted-turn Executive Summary
        if "MINION_STAGE:EXECUTIVE_SUMMARY" in system_text or "Executive Triage Brief" in user_text:
            summary = (
                f"Issue #{self.issue.number} ({self.issue.title}) has been triaged, "
                f"verified against the target repository, and paired with a minimal "
                f"reproduction checklist and test stub. Confirmed files were checked via "
                f"read-only OpenMinion tools while stale paths were flagged separately; "
                f"disk writes remained guarded behind OpenMinion's action-policy approval gate."
            )
            return self._text_response(model, summary)

        return self._text_response(model, f"Acknowledged: {user_text[:160]}")

    def _synthesize_classification(
        self, tool_messages: list[dict[str, Any]]
    ) -> dict[str, Any]:
        verified_files: list[dict[str, Any]] = []
        seen_paths: set[str] = set()
        for msg in tool_messages:
            raw_content = str(msg.get("content") or "")
            parsed = _try_parse_json(raw_content)
            if not isinstance(parsed, dict):
                continue
            candidates_data: list[dict[str, Any]] = []
            if isinstance(parsed.get("outputs"), dict):
                out_obj = parsed["outputs"]
                if isinstance(out_obj.get("data"), dict):
                    candidates_data.append(out_obj["data"])
                candidates_data.append(out_obj)
            if isinstance(parsed.get("data"), dict):
                candidates_data.append(parsed["data"])
            summary_parsed = _try_parse_json(str(parsed.get("summary") or ""))
            if isinstance(summary_parsed, dict):
                candidates_data.append(summary_parsed)
            candidates_data.append(parsed)

            for data in candidates_data:
                if "path" in data and "status" in data and "exists" in data:
                    path_str = str(data["path"])
                    if path_str in seen_paths:
                        break
                    seen_paths.add(path_str)
                    verified_files.append(
                        {
                            "path": path_str,
                            "exists": bool(data["exists"]),
                            "line_count": int(data.get("line_count", 0) or 0),
                            "matched_symbols": list(data.get("matched_symbols") or []),
                            "status": str(data["status"]),
                            "notes": str(data.get("notes") or ""),
                        }
                    )
                    break

        if not verified_files:
            for path in self.issue.candidate_files:
                verified_files.append(
                    {
                        "path": path,
                        "exists": False,
                        "line_count": 0,
                        "matched_symbols": [],
                        "status": "stale_or_missing",
                        "notes": "No verification payload received.",
                    }
                )

        lower_text = f"{self.issue.title}\n{self.issue.body}".lower()
        labels_lower = {lbl.lower() for lbl in self.issue.labels}

        if "security" in labels_lower or "p0" in labels_lower or "revoked" in lower_text:
            severity = "P0-Critical"
            rationale = (
                "Revoked credentials remain accepted until TTL expiration, creating an "
                "active authentication bypass / privilege-retention window."
            )
            area = "auth/token-cache"
            root_cause = (
                "TokenCache.get_valid_token() in src/auth/token_cache.py returns the cached "
                "token without checking entry.revoked and uses an inclusive boundary "
                "(current <= entry.expires_at) instead of strict expiration (current < entry.expires_at)."
            )
            rec_labels = ["security", "p0", "auth", "verified-repro"]
        elif any(p.endswith((".ts", ".tsx", ".js")) for p in self.issue.candidate_files) or "coupon" in lower_text:
            severity = "P1-High"
            rationale = (
                "Checkout pricing can become negative via uncapped coupon stacking or "
                "negative item quantities, causing direct financial loss."
            )
            area = "web/checkout-cart"
            root_cause = (
                "applyCoupons() in src/web/cart.ts sums coupon percentages without clamping "
                "to 100% (or flooring the total at 0), and calculateCartTotal() accepts "
                "negative quantities without validation."
            )
            rec_labels = ["bug", "p1", "checkout", "verified-repro"]
        elif "zerodivisionerror" in lower_text or "proration" in lower_text:
            severity = "P1-High"
            rationale = (
                "Unhandled ZeroDivisionError crashes production webhook processing on "
                "same-day zero-length trial cancellations and triggers retry storms."
            )
            area = "billing/proration"
            root_cause = (
                "calculate_prorated_credit() in src/billing/proration.py divides by "
                "change.billing_period_days without validating billing_period_days > 0 "
                "or clamping days_remaining to [0, billing_period_days]."
            )
            rec_labels = ["bug", "p1", "billing", "verified-repro"]
        else:
            severity = "P2-Medium"
            rationale = "Reproducible functional defect with localized impact."
            first_path = (
                verified_files[0]["path"] if verified_files else "core/runtime"
            )
            area = Path(first_path).parent.as_posix() or "core"
            root_cause = (
                f"Defect reported in {self.issue.title}; primary verified target is "
                f"{first_path}."
            )
            rec_labels = ["bug", "triage-complete"]

        return {
            "severity": severity,
            "priority_rationale": rationale,
            "root_cause_area": area,
            "suspected_root_cause": root_cause,
            "confidence": 0.94,
            "verified_files": verified_files,
            "recommended_labels": rec_labels,
        }

    def _synthesize_repro_plan(
        self, tool_messages: list[dict[str, Any]]
    ) -> dict[str, Any]:
        del tool_messages
        lower_text = f"{self.issue.title}\n{self.issue.body}".lower()
        is_ts = any(
            p.endswith((".ts", ".tsx", ".js", ".jsx")) for p in self.issue.candidate_files
        ) or "cart.ts" in lower_text

        if is_ts:
            return {
                "environment_prerequisites": [
                    "Node.js >= 20 and Vitest installed in the target repository",
                    "Target source file verified at src/web/cart.ts",
                ],
                "reproduction_steps": [
                    "Import calculateCartTotal and applyCoupons from src/web/cart.ts.",
                    "Build a cart with 1 item priced at 5000 cents (quantity: 1).",
                    "Apply two 60% coupons (VIP60 and WELCOME60) totaling 120%.",
                    "Observe calculateCartTotal returning -1000 instead of clamping at 0.",
                    "Pass quantity: -2 and observe negative subtotal instead of a thrown error.",
                ],
                "expected_behavior": (
                    "Discounted totals clamp at 0 cents and negative item quantities throw an Error."
                ),
                "actual_behavior": (
                    "applyCoupons sums percentages past 100% (-1000 cents) and negative quantities reduce the total."
                ),
                "test_framework": "vitest",
                "suggested_test_path": f"tests/repro_issue_{self.issue.number}_cart.test.ts",
                "test_stub_code": (
                    'import { describe, expect, it } from "vitest";\n'
                    'import { applyCoupons, calculateCartTotal } from "../src/web/cart";\n\n'
                    f'describe("Issue #{self.issue.number}: cart coupon stacking & quantity guard", () => {{\n'
                    '  it("clamps stacked percentage discounts at zero", () => {\n'
                    "    const total = applyCoupons(5000, [\n"
                    '      { code: "VIP60", percentOff: 60 },\n'
                    '      { code: "WELCOME60", percentOff: 60 },\n'
                    "    ]);\n"
                    "    expect(total).toBeGreaterThanOrEqual(0);\n"
                    "  });\n\n"
                    '  it("rejects negative item quantities", () => {\n'
                    "    expect(() =>\n"
                    '      calculateCartTotal([{ sku: "SKU-1", unitPriceCents: 5000, quantity: -1 }])\n'
                    "    ).toThrow();\n"
                    "  });\n"
                    "});\n"
                ),
            }

        if "revoked" in lower_text or "token_cache" in lower_text:
            return {
                "environment_prerequisites": [
                    "Python >= 3.11 and pytest installed",
                    "Target module verified at src/auth/token_cache.py",
                ],
                "reproduction_steps": [
                    "Instantiate TokenCache from src.auth.token_cache.",
                    "Call cache.put('svc-1', 'secret-tok', ttl_seconds=60).",
                    "Call cache.revoke('svc-1') and immediately call cache.get_valid_token('svc-1').",
                    "Observe that 'secret-tok' is still returned despite revocation.",
                    "Also call cache.get_valid_token('svc-2', now=entry.expires_at) to verify exact-boundary acceptance.",
                ],
                "expected_behavior": (
                    "get_valid_token returns None immediately after revoke() and when now >= expires_at."
                ),
                "actual_behavior": (
                    "get_valid_token ignores entry.revoked and accepts tokens at current == entry.expires_at."
                ),
                "test_framework": "pytest",
                "suggested_test_path": f"tests/test_repro_issue_{self.issue.number}_token_cache.py",
                "test_stub_code": (
                    '"""Minimal reproduction stub generated by MinionTriage."""\n\n'
                    "from src.auth.token_cache import TokenCache\n\n\n"
                    f"def test_issue_{self.issue.number}_revoked_token_is_rejected() -> None:\n"
                    "    cache = TokenCache()\n"
                    '    cache.put("svc-1", "secret-tok", ttl_seconds=60.0)\n'
                    '    cache.revoke("svc-1")\n'
                    '    assert cache.get_valid_token("svc-1") is None\n\n\n'
                    f"def test_issue_{self.issue.number}_token_expired_at_exact_boundary() -> None:\n"
                    "    cache = TokenCache()\n"
                    '    cache.put("svc-2", "boundary-tok", ttl_seconds=10.0)\n'
                    '    exact_expiry = cache._entries["svc-2"].expires_at\n'
                    '    assert cache.get_valid_token("svc-2", now=exact_expiry) is None\n'
                ),
            }

        return {
            "environment_prerequisites": [
                "Python >= 3.11 and pytest installed",
                "Target module verified at src/billing/proration.py",
            ],
            "reproduction_steps": [
                "Import PlanChange and calculate_prorated_credit from src.billing.proration.",
                "Construct PlanChange(old_plan_cents=2900, new_plan_cents=0, days_remaining=0, billing_period_days=0).",
                "Invoke calculate_prorated_credit(change) and observe unhandled ZeroDivisionError.",
                "Invoke summarize_invoice_line(change) to confirm webhook caller receives the uncaught exception.",
            ],
            "expected_behavior": (
                "calculate_prorated_credit raises a clean ValueError for billing_period_days <= 0 "
                "(or returns 0 when days_remaining == 0) instead of ZeroDivisionError."
            ),
            "actual_behavior": (
                "calculate_prorated_credit raises ZeroDivisionError (divides by zero) at "
                "src/billing/proration.py:23 and crashes webhook handling."
            ),
            "test_framework": "pytest",
            "suggested_test_path": f"tests/test_repro_issue_{self.issue.number}_proration.py",
            "test_stub_code": (
                '"""Minimal reproduction stub generated by MinionTriage."""\n\n'
                "import pytest\n"
                "from src.billing.proration import PlanChange, calculate_prorated_credit\n\n\n"
                f"def test_issue_{self.issue.number}_zero_billing_period_raises_value_error() -> None:\n"
                "    change = PlanChange(\n"
                "        old_plan_cents=2900,\n"
                "        new_plan_cents=0,\n"
                "        days_remaining=0,\n"
                "        billing_period_days=0,\n"
                "    )\n"
                "    with pytest.raises(ValueError, match='billing_period_days'):\n"
                "        calculate_prorated_credit(change)\n"
            ),
        }

    @staticmethod
    def _extract_stub_write_request(text: str) -> tuple[str, str]:
        path_match = re.search(r"TARGET_PATH:\s*(.+)", text)
        code_match = re.search(r"```[a-zA-Z]*\n(.*?)```", text, flags=re.DOTALL)
        path = (
            path_match.group(1).strip()
            if path_match
            else "tests/test_repro_stub.py"
        )
        code = (
            code_match.group(1).strip()
            if code_match
            else "def test_repro_placeholder():\n    assert False\n"
        )
        return path, code

    @staticmethod
    def _tool_call_response(
        model: str, calls: list[tuple[str, dict[str, Any]]]
    ) -> dict[str, Any]:
        tool_calls = []
        for idx, (name, args) in enumerate(calls):
            tool_calls.append(
                {
                    "id": f"call_{uuid4().hex[:10]}_{idx}",
                    "type": "function",
                    "function": {
                        "name": name,
                        "arguments": json.dumps(args),
                    },
                }
            )
        return {
            "id": f"chatcmpl-{uuid4().hex[:12]}",
            "object": "chat.completion",
            "created": 1764060000,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": tool_calls,
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 240, "completion_tokens": 64, "total_tokens": 304},
        }

    @staticmethod
    def _text_response(model: str, content: str) -> dict[str, Any]:
        return {
            "id": f"chatcmpl-{uuid4().hex[:12]}",
            "object": "chat.completion",
            "created": 1764060000,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 310, "completion_tokens": 185, "total_tokens": 495},
        }


def _try_parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
