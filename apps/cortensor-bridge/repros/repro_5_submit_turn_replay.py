"""Repro 5: APIRuntime.submit_turn(deliver=False) silently replays Turn 1 on Turn 2+."""

from __future__ import annotations

import tempfile
from pathlib import Path

import openminion
from openminion.api import APIRuntime
from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config


def main() -> None:
    print(f"openminion={openminion.__version__}")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp = Path(td)
        cfg = OpenMinionConfig()
        cfg.agents["default"] = AgentProfileConfig(
            name="default",
            provider="echo",
            default_channel="console",
        )
        cfg.default_agent = "default"
        cfg.runtime.process_mode = "single-process"
        cfg.runtime.daemon_auto_start = False
        cfg.runtime.log_level = "ERROR"
        cfg.storage.path = str(tmp / "state.db")
        cfg_path = tmp / "agents.json"
        save_config(cfg, str(cfg_path))

        rt = APIRuntime.from_config_path(
            str(cfg_path),
            home_root=tmp / "home",
            data_root=tmp / "data",
        )
        try:
            r1 = rt.submit_turn(
                payload={"message": "alpha", "session_id": "s-replay", "deliver": False}
            ).result(timeout_s=15)
            r2 = rt.submit_turn(
                payload={"message": "beta", "session_id": "s-replay", "deliver": False}
            ).result(timeout_s=15)
            print("Turn 1:", repr(r1.final_text), "stats:", r1.stats)
            print(
                "Turn 2:",
                repr(r2.final_text),
                "replayed_response:",
                r2.metadata.get("replayed_response"),
                "stats:",
                r2.stats,
            )
        finally:
            rt.close()


if __name__ == "__main__":
    main()
