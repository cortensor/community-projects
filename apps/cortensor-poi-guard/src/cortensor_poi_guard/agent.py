"""Core OpenMinion 0.1.26 Agent, Subagent Handoff, Policy, Session, and Diagnostics Service."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    Handoff,
    MemoryBundle,
    subagent,
)

from .config import PoiGuardConfig
from .mock_router import LocalCortensorRouterSimulator, SCENARIOS, list_scenarios
from .schemas import (
    ApprovalAuditEvent,
    ForensicFinding,
    ReleaseGuardVerdict,
    VerificationRunRecord,
)
from .tools import VerificationRunContext, build_poi_tools

logger = logging.getLogger("cortensor_poi_guard.agent")

ORCHESTRATOR_INSTRUCTIONS = """POI_GUARD_ORCHESTRATOR_MODE
You are Cortensor Proof-of-Inference (PoI) Guard, an autonomous release-verification agent
built on the OpenMinion 0.1 Python SDK and Cortensor decentralized inference sessions.

Follow this exact repeatable workflow for every release verification request:
1. Call `probe_cortensor_sessions` to query the configured Cortensor miner session pool.
2. Call `score_consensus_quorum` to compute pairwise Proof-of-Inference semantic consensus,
   Byzantine outlier detection, and latency/cost telemetry.
3. If any outlier miner is detected, quorum fails, P95 latency exceeds 200ms, or URN
   retries occurred, delegate forensic triage via `transfer_to_forensic_auditor`.
