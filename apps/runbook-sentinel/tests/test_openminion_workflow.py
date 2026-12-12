"""End-to-end OpenMinion 0.1.26 SDK integration and live opt-in tests."""

from __future__ import annotations

import json
import os
import subprocess
import urllib.request
from pathlib import Path

import pytest
from openminion.modules.memory.portability import import_bundle, load_bundle

from runbook_sentinel import RunbookSentinel, build_agents_config, write_agents_config
from runbook_sentinel.analyzers import inspect_openminion_config
from runbook_sentinel.evidence import EvidenceLedger
from runbook_sentinel.mock_gateway import LocalWireMockServer
from runbook_sentinel.tools import build_sentinel_toolkit


def _create_sample_incident_repo(root: Path) -> tuple[Path, Path]:
    repo = root / "incident-repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "src" / "gateway.py").write_text(
        'import os\nURL = os.getenv("CORTENSOR_ROUTER_URL", "http://127.0.0.1:8080")\n',
        encoding="utf-8",
    )
    (repo / ".env.example").write_text("CORTENSOR_API_KEY=\n", encoding="utf-8")
    (repo / "README.md").write_text(
        "# Service\n\n```bash\npython scripts/check_router.py\n```\n",
        encoding="utf-8",
    )
    (repo / ".openminion").mkdir()
    (repo / ".openminion" / "agents.json").write_text(
        json.dumps(
            {
                "default_agent": "default",
                "agents": {"default": {"provider": "cortensor", "model": "ignored-field"}},
                "providers": {"cortensor": {"model": "gpt-oss-20b", "timeout_seconds": 60}},
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "ci@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "CI"], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "hotfix: bypass retry"], check=True)

    ci_log = repo / "ci.log"
    ci_log.write_text(
        "\n".join(
            [
                '  File "tests/test_gateway.py", line 9, in test_router',
                "FAILED tests/test_gateway.py::test_router - AssertionError: expected 200 got 502",
                "ProviderError: HTTP 502 gateway_timeout",
                "DEBUG Authorization: Bearer demo_test_token_1234567890abcdef",
            ]
        ),
        encoding="utf-8",
    )
    return repo, ci_log


@pytest.mark.parametrize(
    "preset",
    [
        "cortensor-portal",
        "cortensor-router",
        "gemini",
        "openai",
        "openrouter",
        "groq",
        "ollama",
        "echo",
    ],
)
def test_config_presets_avoid_profile_and_model_traps(tmp_path: Path, monkeypatch, preset: str) -> None:
    for env_name in (
        "CORTENSOR_API_KEY",
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "OPENROUTER_API_KEY",
        "GROQ_API_KEY",
    ):
        monkeypatch.setenv(env_name, "dummy-test-key")
    payload = build_agents_config(provider=preset, storage_path=tmp_path / f"{preset}.db")
    assert payload["default_agent"] == "default"
    assert "name" not in payload["agents"]["default"]
    assert "model" not in payload["agents"]["default"]
    assert payload["runtime"]["process_mode"] == "single-process"
    assert payload["action_policy"]["mode"] == "enforce_safe"

    cfg_path = write_agents_config(tmp_path / f"{preset}.json", provider=preset)
    finding = inspect_openminion_config(cfg_path)
    assert finding.exists is True
    assert finding.warnings == []


def test_toolkit_path_confinement_blocks_traversal(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    toolkit = build_sentinel_toolkit(ledger=EvidenceLedger(), repo_root=repo)
    with pytest.raises(ValueError, match="escapes allowed root"):
        toolkit.inspect_git_history(repo_path="../outside")
    with pytest.raises(ValueError, match="escapes allowed root"):
        toolkit.triage_ci_log(log_path="/etc/passwd")


def test_openminion_full_sdk_workflow_deny_recover_subagent_allow_stream_bundle(
    tmp_path: Path, monkeypatch
) -> None:
    repo, ci_log = _create_sample_incident_repo(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-local-wire-key")

    with LocalWireMockServer(inject_ungrounded_once=False) as server:
        # Verify Cortensor raw completion mock endpoint is also served cleanly
        req = urllib.request.Request(
            server.cortensor_completion_url,
            data=json.dumps({"model": "gpt-oss-20b", "prompt": "ping"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            cortensor_resp = json.loads(resp.read().decode("utf-8"))
        assert cortensor_resp["choices"][0]["finish_reason"] == "stop"

        cfg_path = write_agents_config(
            tmp_path / "agents.json",
            provider="openai",
            model="local-wire-test",
            base_url=server.base_url,
            api_key_env="OPENAI_API_KEY",
            timeout_seconds=30,
            storage_path=tmp_path / "om_storage.db",
        )

        with RunbookSentinel(
            config_path=cfg_path,
            home_root=tmp_path / "om_home",
            data_root=tmp_path / "om_data",
            db_path=tmp_path / "app_state.db",
        ) as sentinel:
            denied_out = tmp_path / "out_denied"
            denied = sentinel.run_triage(
                repo_path=repo,
                ci_log_path=ci_log,
                output_dir=denied_out,
                request_id="test-deny-1",
                session_id="test-sess-deny",
                approval_callback=lambda *_args: False,
                run_followup_stream=False,
                save_memory_bundle=False,
            )
            assert denied.write_approved is False
            assert not (denied_out / "remediation_report.md").exists()
            assert denied.report.verdict == "BLOCK"
            assert denied.evidence_count == 4

            # Arm one-shot ungrounded draft injection -> must trigger correction turn
            server.state.inject_ungrounded_once = True
            allowed_out = tmp_path / "out_allowed"
            approved = sentinel.run_triage(
                repo_path=repo,
                ci_log_path=ci_log,
                output_dir=allowed_out,
                request_id="test-allow-1",
                session_id="test-sess-allow",
                approval_callback=lambda *_args: True,
                run_followup_stream=True,
                save_memory_bundle=True,
            )
            assert approved.report.verdict == "BLOCK"
            assert approved.report.grounded is True
            assert approved.report.fallback_used is False
            assert approved.report.verified_by_subagent is True
            assert "unknown_evidence_ref:ev-999-missing" in approved.grounding_reasons
            assert "unobserved_commit_sha:deadbeef99" in approved.grounding_reasons
            assert "unobserved_identifier:FAKE_UNOBSERVED_VAR" in approved.grounding_reasons
            assert approved.write_approved is True
            assert (allowed_out / "remediation_report.md").exists()
            assert (allowed_out / "triage_summary.json").exists()
            assert "final_text" in approved.followup_chunks
            assert approved.memory_bundle_path
            loaded_bundle = load_bundle(Path(approved.memory_bundle_path))
            imported = import_bundle(loaded_bundle, trust_mode="candidate")
            assert imported["item_count"] >= 5


def test_cli_verify_config_and_triage_echo_keeps_repo_clean(tmp_path: Path) -> None:
    from runbook_sentinel.cli import main as cli_main

    repo, _ci_log = _create_sample_incident_repo(tmp_path)
    good_cfg = write_agents_config(
        tmp_path / "cli_echo.json",
        provider="echo",
        storage_path=tmp_path / "cli_echo.db",
    )
    assert cli_main(["verify-config", "--config", str(good_cfg)]) == 0
    assert cli_main(["verify-config", "--config", str(repo / ".openminion" / "agents.json")]) == 1

    out_dir = tmp_path / "cli_out"
    rc = cli_main(
        [
            "triage",
            "--repo",
            str(repo),
            "--provider",
            "echo",
            "--out",
            str(out_dir),
            "--yes",
        ]
    )
    assert rc == 0
    assert (out_dir / "incident_memory_bundle.json").exists()
    assert not (repo / ".runbook_sentinel").exists()


def test_echo_provider_fallback_workflow(tmp_path: Path) -> None:
    repo, ci_log = _create_sample_incident_repo(tmp_path)
    cfg_path = write_agents_config(
        tmp_path / "echo_agents.json",
        provider="echo",
        storage_path=tmp_path / "echo_om.db",
    )
    with RunbookSentinel(
        config_path=cfg_path,
        home_root=tmp_path / "om_home",
        data_root=tmp_path / "om_data",
        db_path=tmp_path / "echo_app.db",
    ) as sentinel:
        out = sentinel.run_triage(
            repo_path=repo,
            ci_log_path=ci_log,
            output_dir=tmp_path / "echo_out",
            request_id="echo-req-1",
            session_id="echo-sess-1",
            approval_callback=lambda *_args: True,
            run_followup_stream=False,
            save_memory_bundle=True,
        )
    assert out.report.verdict == "BLOCK"
    assert out.report.fallback_used is True
    assert out.report.grounded is True
    assert out.evidence_count == 4


@pytest.mark.live
def test_live_provider_smoke(tmp_path: Path) -> None:
    live_cfg = os.getenv("OPENMINION_LIVE_CONFIG", "").strip()
    if not live_cfg and not os.getenv("CORTENSOR_API_KEY", "").strip():
        pytest.skip("Set OPENMINION_LIVE_CONFIG or CORTENSOR_API_KEY to run live provider tests.")

    repo, ci_log = _create_sample_incident_repo(tmp_path)
    cfg_path = (
        Path(live_cfg).expanduser().resolve()
        if live_cfg
        else write_agents_config(
            tmp_path / "live_agents.json",
            provider=os.getenv("RUNBOOK_SENTINEL_PROVIDER", "cortensor-portal"),
            model=os.getenv("RUNBOOK_SENTINEL_MODEL") or None,
            storage_path=tmp_path / "live_om.db",
        )
    )
    with RunbookSentinel(
        config_path=cfg_path,
        home_root=tmp_path / "om_home",
        data_root=tmp_path / "om_data",
        db_path=tmp_path / "live_app.db",
    ) as sentinel:
        out = sentinel.run_triage(
            repo_path=repo,
            ci_log_path=ci_log,
            output_dir=tmp_path / "live_out",
            approval_callback=lambda *_args: True,
            timeout_seconds=180.0,
        )
    assert out.report.verdict in {"BLOCK", "WARN", "PASS"}
    assert out.evidence_count == 4
