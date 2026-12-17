"""Describe the configured OpenMinion runtime without leaking credentials."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import openminion

_SECRETISH = ("key", "token", "secret", "password")


def resolve_config_path(openminion_home: str | Path | None = None) -> Path | None:
    """Locate agents.json for OPENMINION_HOME (or ~/.openminion)."""

    raw = openminion_home or os.environ.get("OPENMINION_HOME") or ""
    home = Path(raw).expanduser() if raw else Path.home() / ".openminion"
    candidates = [home / ".openminion" / "agents.json", home / "agents.json"]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def describe_runtime(openminion_home: str | Path | None = None) -> dict[str, Any]:
    """Read-only summary of provider/model configuration (no secrets)."""

    info: dict[str, Any] = {
        "sdk_version": getattr(openminion, "__version__", "unknown"),
        "config_path": None,
        "default_agent": None,
        "agents": {},
        "primary_model": "",
        "fallback_model": "",
        "provider_host": "",
        "api_key_env": "",
        "python": "",
    }
    path = resolve_config_path(openminion_home)
    if path is None:
        return info
    info["config_path"] = str(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return info
    info["default_agent"] = data.get("default_agent")
    for name, agent in (data.get("agents") or {}).items():
        if not isinstance(agent, dict):
            continue
        entry: dict[str, Any] = {
            "provider": agent.get("provider", ""),
            "models": [],
            "base_url_host": "",
            "api_key_env": "",
            "model_family": "",
        }
        connections = agent.get("model_connections") or {}
        for connection in connections.values():
            if not isinstance(connection, dict):
                continue
            entry["models"].extend(
                str(model) for model in (connection.get("models") or [])
            )
            overrides = connection.get("provider_config_overrides") or {}
            if not isinstance(overrides, dict):
                continue
            base_url = str(overrides.get("base_url") or "")
            if base_url:
                entry["base_url_host"] = urlparse(base_url).netloc
            entry["api_key_env"] = str(overrides.get("api_key_env") or "")
            identity = overrides.get("provider_identity") or {}
            if isinstance(identity, dict) and identity.get("model_family"):
                entry["model_family"] = str(identity.get("model_family"))
        info["agents"][name] = entry
    primary = info["agents"].get("openminion") or info["agents"].get(
        info["default_agent"] or ""
    )
    if primary:
        models = primary.get("models") or []
        info["primary_model"] = models[-1] if models else ""
        info["provider_host"] = primary.get("base_url_host", "")
        info["api_key_env"] = primary.get("api_key_env", "")
    fallback = info["agents"].get("fallback") or {}
    fallback_models = fallback.get("models") or []
    info["fallback_model"] = fallback_models[-1] if fallback_models else ""
    return info


def model_summary(openminion_home: str | Path | None = None) -> dict[str, Any]:
    """Compact model/provider facts to embed in verdict.json and manifests."""

    info = describe_runtime(openminion_home)
    return {
        "sdk_version": info["sdk_version"],
        "provider": "openai-compatible" if info["provider_host"] else "unknown",
        "provider_host": info["provider_host"],
        "primary_model": info["primary_model"],
        "fallback_model": info["fallback_model"],
        "configured_models": (info["agents"].get("openminion") or {}).get("models", []),
        "api_key_env": info["api_key_env"],
        "config_path": info["config_path"],
        "default_agent": info["default_agent"],
    }


def ensure_provider_key(info: dict[str, Any]) -> None:
    """Fail early with a clear message when the configured key env var is unset."""

    key_env = (info.get("api_key_env") or "").strip()
    if not key_env:
        raise RuntimeError(
            "no provider API key env var is configured; run scripts/setup_provider.sh "
            "or `openminion setup --provider custom-openai-compatible ...` first"
        )
    if not (os.environ.get(key_env) or "").strip():
        raise RuntimeError(
            f"provider credential env var {key_env} is not set in this shell; "
            "export it (see .env.example) and retry"
        )