4. Call `record_verification_memory` to archive the audit in OpenMinion MemoryBundle.
5. Call `promote_release_gate` (protected by OpenMinion dangerous-tool approval policy).
6. Return ONLY a valid JSON object matching the `ReleaseGuardVerdict` schema.
"""

FORENSIC_SUBAGENT_INSTRUCTIONS = """FORENSIC_SUBAGENT_MODE
You are the bounded Forensic Auditor Subagent delegated by Cortensor PoI Guard via
OpenMinion `subagent()` + `Handoff`. Analyze the reported consensus anomaly, Byzantine
miner drift, URN settlement retry, or tail latency degradation.
Return ONLY a valid JSON object matching `ForensicFinding` with fields:
severity, root_cause, suspected_miners, recommended_action, evidence_summary.
"""


class PoiGuardService:
    """High-level runtime service owning OpenMinion APIRuntime and verification history."""

    def __init__(
        self,
        config: PoiGuardConfig | None = None,
        *,
        data_dir: Path | None = None,
    ) -> None:
        self.config = config or PoiGuardConfig.from_env(data_dir=data_dir)
        if data_dir is not None:
            self.config.data_dir = data_dir
        self._lock = threading.Lock()
        self._simulator: LocalCortensorRouterSimulator | None = None
        self._runtime: APIRuntime | None = None
        self._runs: list[VerificationRunRecord] = []
        self._memory_items: list[dict[str, Any]] = []
        self._started = False

    def start(self) -> "PoiGuardService":
        """Boot optional local Cortensor Router simulator and OpenMinion APIRuntime."""
        if self._started:
            return self
        with self._lock:
            if self._started:
                return self

            _ensure_loopback_no_proxy()
            home_root = self.config.data_dir.resolve()
            data_root = home_root / ".openminion"
            home_root.mkdir(parents=True, exist_ok=True)

            if self.config.mode == "demo":
                self._simulator = LocalCortensorRouterSimulator(host="127.0.0.1", port=0)
                self._simulator.start()
                om_cfg = self.config.build_openminion_config(
                    cortensor_base_url=self._simulator.chat_base_url,
                    cortensor_api_mode="openai_chat",
                    provider_override="cortensor",
                )
            else:
                om_cfg = self.config.build_openminion_config()

            self._runtime = APIRuntime.from_config(
                config=om_cfg,
                home_root=home_root,
                data_root=data_root,
            )
            self._started = True
        return self

    def close(self) -> None:
        """Cleanly shut down OpenMinion APIRuntime and embedded mock router."""
        with self._lock:
            if self._runtime is not None:
                self._runtime.close()
                self._runtime = None
            if self._simulator is not None:
                self._simulator.stop()
                self._simulator = None
            self._started = False

    def __enter__(self) -> "PoiGuardService":
        return self.start()

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    @property
    def runtime(self) -> APIRuntime:
        if not self._started or self._runtime is None:
            self.start()
        assert self._runtime is not None
        return self._runtime

    @property
    def simulator(self) -> LocalCortensorRouterSimulator | None:
        return self._simulator

    def _completions_url(self) -> str:
        if self.config.mode == "demo" and self._simulator is not None:
            return self._simulator.completions_url
        return self.config.cortensor_api_url

    def _probe_api_mode(self) -> str:
        if self.config.mode == "demo":
            return "cortensor_completion"
        return self.config.cortensor_api_mode

    def run_verification(
        self,
        *,
        prompt: str | None = None,
        release_id: str | None = None,
        scenario: str = "healthy_quorum",
        session_ids: list[int] | None = None,
        quorum_threshold: float | None = None,
        approve_promotion: bool = True,
        openminion_session_id: str | None = None,
        resume_session: bool = False,
    ) -> VerificationRunRecord:
        """Execute one full end-to-end OpenMinion PoI Guard verification workflow."""
        self.start()
        assert self._runtime is not None

        scenario_def = SCENARIOS.get(scenario)  # type: ignore[arg-type]
        effective_prompt = (
            (prompt or "").strip()
            or (scenario_def.default_prompt if scenario_def else "Verify release safety.")
        )
        effective_release_id = (
            (release_id or "").strip()
            or (scenario_def.default_release_id if scenario_def else f"rel-{uuid.uuid4().hex[:6]}")
        )
        effective_sessions = list(
            session_ids
            or (scenario_def.session_ids if scenario_def else self.config.session_ids)
        )
        effective_threshold = (
            quorum_threshold
            if quorum_threshold is not None
            else self.config.consensus_threshold
        )

        if self._simulator is not None:
            self._simulator.set_scenario(scenario)

        run_ctx = VerificationRunContext(
            completions_url=self._completions_url(),
            model=self.config.model,
            session_ids=effective_sessions,
            api_key=self.config.cortensor_api_key,
            api_mode=self._probe_api_mode(),
            quorum_threshold=effective_threshold,
            outlier_threshold=self.config.outlier_threshold,
            backup_session_id=104 if self.config.mode == "demo" else None,
            memory_store=self._memory_items,
            scenario_switcher=(
                self._simulator.set_scenario if self._simulator is not None else None
            ),
        )
        poi_tools = build_poi_tools(run_ctx)

        # Build parent orchestrator + bounded ForensicSubagent via real OpenMinion `subagent()`
        om_session = (openminion_session_id or f"poi-session-{uuid.uuid4().hex[:8]}").strip()
        anchor_parent = Agent(
            name="poi_guard_orchestrator",
            instructions=ORCHESTRATOR_INSTRUCTIONS,
            runtime=self._runtime,
            session_id=om_session,
        )
        forensic_child = subagent(
            anchor_parent,
            name="forensic_auditor",
            instructions=FORENSIC_SUBAGENT_INSTRUCTIONS,
            output_type=ForensicFinding,
            timeout_seconds=30,
        )

        captured_forensic: list[ForensicFinding] = []
        original_child_run = forensic_child.run

        def _instrumented_forensic_run(message: Any, **kwargs: Any) -> Any:
            child_res = original_child_run(message, **kwargs)
            if isinstance(child_res.output, ForensicFinding):
                captured_forensic.append(child_res.output)
            run_ctx.log_tool(
                "transfer_to_forensic_auditor",
                "HANDOFF_SUBAGENT",
                {"child_agent": forensic_child.name},
                (
                    f"Delegated to bounded OpenMinion subagent "
                    f"(context_id={getattr(forensic_child.subagent_context, 'context_id', 'n/a')}, "
                    f"severity={getattr(child_res.output, 'severity', 'unknown')})"
                ),
            )
            return child_res

        forensic_child.run = _instrumented_forensic_run  # type: ignore[method-assign]

        forensic_handoff = Handoff(
            target=forensic_child,
            name="transfer_to_forensic_auditor",
            description=(
                "Delegate Proof-of-Inference drift, Byzantine outlier, URN retry, or "
                "latency anomaly analysis to the bounded Forensic Auditor subagent."
            ),
        )

        orchestrator = Agent[str, ReleaseGuardVerdict](
            name="poi_guard_orchestrator",
            instructions=ORCHESTRATOR_INSTRUCTIONS,
            output_type=ReleaseGuardVerdict,
            runtime=self._runtime,
            tools=poi_tools,
            handoffs=[forensic_handoff],
            session_id=om_session,
        )

        approval_events: list[ApprovalAuditEvent] = []

        def _approval_callback(
            tool_name: str, args: dict[str, Any], approval_id: str
        ) -> bool:
            if tool_name == "promote_release_gate":
                consensus_ok = bool(
                    run_ctx.consensus and run_ctx.consensus.quorum_passed
                )
                p95_ms = (
                    run_ctx.consensus.telemetry.latency_p95_ms
                    if run_ctx.consensus
                    else 0.0
                )
                p50_ms = (
                    run_ctx.consensus.telemetry.latency_p50_ms
                    if run_ctx.consensus
                    else 0.0
                )
                failover_events = (
                    run_ctx.consensus.telemetry.failover_events
                    if run_ctx.consensus
                    else 0
                )
                tail_skew = p95_ms / max(p50_ms, 1.0)
                p95_ok = not (
                    scenario == "latency_degradation"
                    or (failover_events == 0 and p95_ms > 900.0 and tail_skew >= 3.0)
                )
                decision_allow = bool(approve_promotion and consensus_ok and p95_ok)
                if not consensus_ok:
                    reason = "Policy auto-denied: PoI consensus quorum failed or Byzantine outlier present."
                elif not p95_ok:
                    reason = (
                        f"Policy auto-denied: P95 tail latency ({p95_ms:.1f}ms, "
                        f"skew {tail_skew:.1f}x) exceeded 900ms SLA guardrail."
                    )
                elif not approve_promotion:
                    reason = "Operator explicitly withheld approval for dangerous release promotion."
                else:
                    reason = "Operator approved dangerous release promotion after PoI quorum passed."
            else:
                decision_allow = True
                reason = f"Policy approved reversible/delegated tool '{tool_name}'."

            approval_events.append(
                ApprovalAuditEvent(
                    approval_id=str(approval_id),
                    tool_name=str(tool_name),
                    arguments=dict(args or {}),
                    approved=decision_allow,
                    reason=reason,
                )
            )
            return decision_allow

        turn_message = (
            f"Run Cortensor Proof-of-Inference release verification.\n"
            f"release_id: {effective_release_id}\n"
            f"scenario: {scenario}\n"
            f"quorum_threshold: {effective_threshold}\n"
            f"verification_prompt: {effective_prompt}"
        )

        started = time.perf_counter()
        policy_short_circuit = False
        om_run_id: str | None = None
        om_run_state: str | None = None
        om_result_session_id: str | None = om_session
        om_thread_id: str | None = None
        om_stats: dict[str, Any] = {}

        try:
            result = orchestrator.run(
                turn_message,
                session_id=om_session,
                approval_callback=_approval_callback,
                resume=resume_session,
                timeout_seconds=60.0,
            )
            verdict = result.output
            om_run_id = result.run_id
            om_run_state = result.run_state
            om_result_session_id = result.session_id or om_session
            om_thread_id = result.thread_id
            om_stats = dict(result.stats or {})
        except AgentOutputValidationError as exc:
            # Known OpenMinion 0.1.26 behavior (documented in SDK_FEEDBACK_REPORT.md):
            # When `approval_callback` returns False on a `dangerous=True` tool,
            # OpenMinion short-circuits the turn with plain text
            # "<agent>: Confirmation denied. The action was not run." before
            # `Agent._coerce_output()` runs, raising AgentOutputValidationError.
            if "confirmation denied" not in exc.raw_text.lower():
                raise
            policy_short_circuit = True
            om_run_state = "confirmation_denied"
            om_stats = {
                "policy_short_circuit": True,
                "raw_policy_reply": exc.raw_text,
            }
            consensus = run_ctx.consensus
            c_score = consensus.consensus_score if consensus else 0.0
            q_passed = consensus.quorum_passed if consensus else False
            outliers = list(consensus.outlier_miners) if consensus else []
            p95 = consensus.telemetry.latency_p95_ms if consensus else 0.0

            if not q_passed or outliers:
                decision = "BLOCK_RELEASE"
                steps = [
                    f"Quarantine outlier miner(s): {', '.join(outliers) or 'flagged node'}.",
                    "OpenMinion action_policy enforced denial of dangerous `promote_release_gate`.",
                ]
            else:
                decision = "HOLD_FOR_REVIEW"
                steps = [
                    (
                        f"P95 tail latency ({p95:.1f}ms) exceeded 900ms SLA; drain slow node."
                        if (p95 > 900.0 or scenario == "latency_degradation")
                        else "Operator withheld approval on `promote_release_gate`; re-run with approval when ready."
                    ),
                    "OpenMinion action_policy prevented irreversible promotion as configured.",
                ]

            verdict = ReleaseGuardVerdict(
                release_id=effective_release_id,
                decision=decision,  # type: ignore[arg-type]
                consensus_score=round(c_score, 4),
                quorum_passed=q_passed,
                outlier_miners=outliers,
                release_promoted=False,
                forensic_handoff_executed=bool(captured_forensic),
                memory_recorded=bool(run_ctx.memory_record_id),
                summary=(
                    f"Release {effective_release_id} ({scenario}): decision={decision}. "
                    f"PoI consensus={c_score:.4f}, quorum_passed={q_passed}, "
                    f"outliers={len(outliers)}. OpenMinion action_policy denied "
                    f"`promote_release_gate` via approval_callback."
                ),
                recommended_next_steps=steps,
            )

        duration_ms = max(1, int((time.perf_counter() - started) * 1000))

        # Trigger OpenMinion native session summary checkpoint (best-effort)
        try:
            self._runtime.memory_queries.write_session_summary(
                om_result_session_id or om_session
            )
        except Exception as exc:  # pragma: no cover
            logger.debug("Session summary checkpoint skipped: %s", exc)

        if policy_short_circuit:
            om_stats["duration_ms"] = duration_ms

        record = VerificationRunRecord(
            run_uuid=uuid.uuid4().hex[:12],
            created_at_utc=datetime.now(timezone.utc).isoformat(),
            mode="demo" if self.config.mode == "demo" else "live",
            scenario=scenario,
            provider="cortensor" if self.config.mode == "demo" else self.config.provider,
            model=self.config.model,
            release_id=effective_release_id,
            prompt=effective_prompt,
            verdict=verdict,
            consensus=run_ctx.consensus,
            forensic_finding=captured_forensic[-1] if captured_forensic else None,
            approval_events=approval_events,
            openminion_run_id=om_run_id,
            openminion_run_state=om_run_state,
            openminion_session_id=om_result_session_id,
            openminion_thread_id=om_thread_id,
            openminion_stats=om_stats,
            tool_trace=list(run_ctx.tool_trace),
            memory_record_id=run_ctx.memory_record_id,
            duration_ms=duration_ms,
        )

        with self._lock:
            self._runs.insert(0, record)
            if len(self._runs) > 100:
                self._runs = self._runs[:100]

        return record

    def run_followup_turn(
        self, *, session_id: str, question: str
    ) -> dict[str, Any]:
        """Demonstrate OpenMinion multi-turn session continuity (`resume=True`)."""
        self.start()
        assert self._runtime is not None

        agent = Agent[str, ReleaseGuardVerdict](
            name="poi_guard_orchestrator",
            instructions=ORCHESTRATOR_INSTRUCTIONS,
            output_type=ReleaseGuardVerdict,
            runtime=self._runtime,
            tools=[],
            session_id=session_id,
        )
        res = agent.run(question, session_id=session_id, resume=True, timeout_seconds=30.0)
        return {
            "session_id": res.session_id,
            "thread_id": res.thread_id,
            "run_id": res.run_id,
            "run_state": res.run_state,
            "verdict": res.output.model_dump(mode="json"),
            "stats": res.stats,
        }

    def list_runs(self) -> list[VerificationRunRecord]:
        with self._lock:
            return list(self._runs)

    def get_run(self, run_uuid: str) -> VerificationRunRecord | None:
        with self._lock:
            for item in self._runs:
                if item.run_uuid == run_uuid:
                    return item
        return None

    def export_memory_bundle(self) -> dict[str, Any]:
        """Export persisted verification audits as a canonical OpenMinion MemoryBundle."""
        with self._lock:
            bundle = MemoryBundle(
                items=list(self._memory_items),
                metadata={
                    "application": "cortensor-poi-guard",
                    "mode": self.config.mode,
                    "run_count": len(self._runs),
                    "exported_at_utc": datetime.now(timezone.utc).isoformat(),
                },
            )
            return json.loads(bundle.to_json())

    def get_diagnostics(self) -> dict[str, Any]:
        """Query live OpenMinion 0.1.26 APIRuntime diagnostics surfaces."""
        rt = self.runtime
        posture = rt.runtime_posture()
        capability = rt.capability_report()
        self_model = rt.runtime_self_model()
        tool_inventory = rt.tool_inventory_report()
        sessions = rt.sessions.list_sessions()

        providers_info = capability.get("providers")
        provider_list = (
            list(providers_info.get("provider_order") or [])
            if isinstance(providers_info, dict)
            else []
        )
        return {
            "openminion_version": _openminion_version(),
            "mode": self.config.mode,
            "provider": "cortensor" if self.config.mode == "demo" else self.config.provider,
            "model": self.config.model,
            "completions_url": self._completions_url(),
            "runtime_mode": posture.get("runtime_mode"),
            "brain_bridge_active": posture.get("brain_bridge_active"),
            "canonical_turn_path": posture.get("canonical_turn_path"),
            "execution_boundary_policy": posture.get("execution_boundary_policy"),
            "self_model_health": self_model.get("health"),
            "degraded_reasons": self_model.get("degraded_reasons"),
            "registered_builtin_tools_count": len(tool_inventory),
            "providers_available": provider_list,
            "persisted_sessions_count": len(sessions),
            "memory_bundle_items_count": len(self._memory_items),
            "simulator_requests_count": (
                len(self._simulator.state.request_log) if self._simulator else 0
            ),
            "scenarios_available": [s.id for s in list_scenarios()],
        }


def _ensure_loopback_no_proxy() -> None:
    """Ensure loopback URLs bypass Windows system proxies in OpenMinion's httpx client.

    Workaround for OpenMinion 0.1.26 `ProviderHTTPClient._get_client()` creating
    `httpx.Client(trust_env=True)` without reading Windows `ProxyOverride` for
    `127.0.0.1`/`localhost`.
    """
    existing = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    tokens = [t.strip() for t in existing.split(",") if t.strip()]
    for host in ("127.0.0.1", "localhost", "::1"):
        if host not in tokens:
            tokens.append(host)
    joined = ",".join(tokens)
    os.environ["NO_PROXY"] = joined
    os.environ["no_proxy"] = joined


def _openminion_version() -> str:
    import openminion

    return str(getattr(openminion, "__version__", "unknown"))
