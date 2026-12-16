"""Configuration loader and OpenMinion runtime config builder for Night Shift."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from night_shift.observability import capture_handled


def load_dotenv(path: Path | None = None) -> None:
    """Load simple KEY=VALUE pairs from a .env file without overriding os.environ."""
    env_path = path or Path(".env")
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class NightShiftConfig:
    provider: str
    cortensor_api_key: str
    cortensor_base_url: str
    cortensor_model: str
    openrouter_api_key: str
    openrouter_base_url: str
    openrouter_model: str
    openrouter_fallback_model: str
    ollama_base_url: str
    ollama_model: str
    telegram_bot_token: str
    telegram_chat_id: str
    db_path: Path
    runs_dir: Path
    timezone: str
    explorer_base_url: str
    dashboard_base_url: str
    portal_health_url: str
    public_status_url: str = ""
    portal_compare_interval: int = 4
    telegram_admin_chat_id: str = ""

    @classmethod
    def from_env(cls, *, root: Path | None = None) -> "NightShiftConfig":
        base = root or Path.cwd()
        load_dotenv(base / ".env")

        provider = os.environ.get("NIGHT_SHIFT_PROVIDER", "").strip()
        if not provider:
            if os.environ.get("CORTENSOR_API_KEY", "").strip():
                provider = "cortensor-portal"
            elif os.environ.get("OPENROUTER_API_KEY", "").strip():
                provider = "openrouter"
            else:
                provider = "ollama"

        db_raw = os.environ.get("NIGHT_SHIFT_DB_PATH", "data/night_shift.db").strip()
        runs_raw = os.environ.get("NIGHT_SHIFT_RUNS_DIR", "runs").strip()
        interval_raw = os.environ.get("PORTAL_COMPARE_INTERVAL", "4").strip()
        try:
            compare_interval = max(1, int(interval_raw))
        except ValueError as exc:
            capture_handled(exc, "config.py:69")
            compare_interval = 4
        return cls(
            provider=provider,
            cortensor_api_key=os.environ.get("CORTENSOR_API_KEY", "").strip(),
            cortensor_base_url=os.environ.get(
                "CORTENSOR_PORTAL_BASE_URL", "https://api.cortensor.app/v1"
            ).strip(),
            cortensor_model=os.environ.get("CORTENSOR_MODEL", "oss-20b").strip(),
            openrouter_api_key=os.environ.get("OPENROUTER_API_KEY", "").strip(),
            openrouter_base_url=os.environ.get(
                "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
            ).strip(),
            openrouter_model=os.environ.get(
                "OPENROUTER_MODEL", "openai/gpt-4.1-mini"
            ).strip(),
            openrouter_fallback_model=os.environ.get(
                "OPENROUTER_FALLBACK_MODEL", "meta-llama/llama-3.3-70b-instruct:free"
            ).strip(),
            ollama_base_url=os.environ.get(
                "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
            ).strip(),
            ollama_model=os.environ.get("OLLAMA_MODEL", "qwen2.5-coder:7b").strip(),
            telegram_bot_token=os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat_id=os.environ.get("TELEGRAM_CHAT_ID", "").strip(),
            db_path=Path(db_raw) if Path(db_raw).is_absolute() else base / db_raw,
            runs_dir=Path(runs_raw) if Path(runs_raw).is_absolute() else base / runs_raw,
            timezone=os.environ.get("NIGHT_SHIFT_TZ", "UTC").strip(),
            explorer_base_url=os.environ.get(
                "CORTENSOR_EXPLORER_URL", "https://explorer.cortensor.network"
            ).strip(),
            dashboard_base_url=os.environ.get(
                "CORTENSOR_DASHBOARD_BACKEND_URL",
                "https://db-be-mainnet1.cortensor.network",
            ).strip(),
            portal_health_url=os.environ.get(
                "CORTENSOR_PORTAL_HEALTH_URL", "https://api.cortensor.app/health"
            ).strip(),
            public_status_url=os.environ.get("PUBLIC_STATUS_URL", "").strip(),
            portal_compare_interval=compare_interval,
            telegram_admin_chat_id=os.environ.get("TELEGRAM_ADMIN_CHAT_ID", "").strip(),
        )

    def with_provider(
        self, provider: str, *, model: str | None = None
    ) -> "NightShiftConfig":
        """Return a copy pinned to an explicit provider (and optional model override)."""
        from dataclasses import replace

        norm = provider.strip().lower()
        if norm in {"cortensor-portal", "cortensor_portal", "portal"}:
            return replace(
                self,
                provider="cortensor-portal",
                cortensor_model=model or self.cortensor_model,
            )
        if norm == "openrouter":
            return replace(
                self,
                provider="openrouter",
                openrouter_model=model or self.openrouter_model,
            )
        return replace(
            self,
            provider="ollama",
            ollama_model=model or self.ollama_model,
        )

    def build_provider_fallback_chain(self) -> list[tuple[str, str]]:
        """Ordered (provider, model) fallback chain: Portal (if keyed) -> OpenRouter primary -> OpenRouter backup -> Ollama."""
        chain: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()

        def _add(prov: str, mod: str) -> None:
            pair = (prov, mod)
            if mod and pair not in seen:
                seen.add(pair)
                chain.append(pair)

        if self.cortensor_api_key and self.provider in {"cortensor-portal", "cortensor_portal", "portal"}:
            _add("cortensor-portal", self.cortensor_model)
        if self.openrouter_api_key or self.provider == "openrouter":
            _add("openrouter", self.openrouter_model)
            _add("openrouter", self.openrouter_fallback_model)
        _add("ollama", self.ollama_model)
        if self.cortensor_api_key:
            _add("cortensor-portal", self.cortensor_model)
        return chain

    def active_openminion_provider_and_model(self) -> tuple[str, str]:
        if self.provider in {"cortensor-portal", "cortensor_portal", "portal"}:
            # Portal exposes an OpenAI-compatible /v1 surface; OpenMinion's built-in
            # `openai` adapter targets any OpenAI-compatible base_url with api_key_env.
            return "openai", self.cortensor_model
        if self.provider == "openrouter":
            return "openrouter", self.openrouter_model
        return "ollama", self.ollama_model

    def write_openminion_config(
        self,
        *,
        home_root: Path,
        process_mode: str = "single-process",
        timeout_seconds: int = 120,
    ) -> Path:
        """Write an OpenMinion agents.json with env-backed provider secrets only."""
        om_dir = home_root / ".openminion"
        state_dir = om_dir / "state"
        om_dir.mkdir(parents=True, exist_ok=True)
        state_dir.mkdir(parents=True, exist_ok=True)

        om_provider, om_model = self.active_openminion_provider_and_model()
        openai_base_url = (
            self.cortensor_base_url
            if self.provider in {"cortensor-portal", "cortensor_portal", "portal"}
            else "https://api.openai.com/v1"
        )
        openai_api_key_env = (
            "CORTENSOR_API_KEY"
            if self.provider in {"cortensor-portal", "cortensor_portal", "portal"}
            else "OPENAI_API_KEY"
        )

        payload = {
            "default_agent": "night-shift",
            "enabled_channels": ["console"],
            "enabled_plugins": ["validate"],
            "agents": {
                "night-shift": {
                    "name": "night-shift",
                    "provider": om_provider,
                    "default_channel": "console",
                    "role": "Cortensor network monitor",
                    "system_prompt": "",
                    "thinking": "",
                    "model_connections": {
                        om_provider: {
                            "default": True,
                            "display_name": self.provider,
                            "provider": om_provider,
                            "models": [om_model],
                            "provider_config_overrides": {
                                "base_url": (
                                    self.openrouter_base_url
                                    if om_provider == "openrouter"
                                    else (
                                        self.ollama_base_url
                                        if om_provider == "ollama"
                                        else openai_base_url
                                    )
                                )
                            },
                        }
                    },
                },
                "investigator": {
                    "name": "investigator",
                    "provider": om_provider,
                    "default_channel": "console",
                    "role": "Cortensor incident investigator",
                    "system_prompt": "",
                    "thinking": "",
                },
                "verifier": {
                    "name": "verifier",
                    "provider": om_provider,
                    "default_channel": "console",
                    "role": "Cortensor morning report numeric auditor",
                    "system_prompt": "",
                    "thinking": "",
                    "model_connections": {
                        om_provider: {
                            "default": True,
                            "display_name": self.provider,
                            "provider": om_provider,
                            "models": [om_model],
                        }
                    },
                },
            },
            "providers": {
                "openai": {
                    "api_key": "",
                    "api_key_env": openai_api_key_env,
                    "base_url": openai_base_url,
                    "model": self.cortensor_model,
                    "temperature": 0.2,
                    "timeout_seconds": timeout_seconds,
                    "tool_call_strategy": "hybrid",
                },
                "openrouter": {
                    "api_key": "",
                    "api_key_env": "OPENROUTER_API_KEY",
                    "base_url": self.openrouter_base_url,
                    "model": self.openrouter_model,
                    "temperature": 0.2,
                    "timeout_seconds": timeout_seconds,
                    "tool_call_strategy": "hybrid",
                },
                "ollama": {
                    "api_key": "",
                    "api_key_env": "OLLAMA_API_KEY",
                    "base_url": self.ollama_base_url,
                    "model": self.ollama_model,
                    "temperature": 0.2,
                    "timeout_seconds": max(timeout_seconds, 180),
                    "tool_call_strategy": "fallback",
                },
            },
            "runtime": {
                "process_mode": process_mode,
                "daemon_auto_start": False,
                "complex_request_plan_policy": "off",
                "chat_turn_timeout_seconds": float(max(timeout_seconds, 180)),
                "brain_turn_timeout_seconds": max(timeout_seconds, 180),
                "memory_enabled": True,
                "session_archive_enabled": True,
                "provider_retry_max_attempts": 3,
                "tool_selection": {
                    "mode": "typed",
                    "max_tools_per_turn": 8,
                    "enforce_required_tool_call": False,
                },
            },
            "storage": {
                "backend": "sqlite",
                "path": str(state_dir / "openminion.db"),
            },
        }
        config_path = om_dir / "agents.json"
        config_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return config_path
