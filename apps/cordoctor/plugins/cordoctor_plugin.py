"""Reusable OpenMinion 0.1.25 manifest plugin exposing CorDoctor read-only diagnostic & PoI/SLA tools."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from openminion.modules.tool.framework import ToolDecl, ToolFamilySpec, build_registrar
from openminion.services.runtime.plugins.hooks import Plugin

from cordoctor.tools import (
    analyze_workspace_config,
    inspect_env_and_gitignore,
    probe_cortensor_poi_sla_sync,
    scan_runtime_logs,
)


class InspectWorkspaceArgs(BaseModel):
    workspace_dir: str = Field(description="Path to target Cortensor/OpenMinion workspace")


class ProbePoiSlaArgs(BaseModel):
    endpoint_url: str = Field(description="Cortensor Router v2 or Portal HTTP(S) endpoint URL")
    rounds: int = Field(default=3, ge=1, le=6)
    api_mode: str = Field(default="auto")
    session_id: int = Field(default=7, ge=1)
    latency_sla_ms: float = Field(default=1500.0, gt=0.0)
    poi_min_agreement: float = Field(default=0.75, ge=0.0, le=1.0)


def _handle_inspect(args: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    ws = str(args["workspace_dir"])
    return {
        "ok": True,
        "data": {
            "config_analysis": analyze_workspace_config(ws),
            "env_and_gitignore": json.loads(inspect_env_and_gitignore(ws)),
            "runtime_logs": json.loads(scan_runtime_logs(ws)),
        },
    }


def _handle_poi_probe(args: dict[str, Any], _ctx: Any) -> dict[str, Any]:
    report = probe_cortensor_poi_sla_sync(
        str(args["endpoint_url"]),
        rounds=int(args.get("rounds", 3)),
        api_mode=str(args.get("api_mode", "auto")),
        session_id=int(args.get("session_id", 7)),
        latency_sla_ms=float(args.get("latency_sla_ms", 1500.0)),
        poi_min_agreement=float(args.get("poi_min_agreement", 0.75)),
    )
    return {"ok": bool(report.get("ok")), "data": report}


CORDOCTOR_FAMILY = ToolFamilySpec(
    module_id="cordoctor",
    min_scope_default="READ_ONLY",
    common_tags=("cordoctor", "cortensor", "diagnostics"),
    tools=(
        ToolDecl(
            name="plugin.cordoctor.inspect_workspace",
            args_model=InspectWorkspaceArgs,
            handler=_handle_inspect,
            min_scope="READ_ONLY",
            dangerous=False,
            idempotent=True,
            description=(
                "Audit an OpenMinion/Cortensor workspace (agents.json, .env/.gitignore, "
                "and runtime logs) with automatic secret redaction."
            ),
        ),
        ToolDecl(
            name="plugin.cordoctor.probe_poi_sla",
            args_model=ProbePoiSlaArgs,
            handler=_handle_poi_probe,
            min_scope="READ_ONLY",
            dangerous=False,
            idempotent=True,
            description=(
                "Probe a Cortensor Router v2 or Portal endpoint across redundant rounds to measure "
                "p50/p95 SLA latency, EMPTY_URN_CONTENT errors, and PoI cosine agreement."
            ),
        ),
    ),
)

REGISTRAR = build_registrar(CORDOCTOR_FAMILY)


class CorDoctorPlugin(Plugin):
    """OpenMinion 0.1.25 manifest plugin bound declaratively via REGISTRAR."""

    name = "cordoctor"


def create_plugin() -> Plugin:
    """Factory entrypoint discovered by OpenMinion's PluginRegistry loader."""
    return CorDoctorPlugin()
