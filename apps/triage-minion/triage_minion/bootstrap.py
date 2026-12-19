"""Create a credential-free OpenMinion runtime config if the project has none.

`openminion config init --provider echo` does the same thing from the CLI; doing
it here keeps `python -m triage_minion.cli` runnable straight after install.
"""
from __future__ import annotations

from pathlib import Path

CONFIG_REL = Path(".openminion") / "agents.json"


def ensure_config(root: str | Path = ".", provider: str = "echo") -> Path:
    from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config

    root = Path(root).resolve()
    path = root / CONFIG_REL
    if path.exists():
        return path
    cfg = OpenMinionConfig()
    cfg.agents = {
        "openminion": AgentProfileConfig(
            name="openminion", provider=provider, default_channel="console"
        )
    }
    cfg.runtime.demo_mode = provider == "echo"
    cfg.storage.path = str(root / ".openminion" / "state" / "openminion.db")
    save_config(cfg, path)
    return path
