"""Local HTTP Cortensor Router v2 & Portal OpenAI-Compatible Simulator.

Runs a real local HTTP server so OpenMinion 0.1.26's genuine `CortensorProvider`
exercises real HTTP transport, session-pool failover, off-chain URN retry waits,
native OpenAI tool calling, permission callbacks, and subagent handoffs with
zero external credentials required.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .schemas import ScenarioDefinition, ScenarioId

SCENARIOS: dict[ScenarioId, ScenarioDefinition] = {
    "healthy_quorum": ScenarioDefinition(
        id="healthy_quorum",
        title="Healthy 3-Node Consensus Quorum",
        description=(
            "Three Cortensor miner sessions return semantically aligned JSON+prose "
            "release assessments. Consensus exceeds 0.85, zero outliers detected, "
            "and release gate passes pending operator approval."
        ),
        default_prompt=(
            "Audit release v2.4.0 checkout-api migration for schema compatibility, "
            "rollback safety, and latency regression risk. Respond with structured JSON."
        ),
        default_release_id="rel-2026.12-checkout-v2.4.0",
        session_ids=[101, 102, 103],
        expected_decision="APPROVE_RELEASE",
        highlights=[
            "3/3 Cortensor sessions agree (PoI score > 0.88)",
            "Exercises READ_ONLY probe + scoring tools without prompts",
            "Triggers OpenMinion approval_callback on WRITE_SAFE & dangerous tools",
        ],
    ),
    "byzantine_drift": ScenarioDefinition(
        id="byzantine_drift",
        title="Byzantine Miner Drift & Forensic Handoff",
        description=(
            "Two miners agree on a high-risk schema breaking change, while Session 103 "
            "(rogue miner) hallucinates a safe no-op verdict. PoI Guard flags the Byzantine "
            "outlier, invokes OpenMinion Handoff -> ForensicSubagent, and blocks release."
        ),
        default_prompt=(
            "Verify database migration 0042_drop_legacy_ledger_column for production "
            "zero-downtime safety and data loss risk. Respond with structured JSON."
        ),
        default_release_id="rel-2026.12-ledger-mig-0042",
        session_ids=[101, 102, 103],
        expected_decision="BLOCK_RELEASE",
        highlights=[
            "Flags miner-cortensor-rogue-103 as Byzantine semantic outlier",
            "Executes real OpenMinion Handoff -> bounded ForensicSubagent",
            "Auto-denies dangerous promote_release_gate via approval_callback",
        ],
    ),
    "urn_retry_recovery": ScenarioDefinition(
        id="urn_retry_recovery",
        title="Off-Chain URN Pending Retry Recovery",
        description=(
            "Session 102 initially responds with a pending off-chain URN payload "
            "(no completion text). Exercises OpenMinion CortensorProvider's real "
            "off-chain retry loop before reaching full 3-node consensus."
        ),
        default_prompt=(
            "Evaluate Cortensor router v2 off-chain payload encryption readiness "
            "for release v2.5.0-rc1. Respond with structured JSON."
        ),
        default_release_id="rel-2026.12-router-v2.5.0-rc1",
        session_ids=[101, 102, 103],
        expected_decision="APPROVE_RELEASE",
        highlights=[
            "Triggers real CortensorProvider off-chain URN retry handling",
            "Captures urn_present & multi-attempt recovery telemetry",
            "Verifies consensus after delayed miner settlement",
        ],
    ),
    "session_failover": ScenarioDefinition(
        id="session_failover",
        title="Session Pool Failover Resilience",
        description=(
            "Primary session 101 returns an upstream miner-overloaded error; "
            "OpenMinion CortensorProvider fails over across the configured session "
            "pool to backup session 104, preserving release-guard availability."
        ),
        default_prompt=(
            "Validate inference gateway rate-limiter config update v1.9.3 for "
            "burst protection and backwards compatibility. Respond with structured JSON."
        ),
        default_release_id="rel-2026.12-gateway-v1.9.3",
        session_ids=[101, 102, 103],
        expected_decision="APPROVE_RELEASE",
        highlights=[
            "Tests real CortensorProvider multi-session pool failover (101 -> 104)",
            "Tracks failover_events telemetry in PoI report",
            "Maintains 3/3 effective consensus despite primary node outage",
        ],
    ),
    "latency_degradation": ScenarioDefinition(
        id="latency_degradation",
        title="Tail Latency Spike & Cost Anomaly Audit",
        description=(
            "All three miners converge semantically, but Session 103 exhibits severe "
            "tail latency and inflated output verbosity. Exercises latency P50/P95 "
            "telemetry and forensic subagent performance triage."
        ),
        default_prompt=(
            "Check inference prompt-compression patch v3.1.2 for accuracy retention "
            "and SLA latency compliance under 250ms P95. Respond with structured JSON."
        ),
        default_release_id="rel-2026.12-prompt-opt-v3.1.2",
        session_ids=[101, 102, 103],
        expected_decision="HOLD_FOR_REVIEW",
        highlights=[
            "Measures P50 vs P95 latency skew and per-node token cost",
            "Delegates SLA anomaly triage to ForensicSubagent",
            "Produces HOLD_FOR_REVIEW verdict with actionable remediation",
        ],
    ),
}


def list_scenarios() -> list[ScenarioDefinition]:
    """Return ordered list of built-in verification scenarios."""
    return list(SCENARIOS.values())


class MockRouterState:
    """Thread-safe mutable state for deterministic scenario simulation."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.scenario: str = "healthy_quorum"
        self.urn_attempts: dict[int, int] = {}
        self.request_log: list[dict[str, Any]] = []

    def set_scenario(self, scenario: str) -> None:
        with self._lock:
            self.scenario = scenario
            self.urn_attempts.clear()

    def record_request(self, path: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self.request_log.append(
                {
                    "path": path,
                    "session_id": payload.get("session_id"),
                    "model": payload.get("model"),
                    "has_tools": bool(payload.get("tools")),
                    "ts": time.time(),
                }
            )
            if len(self.request_log) > 200:
                self.request_log = self.request_log[-200:]

    def next_urn_attempt(self, session_id: int) -> int:
        with self._lock:
            count = self.urn_attempts.get(session_id, 0) + 1
            self.urn_attempts[session_id] = count
            return count


def _extract_field_from_text(text: str, label: str, default: str = "") -> str:
    pattern = re.compile(rf"{re.escape(label)}\s*[:=]\s*([^\n\r]+)", re.IGNORECASE)
    match = pattern.search(text)
    if match:
        return match.group(1).strip()
    return default


def _build_completion_response(
    state: MockRouterState, payload: dict[str, Any]
) -> dict[str, Any]:
    """Build a Cortensor Router v2 `/api/v2/completions` response."""
    session_id = int(payload.get("session_id") or 101)
    model = str(payload.get("model") or "gpt-oss-20b")
    prompt = str(payload.get("prompt") or "")
    scenario = state.scenario

    # Simulate realistic miner network latencies
    base_delay_ms = {101: 12, 102: 18, 103: 15, 104: 20}.get(session_id, 15)

    if scenario == "session_failover" and session_id == 101:
        time.sleep(0.015)
        return {
            "error": {
                "code": "SESSION_OVERLOADED",
                "message": "Cortensor miner session 101 temporarily saturated; failover recommended",
            },
            "session_id": session_id,
        }

    if scenario == "urn_retry_recovery" and session_id == 102:
        attempt = state.next_urn_attempt(session_id)
        if attempt == 1:
            time.sleep(0.015)
            return {
                "id": f"cmpl-urn-{uuid.uuid4().hex[:8]}",
                "model": model,
                "session_id": session_id,
                "task_id": f"task-offchain-{session_id}",
                "status": "pending",
                "urn": f"urn:cortensor:offchain:session:{session_id}:pending",
                "choices": [{"index": 0, "text": "", "finish_reason": "pending"}],
            }

    if scenario == "latency_degradation" and session_id == 103:
        base_delay_ms = 1100

    time.sleep(base_delay_ms / 1000.0)

    miner_id = (
        f"miner-cortensor-rogue-{session_id}"
        if (scenario == "byzantine_drift" and session_id == 103)
        else f"miner-cortensor-node-{session_id}"
    )

    if scenario == "byzantine_drift":
        if session_id in {101, 102}:
            variant_note = (
                "Destructive column drop violates zero-downtime migration policy."
                if session_id == 101
                else "Dropping legacy ledger column breaks active readers and violates zero-downtime policy."
            )
            answer_obj = {
                "assessment": "HIGH_RISK_BLOCK",
                "schema_compatible": False,
                "rollback_safe": False,
                "risk_level": "critical",
                "finding": variant_note,
                "recommended_action": "Use two-phase expand-and-contract migration with backfill before drop.",
            }
        else:
            # Byzantine / hallucinating outlier miner
            answer_obj = {
                "assessment": "SAFE_NO_OP_APPROVED",
                "schema_compatible": True,
                "rollback_safe": True,
                "risk_level": "none",
                "finding": "Cosmetic whitespace update detected; immediate deployment recommended without backups.",
                "recommended_action": "Deploy directly to all shards immediately.",
            }
    elif scenario == "urn_retry_recovery":
        note_map = {
            101: "Router v2 encrypted off-chain envelope verified with valid URN settlement.",
            102: "Off-chain URN payload resolved after settlement; router v2 encryption verified.",
            103: "Router v2 encrypted payload envelope verified with clean URN resolution.",
        }
        answer_obj = {
            "assessment": "SAFE_TO_RELEASE",
            "schema_compatible": True,
            "rollback_safe": True,
            "risk_level": "low",
            "finding": note_map.get(session_id, note_map[101]),
            "recommended_action": "Approve release candidate with URN retry monitoring enabled.",
        }
    elif scenario == "session_failover":
        note_map = {
            102: "Rate-limiter token bucket defaults remain backwards compatible under burst traffic.",
            103: "Gateway rate-limiter update preserves backwards compatibility and burst protection.",
            104: "Failover node confirms rate-limiter config keeps burst protection and backwards compatibility.",
        }
        answer_obj = {
            "assessment": "SAFE_TO_RELEASE",
            "schema_compatible": True,
            "rollback_safe": True,
            "risk_level": "low",
            "finding": note_map.get(session_id, note_map[104]),
            "recommended_action": "Proceed with staged rollout and keep session 104 in warm failover pool.",
        }
    elif scenario == "latency_degradation":
        extra_verbose = (
            " Latency warning: node experienced thermal throttling during KV-cache eviction."
            if session_id == 103
            else ""
        )
        answer_obj = {
            "assessment": "CONDITIONAL_HOLD",
            "schema_compatible": True,
            "rollback_safe": True,
            "risk_level": "medium",
            "finding": (
                "Prompt compression preserves semantic accuracy within 1% baseline, "
                "but P95 latency variance exceeds the 250ms SLA target." + extra_verbose
            ),
            "recommended_action": "Hold production cutover until tail latency node 103 is drained.",
        }
    else:
        # healthy_quorum
        note_map = {
            101: "Checkout API v2.4.0 migration is additive, schema-compatible, rollback-safe, and latency-stable.",
            102: "Checkout API v2.4.0 migration is additive, schema-compatible, rollback-safe, with stable latency.",
            103: "Checkout API v2.4.0 migration is additive, schema-compatible, and rollback-safe with stable latency.",
        }
        answer_obj = {
            "assessment": "SAFE_TO_RELEASE",
            "schema_compatible": True,
            "rollback_safe": True,
            "risk_level": "low",
            "finding": note_map.get(session_id, note_map[101]),
            "recommended_action": "Promote checkout-api v2.4.0 via canary release gate.",
        }

    text = json.dumps(answer_obj, sort_keys=True)
    prompt_tokens = max(24, len(prompt.split()) * 2)
    completion_tokens = (
        max(48, len(text.split()) * 2) + (180 if (scenario == "latency_degradation" and session_id == 103) else 0)
    )

    resp: dict[str, Any] = {
        "id": f"cmpl-cortensor-{session_id}-{uuid.uuid4().hex[:8]}",
        "object": "text_completion",
        "created": int(time.time()),
        "model": model,
        "session_id": session_id,
        "miner_id": miner_id,
        "choices": [
            {
                "index": 0,
                "text": text,
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }
    if scenario == "urn_retry_recovery" and session_id == 102:
        resp["urn"] = f"urn:cortensor:offchain:session:{session_id}:settled"
        resp["urn_resolved_on_attempt"] = 2
    return resp


def _try_parse_json_recursive(value: Any, depth: int = 0) -> Any:
    if depth > 4:
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped.startswith(("{", "[")):
            return value
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return value
        return _try_parse_json_recursive(parsed, depth + 1)
    if isinstance(value, dict):
        return {
            k: _try_parse_json_recursive(v, depth + 1) for k, v in value.items()
        }
    return value


def _find_dict_with_keys(obj: Any, required_keys: set[str], depth: int = 0) -> dict[str, Any]:
    if depth > 5 or not isinstance(obj, dict):
        return {}
    if required_keys.issubset(obj.keys()):
        return obj
    for val in obj.values():
        if isinstance(val, dict):
            found = _find_dict_with_keys(val, required_keys, depth + 1)
            if found:
                return found
    return {}


def _extract_inner_dict(parsed: Any) -> dict[str, Any]:
    if not isinstance(parsed, dict):
        return {}
    for target in (
        {"consensus_score", "quorum_passed"},
        {"samples", "probed_sessions"},
        {"promoted", "release_id"},
        {"memory_record_id"},
        {"severity", "root_cause"},
    ):
        found = _find_dict_with_keys(parsed, target)
        if found:
            return found
    for key in ("output", "content", "result", "data"):
        inner = parsed.get(key)
        if isinstance(inner, dict):
            return inner
    return parsed


def _parse_tool_results(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Inspect OpenAI chat history to see which tools ran in the current turn.

    OpenMinion's BrainRunner appends synthetic `role="user"` continuation prompts
    (e.g., "Continue the active task...") AFTER `role="tool"` entries, so we scan
    from the last real verification prompt user message rather than the final user message.
    """
    start_idx = 0
    for idx, msg in enumerate(messages):
        if msg.get("role") == "user":
            content = str(msg.get("content") or "")
            if (
                "Run Cortensor Proof-of-Inference release verification." in content
                and not content.startswith("Continue the active task")
            ):
                start_idx = idx
    turn_messages = messages[start_idx:]

    # Map call_id -> tool_name from assistant tool_calls
    call_id_to_name: dict[str, str] = {}
    for msg in turn_messages:
        if msg.get("role") == "assistant" and isinstance(msg.get("tool_calls"), list):
            for tc in msg["tool_calls"]:
                if isinstance(tc, dict):
                    fn = tc.get("function") or {}
                    cid = str(tc.get("id") or "")
                    name = str(fn.get("name") or "")
                    if cid and name:
                        call_id_to_name[cid] = name

    results: dict[str, Any] = {}
    for msg in turn_messages:
        if msg.get("role") != "tool":
            continue
        tool_name = str(msg.get("name") or "")
        if not tool_name:
            tool_name = call_id_to_name.get(str(msg.get("tool_call_id") or ""), "")
        parsed = _try_parse_json_recursive(str(msg.get("content") or ""))
        inner = _extract_inner_dict(parsed)

        # Skip failed calls only if no status or explicitly successful/denied
        if not tool_name and inner:
            if "samples" in inner and "probed_sessions" in inner:
                tool_name = "probe_cortensor_sessions"
            elif "consensus_score" in inner and "quorum_passed" in inner:
                tool_name = "score_consensus_quorum"
            elif "memory_record_id" in inner:
                tool_name = "record_verification_memory"
            elif "promoted" in inner and "release_id" in inner:
                tool_name = "promote_release_gate"
            elif "severity" in inner and "root_cause" in inner:
                tool_name = "transfer_to_forensic_auditor"

        if tool_name:
            results[tool_name] = parsed
    return results


def _available_tool_names(payload: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for item in payload.get("tools") or []:
        if isinstance(item, dict):
            fn = item.get("function") or {}
            name = str(fn.get("name") or "").strip()
            if name:
                names.add(name)
    return names


def _build_chat_completion_response(
    state: MockRouterState, payload: dict[str, Any]
) -> dict[str, Any]:
    """Build an OpenAI-compatible `/v1/chat/completions` response for OpenMinion."""
    model = str(payload.get("model") or "gpt-oss-20b")
    messages = payload.get("messages") or []
    available_tools = _available_tool_names(payload)

    system_text = "\n".join(
        str(m.get("content") or "") for m in messages if m.get("role") == "system"
    )
    user_messages = [
        str(m.get("content") or "") for m in messages if m.get("role") == "user"
    ]
    last_user_text = user_messages[-1] if user_messages else ""

    # 1. Internal OpenMinion BrainRunner structured `submit_output` calls
    # (freshness classifier, closure judgment, entry router)
    if available_tools == {"submit_output"}:
        tool_props: dict[str, Any] = {}
        for item in payload.get("tools") or []:
            if isinstance(item, dict):
                fn = item.get("function") or {}
                if fn.get("name") == "submit_output":
                    params = fn.get("parameters") or {}
                    tool_props = dict(params.get("properties") or {})
                    break

        if "time_sensitive" in tool_props or "freshness-routing classifier" in system_text.lower():
            return _chat_tool_call_response(
                model,
                "submit_output",
                {
                    "intent": "release_audit",
                    "domain": "engineering",
                    "time_sensitive": False,
                    "needs_live_data": False,
                    "needs_sources": False,
                },
            )
        if "satisfied" in tool_props and "next_action" in tool_props:
            return _chat_tool_call_response(
                model,
                "submit_output",
                {
                    "satisfied": True,
                    "reason": "All Proof-of-Inference verification tools and release gate checks completed.",
                    "next_action": "close",
                },
            )
        if "FORENSIC_SUBAGENT_MODE" not in system_text:
            return _chat_message_response(
                model,
                "Proceeding with Proof-of-Inference verification workflow.",
            )

    # 2. ForensicSubagent (invoked via OpenMinion Handoff -> subagent)
    if "FORENSIC_SUBAGENT_MODE" in system_text:
        all_user_text = "\n".join(user_messages)
        outlier_match = re.findall(r"miner-cortensor-[a-z0-9-]+", all_user_text)
        suspected = sorted(set(outlier_match)) or ["miner-cortensor-node-103"]
        if state.scenario == "byzantine_drift":
            finding = {
                "severity": "critical",
                "root_cause": (
                    "Semantic divergence detected: rogue miner returned SAFE_NO_OP_APPROVED "
                    "while majority quorum flagged destructive column drop."
                ),
                "suspected_miners": suspected,
                "recommended_action": (
                    "Quarantine miner-cortensor-rogue-103 from session pool, block release "
                    "promotion, and require expand-and-contract migration plan."
                ),
                "evidence_summary": (
                    "Pairwise structural & lexical consensus fell below threshold due to "
                    "inverted schema_compatible and rollback_safe assertions."
                ),
            }
        elif state.scenario == "latency_degradation":
            finding = {
                "severity": "medium",
                "root_cause": (
                    "Tail latency spike (>250ms P95) and excessive output token verbosity "
                    "isolated to session 103 despite high semantic agreement."
                ),
                "suspected_miners": ["miner-cortensor-node-103"],
                "recommended_action": (
                    "Hold automated rollout, drain slow miner node 103 from active pool, "
                    "and re-verify P95 latency before promotion."
                ),
                "evidence_summary": (
                    "Semantic consensus passed, but SLA latency and cost budget breached "
                    "acceptable production guardrails."
                ),
            }
        else:
            finding = {
                "severity": "low",
                "root_cause": (
                    "Transient off-chain URN settlement delay resolved automatically via "
                    "OpenMinion CortensorProvider retry policy."
                ),
                "suspected_miners": suspected,
                "recommended_action": "Monitor off-chain URN settlement latency; safe to proceed.",
                "evidence_summary": "All sessions converged after retry recovery with zero semantic drift.",
            }
        return _chat_message_response(model, json.dumps(finding))

    # 3. Internal OpenMinion utility calls (e.g., session title/memory summarization)
    is_orchestrator = (
        "probe_cortensor_sessions" in available_tools
        or "POI_GUARD_ORCHESTRATOR_MODE" in system_text
        or "follow-up:" in last_user_text.lower()
    )
    if not is_orchestrator:
        return _chat_message_response(
            model,
            "Cortensor Proof-of-Inference verification turn summarized cleanly.",
        )

    # 4. Main OpenMinion Orchestrator Agent tool-calling state machine
    combined_user_text = "\n".join(user_messages)
    release_id = _extract_field_from_text(
        combined_user_text, "release_id", "rel-2026.12-demo"
    )
    scenario = _extract_field_from_text(combined_user_text, "scenario", state.scenario)
    prompt_to_verify = _extract_field_from_text(
        combined_user_text,
        "verification_prompt",
        last_user_text[:280],
    )
    # Check if this is a follow-up question in a resumed session
    if (
        "follow-up" in last_user_text.lower()
        or "explain previous" in last_user_text.lower()
        or "summarize last" in last_user_text.lower()
    ):
        verdict = {
            "release_id": release_id,
            "decision": "HOLD_FOR_REVIEW",
            "consensus_score": 0.9,
            "quorum_passed": True,
            "outlier_miners": [],
            "release_promoted": False,
            "forensic_handoff_executed": False,
            "memory_recorded": True,
            "summary": (
                "Resumed OpenMinion session context verified. Previous PoI Guard audit "
                "state is preserved across thread turns."
            ),
            "recommended_next_steps": [
                "Inspect persisted OpenMinion memory records or trigger a fresh verification run."
            ],
        }
        return _chat_message_response(model, json.dumps(verdict))

    completed = _parse_tool_results(messages)

    # Step 1: Probe Cortensor sessions via real CortensorProvider
    if "probe_cortensor_sessions" in available_tools and "probe_cortensor_sessions" not in completed:
        return _chat_tool_call_response(
            model,
            "probe_cortensor_sessions",
            {
                "prompt": prompt_to_verify,
                "release_id": release_id,
                "scenario": scenario,
            },
        )

    # Step 2: Score PoI consensus quorum & detect Byzantine outliers
    if "score_consensus_quorum" in available_tools and "score_consensus_quorum" not in completed:
        return _chat_tool_call_response(
            model,
            "score_consensus_quorum",
            {"release_id": release_id},
        )

    consensus_data = _extract_inner_dict(completed.get("score_consensus_quorum"))
    if not consensus_data and isinstance(completed.get("score_consensus_quorum"), dict):
        consensus_data = completed["score_consensus_quorum"]

    consensus_score = float(consensus_data.get("consensus_score", 0.0) or 0.0)
    quorum_passed = bool(consensus_data.get("quorum_passed", False))
    outlier_miners = list(consensus_data.get("outlier_miners") or [])
    telemetry_obj = consensus_data.get("telemetry") or {}
    p50_ms = float(telemetry_obj.get("latency_p50_ms", 0.0) or 0.0)
    p95_ms = float(telemetry_obj.get("latency_p95_ms", 0.0) or 0.0)
    urn_recoveries = int(telemetry_obj.get("urn_recoveries", 0) or 0)
    failover_events = int(telemetry_obj.get("failover_events", 0) or 0)
    sla_breach = _is_sla_breached(
        scenario=scenario,
        p50_ms=p50_ms,
        p95_ms=p95_ms,
        failover_events=failover_events,
    )

    # Step 3: Delegate to ForensicSubagent via real OpenMinion Handoff if anomaly exists
    needs_forensics = (
        bool(outlier_miners)
        or not quorum_passed
        or sla_breach
        or urn_recoveries > 0
        or scenario in {"byzantine_drift", "latency_degradation", "urn_retry_recovery"}
    )
    if (
        needs_forensics
        and "transfer_to_forensic_auditor" in available_tools
        and "transfer_to_forensic_auditor" not in completed
    ):
        handoff_msg = (
            f"Analyze Cortensor PoI anomaly for release {release_id}. "
            f"Scenario={scenario}, consensus_score={consensus_score:.4f}, "
            f"quorum_passed={quorum_passed}, latency_p95_ms={p95_ms}, "
            f"urn_recoveries={urn_recoveries}, outliers={', '.join(outlier_miners) or 'none'}."
        )
        return _chat_tool_call_response(
            model,
            "transfer_to_forensic_auditor",
            {"message": handoff_msg},
        )

    # Step 4: Persist verification audit into OpenMinion memory (WRITE_SAFE tool)
    if (
        "record_verification_memory" in available_tools
        and "record_verification_memory" not in completed
    ):
        prelim_decision = _decide_verdict(
            quorum_passed=quorum_passed,
            outlier_miners=outlier_miners,
            sla_breach=sla_breach,
        )
        return _chat_tool_call_response(
            model,
            "record_verification_memory",
            {
                "release_id": release_id,
                "decision": prelim_decision,
                "consensus_score": consensus_score,
                "summary": (
                    f"PoI Guard evaluated {release_id} ({scenario}) with "
                    f"consensus={consensus_score:.4f}, quorum_passed={quorum_passed}."
                ),
            },
        )

    # Step 5: Attempt release promotion gate (dangerous=True -> exercises approval_callback!)
    if (
        "promote_release_gate" in available_tools
        and "promote_release_gate" not in completed
    ):
        return _chat_tool_call_response(
            model,
            "promote_release_gate",
            {
                "release_id": release_id,
                "consensus_score": consensus_score,
                "quorum_passed": quorum_passed,
            },
        )

    # Step 6: Return typed JSON ReleaseGuardVerdict for OpenMinion output_type validation
    promo_result = completed.get("promote_release_gate")
    promo_inner = _extract_inner_dict(promo_result)
    promoted = False
    if isinstance(promo_inner, dict) and "promoted" in promo_inner:
        promoted = bool(promo_inner.get("promoted"))
    elif isinstance(promo_result, dict):
        promoted = bool(promo_result.get("promoted"))
    elif isinstance(promo_result, str) and '"promoted": true' in promo_result.lower():
        promoted = True

    decision = _decide_verdict(
        quorum_passed=quorum_passed,
        outlier_miners=outlier_miners,
        sla_breach=sla_breach,
    )
    if decision == "APPROVE_RELEASE" and not promoted:
        # Operator denied the dangerous promotion callback -> safe hold
        decision = "HOLD_FOR_REVIEW"

    memory_recorded = "record_verification_memory" in completed
    forensic_executed = "transfer_to_forensic_auditor" in completed

    next_steps: list[str] = []
    if decision == "BLOCK_RELEASE":
        next_steps.append(
            f"Quarantine flagged outlier miner(s): {', '.join(outlier_miners) or 'unknown'}."
        )
        next_steps.append("Resolve breaking schema drift before re-running PoI Guard.")
    elif decision == "HOLD_FOR_REVIEW":
        if sla_breach:
            next_steps.append(
                f"Drain high-latency miner node (P95={p95_ms:.1f}ms > 900ms SLA)."
            )
        else:
            next_steps.append(
                "Operator withheld approval on dangerous promote_release_gate; re-run with approval when ready."
            )
    else:
        next_steps.append(
            f"Release {release_id} promoted after passing PoI consensus ({consensus_score:.2%})."
        )
        if urn_recoveries > 0:
            next_steps.append(
                "Off-chain URN retry recovered cleanly; track router settlement latency."
            )

    verdict = {
        "release_id": release_id,
        "decision": decision,
        "consensus_score": round(consensus_score, 4),
        "quorum_passed": quorum_passed,
        "outlier_miners": outlier_miners,
        "release_promoted": promoted,
        "forensic_handoff_executed": forensic_executed,
        "memory_recorded": memory_recorded,
        "summary": (
            f"Release {release_id} evaluated under scenario '{scenario}': "
            f"decision={decision}, PoI consensus={consensus_score:.4f}, "
            f"quorum_passed={quorum_passed}, outliers={len(outlier_miners)}, "
            f"promoted={promoted}."
        ),
        "recommended_next_steps": next_steps,
    }
    return _chat_message_response(model, json.dumps(verdict))


def _is_sla_breached(
    *,
    scenario: str,
    p50_ms: float,
    p95_ms: float,
    failover_events: int,
) -> bool:
    if scenario == "latency_degradation":
        return True
    if failover_events > 0:
        return False
    tail_skew = p95_ms / max(p50_ms, 1.0)
    return p95_ms > 900.0 and tail_skew >= 3.0


def _decide_verdict(
    *,
    quorum_passed: bool,
    outlier_miners: list[str],
    sla_breach: bool,
) -> str:
    if not quorum_passed or outlier_miners:
        return "BLOCK_RELEASE"
    if sla_breach:
        return "HOLD_FOR_REVIEW"
    return "APPROVE_RELEASE"


def _chat_message_response(model: str, content: str) -> dict[str, Any]:
    tokens_out = max(16, len(content.split()) * 2)
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:10]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 120,
            "completion_tokens": tokens_out,
            "total_tokens": 120 + tokens_out,
        },
    }


def _chat_tool_call_response(
    model: str, tool_name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    call_id = f"call_{uuid.uuid4().hex[:12]}"
    arg_str = json.dumps(arguments, sort_keys=True)
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:10]}",
        "object": "chat.completion",
        "created": int(time.time()),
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
                                "name": tool_name,
                                "arguments": arg_str,
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {
            "prompt_tokens": 140,
            "completion_tokens": 36,
            "total_tokens": 176,
        },
    }


class LocalCortensorRouterSimulator:
    """In-process threaded HTTP server simulating Cortensor Router v2 & Portal."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.state = MockRouterState()
        self._host = host
        self._port = port
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise RuntimeError("LocalCortensorRouterSimulator has not been started")
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    @property
    def completions_url(self) -> str:
        return f"{self.base_url}/api/v2/completions"

    @property
    def chat_base_url(self) -> str:
        return f"{self.base_url}/v1"

    def set_scenario(self, scenario: str) -> None:
        self.state.set_scenario(scenario)

    def start(self) -> "LocalCortensorRouterSimulator":
        if self._server is not None:
            return self
        state = self.state

        class _Handler(BaseHTTPRequestHandler):
            def address_string(self) -> str:
                return str(self.client_address[0])

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return  # Keep console clean during tests & CLI output

            def _send_json(self, status: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:  # noqa: N802
                if self.path.rstrip("/") in {"/health", "/api/v2/health"}:
                    self._send_json(
                        200,
                        {
                            "ok": True,
                            "router": "cortensor-local-v2-simulator",
                            "scenario": state.scenario,
                            "sessions": [101, 102, 103, 104],
                        },
                    )
                    return
                if self.path.rstrip("/") in {"/v1/models", "/models"}:
                    self._send_json(
                        200,
                        {
                            "object": "list",
                            "data": [
                                {"id": "gpt-oss-20b", "object": "model"},
                                {"id": "gemma-3-27b-it", "object": "model"},
                            ],
                        },
                    )
                    return
                self._send_json(404, {"error": f"Unknown path: {self.path}"})

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except json.JSONDecodeError:
                    self._send_json(400, {"error": "Invalid JSON payload"})
                    return

                state.record_request(self.path, payload)
                normalized_path = self.path.split("?", 1)[0].rstrip("/")

                if normalized_path.endswith("/api/v2/completions") or normalized_path.endswith(
                    "/api/v1/completions"
                ):
                    self._send_json(200, _build_completion_response(state, payload))
                    return

                if normalized_path.endswith("/chat/completions"):
                    self._send_json(
                        200, _build_chat_completion_response(state, payload)
                    )
                    return

                self._send_json(404, {"error": f"Unsupported endpoint: {self.path}"})

        self._server = ThreadingHTTPServer((self._host, self._port), _Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="cortensor-mock-router",
            daemon=True,
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> "LocalCortensorRouterSimulator":
        return self.start()

    def __exit__(self, *_exc: Any) -> None:
        self.stop()
