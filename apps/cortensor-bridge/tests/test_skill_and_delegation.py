"""Tests for SKILL.md validation, Handoff/subagent context, and MemoryBundle round-trip."""

from __future__ import annotations

from pathlib import Path

from openminion import MemoryBundle
from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config
from openminion.modules.skill.runtime.parser import build_recipe, parse_markdown

from cortensor_bridge.simulator import CortensorFaultSimulator
from cortensor_bridge.workbench import (
    build_bridge_runtime,
    default_skill_path,
    run_delegated_review,
)


def test_skill_markdown_parses_and_validates_recipe_cleanly(tmp_path: Path) -> None:
    cfg = OpenMinionConfig()
    cfg.agents["default"] = AgentProfileConfig(
        name="default",
        provider="echo",
        default_channel="console",
    )
    cfg.default_agent = "default"
    cfg.enabled_plugins = ["cortensor_bridge"]
    cfg.storage.path = str(tmp_path / "state.db")
    cfg.runtime.process_mode = "single-process"
    cfg.runtime.daemon_auto_start = False
    cfg_path = tmp_path / "agents.json"
    save_config(cfg, str(cfg_path))

    runtime = build_bridge_runtime(
        cfg_path,
        home_root=tmp_path / "home",
        data_root=tmp_path / "data",
    )
    try:
        known_tools = [item["name"] for item in runtime.tool_inventory_report(readiness=False)]
    finally:
        runtime.close()

    skill_text = default_skill_path().read_text(encoding="utf-8")
    fm, sections, summary, parse_warnings = parse_markdown(skill_text)
    assert parse_warnings == []
    assert "summary" in sections
    assert summary

    recipe, recipe_warnings = build_recipe(
        front_matter=fm,
        skill_name=str(fm["name"]),
        risk_class=str(fm["risk"]),
        known_tools=known_tools,
    )
    assert recipe is not None
    assert recipe_warnings == []
    assert [step.tool_id for step in recipe.steps] == [
        "plugin.cortensor_bridge.probe_endpoint",
        "plugin.cortensor_bridge.check_tool_fidelity",
        "plugin.cortensor_bridge.audit_posture",
        "plugin.cortensor_bridge.write_cutover_profile",
    ]


def test_delegated_review_subagent_and_memory_bundle_roundtrip(tmp_path: Path) -> None:
    cfg = OpenMinionConfig()
    cfg.agents["default"] = AgentProfileConfig(
        name="default",
        provider="echo",
        default_channel="console",
    )
    cfg.default_agent = "default"
    cfg.enabled_plugins = ["cortensor_bridge"]
    cfg.storage.path = str(tmp_path / "state.db")
    cfg.runtime.process_mode = "single-process"
    cfg.runtime.daemon_auto_start = False
    cfg_path = tmp_path / "agents.json"
    save_config(cfg, str(cfg_path))

    bundle_file = tmp_path / "memory_bundle.json"
    with CortensorFaultSimulator("healthy_portal") as sim:
        result = run_delegated_review(
            cfg_path,
            target_url=sim.openai_base_url,
            audit_config_path=cfg_path,
            home_root=tmp_path / "home",
            data_root=tmp_path / "data",
            session_id="delegate-coord-s1",
            memory_bundle_path=bundle_file,
        )

    assert result["coordinator_session_id"] == "delegate-coord-s1"
    ctx = result["subagent_context"]
    assert ctx["parent_agent_id"] == "cutover_coordinator"
    assert ctx["child_agent_id"] == "diagnostics_specialist"
    assert ctx["tool_allowlist"] == [
        "plugin.cortensor_bridge.probe_endpoint",
        "plugin.cortensor_bridge.audit_posture",
    ]
    assert bundle_file.exists()
    loaded = MemoryBundle.from_json(bundle_file.read_text(encoding="utf-8"))
    assert loaded.items[0]["session_id"] == "delegate-coord-s1"
