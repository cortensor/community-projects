"""Native OpenMinion 0.1.25 Python SDK bridge with graceful Python 3.10 fallback."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from src.cortensor_router import simulate_cortensor_session
from src.openminion_trace import audit_openminion_trace, get_trace_preset

try:
    import openminion  # type: ignore[import-not-found]
    from openminion import Agent, AgentOutputValidationError, tool  # type: ignore[attr-defined]

    SDK_AVAILABLE = True
    SDK_VERSION = str(getattr(openminion, "__version__", "0.1.25"))
    SDK_IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - exercised on Python 3.10 LTS
    openminion = None  # type: ignore[assignment]
    Agent = None  # type: ignore[assignment,misc]
    AgentOutputValidationError = None  # type: ignore[assignment,misc]
    tool = None  # type: ignore[assignment]
    SDK_AVAILABLE = False
    SDK_VERSION = None
    SDK_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


def _decorator(**kwargs: Any):
    if tool is not None:
        return tool(**kwargs)

    def _passthrough(fn: Any) -> Any:
        fn._fallback_tool_meta = kwargs
        return fn

    return _passthrough


@_decorator(
    name="audit_openminion_trace",
    description="Inspect an OpenMinion session trace for path traversal, shell injection, loop repetition, budget cap, and Cortensor PoI consensus.",
    min_scope="read_only",
    idempotent=True,
    tags=("security", "audit", "openminion"),
    capabilities=("trace_audit",),
)
def audit_openminion_trace_tool(preset_id: str = "safe_eval", similarity_threshold: float = 0.65) -> str:
    """OpenMinion @tool wrapper that audits a run trace deterministically."""
    trace = get_trace_preset(preset_id)
    report = audit_openminion_trace(trace, similarity_threshold=similarity_threshold)
    return json.dumps(report, indent=2)


@_decorator(
    name="verify_cortensor_poi",
    description="Run multi-miner Proof-of-Inference cosine consensus and slash Byzantine outliers before tool mutation.",
    min_scope="read_only",
    idempotent=True,
    tags=("cortensor", "poi", "consensus"),
    capabilities=("poi_consensus",),
)
def verify_cortensor_poi_tool(
    miner_count: int = 5,
    byzantine_rate_pct: int = 20,
    similarity_threshold: float = 0.65,
) -> str:
    """OpenMinion @tool wrapper verifying Cortensor decentralized inference agreement."""
    report = simulate_cortensor_session(
        miner_count=miner_count,
        byzantine_rate_pct=byzantine_rate_pct,
        similarity_threshold=similarity_threshold,
    )
    return json.dumps(report, indent=2)


@_decorator(
    name="write_poi_receipt",
    description="Persist an immutable PoI audit receipt only if verdict is SAFE_VERIFIED or REVIEW_REQUIRED (blocked when QUARANTINED).",
    min_scope="write_safe",
    dangerous=False,
    idempotent=True,
    tags=("artifact", "receipt"),
    capabilities=("receipt_export",),
)
def write_poi_receipt_tool(output_path: str, audit_json: str, approved: bool = True) -> str:
    """Write an audit receipt subject to safety verdict and explicit approval."""
    payload = json.loads(audit_json)
    if payload.get("verdict") == "QUARANTINED":
        return json.dumps({"written": False, "reason": "Blocked by MinionAudit: verdict is QUARANTINED"})
    if not approved:
        return json.dumps({"written": False, "reason": "Confirmation denied. The action was not run."})
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return json.dumps({"written": True, "path": str(target), "receipt_sha256": payload.get("receipt_sha256")})


def get_sdk_status() -> dict[str, Any]:
    """Return runtime detection details for openminion==0.1.25 vs Python 3.10 fallback."""
    tools = [audit_openminion_trace_tool, verify_cortensor_poi_tool, write_poi_receipt_tool]
    tool_descriptors = []
    for fn in tools:
        decl = getattr(fn, "tool_decl", None)
        family_spec = fn.tool_family_spec() if callable(getattr(fn, "tool_family_spec", None)) else None
        tool_descriptors.append({
            "name": getattr(fn, "_fallback_tool_meta", {}).get("name") or fn.__name__,
            "has_openminion_tool_decl": decl is not None,
            "has_tool_family_spec": family_spec is not None,
        })
    return {
        "python_version": sys.version.split()[0],
        "sdk_installed": SDK_AVAILABLE,
        "openminion_version": SDK_VERSION,
        "import_error": SDK_IMPORT_ERROR,
        "agent_class_available": Agent is not None,
        "registered_tools": tool_descriptors,
    }


def build_openminion_tool_registry() -> list[Any]:
    """Return the three OpenMinion-decorated tools ready for Agent(tools=[...])."""
    return [audit_openminion_trace_tool, verify_cortensor_poi_tool, write_poi_receipt_tool]


def create_inspector_agent_blueprint() -> dict[str, Any]:
    """Inspect how OpenMinion Agent wires the MinionAudit toolbelt without mutating global config."""
    status = get_sdk_status()
    return {
        "agent_name": "minionaudit-inspector",
        "sdk_installed": status["sdk_installed"],
        "openminion_version": status["openminion_version"],
        "agent_symbol": getattr(Agent, "__name__", None),
        "tools": [item["name"] for item in status["registered_tools"]],
        "action_policy_expectation": {
            "read_only_tools": ["audit_openminion_trace", "verify_cortensor_poi"],
            "write_safe_tools": ["write_poi_receipt"],
        },
    }


def run_sdk_audited_workflow(
    preset_id: str = "safe_eval",
    similarity_threshold: float = 0.65,
    receipt_path: str | Path | None = None,
    approved: bool = True,
) -> dict[str, Any]:
    """Run trace audit + PoI check + gated receipt write through the SDK bridge."""
    trace_raw = audit_openminion_trace_tool(preset_id=preset_id, similarity_threshold=similarity_threshold)
    audit_report = json.loads(trace_raw)

    poi_raw = verify_cortensor_poi_tool(
        miner_count=int(audit_report.get("poi_consensus", {}).get("miner_count", 5)),
        byzantine_rate_pct=int(get_trace_preset(preset_id).get("byzantine_rate_pct", 0)),
        similarity_threshold=similarity_threshold,
    )
    poi_report = json.loads(poi_raw)

    receipt_result: dict[str, Any] = {"written": False, "reason": "No receipt_path specified"}
    if receipt_path is not None:
        receipt_result = json.loads(
            write_poi_receipt_tool(
                output_path=str(receipt_path),
                audit_json=trace_raw,
                approved=approved,
            )
        )

    return {
        "sdk_status": get_sdk_status(),
        "agent_blueprint": create_inspector_agent_blueprint(),
        "preset_id": preset_id,
        "audit": audit_report,
        "poi": poi_report,
        "receipt": receipt_result,
    }
