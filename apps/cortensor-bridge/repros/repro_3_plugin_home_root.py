"""Repro 3: Local manifest plugin discovery ignores APIRuntime(..., home_root=...) and tests plugin tool execution on Windows."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import openminion
from openminion import Agent
from openminion.api import APIRuntime
from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config


PLUGIN_PY = '''from pydantic import BaseModel
from openminion.tools import (
    Plugin,
    ToolDecl,
    ToolFamilySpec,
    build_registrar,
)


class PingArgs(BaseModel):
    value: str


def ping(args, context):
    del context
    return {"pong": args["value"]}


REGISTRAR = build_registrar(
    ToolFamilySpec(
        module_id="repro.homeplug",
        tools=(
            ToolDecl(
                name="plugin.repro.homeplug.ping",
                args_model=PingArgs,
                handler=ping,
                description="Echo ping value.",
                min_scope="READ_ONLY",
                idempotent=True,
            ),
        ),
    )
)


class HomePlugPlugin(Plugin):
    name = "repro-homeplug"
'''


def write_plugin(plugin_dir: Path) -> None:
    plugin_dir.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "homeplug.py").write_text(PLUGIN_PY, encoding="utf-8")
    (plugin_dir / "homeplug.manifest.json").write_text(
        json.dumps(
            {
                "id": "repro.homeplug",
                "name": "HomePlug Repro",
                "version": "0.1.0",
                "contract_version": "1",
                "description": "Minimal manifest plugin.",
                "config_schema": {"type": "object"},
                "trust_tier": "local-dev",
                "requested_capabilities": [],
                "provenance": {"source": "local-path", "verified": False},
            }
        ),
        encoding="utf-8",
    )


def main() -> None:
    print(f"openminion={openminion.__version__}")
    prev = os.environ.pop("OPENMINION_PLUGIN_PATHS", None)
    try:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home = root / "isolated_home"
            data = root / "isolated_data"
            plugin_dir = home / "src" / "openminion" / "extensions" / "custom" / "homeplug"
            write_plugin(plugin_dir)

            cfg = OpenMinionConfig()
            cfg.agents["default"] = AgentProfileConfig(
                name="default",
                provider="echo",
                default_channel="console",
            )
            cfg.default_agent = "default"
            cfg.storage.path = str(root / "state.db")
            cfg.enabled_plugins = ["repro.homeplug"]
            cfg_path = root / "agents.json"
            save_config(cfg, str(cfg_path))

            # 3a: Without OPENMINION_PLUGIN_PATHS, home_root default discovery root should be checked, not CWD
            try:
                rt = APIRuntime.from_config_path(str(cfg_path), home_root=home, data_root=data)
                print("3a UNEXPECTED OK: loaded plugins=", rt.plugins.manifest_ids())
                rt.close()
            except Exception as exc:
                print(f"3a RAISED {type(exc).__name__}: {exc}")

            # 3b: With OPENMINION_PLUGIN_PATHS set, test if plugin tool appears in inventory & executes via submit_turn
            os.environ["OPENMINION_PLUGIN_PATHS"] = str(plugin_dir)
            rt2 = APIRuntime.from_config_path(str(cfg_path), home_root=home, data_root=data)
            try:
                inv = [x["name"] for x in rt2.tool_inventory_report() if x["name"].startswith("plugin.")]
                print("3b with OPENMINION_PLUGIN_PATHS -> manifest_ids=", rt2.plugins.manifest_ids(), "tools=", inv)
                handle = rt2.submit_turn(
                    payload={
                        "message": "ping",
                        "session_id": "plug-s1",
                        "forced_tools": ["plugin.repro.homeplug.ping"],
                    }
                )
                resp = handle.result()
                print("3b submit_turn result errors=", resp.errors, "final_text=", repr(resp.final_text), "stats=", resp.stats)
            finally:
                rt2.close()
    finally:
        if prev is not None:
            os.environ["OPENMINION_PLUGIN_PATHS"] = prev
        else:
            os.environ.pop("OPENMINION_PLUGIN_PATHS", None)


if __name__ == "__main__":
    main()
