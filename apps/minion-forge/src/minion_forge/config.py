"""Configuration loading, OpenMinionConfig construction, and secret redaction."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from dotenv import load_dotenv
from openminion import OpenMinionConfig
from openminion.base.config import AgentProfileConfig, save_config

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent.parent
DEFAULT_RUNS_DIR = (
    (Path.cwd() / "runs")
    if "site-packages" in str(PACKAGE_ROOT)
    else (PROJECT_ROOT / "runs")
)
DEFAULT_AUDIT_REPORT_PATH = DEFAULT_RUNS_DIR / "audit_report.json"
DEFAULT_SAMPLE_TRACE_PATH = DEFAULT_RUNS_DIR / "sample_trace.json"

_SECRET_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_-]{10,}|[0-9a-f]{32}\.[A-Za-z0-9]{10,}|Bearer\s+[A-Za-z0-9._-]{12,})"
)


@dataclass(frozen=True)
class ForgeSettings:
    """Resolved runtime settings for a MinionForge run."""

    mode: str  # "live" or "echo"
    provider: str
    model: str
    base_url: str
    api_key: str
    runs_dir: Path
    tool_call_strategy: str = "hybrid"

    def sanitized_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url if self.mode == "live" else "",
            "api_key_configured": bool(self.api_key),
            "tool_call_strategy": self.tool_call_strategy,
        }


def redact_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    """Mask known API keys or token-like strings from logs and trace artifacts."""
    cleaned = text
    for secret in extra_secrets:
        if secret and len(secret) >= 6:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return _SECRET_PATTERN.sub("[REDACTED]", cleaned)


def redact_paths(text: str, *, extra_roots: tuple[Path, ...] = ()) -> str:
    """Replace local user/home/workspace/temp paths with portable placeholders."""
    candidates: list[tuple[Path, str]] = [
        *((root, "<RUN_DIR>") for root in extra_roots),
        (PROJECT_ROOT, "<WORKSPACE>"),
        (Path(tempfile.gettempdir()), "<TEMP>"),
        (Path.home(), "<HOME>"),
    ]
    replacements: list[tuple[str, str]] = []
    for path_obj, placeholder in candidates:
        try:
            resolved = str(path_obj.resolve())
        except Exception:
            resolved = str(path_obj)
        for variant in (
            resolved,
            resolved.replace("\\", "/"),
            resolved.replace("\\", "\\\\"),
        ):
            if variant and len(variant) >= 3:
                replacements.append((variant, placeholder))

    # Apply longest prefixes first so <WORKSPACE> / <TEMP> win over <HOME>.
    replacements.sort(key=lambda item: len(item[0]), reverse=True)
    cleaned = text
    for raw_prefix, placeholder in replacements:
        cleaned = cleaned.replace(raw_prefix, placeholder)
    return cleaned


def load_forge_settings(
    *,
    mode: str = "auto",
    model_override: str | None = None,
    base_url_override: str | None = None,
    runs_dir: Path | None = None,
    env_file: Path | None = None,
) -> ForgeSettings:
    """Resolve settings from `.env` and process environment without leaking secrets."""
    candidate_env = env_file or (PROJECT_ROOT / ".env")
    if candidate_env.exists():
        load_dotenv(candidate_env, override=False)

    api_key = (
        os.getenv("ZHIPU_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or os.getenv("CORTENSOR_API_KEY")
        or os.getenv("OPENROUTER_API_KEY")
        or ""
    ).strip()
    base_url = (
        base_url_override
        or os.getenv("OPENAI_BASE_URL")
        or "https://open.bigmodel.cn/api/paas/v4"
    ).strip()
    model = (
        model_override
        or os.getenv("MINION_FORGE_MODEL")
        or "glm-4-flash"
    ).strip()

    normalized_mode = mode.strip().lower()
    if normalized_mode == "auto":
        normalized_mode = "live" if api_key else "echo"
    if normalized_mode not in {"live", "echo"}:
        raise ValueError(f"Unsupported mode {mode!r}; expected 'auto', 'live', or 'echo'.")
    if normalized_mode == "live" and not api_key:
        raise ValueError(
            "Live mode requires ZHIPU_API_KEY or OPENAI_API_KEY (set in .env or environment)."
        )

    if normalized_mode == "echo":
        return ForgeSettings(
            mode="echo",
            provider="echo",
            model="echo",
            base_url="",
            api_key="",
            runs_dir=(runs_dir or DEFAULT_RUNS_DIR).resolve(),
            tool_call_strategy="hybrid",
        )

    return ForgeSettings(
        mode="live",
        provider="openai",
        model=model,
        base_url=base_url,
        api_key=api_key,
        runs_dir=(runs_dir or DEFAULT_RUNS_DIR).resolve(),
        tool_call_strategy="hybrid",
    )


def build_openminion_config(
    settings: ForgeSettings,
    *,
    persist_dir: Path | None = None,
) -> OpenMinionConfig:
    """Build an OpenMinionConfig for builder & verifier profiles."""
    if settings.mode == "echo":
        cfg = OpenMinionConfig(
            agents={
                "default": AgentProfileConfig(
                    name="default",
                    role="MinionForge Builder & Orchestrator",
                    provider="echo",
                ),
                "verifier": AgentProfileConfig(
                    name="verifier",
                    role="MinionForge Sandboxed Plugin Verifier",
                    provider="echo",
                ),
            },
            default_agent="default",
        )
    else:
        cfg = OpenMinionConfig(
            agents={
                "default": AgentProfileConfig(
                    name="default",
                    role="MinionForge Builder & Orchestrator",
                    provider=settings.provider,
                ),
                "verifier": AgentProfileConfig(
                    name="verifier",
                    role="MinionForge Sandboxed Plugin Verifier",
                    provider=settings.provider,
                ),
            },
            default_agent="default",
        )
        cfg.providers.openai.api_key = settings.api_key
        cfg.providers.openai.base_url = settings.base_url
        cfg.providers.openai.model = settings.model
        cfg.providers.openai.tool_call_strategy = settings.tool_call_strategy
        cfg.providers.openai.timeout_seconds = 90

    if persist_dir is not None:
        cfg_dir = persist_dir / ".openminion"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        # Never write live API keys to disk config; keep api_key_env reference only.
        disk_cfg = OpenMinionConfig(
            agents=cfg.agents,
            default_agent=cfg.default_agent,
        )
        disk_cfg.providers.openai.base_url = cfg.providers.openai.base_url
        disk_cfg.providers.openai.model = cfg.providers.openai.model
        save_config(disk_cfg, cfg_dir / "agents.json")

    return cfg
