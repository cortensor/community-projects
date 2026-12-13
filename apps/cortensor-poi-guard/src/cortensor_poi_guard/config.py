"""Configuration management and OpenMinionConfig factory."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from openminion import OpenMinionConfig
from openminion.base.config import AgentProfileConfig


def _parse_int_csv(raw: str, default: list[int]) -> list[int]:
    parsed: list[int] = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            value = int(item)
        except ValueError:
            continue
        if value > 0:
            parsed.append(value)
    return parsed or list(default)


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass
class PoiGuardConfig:
    """Application and OpenMinion runtime settings."""

    mode: str = "demo"  # "demo" | "live"
    provider: str = "cortensor"
    model: str = "gpt-oss-20b"
    cortensor_api_url: str = "http://127.0.0.1:8080/api/v2/completions"
    cortensor_api_mode: str = "auto"
    cortensor_api_key: str = ""
    session_ids: list[int] = field(default_factory=lambda: [101, 102, 103])
    session_retry_rounds: int = 2
    max_tokens: int = 2048
    consensus_threshold: float = 0.75
    outlier_threshold: float = 0.60
    auto_approve_promotion: bool = False
    data_dir: Path = field(
        default_factory=lambda: Path.cwd() / ".openminion_data"
    )
    dashboard_host: str = "127.0.0.1"
    dashboard_port: int = 8765

    @classmethod
    def from_env(cls, *, data_dir: Path | None = None) -> "PoiGuardConfig":
        """Load configuration from environment variables with safe defaults."""
        return cls(
            mode=os.getenv("POI_GUARD_MODE", "demo").strip().lower() or "demo",
            provider=os.getenv("POI_GUARD_PROVIDER", "cortensor").strip().lower()
            or "cortensor",
            model=os.getenv("POI_GUARD_MODEL", "gpt-oss-20b").strip()
            or "gpt-oss-20b",
            cortensor_api_url=os.getenv(
                "CORTENSOR_API_URL", "http://127.0.0.1:8080/api/v2/completions"
            ).strip(),
            cortensor_api_mode=os.getenv("CORTENSOR_API_MODE", "auto").strip()
            or "auto",
            cortensor_api_key=os.getenv("CORTENSOR_API_KEY", "").strip(),
            session_ids=_parse_int_csv(
                os.getenv("CORTENSOR_SESSION_IDS", "101,102,103"),
                [101, 102, 103],
            ),
            session_retry_rounds=max(
                1, int(os.getenv("CORTENSOR_SESSION_RETRY_ROUNDS", "2"))
            ),
            max_tokens=max(256, int(os.getenv("CORTENSOR_MAX_TOKENS", "2048"))),
            consensus_threshold=float(
                os.getenv("POI_CONSENSUS_THRESHOLD", "0.75")
            ),
            outlier_threshold=float(os.getenv("POI_OUTLIER_Z_THRESHOLD", "0.60")),
            auto_approve_promotion=_parse_bool(
                os.getenv("POI_AUTO_APPROVE_PROMOTION"), default=False
            ),
            data_dir=data_dir or (Path.cwd() / ".openminion_data"),
            dashboard_host=os.getenv("POI_DASHBOARD_HOST", "127.0.0.1").strip()
            or "127.0.0.1",
            dashboard_port=int(os.getenv("POI_DASHBOARD_PORT", "8765")),
        )

    def build_openminion_config(
        self,
        *,
        cortensor_base_url: str | None = None,
        cortensor_api_mode: str | None = None,
        provider_override: str | None = None,
    ) -> OpenMinionConfig:
        """Construct a real OpenMinion 0.1.26 OpenMinionConfig instance."""
        effective_provider = (provider_override or self.provider).strip().lower()
        cfg = OpenMinionConfig(
            default_agent="poi_guard",
            agents={
                "poi_guard": AgentProfileConfig(
                    name="poi_guard",
                    provider=effective_provider,
                    role="Cortensor Proof-of-Inference Release Guard",
                    system_prompt=(
                        "You are Cortensor PoI Guard, a deterministic release-gate "
                        "verification agent powered by OpenMinion 0.1 SDK."
                    ),
                )
            },
        )
        # Tune Cortensor provider natively on OpenMinionConfig.providers.cortensor
        cortensor_cfg = cfg.providers.cortensor
        cortensor_cfg.model = self.model
        cortensor_cfg.base_url = cortensor_base_url or self.cortensor_api_url
        cortensor_cfg.api_mode = cortensor_api_mode or self.cortensor_api_mode
        if self.cortensor_api_key:
            cortensor_cfg.api_key = self.cortensor_api_key
        cortensor_cfg.session_id = self.session_ids[0] if self.session_ids else 101
        cortensor_cfg.session_ids = list(self.session_ids)
        cortensor_cfg.session_retry_rounds = self.session_retry_rounds
        cortensor_cfg.max_tokens = self.max_tokens
        cortensor_cfg.timeout_seconds = 30
        cortensor_cfg.precommit_timeout_seconds = 15
        cortensor_cfg.result_wait_attempts = 3
        cortensor_cfg.result_wait_interval_seconds = 0.05
        cortensor_cfg.tool_call_strategy = "hybrid"

        # Configure OpenMinion action_policy to enforce READ_ONLY auto-allow
        # and explicit approval_callback gating on WRITE_SAFE / dangerous tools.
        cfg.action_policy.allow_read_only_without_prompt = True
        cfg.action_policy.default_action = "require_confirm"
        cfg.action_policy.mode = "auto"

        return cfg
