"""Tests for provider switching, OpenMinion wiring, and resilient error handling."""

import json
from pathlib import Path
import shutil

from openminion import Agent, AgentOutputValidationError, ProviderError, TurnTimeoutError

from driftguard.agents import coordinator
from driftguard.agents.coordinator import AuditOptions, run_audit
from driftguard.agents.patch_handoff import create_patch_drafter_agent, create_patch_handoff
from driftguard.agents.provider_factory import resolve_provider_spec, write_agent_profile_config
from driftguard.agents.verifier_subagent import create_verifier_subagent
from driftguard.domain.models import DriftAuditReport

FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "sample_drifted_repo"


def test_writes_provider_configs_without_leaking_keys(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyFakeSecretNeverWrittenToDisk1234")
    for provider in ("gemini", "openai", "openrouter", "cortensor"):
        spec = resolve_provider_spec(provider)
        cfg_file = write_agent_profile_config(spec, tmp_path / f"{provider}.json")
        raw = cfg_file.read_text(encoding="utf-8")
        assert "AIzaSyFakeSecretNeverWrittenToDisk1234" not in raw
        parsed = json.loads(raw)
        assert spec.agent_id in parsed["agents"]
        assert "patch_drafter" in parsed["agents"]
        assert parsed["providers"][spec.sdk_provider]["api_key"] == ""


    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.apinex.bond/v1")
    openai_custom = resolve_provider_spec("openai", "free/claude-sonnet-4.6")
    assert openai_custom.base_url == "https://api.apinex.bond/v1"
    assert openai_custom.model == "free/claude-sonnet-4.6"
    custom_cfg = json.loads(write_agent_profile_config(openai_custom, tmp_path / "apinex.json").read_text(encoding="utf-8"))
    assert custom_cfg["providers"]["openai"]["base_url"] == "https://api.apinex.bond/v1"
    assert custom_cfg["providers"]["openai"]["api_key"] == ""


def test_real_openminion_handoff_and_subagent_wiring(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-dummy-wiring-test-key-0000")
    cfg = write_agent_profile_config(resolve_provider_spec("openai"), tmp_path / "agents.json")
    with create_patch_drafter_agent(config_path=str(cfg)) as drafter:
        handoff = create_patch_handoff(drafter)
        assert handoff.name == "transfer_to_patch_drafter"
        with Agent(
            name="coord-test",
            config_path=str(cfg),
            agent_id="drift_coordinator",
            handoffs=[handoff],
            output_type=DriftAuditReport,
        ) as parent:
            child = create_verifier_subagent(parent, timeout_seconds=45)
            assert "verify_cli_command" in child.tools


def test_handles_provider_and_validation_errors(tmp_path: Path, monkeypatch) -> None:
    repo_copy = tmp_path / "repo"
    shutil.copytree(FIXTURE_ROOT, repo_copy)

    for exc in (
        AgentOutputValidationError("bad json", raw_text="{invalid"),
        ProviderError(code="rate_limit", message="429 retry"),
        TurnTimeoutError("timed out"),
    ):
        def _fail(*args, _err=exc, **kwargs):
            raise _err

        monkeypatch.setattr(coordinator, "_execute_live_sdk_turn", _fail)
        out_dir = tmp_path / f"out_{type(exc).__name__}"
        opts = AuditOptions(
            repo_path=str(repo_copy),
            cli_binaries="samplecli",
            module_name="samplecli",
            offline=False,
            output_dir=str(out_dir),
        )
        report, trace = run_audit(opts)
        # Deterministic evidence is preserved even when the LLM call fails
        assert len(report.findings) == 3
        assert len(trace.errors) == 1
