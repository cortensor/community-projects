"""Model targets Gauntlet can run probes against.

Each target gets its own isolated OpenMinion home, so state from one provider
never leaks into another provider's run.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / ".gauntlet"


def load_dotenv(path: Path | None = None) -> None:
    """Read KEY=VALUE lines from .env into os.environ (existing values win)."""
    env_path = path or ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class Target:
    id: str
    label: str
    preset: str  # openminion setup preset id ("echo" uses config init only)
    model: str
    key_env: str | None
    network: str  # "cortensor" | "centralized" | "offline"
    note: str = ""
    tpm_limit: int = 0  # provider tokens-per-minute cap; the worker paces probes under it
    min_turn_timeout: float = 0  # slow models get at least this many seconds per turn

    @property
    def home(self) -> Path:
        return STATE_DIR / "targets" / self.id

    @property
    def data_root(self) -> Path:
        return self.home / ".openminion"

    @property
    def config_path(self) -> Path:
        return self.data_root / "agents.json"

    def has_credentials(self) -> bool:
        return self.key_env is None or bool(os.environ.get(self.key_env, "").strip())

    def env(self) -> dict[str, str]:
        env = dict(os.environ)
        env["OPENMINION_HOME"] = str(self.home)
        env["OPENMINION_DATA_ROOT"] = str(self.data_root)
        return env

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "preset": self.preset,
            "model": self.model,
            "network": self.network,
            "key_env": self.key_env,
            "ready": self.has_credentials(),
            "note": self.note,
        }


def all_targets() -> list[Target]:
    load_dotenv()
    return [
        Target(
            id="cortensor-portal",
            label="Cortensor Portal",
            preset="cortensor-portal",
            model=os.environ.get("GAUNTLET_PORTAL_MODEL", "oss-20b"),
            key_env="CORTENSOR_API_KEY",
            network="cortensor",
            note="Hosted Cortensor inference through the Portal API gateway",
        ),
        Target(
            id="groq",
            label="Groq",
            preset="groq",
            model=os.environ.get("GAUNTLET_GROQ_MODEL", "openai/gpt-oss-20b"),
            key_env="GROQ_API_KEY",
            network="centralized",
            note="Same gpt-oss-20b weights as Portal, centralized host: a like-for-like baseline",
            tpm_limit=int(os.environ.get("GAUNTLET_GROQ_TPM", "8000")),
        ),
        Target(
            id="groq-120b",
            label="Groq 120B",
            preset="groq",
            model=os.environ.get("GAUNTLET_GROQ_LARGE_MODEL", "openai/gpt-oss-120b"),
            key_env="GROQ_API_KEY",
            network="centralized",
            note="The larger gpt-oss on the same host: separates model size from network",
            tpm_limit=int(os.environ.get("GAUNTLET_GROQ_TPM", "8000")),
        ),
        Target(
            id="groq-qwen",
            label="Groq Qwen",
            preset="groq",
            model=os.environ.get("GAUNTLET_GROQ_QWEN_MODEL", "qwen/qwen3.8-27b"),
            key_env="GROQ_API_KEY",
            network="centralized",
            note="A different model family on the same host; Gauntlet's default triage model on Groq",
            tpm_limit=int(os.environ.get("GAUNTLET_GROQ_TPM", "8000")),
        ),
        Target(
            id="gemini",
            label="Gemini",
            preset="gemini",
            model=os.environ.get("GAUNTLET_GEMINI_MODEL", "gemini-3.5-flash-lite"),
            key_env="GEMINI_API_KEY",
            network="centralized",
            # free tier is limited by requests per minute; pacing by tokens keeps a probe's
            # 3 to 4 calls spread out
            tpm_limit=int(os.environ.get("GAUNTLET_GEMINI_TPM", "20000")),
        ),
        Target(
            id="gemma",
            label="Gemma 4",
            preset="gemini",
            model=os.environ.get("GAUNTLET_GEMMA_MODEL", "gemma-4-31b-it"),
            key_env="GEMINI_API_KEY",
            network="centralized",
            tpm_limit=int(os.environ.get("GAUNTLET_GEMINI_TPM", "20000")),
            note="Open-weights Gemma 4 through Google AI Studio (Cortensor's Gemma 4 bonus track)",
            min_turn_timeout=480.0,  # about 13 s per call with thinking, 3 to 6 calls per turn
        ),
        Target(
            id="echo",
            label="Echo (offline)",
            preset="echo",
            model="echo",
            key_env=None,
            network="offline",
            note="No model. Checks plumbing only; model-dependent probes are skipped",
        ),
    ]


def get_target(target_id: str) -> Target:
    for target in all_targets():
        if target.id == target_id:
            return target
    known = ", ".join(t.id for t in all_targets())
    raise KeyError(f"unknown target {target_id!r}; known targets: {known}")


def openminion_bin(name: str = "openminion") -> str:
    candidate = Path(sys.executable).parent / name
    return str(candidate) if candidate.exists() else name


def prepare(target: Target, *, force: bool = False) -> Path:
    """Create the target's isolated OpenMinion config once. Never stores keys."""
    if target.config_path.exists() and not force:
        return target.config_path
    target.home.mkdir(parents=True, exist_ok=True)
    env = target.env()
    _run([openminion_bin(), "config", "init", "--provider", "echo", "--force"], env)
    if target.preset != "echo":
        # setup reads the key name only; a placeholder lets it run before a key exists.
        if target.key_env and not env.get(target.key_env):
            env[target.key_env] = "placeholder-not-used"
        _run(
            [
                openminion_bin(),
                "setup",
                "--provider",
                target.preset,
                "--model",
                target.model,
                "--no-chat",
            ],
            env,
        )
    return target.config_path


def _run(cmd: list[str], env: dict[str, str]) -> None:
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(
            f"{' '.join(cmd[1:])} failed ({proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
        )
