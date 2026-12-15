"""OpenMinion APIRuntime workbench, streamed approvals, delegation, and MemoryBundle."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from openminion import Agent, APIRuntime, Handoff, MemoryBundle, subagent
from openminion.modules.controlplane.constants import (
    CALLER_HANDLES_DELIVERY_METADATA_KEY,
)
from openminion.modules.llm.orchestration import (
    LLMCatalogConfig,
    ProviderProfile,
    provider_capability_matrix,
)

from cortensor_bridge.ledger import CutoverLedger


def default_plugin_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "plugins" / "cortensor_bridge"


def default_skill_path() -> Path:
    return (
        Path(__file__).resolve().parents[2]
        / "skills"
        / "cortensor-cutover-runbook"
        / "SKILL.md"
    )


@contextmanager
def scoped_plugin_paths(plugin_dir: str | Path | None) -> Iterator[None]:
    resolved = str(Path(plugin_dir or default_plugin_dir()).resolve())
    previous = os.environ.get("OPENMINION_PLUGIN_PATHS")
    if previous:
        existing = [item for item in previous.split(os.pathsep) if item.strip()]
        if resolved not in existing:
            os.environ["OPENMINION_PLUGIN_PATHS"] = os.pathsep.join([resolved, *existing])
    else:
        os.environ["OPENMINION_PLUGIN_PATHS"] = resolved
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("OPENMINION_PLUGIN_PATHS", None)
        else:
            os.environ["OPENMINION_PLUGIN_PATHS"] = previous


def build_bridge_runtime(
    config_path: str | Path,
    *,
    home_root: str | Path | None = None,
    data_root: str | Path | None = None,
    plugin_dir: str | Path | None = None,
) -> APIRuntime:
    resolved_cfg = Path(config_path).resolve()
    resolved_home = Path(home_root).resolve() if home_root else resolved_cfg.parent
    resolved_data = Path(data_root).resolve() if data_root else (resolved_home / ".openminion")
    with scoped_plugin_paths(plugin_dir):
        return APIRuntime.from_config_path(
            str(resolved_cfg),
            home_root=resolved_home,
            data_root=resolved_data,
        )


def collect_diagnostics(
    runtime: APIRuntime,
    *,
    agent_id: str = "default",
) -> dict[str, Any]:
    inventory = runtime.tool_inventory_report(readiness=True)
    plugin_tools = []
    for item in inventory:
        name = str(item.get("name", ""))
        if not name.startswith("plugin.cortensor_bridge."):
            continue
        spec = runtime.tools.get(name)
        plugin_tools.append(
            {
                "name": name,
                "scope": getattr(spec, "min_scope", None),
                "dangerous": getattr(spec, "dangerous", False),
                "policy_allowed": item.get("policy_allowed"),
                "dependency_readiness": item.get("dependency_readiness"),
            }
        )
    posture = runtime.runtime_posture(agent_id=agent_id)
    capability = runtime.capability_report(agent_id=agent_id)
    self_model = runtime.runtime_self_model(agent_id=agent_id)

    sample_catalog = LLMCatalogConfig(
        profiles=[
            ProviderProfile(
                id="cortensor-portal",
                provider="openai",
                model="oss-20b",
                capabilities={"supports_json": True, "supports_tools": True, "supports_streaming": True},
            ),
            ProviderProfile(
                id="cortensor-router",
                provider="cortensor",
                model="gpt-oss-20b",
                capabilities={"supports_json": True, "supports_tools": True, "supports_streaming": False},
            ),
        ]
    )
    matrix_rows = [row.as_dict() for row in provider_capability_matrix(sample_catalog)]
    return {
        "plugin_manifest_ids": runtime.plugins.manifest_ids(),
        "plugin_tools": plugin_tools,
        "posture_keys": sorted(posture.keys()),
        "capability_report": capability,
        "self_model_summary": {
            "keys": sorted(self_model.keys()),
            "agent_id": agent_id,
        },
        "provider_capability_matrix": matrix_rows,
    }


@dataclass(frozen=True)
class SubmittedCutoverOutcome:
    request_id: str
    session_id: str
    trace_id: str
    result_id: str
    final_text: str
    errors: list[dict[str, str]]
    stats: dict[str, Any]
    chunks: list[dict[str, Any]]
    approval_events: list[dict[str, Any]]
    cancelled: bool


def submit_cutover_turn(
    runtime: APIRuntime,
    ledger: CutoverLedger | None,
    *,
    message: str,
    session_id: str,
    request_id: str | None = None,
    idempotency_key: str | None = None,
    approval_decision: str = "allow_once",
    cancel_on_approval: bool = False,
    allowed_tools: list[str] | None = None,
    forced_tools: list[str] | None = None,
    timeout_seconds: float = 120.0,
) -> SubmittedCutoverOutcome:
    req_id = request_id or f"req-{uuid4().hex[:12]}"
    payload: dict[str, Any] = {
        "message": message,
        "session_id": session_id,
        "timeout_seconds": timeout_seconds,
        "deliver": False,
        "inbound_metadata": {CALLER_HANDLES_DELIVERY_METADATA_KEY: "true"},
    }
    if idempotency_key:
        payload["idempotency_key"] = idempotency_key
    if allowed_tools is not None:
        payload["allowed_tools"] = list(allowed_tools)
    if forced_tools is not None:
        payload["forced_tools"] = list(forced_tools)

    handle = runtime.submit_turn(payload=payload)
    recorded_chunks: list[dict[str, Any]] = []
    approval_events: list[dict[str, Any]] = []
    did_cancel = False

    for chunk in handle.stream(timeout_s=timeout_seconds):
        recorded_chunks.append(
            {
                "sequence": chunk.sequence,
                "kind": chunk.kind,
                "event_id": chunk.event_id,
                "data": dict(chunk.data),
            }
        )
        if chunk.kind == "approval" and chunk.data.get("phase") == "requested":
            approval_id = str(chunk.data.get("approval_id") or "")
            approval_events.append(dict(chunk.data))
            if cancel_on_approval:
                did_cancel = handle.cancel()
            elif approval_id:
                handle.resolve_approval(
                    approval_id=approval_id,
                    decision=approval_decision,
                )

    response = handle.result(timeout_s=timeout_seconds)
    errors_payload = [
        {"code": str(err.code), "message": str(err.message)} for err in response.errors
    ]
    stats_payload = (
        response.stats.as_payload()
        if hasattr(response.stats, "as_payload")
        else (dict(response.stats) if isinstance(response.stats, dict) else {})
    )
    result_id = str(response.metadata.get("result_id") or response.metadata.get("run_id") or "")
    status = "cancelled" if did_cancel else ("failed" if errors_payload else "completed")

    if ledger is not None:
        ledger.record_turn(
            request_id=req_id,
            session_id=session_id,
            trace_id=handle.trace_id,
            result_id=result_id,
            idempotency_key=idempotency_key,
            status=status,
            approval_decision="cancelled" if did_cancel else (approval_decision if approval_events else None),
            chunk_count=len(recorded_chunks),
            metadata={"errors": errors_payload, "tool_calls": len(response.tool_calls_summary)},
        )

    return SubmittedCutoverOutcome(
        request_id=req_id,
        session_id=session_id,
        trace_id=handle.trace_id,
        result_id=result_id,
        final_text=response.final_text,
        errors=errors_payload,
        stats=stats_payload,
        chunks=recorded_chunks,
        approval_events=approval_events,
        cancelled=did_cancel,
    )


def run_delegated_review(
    config_path: str | Path,
    *,
    target_url: str,
    audit_config_path: str | Path,
    plugin_dir: str | Path | None = None,
    home_root: str | Path | None = None,
    data_root: str | Path | None = None,
    timeout_seconds: int = 90,
    memory_bundle_path: str | Path | None = None,
    session_id: str | None = None,
) -> dict[str, Any]:
    runtime = build_bridge_runtime(
        config_path,
        home_root=home_root,
        data_root=data_root,
        plugin_dir=plugin_dir,
    )
    try:
        coordinator = Agent(
            runtime=runtime,
            name="cutover_coordinator",
            session_id=session_id,
            instructions=(
                "Coordinate Cortensor cutover readiness. Delegate endpoint and posture checks "
                "to the diagnostics specialist handoff, then summarize the result."
            ),
        )
        specialist = subagent(
            coordinator,
            name="diagnostics_specialist",
            instructions=(
                "Run plugin.cortensor_bridge.probe_endpoint and plugin.cortensor_bridge.audit_posture "
                "using the provided parameters and return a concise readiness verdict."
            ),
            tools=[
                "plugin.cortensor_bridge.probe_endpoint",
                "plugin.cortensor_bridge.audit_posture",
            ],
            timeout_seconds=timeout_seconds,
        )
        coordinator.handoffs.append(
            Handoff(
                target=specialist,
                name="transfer_to_diagnostics_specialist",
                description="Delegate read-only Cortensor endpoint probe and config posture audit.",
            )
        )
        # Rebuild handoff tool family on coordinator explicitly after appending handoff
        from openminion.api.handoff import build_delegate_tool

        coordinator.handoff_tool_names = [build_delegate_tool(coordinator.handoffs[0]).name]

        prompt = (
            f"Run a readiness review for target_url={target_url} and "
            f"config_path={Path(audit_config_path).resolve()}."
        )
        sub_result = specialist.run(prompt, timeout_seconds=timeout_seconds)

        bundle = MemoryBundle(
            items=[
                {
                    "kind": "cortensor_cutover_review",
                    "session_id": coordinator.session_id,
                    "target_url": target_url,
                    "audit_config_path": str(audit_config_path),
                    "specialist_summary": sub_result.text[:400],
                }
            ],
            metadata={
                "coordinator_session_id": coordinator.session_id,
                "specialist_agent_id": specialist.subagent_context.child_agent_id
                if specialist.subagent_context
                else "diagnostics_specialist",
            },
        )
        bundle_json = bundle.to_json()
        if memory_bundle_path is not None:
            bp = Path(memory_bundle_path)
            bp.parent.mkdir(parents=True, exist_ok=True)
            bp.write_text(bundle_json + "\n", encoding="utf-8")

        return {
            "coordinator_session_id": coordinator.session_id,
            "subagent_context": (
                specialist.subagent_context.as_payload()
                if specialist.subagent_context is not None
                else None
            ),
            "specialist_run_id": sub_result.run_id,
            "specialist_run_state": sub_result.run_state,
            "specialist_text": sub_result.text,
            "memory_bundle": json.loads(bundle_json),
        }
    finally:
        runtime.close()
