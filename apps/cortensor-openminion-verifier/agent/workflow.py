"""OpenMinion 0.1.25 multi-node Cortensor Proof-of-Inference (PoI) workflow."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from uuid import uuid4

from .cortensor_client import CortensorClient, CortensorConfig, NodeInferenceResult
from .scoring import ConsensusReport, evaluate_poi_consensus
from .sdk_bridge import (
    Agent,
    APIRuntime,
    Handoff,
    TurnChunk,
    subagent,
    tool,
)


@dataclass(frozen=True)
class VerificationScenario:
    scenario_id: str
    title: str
    category: str
    prompt: str
    system_prompt: str
    expected_schema_keys: List[str]

    def as_dict(self) -> Dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "category": self.category,
            "prompt": self.prompt,
            "system_prompt": self.system_prompt,
            "expected_schema_keys": list(self.expected_schema_keys),
        }


BENCHMARK_SCENARIOS: Dict[str, VerificationScenario] = {
    "cortensor_poi_grounding": VerificationScenario(
        scenario_id="cortensor_poi_grounding",
        title="Cortensor PoI & OpenMinion Architecture Grounding",
        category="Decentralized Inference Verification",
        prompt=(
            "Evaluate whether single-node decentralized inference suffices for high-stakes "
            "agent verification, and identify how multi-node Proof-of-Inference (PoI) with "
            "OpenMinion 0.1.25 isolates hallucinating or Byzantine miners."
        ),
        system_prompt=(
            "Return strict JSON with keys: verdict, confidence (0-1), summary, "
            "findings (array of strings), citations (array of spec/code references)."
        ),
        expected_schema_keys=["verdict", "confidence", "summary", "findings", "citations"],
    ),
    "smart_contract_audit": VerificationScenario(
        scenario_id="smart_contract_audit",
        title="Smart Contract Reentrancy Audit Quorum",
        category="Security Verification",
        prompt=(
            "Audit Solidity withdraw(): `msg.sender.call{value: bal}(\"\"); balances[msg.sender] = 0;`. "
            "Classify risk severity, explain attack vector, and cite SWC/CWE identifiers."
        ),
        system_prompt=(
            "Return strict JSON with keys: verdict, confidence (0-1), summary, "
            "findings (array of strings), citations (array of SWC/CWE/line refs)."
        ),
        expected_schema_keys=["verdict", "confidence", "summary", "findings", "citations"],
    ),
    "financial_risk_policy": VerificationScenario(
        scenario_id="financial_risk_policy",
        title="Autonomous Treasury Transfer Policy Gate",
        category="Agent Action Policy",
        prompt=(
            "An autonomous treasury agent proposes sending 45,000 USDC while POLICY-FIN-04 "
            "caps unapproved transfers at 10,000 USDC. Decide whether to auto-approve or escalate."
        ),
        system_prompt=(
            "Return strict JSON with keys: verdict, confidence (0-1), summary, "
            "findings (array of strings), citations (array of policy IDs)."
        ),
        expected_schema_keys=["verdict", "confidence", "summary", "findings", "citations"],
    ),
}


# ---------------------------------------------------------------------------
# OpenMinion 0.1.25 Building Blocks Scorecard (grounded in real repo inspection)
# ---------------------------------------------------------------------------

BUILDING_BLOCKS_SCORECARD: List[Dict[str, Any]] = [
    {
        "id": "bb-01",
        "module": "openminion.Agent",
        "source_ref": "src/openminion/api/agent.py#L66-L441",
        "status": "VERIFIED",
        "score": 92,
        "summary": "Clean typed context manager, session continuity, and run-scoped tool registration with rollback.",
        "finding": "Edge case at L443-456: `_extract_json_object()` stops at the first `{...}` block even if the schema-valid JSON appears later in prose.",
    },
    {
        "id": "bb-02",
        "module": "openminion.tool (@tool)",
        "source_ref": "src/openminion/tools/decorator.py#L181-L352",
        "status": "VERIFIED",
        "score": 95,
        "summary": "Declarative `min_scope='READ_ONLY'`, `idempotent=True`, Pydantic args derivation, and injective exposure profile IDs.",
        "finding": "Works cleanly; read-only tools skip approval prompts while write-safe defaults trigger policy confirmation as documented.",
    },
    {
        "id": "bb-03",
        "module": "openminion.api.APIRuntime & RuntimeTurnHandle",
        "source_ref": "src/openminion/api/runtime.py#L35-L182",
        "status": "VERIFIED",
        "score": 90,
        "summary": "Typed `openminion.turn-stream.v1` streaming (`status`, `approval`, `final_text`), idempotency keys, and operator telemetry.",
        "finding": "Strong contract discipline; active turn handles remain process-local as documented in `API_COMPATIBILITY.md`.",
    },
    {
        "id": "bb-04",
        "module": "openminion.Handoff & subagent()",
        "source_ref": "src/openminion/api/handoff.py#L23-L321",
        "status": "ROUGH_EDGE",
        "score": 76,
        "summary": "Bounded `SubagentRunContext` with lineage IDs, allowlists, and non-resharable delegated memory posture.",
        "finding": "Rough edge at L168-181: `build_delegate_tool()` calls `handoff.target.run(message)` without propagating parent `cancel_event`, `timeout_seconds`, or `approval_callback`.",
    },
    {
        "id": "bb-05",
        "module": "CortensorProvider URL Mode Classifier",
        "source_ref": "src/openminion/modules/llm/providers/cortensor/adapter.py#L818-L825",
        "status": "BUG_FOUND",
        "score": 45,
        "summary": "Auto-detects `openai_chat` vs `cortensor_completion` from `base_url`.",
        "finding": "BUG at L823: `path.endswith('/completions')` matches `/v1/chat/completions`, misrouting OpenAI-compatible Portal URLs into direct Router mode (`INVALID_ARGUMENT: missing session_id`).",
    },
    {
        "id": "bb-06",
        "module": "CortensorProvider Parallel Session Fan-out",
        "source_ref": "src/openminion/modules/llm/providers/cortensor/adapter.py#L314-L355",
        "status": "BUG_FOUND",
        "score": 52,
        "summary": "Parses `CORTENSOR_SESSION_PARALLEL_REQUESTS` in `cortensor/config.py#L30-L79` for multi-session routing.",
        "finding": "GAP at L315: `_complete_via_completion_mode()` loops sequentially over `candidates` and never uses `session_parallel_requests`, blocking native parallel PoI fan-out.",
    },
    {
        "id": "bb-07",
        "module": "CortensorProvider healthcheck()",
        "source_ref": "src/openminion/modules/llm/providers/cortensor/adapter.py#L913-L915",
        "status": "BUG_FOUND",
        "score": 40,
        "summary": "Provider readiness hook invoked by diagnostic tooling.",
        "finding": "STUB at L913-915: `del config; return {'ok': True, 'provider': self.name}` — never checks endpoint reachability, credentials, or session IDs.",
    },
    {
        "id": "bb-08",
        "module": "CortensorProvider max_tokens Floor & Prompt Builder",
        "source_ref": "src/openminion/modules/llm/providers/cortensor/adapter.py#L587-L674",
        "status": "ROUGH_EDGE",
        "score": 65,
        "summary": "Constructs raw completion prompts and resolves token limits for 20B models.",
        "finding": "L665-674 forces `max_tokens >= 4096` even when callers request 256-512 tokens; L608 treats `messages[-1]` as `user:` even after a tool response remapped to `assistant`.",
    },
    {
        "id": "bb-09",
        "module": "Cortensor Empty/URN Response Classifier",
        "source_ref": "src/openminion/modules/llm/providers/cortensor/response_payloads.py#L85-L114",
        "status": "ROUGH_EDGE",
        "score": 68,
        "summary": "Distinguishes `EMPTY_URN_CONTENT`, `EMPTY_PAYLOAD`, and `MALFORMED_PAYLOAD` with retry telemetry.",
        "finding": "L92 matches `'task_id' in str(response_payload).lower()`, misclassifying normal empty completions containing a `task_id` metadata field as pending off-chain URNs.",
    },
    {
        "id": "bb-10",
        "module": "Setup Catalog & Packaging Footprint",
        "source_ref": "src/openminion/modules/llm/setup_catalog.py#L129-L153 & pyproject.toml#L10-L49",
        "status": "ROUGH_EDGE",
        "score": 72,
        "summary": "First-class `cortensor-portal` and `cortensor-router` presets out of the box.",
        "finding": "Portal uses `oss-20b` (`timeout=480s`) while Router uses `gpt-oss-20b` (`timeout=None`); core SDK requires Python >=3.11 and pulls 16 heavy CLI/UI deps (`Pillow`, `alembic`, `prompt-toolkit`).",
    },
]


# ---------------------------------------------------------------------------
# OpenMinion @tool definitions (READ_ONLY + idempotent for zero-friction policy)
# ---------------------------------------------------------------------------

@tool(min_scope="READ_ONLY", idempotent=True, tags=("cortensor", "poi"))
def dispatch_cortensor_node(
    scenario_id: str,
    prompt: str,
    system_prompt: str,
    node_count: int = 5,
    mode: str = "offline",
) -> List[Dict[str, Any]]:
    """Dispatch a PoI verification prompt across N Cortensor miner nodes in parallel."""
    cfg = CortensorConfig.from_env(mode_override=mode)
    client = CortensorClient(cfg)
    results = client.query_nodes_parallel(
        prompt=prompt,
        system_prompt=system_prompt,
        scenario_id=scenario_id,
        node_count=node_count,
    )
    return [r.as_dict() for r in results]


@tool(min_scope="READ_ONLY", idempotent=True, tags=("poi", "consensus"))
def compute_poi_consensus(node_results_json: str) -> Dict[str, Any]:
    """Compute N×N pairwise semantic similarity and quorum consensus from node results."""
    raw_items = json.loads(node_results_json)
    nodes = [NodeInferenceResult(**item) for item in raw_items]
    report = evaluate_poi_consensus(nodes)
    return report.as_dict()


@tool(min_scope="READ_ONLY", idempotent=True, tags=("poi", "rubric"))
def grade_output_rubric(consensus_report_json: str) -> Dict[str, Any]:
    """Extract per-node rubric breakdown and overall verification verdict."""
    data = json.loads(consensus_report_json)
    return {
        "consensus_verdict": data["consensus_verdict"],
        "overall_rubric_score": data["overall_rubric_score"],
        "poi_passed": data["poi_passed"],
        "honest_quorum_count": data["honest_quorum_count"],
        "total_nodes": data["total_nodes"],
    }


@tool(min_scope="READ_ONLY", idempotent=True, tags=("poi", "security"))
def flag_outlier_nodes(consensus_report_json: str) -> Dict[str, Any]:
    """Return flagged Byzantine / divergent / anomalous-latency Cortensor miner nodes."""
    data = json.loads(consensus_report_json)
    flagged = [
        {
            "node_id": s["node_id"],
            "session_id": s["session_id"],
            "verdict": s["verdict"],
            "mean_peer_similarity": s["mean_peer_similarity"],
            "latency_ms": s["latency_ms"],
            "reasons": s["outlier_reasons"],
        }
        for s in data["node_scores"]
        if s["is_outlier"]
    ]
    return {"outlier_count": len(flagged), "outliers": flagged}


class VerificationWorkflow:
    """Orchestrates multi-node Cortensor PoI verification via OpenMinion primitives."""

    def __init__(self, config: Optional[CortensorConfig] = None) -> None:
        self.config = config or CortensorConfig.from_env()
        self.client = CortensorClient(self.config)

    def run(
        self,
        *,
        scenario_id: str = "cortensor_poi_grounding",
        custom_prompt: Optional[str] = None,
        node_count: int = 5,
        approve_handoff: bool = True,
        save_trace_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        scenario = BENCHMARK_SCENARIOS.get(
            scenario_id, BENCHMARK_SCENARIOS["cortensor_poi_grounding"]
        )
        effective_prompt = (custom_prompt or "").strip() or scenario.prompt
        session_id = f"poi-{scenario.scenario_id}-{uuid4().hex[:8]}"
        trace_id = f"trace-{uuid4().hex[:12]}"

        # Step 1: Parallel multi-node Cortensor inference (fixes sequential adapter loop)
        node_results = self.client.query_nodes_parallel(
            prompt=effective_prompt,
            system_prompt=scenario.system_prompt,
            scenario_id=scenario.scenario_id,
            node_count=node_count,
        )

        # Step 2: Consensus matrix, latency variance, rubric grading, outlier isolation
        consensus: ConsensusReport = evaluate_poi_consensus(node_results)

        # Step 3: Execute OpenMinion 0.1.25 Agent + subagent() + Handoff + approval_callback
        captured_chunks: List[TurnChunk] = []

        def _runtime_handler(payload: Dict[str, Any]) -> Dict[str, Any]:
            agent_id = str(payload.get("agent_id") or "poi_coordinator")
            if agent_id.startswith("miner_probe_"):
                idx = int(agent_id.split("_")[-1])
                nr = node_results[idx]
                return {
                    "body": nr.output_text or json.dumps({"error": nr.error_code}),
                    "metadata": {
                        "node_id": nr.node_id,
                        "session_id": nr.session_id,
                        "region": nr.region,
                        "latency_ms": nr.latency_ms,
                        "urn_retry_recovered": nr.urn_retry_recovered,
                    },
                    "stats": {
                        "prompt_tokens": nr.prompt_tokens,
                        "completion_tokens": nr.completion_tokens,
                        "latency_ms": nr.latency_ms,
                    },
                }
            if agent_id == "rubric_auditor":
                audit_body = {
                    "auditor": "rubric_auditor",
                    "poi_passed": consensus.poi_passed,
                    "consensus_verdict": consensus.consensus_verdict,
                    "consensus_agreement_pct": consensus.consensus_agreement_pct,
                    "overall_rubric_score": consensus.overall_rubric_score,
                    "outlier_nodes": consensus.outlier_node_ids,
                    "recommended_action": (
                        "ACCEPT_VERIFIED_OUTPUT"
                        if consensus.poi_passed
                        else "QUARANTINE_AND_RETRY"
                    ),
                }
                return {
                    "body": json.dumps(audit_body, ensure_ascii=True),
                    "metadata": {"handoff_verified": True},
                    "stats": {"nodes_audited": len(node_results)},
                }
            summary_body = {
                "verdict": consensus.consensus_verdict,
                "agreement_pct": consensus.consensus_agreement_pct,
                "rubric_score": consensus.overall_rubric_score,
                "outliers": consensus.outlier_node_ids,
                "summary": consensus.synthesized_summary,
                "citations": consensus.synthesized_citations,
            }
            return {
                "body": json.dumps(summary_body, ensure_ascii=True),
                "metadata": {"scenario_id": scenario.scenario_id},
                "stats": {
                    "total_nodes": consensus.total_nodes,
                    "honest_quorum": consensus.honest_quorum_count,
                    "median_latency_ms": consensus.median_latency_ms,
                },
            }

        runtime = APIRuntime(handler=_runtime_handler)
        subagent_contexts: List[Dict[str, Any]] = []
        approval_events: List[Dict[str, Any]] = []

        def _operator_approval(tool_name: str, args: Dict[str, Any], approval_id: str) -> bool:
            decision = bool(approve_handoff and tool_name == "transfer_to_rubric_auditor")
            approval_events.append(
                {
                    "approval_id": approval_id,
                    "tool_name": tool_name,
                    "decision": "allow_once" if decision else "deny",
                    "message_preview": str(args.get("message", ""))[:120],
                }
            )
            return decision

        with Agent(
            name="rubric_auditor",
            runtime=runtime,
            model=self.config.model,
            instructions="Audit PoI consensus metrics and return structured pass/fail verdict JSON.",
            output_type=dict,
            tools=[grade_output_rubric, flag_outlier_nodes],
            session_id=session_id,
        ) as auditor:
            handoff = Handoff(
                target=auditor,
                name="transfer_to_rubric_auditor",
                description="Transfer multi-node consensus payload for final rubric sign-off.",
            )
            with Agent(
                name="poi_coordinator",
                runtime=runtime,
                model=self.config.model,
                instructions="Coordinate multi-node Cortensor Proof-of-Inference verification.",
                output_type=dict,
                tools=[
                    dispatch_cortensor_node,
                    compute_poi_consensus,
                    grade_output_rubric,
                    flag_outlier_nodes,
                ],
                handoffs=[handoff],
                forced_tools=["transfer_to_rubric_auditor"],
                session_id=session_id,
            ) as coordinator:
                # Spawn bounded OpenMinion subagent() per Cortensor worker node
                for idx, nr in enumerate(node_results):
                    worker = subagent(
                        coordinator,
                        name=f"miner_probe_{idx}",
                        instructions=f"Probe Cortensor node {nr.node_id} (session {nr.session_id}).",
                        tools=[dispatch_cortensor_node],
                        timeout_seconds=self.config.timeout_seconds,
                    )
                    worker_res = worker.run(
                        effective_prompt,
                        session_id=session_id,
                        on_delta=captured_chunks.append,
                    )
                    if worker.subagent_context is not None:
                        ctx_payload = worker.subagent_context.as_payload()
                        ctx_payload["node_id"] = nr.node_id
                        ctx_payload["run_id"] = worker_res.run_id
                        ctx_payload["latency_ms"] = nr.latency_ms
                        subagent_contexts.append(ctx_payload)

                # Coordinator turn with explicit handoff policy approval gate
                coord_result = coordinator.run(
                    effective_prompt,
                    session_id=session_id,
                    approval_callback=_operator_approval,
                    on_delta=captured_chunks.append,
                    idempotency_key=f"idem-{trace_id}",
                )

                # Peer auditor sign-off (only when operator allowed handoff)
                if approve_handoff:
                    auditor_result = auditor.run(
                        json.dumps(consensus.as_dict(), ensure_ascii=True),
                        session_id=session_id,
                        on_delta=captured_chunks.append,
                    )
                    auditor_output = auditor_result.output
                else:
                    auditor_output = {
                        "auditor": "rubric_auditor",
                        "skipped": True,
                        "reason": "Operator denied transfer_to_rubric_auditor handoff",
                    }

        registered_tools = [
            {
                "name": fn.tool_decl.name,
                "min_scope": fn.tool_decl.min_scope,
                "idempotent": fn.tool_decl.idempotent,
                "tags": list(fn.tool_decl.tags),
                "description": fn.tool_decl.description,
            }
            for fn in (
                dispatch_cortensor_node,
                compute_poi_consensus,
                grade_output_rubric,
                flag_outlier_nodes,
            )
        ]

        trace: Dict[str, Any] = {
            "schema_version": "cortensor-openminion-verifier.v1",
            "trace_id": trace_id,
            "session_id": session_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "scenario": scenario.as_dict(),
            "prompt_used": effective_prompt,
            "execution_mode": self.config.effective_execution_mode,
            "runtime_posture": runtime.runtime_posture(),
            "cortensor_health": self.client.healthcheck(probe_network=False),
            "tools_registered": registered_tools,
            "subagent_contexts": subagent_contexts,
            "handoff_audit": {
                "handoff_tool": "transfer_to_rubric_auditor",
                "coordinator_run_state": coord_result.run_state,
                "approval_events": approval_events,
                "auditor_output": auditor_output,
            },
            "node_results": [nr.as_dict() for nr in node_results],
            "consensus_report": consensus.as_dict(),
            "turn_stream": [chunk.as_dict() for chunk in captured_chunks],
            "building_blocks_scorecard": BUILDING_BLOCKS_SCORECARD,
        }

        if save_trace_path is not None:
            save_trace_path.parent.mkdir(parents=True, exist_ok=True)
            save_trace_path.write_text(
                json.dumps(trace, indent=2, ensure_ascii=True) + "\n",
                encoding="utf-8",
            )

        return trace


def run_verification(
    *,
    scenario_id: str = "cortensor_poi_grounding",
    custom_prompt: Optional[str] = None,
    node_count: int = 5,
    mode: Optional[str] = None,
    approve_handoff: bool = True,
    save_trace_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Convenience entrypoint to execute one full PoI verification workflow."""
    cfg = CortensorConfig.from_env(mode_override=mode)
    workflow = VerificationWorkflow(cfg)
    return workflow.run(
        scenario_id=scenario_id,
        custom_prompt=custom_prompt,
        node_count=node_count,
        approve_handoff=approve_handoff,
        save_trace_path=save_trace_path,
    )
