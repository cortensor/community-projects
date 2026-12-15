"""Isolated OpenMinion APIRuntime factory and MemoryBundle helpers."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from openminion import APIRuntime, MemoryBundle, OpenMinionConfig
from openminion.base.config import AgentProfileConfig

from cortensor_poi_sentinel.models import PoIAuditVerdict


def build_isolated_runtime(
    *,
    state_dir: Path,
    provider: str = "cortensor",
    model: str | None = None,
    base_url: str | None = None,
    api_mode: str = "openai_chat",
    cortensor_session_id: int = 1,
    timeout_seconds: int = 30,
    result_wait_attempts: int = 2,
    result_wait_interval_seconds: float = 0.05,
) -> APIRuntime:
    """Create an isolated APIRuntime backed by temp/workspace home and data directories."""
    state_root = state_dir.resolve()
    home_root = state_root / "home"
    data_root = state_root / "data"
    home_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)

    normalized_provider = provider.strip().lower()
    cfg = OpenMinionConfig()
    cfg.default_agent = "default"
    cfg.agents["default"] = AgentProfileConfig(
        name="default",
        provider=normalized_provider,
    )

    if normalized_provider == "cortensor":
        c = cfg.providers.cortensor
        if model:
            c.model = model
        if base_url:
            c.base_url = base_url
        c.api_mode = api_mode
        c.session_id = int(cortensor_session_id)
        c.timeout_seconds = int(timeout_seconds)
        c.result_wait_attempts = int(result_wait_attempts)
        c.result_wait_interval_seconds = float(result_wait_interval_seconds)
        c.tool_call_strategy = "native"
    elif normalized_provider in {"openai", "ollama", "openrouter", "groq"}:
        provider_cfg = getattr(cfg.providers, normalized_provider)
        if model:
            provider_cfg.model = model
        if base_url:
            provider_cfg.base_url = base_url
        provider_cfg.timeout_seconds = int(timeout_seconds)
        if hasattr(provider_cfg, "tool_call_strategy"):
            provider_cfg.tool_call_strategy = "native"
    elif normalized_provider != "echo":
        raise ValueError(f"Unsupported provider: {provider!r}")

    return APIRuntime.from_config(
        config=cfg,
        home_root=home_root,
        data_root=data_root,
    )


def export_audit_memory_bundle(
    *,
    verdict: PoIAuditVerdict,
    session_id: str,
    workspace: str,
    bundle_path: Path | None = None,
) -> MemoryBundle:
    """Package a PoI audit verdict into a portable OpenMinion MemoryBundle."""
    bundle = MemoryBundle(
        items=[
            {
                "kind": "poi_audit_verdict",
                "session_id": session_id,
                "workspace": workspace,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                "verdict": verdict.model_dump(),
            }
        ],
        metadata={
            "app": "cortensor-poi-sentinel",
            "session_id": session_id,
        },
    )
    if bundle_path is not None:
        bundle_path.parent.mkdir(parents=True, exist_ok=True)
        bundle_path.write_text(bundle.to_json(), encoding="utf-8")
    return bundle


def import_audit_memory_bundle(bundle_path: Path) -> MemoryBundle:
    """Load and validate a serialized MemoryBundle from disk."""
    raw = bundle_path.read_text(encoding="utf-8")
    return MemoryBundle.from_json(raw)


def summarize_bundle_items(bundle: MemoryBundle) -> list[dict[str, Any]]:
    """Extract normalized verdict records stored in a MemoryBundle."""
    records: list[dict[str, Any]] = []
    for item in bundle.items:
        if isinstance(item, dict) and item.get("kind") == "poi_audit_verdict":
            records.append(json.loads(json.dumps(item)))
    return records
