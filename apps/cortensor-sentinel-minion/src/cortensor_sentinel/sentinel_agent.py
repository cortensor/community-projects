"""OpenMinion 0.1.25 multi-step incident triage orchestrator with subagent audit and approval-gated failover."""

from __future__ import annotations

import hashlib
from pathlib import Path
import time
from typing import Any
from uuid import uuid4

from openminion import APIRuntime, Agent, ProviderError
from openminion.api.handoff import subagent
from openminion.api.queries.runtime_reports import build_tool_inventory_report

from .models import (
    EndpointProbeResult,
    EndpointTarget,
    FailoverPlan,
    IncidentVerdict,
    SentinelRunReceipt,
)
from .store import SentinelStore
from .tools import build_sentinel_tools, probe_single_endpoint


DEFAULT_TARGETS: tuple[EndpointTarget, ...] = (
    EndpointTarget(
        name="Arbitrum-Sepolia-Cortensor-L2",
        url="https://sepolia-rollup.arbitrum.io/rpc",
        kind="evm_rpc",
        expected_chain_id=421614,
        sla_latency_ms=1200.0,
    ),
    EndpointTarget(
        name="Base-Sepolia-Standby-RPC",
        url="https://sepolia.base.org",
        kind="evm_rpc",
        expected_chain_id=84532,
        sla_latency_ms=1200.0,
    ),
    EndpointTarget(
        name="Degraded-Edge-Router-Canary",
        url="http://127.0.0.1:19999/v1",
        kind="cortensor_router",
        sla_latency_ms=500.0,
    ),
)


def stable_session_id(scope: str) -> str:
    digest = hashlib.sha256(scope.strip().encode("utf-8")).hexdigest()[:12]
    return f"sentinel-{digest}"


