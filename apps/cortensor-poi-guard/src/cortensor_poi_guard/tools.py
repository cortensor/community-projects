"""Custom @openminion.tool decorated tools with explicit risk & permission scopes.

Exercises OpenMinion 0.1.26's action_policy classification:
  - READ_ONLY + idempotent=True -> auto-allowed without operator prompt
  - WRITE_SAFE + idempotent=True -> reversible local state write (confirms under default policy)
  - dangerous=True -> destructive/irreversible release promotion gate (explicit approval_callback)
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from openminion import MemoryBundle, tool

from .consensus import evaluate_consensus
from .cortensor_client import probe_cortensor_session_pool
from .schemas import ConsensusReport, NodeInferenceSample


@dataclass
class VerificationRunContext:
    """Per-run execution state shared cleanly across OpenMinion tool calls."""

    completions_url: str
    model: str
    session_ids: list[int]
    api_key: str = ""
    api_mode: str = "cortensor_completion"
    quorum_threshold: float = 0.75
    outlier_threshold: float = 0.60
    backup_session_id: int | None = 104
    memory_store: list[dict[str, Any]] = field(default_factory=list)
    samples: list[NodeInferenceSample] = field(default_factory=list)
    consensus: ConsensusReport | None = None
    last_prompt: str = ""
    memory_record_id: str | None = None
    promoted_releases: list[dict[str, Any]] = field(default_factory=list)
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    scenario_switcher: Callable[[str], None] | None = None

    def log_tool(
        self,
        tool_name: str,
        scope: str,
        arguments: dict[str, Any],
        summary: str,
    ) -> None:
        self.tool_trace.append(
            {
                "tool_name": tool_name,
                "scope": scope,
                "arguments": arguments,
                "summary": summary,
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            }
        )


def build_poi_tools(ctx: VerificationRunContext) -> list[Callable[..., Any]]:
    """Construct the four OpenMinion @tool functions bound to `ctx`."""

    @tool(
        name="probe_cortensor_sessions",
        description=(
            "Fan out a verification prompt across configured Cortensor miner sessions "
            "using OpenMinion's CortensorProvider and return raw responses plus telemetry."
        ),
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("cortensor", "inference", "probe"),
    )
    def probe_cortensor_sessions(
        prompt: str,
        release_id: str = "rel-default",
        scenario: str = "healthy_quorum",
    ) -> str:
        if ctx.scenario_switcher is not None and scenario:
            ctx.scenario_switcher(scenario)

        ctx.last_prompt = prompt
        samples = probe_cortensor_session_pool(
            prompt=prompt,
            session_ids=ctx.session_ids,
            base_url=ctx.completions_url,
            model=ctx.model,
            api_mode=ctx.api_mode,
            api_key=ctx.api_key,
            backup_session_id=ctx.backup_session_id,
        )
        ctx.samples = samples
        ok_count = sum(1 for s in samples if s.status == "ok")
        urn_count = sum(1 for s in samples if s.urn_present)
        failover_count = sum(1 for s in samples if s.failover_used)

        ctx.log_tool(
            "probe_cortensor_sessions",
            "READ_ONLY",
            {"release_id": release_id, "scenario": scenario, "sessions": ctx.session_ids},
            f"Probed {len(samples)} Cortensor sessions ({ok_count} ok, {urn_count} URN recoveries, {failover_count} failovers)",
        )
        payload = {
            "release_id": release_id,
            "scenario": scenario,
            "probed_sessions": [s.session_id for s in samples],
            "successful_count": ok_count,
            "urn_recoveries": urn_count,
            "failover_events": failover_count,
            "samples": [
                {
                    "session_id": s.session_id,
                    "miner_id": s.miner_id,
                    "status": s.status,
                    "latency_ms": s.latency_ms,
                    "urn_present": s.urn_present,
                    "failover_used": s.failover_used,
                }
                for s in samples
            ],
        }
        return json.dumps(payload)

    @tool(
        name="score_consensus_quorum",
        description=(
            "Compute Proof-of-Inference (PoI) pairwise semantic consensus score, "
            "detect Byzantine/drifting outlier miners, and summarize latency & cost telemetry."
        ),
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("cortensor", "consensus", "telemetry"),
    )
    def score_consensus_quorum(release_id: str = "rel-default") -> str:
        report = evaluate_consensus(
            prompt=ctx.last_prompt or release_id,
            samples=ctx.samples,
            quorum_threshold=ctx.quorum_threshold,
            outlier_threshold=ctx.outlier_threshold,
        )
        ctx.consensus = report
        ctx.log_tool(
            "score_consensus_quorum",
            "READ_ONLY",
            {"release_id": release_id, "quorum_threshold": ctx.quorum_threshold},
            (
                f"PoI consensus={report.consensus_score:.4f} "
                f"(quorum_passed={report.quorum_passed}, outliers={report.outlier_miners}, "
                f"P95={report.telemetry.latency_p95_ms}ms)"
            ),
        )
        # Keep the LLM-facing tool response compact (< 900 chars) so OpenMinion's
        # BrainRunner `TOOL_MESSAGE_STRING_LIMIT = 1200` never truncates the JSON,
        # while the full `ConsensusReport` (with full samples & matrix) stays on `ctx.consensus`.
        compact = {
            "release_id": release_id,
            "prompt_digest": report.prompt_digest,
            "consensus_score": report.consensus_score,
            "min_pair_score": report.min_pair_score,
            "quorum_threshold": report.quorum_threshold,
            "quorum_passed": report.quorum_passed,
            "canonical_miner_id": report.canonical_miner_id,
            "outlier_miners": report.outlier_miners,
            "node_scores": report.node_scores,
            "telemetry": report.telemetry.model_dump(mode="json"),
        }
        return json.dumps(compact)

    @tool(
        name="record_verification_memory",
        description=(
            "Persist a structured Proof-of-Inference verification audit record into "
            "portable OpenMinion MemoryBundle history for longitudinal release tracking."
        ),
        min_scope="WRITE_SAFE",
        idempotent=True,
        tags=("memory", "audit"),
    )
    def record_verification_memory(
        release_id: str,
        decision: str,
        consensus_score: float,
        summary: str,
    ) -> str:
        record_id = f"mem-poi-{uuid.uuid4().hex[:10]}"
        entry = {
            "id": record_id,
            "kind": "poi_release_audit",
            "release_id": release_id,
            "decision": decision,
            "consensus_score": round(float(consensus_score), 4),
            "summary": summary,
            "outlier_miners": (
                list(ctx.consensus.outlier_miners) if ctx.consensus else []
            ),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        }
        ctx.memory_store.append(entry)
        ctx.memory_record_id = record_id

        # Materialize an authentic OpenMinion MemoryBundle snapshot for portability
        bundle = MemoryBundle(
            items=list(ctx.memory_store),
            metadata={
                "source": "cortensor-poi-guard",
                "latest_release_id": release_id,
                "record_count": len(ctx.memory_store),
            },
        )
        ctx.log_tool(
            "record_verification_memory",
            "WRITE_SAFE",
            {"release_id": release_id, "decision": decision},
            f"Recorded audit {record_id} into OpenMinion MemoryBundle ({len(ctx.memory_store)} items)",
        )
        return json.dumps(
            {
                "ok": True,
                "memory_record_id": record_id,
                "bundle_version": bundle.version,
                "total_records": len(ctx.memory_store),
            }
        )

    @tool(
        name="promote_release_gate",
        description=(
            "Irreversibly promote a release artifact past the production verification gate. "
            "Marked dangerous=True to require OpenMinion action_policy approval_callback."
        ),
        dangerous=True,
        idempotent=False,
        tags=("release", "gate", "dangerous"),
    )
    def promote_release_gate(
        release_id: str,
        consensus_score: float,
        quorum_passed: bool,
    ) -> str:
        if not quorum_passed:
            ctx.log_tool(
                "promote_release_gate",
                "DANGEROUS",
                {"release_id": release_id, "consensus_score": consensus_score},
                f"Refused promotion for {release_id}: PoI quorum not met ({consensus_score:.4f})",
            )
            return json.dumps(
                {
                    "ok": False,
                    "promoted": False,
                    "release_id": release_id,
                    "reason": "PoI consensus quorum did not pass.",
                }
            )
        promo = {
            "release_id": release_id,
            "consensus_score": round(float(consensus_score), 4),
            "promoted_at_utc": datetime.now(timezone.utc).isoformat(),
            "gate_token": f"poi-gate-{uuid.uuid4().hex[:10]}",
        }
        ctx.promoted_releases.append(promo)
        ctx.log_tool(
            "promote_release_gate",
            "DANGEROUS",
            {"release_id": release_id, "consensus_score": consensus_score},
            f"Promoted {release_id} after operator approval (token={promo['gate_token']})",
        )
        return json.dumps({"ok": True, "promoted": True, **promo})

    return [
        probe_cortensor_sessions,
        score_consensus_quorum,
        record_verification_memory,
        promote_release_gate,
    ]
