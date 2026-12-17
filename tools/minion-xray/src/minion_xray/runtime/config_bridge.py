"""Managed configuration bridge between Minion X-Ray and OpenMinion 0.1.27."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from minion_xray.models import (
    PROVIDER_PRESETS,
    PermissionMode,
    PresetProfileView,
    ProviderPresetId,
    ProviderSettings,
    ProviderSettingsView,
)

logger = logging.getLogger(__name__)

MANAGED_AGENT_ID = "minion_xray"
_FALLBACK_READONLY_BLOCKED = ("file.write", "file.edit", "shell.exec", "shell.run")
_PRESET_CONFIG_FIELDS = ("model", "upstream_base_url", "custom_label")


def _extract_preset_configs(raw: dict[str, Any]) -> dict[str, dict[str, str]]:
    configs: dict[str, dict[str, str]] = {}
    raw_configs = raw.get("preset_configs")
    if isinstance(raw_configs, dict):
        for preset_id, entry in raw_configs.items():
            if preset_id not in PROVIDER_PRESETS or not isinstance(entry, dict):
                continue
            configs[str(preset_id)] = {
                field: entry.get(field).strip() if isinstance(entry.get(field), str) else ""
                for field in _PRESET_CONFIG_FIELDS
            }
    active = raw.get("preset")
    if isinstance(active, str) and active in PROVIDER_PRESETS and active not in configs:
        model = raw.get("model")
        upstream = raw.get("upstream_base_url")
        label = raw.get("custom_label", "")
        if isinstance(model, str) and isinstance(upstream, str):
            configs[active] = {
                "model": model.strip(),
                "upstream_base_url": upstream.strip(),
                "custom_label": label.strip() if isinstance(label, str) else "",
            }
    return configs


def _mask_secret(secret: str) -> str:
    cleaned = secret.strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 8:
        return "*" * len(cleaned)
    return f"{'*' * 8}{cleaned[-4:]}"


def _read_json_object(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("Failed to read JSON file %s: %s", path, exc)
        return {}
    if not isinstance(raw, dict):
        logger.warning("Ignoring non-object JSON in %s", path)
        return {}
    return raw


def _write_json_object(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


class SettingsStore:
    def __init__(self, data_dir: str | Path, default_workspace: str | Path | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.data_dir / "settings.json"
        self.secrets_path = self.data_dir / ".secrets.json"
        self.default_workspace = (
            Path(default_workspace) if default_workspace is not None else Path.cwd()
        )

    def _default_settings(self) -> ProviderSettings:
        preset: ProviderPresetId = "deepseek"
        info = PROVIDER_PRESETS[preset]
        return ProviderSettings(
            preset=preset,
            model=info.default_model,
            upstream_base_url=info.upstream_base_url,
            api_key="",
            workspace_dir=str(self.default_workspace),
            permission_mode="ask",
        )

    def _read_secrets(self) -> dict[str, str]:
        raw = _read_json_object(self.secrets_path)
        secrets: dict[str, str] = {}
        for key, value in raw.items():
            if isinstance(value, str) and value.strip():
                secrets[str(key)] = value.strip()
        return secrets

    def _resolve_api_key(self, preset: ProviderPresetId, secrets: dict[str, str]) -> str:
        stored = secrets.get(preset, "").strip()
        if stored:
            return stored
        env_name = PROVIDER_PRESETS[preset].api_key_env
        return os.environ.get(env_name, "").strip()

    def get_settings(self) -> ProviderSettings:
        raw = _read_json_object(self.settings_path)
        if raw:
            preset = raw.get("preset")
            if not isinstance(preset, str) or preset not in PROVIDER_PRESETS:
                logger.warning("Unknown preset in settings.json: %r; using defaults", preset)
                base = self._default_settings()
            else:
                try:
                    base = ProviderSettings.model_validate({**raw, "api_key": ""})
                except ValidationError as exc:
                    logger.warning("Invalid settings.json, using defaults: %s", exc)
                    base = self._default_settings()
        else:
            base = self._default_settings()
        api_key = self._resolve_api_key(base.preset, self._read_secrets())
        return base.model_copy(update={"api_key": api_key})

    def get_view(self) -> ProviderSettingsView:
        settings = self.get_settings()
        return ProviderSettingsView(
            preset=settings.preset,
            model=settings.model,
            upstream_base_url=settings.upstream_base_url,
            api_key_masked=_mask_secret(settings.api_key),
            has_api_key=bool(settings.api_key.strip()),
            workspace_dir=settings.workspace_dir,
            permission_mode=settings.permission_mode,
        )

    def get_preset_profiles(self) -> dict[ProviderPresetId, PresetProfileView]:
        raw = _read_json_object(self.settings_path)
        preset_configs = _extract_preset_configs(raw)
        secrets = self._read_secrets()
        profiles: dict[ProviderPresetId, PresetProfileView] = {}
        for preset_id, info in PROVIDER_PRESETS.items():
            entry = preset_configs.get(preset_id, {})
            api_key = self._resolve_api_key(preset_id, secrets)
            profiles[preset_id] = PresetProfileView(
                preset=preset_id,
                model=entry.get("model") or info.default_model,
                upstream_base_url=entry.get("upstream_base_url") or info.upstream_base_url,
                custom_label=entry.get("custom_label", ""),
                api_key_masked=_mask_secret(api_key),
                has_api_key=bool(api_key.strip()),
            )
        return profiles

    def get_all_upstreams(self) -> dict[ProviderPresetId, str]:
        raw = _read_json_object(self.settings_path)
        preset_configs = _extract_preset_configs(raw)
        upstreams: dict[ProviderPresetId, str] = {}
        for preset_id, info in PROVIDER_PRESETS.items():
            saved = preset_configs.get(preset_id, {}).get("upstream_base_url", "").strip()
            valid = saved.lower().startswith(("http://", "https://"))
            upstreams[preset_id] = saved if valid else info.upstream_base_url
        return upstreams

    def save_settings(self, payload: ProviderSettings) -> ProviderSettingsView:
        preset_configs = _extract_preset_configs(_read_json_object(self.settings_path))
        preset_configs[payload.preset] = {
            "model": payload.model,
            "upstream_base_url": payload.upstream_base_url,
            "custom_label": payload.custom_label,
        }
        secrets = self._read_secrets()
        submitted_key = payload.api_key.strip()
        if submitted_key:
            secrets[payload.preset] = submitted_key
            _write_json_object(self.secrets_path, secrets)
        non_sensitive = payload.model_dump(exclude={"api_key"})
        non_sensitive["preset_configs"] = preset_configs
        _write_json_object(self.settings_path, non_sensitive)
        return self.get_view()


@dataclass(frozen=True, slots=True)
class ManagedRunConfig:
    config_path: Path
    home_dir: Path
    data_root: Path
    storage_path: Path
    proxy_base_url: str
    run_id: str
    preset: ProviderPresetId
    provider: str
    workspace_dir: Path


def _validate_run_id(run_id: str) -> str:
    cleaned = str(run_id or "").strip()
    if not cleaned or cleaned in {".", ".."}:
        raise ValueError("run_id must be a non-empty identifier")
    if any(token in cleaned for token in ("/", "\\", ":", "\x00")):
        raise ValueError(f"run_id contains illegal path characters: {run_id!r}")
    return cleaned


def _blocked_readonly_tools() -> tuple[str, ...]:
    try:
        from openminion.modules.brain.adapters.tool.permission_mode import (
            readonly_blocked_tool_names,
        )

        return tuple(sorted(readonly_blocked_tool_names()))
    except Exception:  # noqa: BLE001 - defensive fallback across OpenMinion builds
        logger.warning("Falling back to static read-only block list", exc_info=True)
        return _FALLBACK_READONLY_BLOCKED


def _action_policy_for(permission_mode: PermissionMode) -> dict[str, Any]:
    policy: dict[str, Any] = {
        "mode": "auto",
        "default_action": "require_confirm",
        "allow_read_only_without_prompt": True,
        "rules": [],
    }
    rules: list[dict[str, Any]] = []
    if permission_mode == "workspace_auto":
        rules.extend(
            {"match": {"tool_name": name}, "mode": "auto"} for name in ("file.write", "file.edit")
        )
    elif permission_mode == "read_only":
        rules.extend(
            {"match": {"tool_name": name}, "mode": "block"} for name in _blocked_readonly_tools()
        )
    policy["rules"] = rules
    return policy


class ManagedConfigBridge:
    def __init__(self, data_dir: str | Path, proxy_port: int) -> None:
        port = int(proxy_port)
        if not 1 <= port <= 65535:
            raise ValueError(f"proxy_port must be between 1 and 65535, got {proxy_port}")
        self.data_dir = Path(data_dir)
        self.proxy_port = port

    def build_proxy_base_url(self, preset: ProviderPresetId, run_id: str) -> str:
        cleaned = _validate_run_id(run_id)
        return f"http://127.0.0.1:{self.proxy_port}/proxy/{preset}/{cleaned}"

    def write_run_config(
        self,
        run_id: str,
        settings: ProviderSettings,
        *,
        provider_override: str | None = None,
    ) -> ManagedRunConfig:
        cleaned = _validate_run_id(run_id)
        run_dir = self.data_dir / "runs" / cleaned
        home_dir = run_dir / "home"
        data_root = run_dir / "data"
        storage_path = run_dir / "state.db"
        workspace_dir = Path(settings.workspace_dir).expanduser().resolve()
        for directory in (home_dir, data_root, workspace_dir, storage_path.parent):
            directory.mkdir(parents=True, exist_ok=True)
        proxy_base_url = self.build_proxy_base_url(settings.preset, cleaned)
        provider = provider_override or PROVIDER_PRESETS[settings.preset].openminion_provider
        config = self._build_config(
            settings=settings,
            storage_path=storage_path,
            workspace_dir=workspace_dir,
            proxy_base_url=proxy_base_url,
            provider=provider,
            provider_override=provider_override,
        )
        config_path = run_dir / "agents.json"
        _write_json_object(config_path, config)
        return ManagedRunConfig(
            config_path=config_path,
            home_dir=home_dir,
            data_root=data_root,
            storage_path=storage_path,
            proxy_base_url=proxy_base_url,
            run_id=cleaned,
            preset=settings.preset,
            provider=provider,
            workspace_dir=workspace_dir,
        )

    @staticmethod
    def _build_config(
        *,
        settings: ProviderSettings,
        storage_path: Path,
        workspace_dir: Path,
        proxy_base_url: str,
        provider: str,
        provider_override: str | None,
    ) -> dict[str, Any]:
        config: dict[str, Any] = {
            "agents": {
                MANAGED_AGENT_ID: {
                    "name": MANAGED_AGENT_ID,
                    "provider": provider,
                    "default_channel": "console",
                }
            },
            "default_agent": MANAGED_AGENT_ID,
            "action_policy": _action_policy_for(settings.permission_mode),
            "runtime": {
                "log_level": "ERROR",
                "tool_workspace_root": str(workspace_dir),
            },
            "storage": {"path": str(storage_path)},
        }
        if provider == "echo":
            return config
        preset_info = PROVIDER_PRESETS[settings.preset]
        provider_payload: dict[str, Any] = {
            "model": settings.model,
            "api_key": settings.api_key,
            "api_key_env": preset_info.api_key_env,
            "base_url": proxy_base_url,
        }
        config["providers"] = {provider: provider_payload}
        return config


__all__ = [
    "MANAGED_AGENT_ID",
    "ManagedConfigBridge",
    "ManagedRunConfig",
    "SettingsStore",
    "_mask_secret",
]