class SentinelOrchestrator:
    """Provider-neutral OpenMinion 0.1.25 coordinator + bounded subagent auditor."""

    def __init__(
        self,
        *,
        config_path: str | Path | None = None,
        agent_id: str | None = "sentinel",
        db_path: str | Path = "artifacts/sentinel.db",
        artifacts_dir: str | Path = "artifacts",
        provider_label: str = "openai-compatible",
        model_name: str = "qwen2.5-1.5b-instruct",
    ) -> None:
        self.config_path = str(config_path) if config_path is not None else None
        self.agent_id = agent_id
        self.artifacts_dir = Path(artifacts_dir)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.store = SentinelStore(db_path)
        self.provider_label = provider_label
        self.model_name = model_name

    def run_triage(
        self,
        targets: list[EndpointTarget] | None = None,
        *,
        approve_failover: bool = True,
        session_scope: str = "cortensor-mainnet-alpha-watch",
    ) -> SentinelRunReceipt:
        t0 = time.perf_counter()
        active_targets = list(targets or DEFAULT_TARGETS)
        run_id = f"run-{uuid4().hex[:10]}"
        session_id = stable_session_id(session_scope)
        approval_events: list[dict[str, object]] = []

        def operator_approval_gate(
            tool_name: str, args: dict[str, Any], approval_id: str
        ) -> bool:
            decision = bool(approve_failover and tool_name == "stage_failover_plan")
            approval_events.append(
                {
                    "tool_name": tool_name,
                    "approval_id": approval_id,
                    "args": dict(args),
                    "approved": decision,
                }
            )
            return decision

        bundle = build_sentinel_tools(
            self.store, run_id=run_id, artifacts_dir=self.artifacts_dir
        )
        runtime = APIRuntime.from_config_path(self.config_path)
        try:
            inventory = build_tool_inventory_report(runtime, agent_id=self.agent_id)
            coordinator = Agent(
                runtime=runtime,
                agent_id=self.agent_id,
                name="sentinel_coordinator",
                session_id=session_id,
                instructions=(
                    "You are CortensorSentinel. Probe the requested endpoints using "
                    "probe_endpoint_health, record each endpoint's status with "
                    "record_incident_verdict, and summarize healthy vs CRITICAL endpoints "
                    "with their exact SHA-256 digests in 3 concise bullet points."
                ),
                tools=[
                    bundle["probe_endpoint_health"],
                    bundle["query_incident_history"],
                    bundle["record_incident_verdict"],
                    bundle["stage_failover_plan"],
                ],
                forced_tools=["probe_endpoint_health"],
            )

            first_target = active_targets[0]
            prompt_lines = [
                "Run an endpoint reliability sweep on these targets:",
                *[
                    f"- name={t.name}, url={t.url}, kind={t.kind}, expected_chain_id={t.expected_chain_id or 0}, sla_latency_ms={t.sla_latency_ms}"
                    for t in active_targets
                ],
                f"Start by calling probe_endpoint_health for {first_target.name} ({first_target.url}).",
            ]
            primary_res = coordinator.run(
                "\n".join(prompt_lines),
                timeout_seconds=240,
                approval_callback=operator_approval_gate,
            )

            # Reconcile any remaining targets deterministically so every target in the sweep has a verified SHA-256 probe
            probed_urls = {p.url for p in bundle["captured_probes"]}
            for target in active_targets:
                if target.url not in probed_urls:
                    probe = probe_single_endpoint(
                        name=target.name,
                        url=target.url,
                        kind=target.kind,
                        expected_chain_id=target.expected_chain_id or 0,
                        sla_latency_ms=target.sla_latency_ms,
                    )
                    self.store.save_probe(run_id, probe)
                    bundle["captured_probes"].append(probe)

            recorded_names = {v.target_name for v in bundle["captured_verdicts"]}
            for probe in bundle["captured_probes"]:
                if probe.name not in recorded_names:
                    action = (
                        "Keep active in primary routing pool"
                        if probe.severity == "OK"
                        else (
                            "Throttle weight and monitor p95 latency"
                            if probe.severity == "WARN"
                            else "Drain traffic and stage backup RPC failover"
                        )
                    )
                    verdict = IncidentVerdict(
                        target_name=probe.name,
                        severity=probe.severity,
                        summary=(
                            f"{probe.kind} status={probe.http_status} latency={probe.latency_ms}ms "
                            f"{probe.block_or_version or probe.error}".strip()
                        ),
                        recommended_action=action,
                        evidence_sha256=probe.evidence_sha256,
                    )
                    self.store.save_verdict(run_id, verdict)
                    bundle["captured_verdicts"].append(verdict)

            # Exercise approval-gated high-risk failover tool when a CRITICAL target is detected
            critical_probes: list[EndpointProbeResult] = [
                p for p in bundle["captured_probes"] if p.severity == "CRITICAL"
            ]
            healthy_probes: list[EndpointProbeResult] = [
                p for p in bundle["captured_probes"] if p.severity == "OK"
            ]
            failover_stats: dict[str, Any] = {}
            if (
                critical_probes
                and healthy_probes
                and not bundle["captured_failovers"]
            ):
                degraded = critical_probes[0]
                backup = healthy_probes[0]
                failover_agent = Agent(
                    runtime=runtime,
                    agent_id=self.agent_id,
                    name="failover_executor",
                    session_id=f"{session_id}-failover",
                    instructions=(
                        "Call stage_failover_plan once with the exact degraded_endpoint, "
                        "backup_endpoint, reason, and evidence_sha256 supplied by the operator."
                    ),
                    tools=[bundle["stage_failover_plan"]],
                    forced_tools=["stage_failover_plan"],
                )
                failover_res = failover_agent.run(
                    (
                        f"Stage failover for degraded_endpoint={degraded.name} ({degraded.url}) "
                        f"to backup_endpoint={backup.name} ({backup.url}) because {degraded.error or 'unreachable'} "
                        f"with evidence_sha256={degraded.evidence_sha256}."
                    ),
                    timeout_seconds=180,
                    approval_callback=operator_approval_gate,
                )
                failover_stats = dict(failover_res.stats)

            # Bounded OpenMinion subagent() independent remediation review
            auditor = subagent(
                coordinator,
                name="remediation_auditor",
                instructions=(
                    "You are an independent SRE auditor subagent. Review the endpoint sweep "
                    "telemetry in two crisp sentences: confirm whether SHA-256 evidence hashes "
                    "justify the failover posture and highlight any residual latency risk."
                ),
                timeout_seconds=150,
            )
            compact_digest = "; ".join(
                f"{p.name}: {p.severity} ({p.latency_ms}ms, sha256={p.evidence_sha256[:12]})"
                for p in bundle["captured_probes"]
            )
            auditor_res = auditor.run(
                f"Audit this sweep summary: {compact_digest}",
                timeout_seconds=150,
            )

            failover_plan: FailoverPlan | None = (
                bundle["captured_failovers"][0]
                if bundle["captured_failovers"]
                else None
            )
            combined_stats = {
                "coordinator": dict(primary_res.stats),
                "failover_turn": failover_stats,
                "auditor_subagent": dict(auditor_res.stats),
            }
            diagnostics = {
                "openminion_visible_tool_count": len(inventory),
                "sample_visible_tools": [item["name"] for item in inventory[:8]],
                "subagent_context": (
                    auditor.subagent_context.as_payload()
                    if auditor.subagent_context is not None
                    else {}
                ),
                "coordinator_run_id": primary_res.run_id,
                "coordinator_run_state": primary_res.run_state,
            }
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            receipt = SentinelRunReceipt(
                run_id=run_id,
                session_id=session_id,
                provider_label=self.provider_label,
                model_name=self.model_name,
                agent_text=primary_res.text,
                subagent_review=auditor_res.text,
                probes=list(bundle["captured_probes"]),
                verdicts=list(bundle["captured_verdicts"]),
                failover_plan=failover_plan,
                approval_events=approval_events,
                runtime_diagnostics=diagnostics,
                stats=combined_stats,
                elapsed_ms=elapsed_ms,
            )
            self.store.save_receipt(
                run_id=run_id,
                session_id=session_id,
                provider_label=self.provider_label,
                model_name=self.model_name,
                receipt_payload=receipt.model_dump(mode="json"),
            )
            return receipt
        except ProviderError as exc:
            raise RuntimeError(f"OpenMinion provider error [{exc.code}]: {exc.message}") from exc
        finally:
            runtime.close()

    def ask_followup(
        self,
        question: str,
        *,
        session_scope: str = "cortensor-mainnet-alpha-watch",
    ) -> dict[str, Any]:
        """Answer an operator follow-up question on the same persistent OpenMinion session_id."""
        session_id = stable_session_id(session_scope)
        bundle = build_sentinel_tools(
            self.store, run_id=f"followup-{uuid4().hex[:8]}", artifacts_dir=self.artifacts_dir
        )
        runtime = APIRuntime.from_config_path(self.config_path)
        try:
            agent = Agent(
                runtime=runtime,
                agent_id=self.agent_id,
                name="sentinel_followup",
                session_id=session_id,
                instructions=(
                    "Answer the operator's follow-up question concisely using "
                    "query_incident_history and the active session transcript."
                ),
                tools=[bundle["query_incident_history"]],
            )
            res = agent.run(question, timeout_seconds=150)
            return {
                "session_id": res.session_id,
                "answer": res.text,
                "stats": dict(res.stats),
            }
        finally:
            runtime.close()
