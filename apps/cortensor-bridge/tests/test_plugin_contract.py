"""Tests for the Cortensor Bridge OpenMinion local manifest plugin contract."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config
from openminion.modules.llm.providers.base import ProviderToolCall
from openminion.modules.tool.base import ToolExecutionContext

from cortensor_bridge.simulator import CortensorFaultSimulator
from cortensor_bridge.workbench import (
    build_bridge_runtime,
    collect_diagnostics,
    default_plugin_dir,
)


def _make_echo_config(tmp_path: Path) -> Path:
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
    return cfg_path


def test_plugin_discovery_readiness_and_diagnostics(tmp_path: Path) -> None:
    cfg_path = _make_echo_config(tmp_path)
    runtime = build_bridge_runtime(
        cfg_path,
        home_root=tmp_path / "home",
        data_root=tmp_path / "data",
        plugin_dir=default_plugin_dir(),
    )
    try:
        assert "cortensor_bridge" in runtime.plugins.manifest_ids()
        diag = collect_diagnostics(runtime)
        tools_by_name = {item["name"]: item for item in diag["plugin_tools"]}
        assert set(tools_by_name) == {
            "plugin.cortensor_bridge.probe_endpoint",
            "plugin.cortensor_bridge.check_tool_fidelity",
            "plugin.cortensor_bridge.audit_posture",
            "plugin.cortensor_bridge.write_cutover_profile",
        }
        assert tools_by_name["plugin.cortensor_bridge.probe_endpoint"]["scope"] == "READ_ONLY"
        assert (
            tools_by_name["plugin.cortensor_bridge.probe_endpoint"]["dependency_readiness"][0][
                "state"
            ]
            == "ready"
        )
        assert tools_by_name["plugin.cortensor_bridge.write_cutover_profile"]["dangerous"] is True
        assert len(diag["provider_capability_matrix"]) == 2
    finally:
        runtime.close()


def test_read_only_tools_and_dangerous_policy_gate(tmp_path: Path) -> None:
    cfg_path = _make_echo_config(tmp_path)
    runtime = build_bridge_runtime(
        cfg_path,
        home_root=tmp_path / "home",
        data_root=tmp_path / "data",
    )
    try:
        ctx = ToolExecutionContext(
            channel="console",
            target="test-user",
            session_id="plugin-contract-s1",
        )
        with CortensorFaultSimulator("healthy_portal") as sim:
            probe_batch = runtime.tools.execute_calls(
                [
                    ProviderToolCall(
                        name="plugin.cortensor_bridge.probe_endpoint",
                        arguments={"base_url": sim.openai_base_url, "model": "oss-20b"},
                        id="call-probe",
                    )
                ],
                context=ctx,
            )
            assert probe_batch.results[0].ok is True
            assert probe_batch.results[0].data["models_probe"]["status_code"] == 200
            assert probe_batch.results[0].data["completion_probe"]["status_code"] == 200

            fidelity_batch = runtime.tools.execute_calls(
                [
                    ProviderToolCall(
                        name="plugin.cortensor_bridge.check_tool_fidelity",
                        arguments={"base_url": sim.openai_base_url, "model": "oss-20b", "runs": 2},
                        id="call-fidelity",
                    )
                ],
                context=ctx,
            )
            assert fidelity_batch.results[0].ok is True
            assert fidelity_batch.results[0].data["valid_json_rate"] == 1.0
            assert fidelity_batch.results[0].data["poi_agreement_ratio"] == 1.0

        audit_batch = runtime.tools.execute_calls(
            [
                ProviderToolCall(
                    name="plugin.cortensor_bridge.audit_posture",
                    arguments={"config_path": str(cfg_path)},
                    id="call-audit",
                )
            ],
            context=ctx,
        )
        assert audit_batch.results[0].ok is True
        assert audit_batch.results[0].data["ready"] is True

        # Dangerous write tool requires confirmation when no approval callback grants it
        blocked = runtime.tools.execute_calls(
            [
                ProviderToolCall(
                    name="plugin.cortensor_bridge.write_cutover_profile",
                    arguments={"output_dir": str(tmp_path / "out")},
                    id="call-write-blocked",
                )
            ],
            context=ctx,
        )
        assert blocked.results[0].ok is False
        assert not (tmp_path / "out" / "agents.cortensor.json").exists()
    finally:
        runtime.close()


def test_write_cutover_profile_rejects_plaintext_secrets_and_creates_backup(
    tmp_path: Path,
) -> None:
    import importlib.util

    plugin_py = default_plugin_dir() / "cortensor_bridge.py"
    spec = importlib.util.spec_from_file_location("cortensor_bridge_plugin_test", plugin_py)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    out_dir = tmp_path / "cutover_out"
    for bad_prefix in ("gsk_fake_secret_prefix", "ctp_fake_portal_secret"):
        with pytest.raises(ValueError, match="secret-like"):
            mod.write_cutover_profile(
                {"output_dir": str(out_dir), "api_key_env": bad_prefix},
                None,
            )
        with pytest.raises(ValueError, match="environment variable name"):
            mod._auth_headers(bad_prefix)

    first = mod.write_cutover_profile(
        {
            "output_dir": str(out_dir),
            "target_mode": "cortensor-router",
            "base_url": "http://127.0.0.1:8080/api/v2/completions",
            "model": "gpt-oss-20b",
            "session_ids": [101, 102],
        },
        None,
    )
    cfg_file = Path(first["config_path"])
    assert cfg_file.exists()
    assert Path(first["env_example_path"]).exists()
    expected_sha = hashlib.sha256(cfg_file.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    assert first["config_sha256"] == expected_sha

    second = mod.write_cutover_profile(
        {
            "output_dir": str(out_dir),
            "target_mode": "cortensor-portal",
            "base_url": "https://api.cortensor.app/v1",
            "model": "oss-20b",
        },
        None,
    )
    backups = list(out_dir.glob("agents.cortensor.bak.*.json"))
    assert len(backups) == 1
    written = json.loads(Path(second["config_path"]).read_text(encoding="utf-8"))
    assert written["agents"]["default"]["provider"] == "openai"


def test_detect_envelope_findings_for_live_portal_quirks() -> None:
    import importlib.util

    plugin_py = default_plugin_dir() / "cortensor_bridge.py"
    spec = importlib.util.spec_from_file_location("cortensor_bridge_plugin_env", plugin_py)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    nested = json.dumps(
        {
            "status": "ok",
            "router_pool": "Managed router pool",
            "data": {"choices": [{"index": 0, "text": "OK", "finish_reason": "stop"}]},
        }
    )
    assert "nested_gateway_data_choices_envelope" in mod._detect_envelope_findings(
        nested, "application/json", "https://api.cortensor.app/v1/completions"
    )

    exhausted = json.dumps(
        {
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "length",
                    "message": {"content": "", "reasoning": "Thinking step 1..."},
                }
            ]
        }
    )
    assert "reasoning_budget_exhausted_empty_content" in mod._detect_envelope_findings(
        exhausted, "application/json", "https://api.cortensor.app/v1/chat/completions"
    )
