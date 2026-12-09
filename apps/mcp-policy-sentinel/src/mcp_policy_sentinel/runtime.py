"""OpenMinion 0.1.25 runtime construction and SQLite telemetry diagnostics helpers."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

from openminion import APIRuntime, OpenMinionConfig


def build_config_dict(
    *,
    model: str | None = None,
    base_url: str | None = None,
    api_key_env: str = "OPENAI_API_KEY",
    max_tokens: int = 450,
    temperature: float = 0.2,
) -> dict[str, Any]:
    """Build a Post-CSC OpenMinion 0.1.25 configuration dictionary."""
    resolved_model = model or os.environ.get("OPENAI_MODEL", "@cf/meta/llama-3.1-8b-instruct-fast")
    resolved_base_url = base_url or os.environ.get(
        "OPENAI_BASE_URL", "https://mcpaudit-agent.tunansong06.workers.dev/v1"
    )
    return {
        "default_agent": "sentinel",
        "providers": {
            "active": "openai",
            "openai": {
                "model": resolved_model,
                "api_key_env": api_key_env,
                "base_url": resolved_base_url,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "tool_call_strategy": "hybrid",
            },
        },
        "agents": {
            "sentinel": {
                "provider": "openai",
                "model": resolved_model,
            },
            "patch_architect": {
                "provider": "openai",
                "model": resolved_model,
            },
        },
    }


def create_runtime(
    home_root: Path,
    *,
    model: str | None = None,
    base_url: str | None = None,
    api_key_env: str = "OPENAI_API_KEY",
) -> APIRuntime:
    """Create an isolated APIRuntime backed by SQLite session/memory/telemetry storage."""
    home_root.mkdir(parents=True, exist_ok=True)
    data_root = home_root / "data"
    data_root.mkdir(parents=True, exist_ok=True)
    os.environ["OPENMINION_HOME"] = str(home_root)

    cfg = OpenMinionConfig.from_dict(
        build_config_dict(model=model, base_url=base_url, api_key_env=api_key_env)
    )
    return APIRuntime.from_config(config=cfg, home_root=home_root, data_root=data_root)


def collect_runtime_diagnostics(runtime: APIRuntime, home_root: Path) -> dict[str, Any]:
    """Read OpenMinion capability diagnostics and SQLite storage/telemetry tables directly."""
    cap_report = runtime.capability_report()
    cap_diag = runtime.capability_runtime_diagnostics()

    sqlite_files: dict[str, dict[str, int]] = {}
    for db_path in sorted(home_root.rglob("*.db")):
        table_counts: dict[str, int] = {}
        try:
            with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
                tables = [
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                ]
                for tbl in tables:
                    cnt = conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0]
                    table_counts[tbl] = int(cnt)
        except Exception as exc:
            table_counts["_error"] = -1
            table_counts[f"_msg:{type(exc).__name__}"] = 0
        sqlite_files[str(db_path.relative_to(home_root))] = table_counts

    return {
        "registered_agents": list(runtime.list_registered_agents()),
        "capability_report_keys": sorted(cap_report.keys()) if isinstance(cap_report, dict) else [],
        "capability_diagnostics_keys": sorted(cap_diag.keys()) if isinstance(cap_diag, dict) else [],
        "sqlite_tables": sqlite_files,
    }
