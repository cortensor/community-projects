"""Deterministic unit tests for Git, CI log, runbook, and OpenMinion config analyzers."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from runbook_sentinel.analyzers import (
    analyze_ci_log,
    analyze_git_repo,
    inspect_openminion_config,
    scan_text_for_secret_leaks,
    verify_runbook_markdown,
)
from runbook_sentinel.config_presets import write_agents_config


def _init_git_repo(repo: Path, *, commit_msg: str = "feat: add health endpoint") -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test Bot"], check=True)
    (repo / "app.py").write_text("print('ok')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "app.py"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", commit_msg], check=True)


def test_analyze_git_repo_clean_vs_risky_and_dirty(tmp_path: Path) -> None:
    clean_repo = tmp_path / "clean"
    _init_git_repo(clean_repo)
    clean_summary = analyze_git_repo(clean_repo)
    assert clean_summary.is_git_repo is True
    assert clean_summary.dirty_files == []
    assert clean_summary.risk_flags == []
    assert len(clean_summary.recent_commits) == 1

    risky_repo = tmp_path / "risky"
    _init_git_repo(risky_repo, commit_msg="hotfix: bypass retry guard")
    (risky_repo / ".env").write_text("TOKEN=should_flag\n", encoding="utf-8")
    risky_summary = analyze_git_repo(risky_repo)
    assert any(flag.startswith("risky_commit_message:") for flag in risky_summary.risk_flags)
    assert "sensitive_untracked_or_modified_file" in risky_summary.risk_flags
    assert "dotenv_file_present_in_repo" in risky_summary.risk_flags


def test_analyze_git_repo_missing_and_non_git(tmp_path: Path) -> None:
    missing = analyze_git_repo(tmp_path / "does_not_exist")
    assert missing.is_git_repo is False
    assert missing.risk_flags == ["target_directory_missing"]

    plain_dir = tmp_path / "plain"
    plain_dir.mkdir()
    non_git = analyze_git_repo(plain_dir)
    assert non_git.is_git_repo is False
    assert non_git.risk_flags == ["not_a_git_repository"]


def test_analyze_ci_log_extracts_failures_and_redacts_secrets() -> None:
    fake_openai = "sk-testsecretvalue1234567890abcdef"
    fake_bearer = "demo_bearer_secret_abcdef_9876543210"
    raw_log = "\n".join(
        [
            '  File "src/gateway.py", line 42, in call_upstream',
            "AssertionError: expected status 200 got 502",
            "FAILED tests/test_gateway.py::test_timeout - RuntimeError: boom",
            "ProviderError: HTTP 401 unauthorized",
            f"DEBUG header: Authorization: Bearer {fake_bearer}",
            f"OPENAI_API_KEY={fake_openai}",
        ]
    )

    findings, leaks = analyze_ci_log(raw_log, log_location="ci.log")
    categories = {item.category for item in findings}
    assert "python_exception" in categories
    assert "pytest_failure" in categories
    assert "provider_or_gateway_error" in categories
    assert any(item.severity == "critical" and item.signature == "HTTP 401" for item in findings)
    assert len(leaks) == 2

    serialized = json.dumps(
        {
            "findings": [f.model_dump() for f in findings],
            "leaks": [w.model_dump() for w in leaks],
        }
    )
    assert fake_openai not in serialized
    assert fake_bearer not in serialized

    direct_leaks = scan_text_for_secret_leaks(raw_log, location="ci.log")
    assert {w.pattern_id for w in direct_leaks} == {"generic_bearer_token", "openai_style_key"}


def test_verify_runbook_markdown_flags_missing_paths_and_env_drift(tmp_path: Path) -> None:
    repo = tmp_path / "svc"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "main.py").write_text(
        'import os\nKEY = os.getenv("CORTENSOR_ROUTER_URL", "http://127.0.0.1:8080")\n',
        encoding="utf-8",
    )
    (repo / ".env.example").write_text("OTHER_VAR=\n", encoding="utf-8")
    (repo / "README.md").write_text(
        "# Service\n\n```bash\nsource .venv/bin/activate\npython src/main.py\npython scripts/missing_deploy.py --check\n```\n",
        encoding="utf-8",
    )

    result = verify_runbook_markdown(repo, doc_file="README.md")
    assert result.commands_checked == 3
    assert result.missing_paths == ["scripts/missing_deploy.py"]
    assert result.missing_env_examples == ["CORTENSOR_ROUTER_URL"]
    assert result.undocumented_env_vars == ["CORTENSOR_ROUTER_URL"]
    assert "runbook_references_missing_paths:1" in result.drift_warnings
    assert "code_env_vars_missing_from_env_example:1" in result.drift_warnings

    missing_doc = verify_runbook_markdown(repo, doc_file="RUNBOOK.md")
    assert missing_doc.drift_warnings == ["missing_doc_file:RUNBOOK.md"]


def test_inspect_openminion_config_traps_and_valid_presets(tmp_path: Path, monkeypatch) -> None:
    bad_cfg = tmp_path / "bad_agents.json"
    bad_cfg.write_text(
        json.dumps(
            {
                "default_agent": "default",
                "agents": {"default": {"provider": "cortensor", "model": "wrong-place"}},
                "providers": {
                    "cortensor": {
                        "model": "gpt-oss-20b",
                        "timeout_seconds": 60,
                        "api_key": "inline-should-warn",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    bad = inspect_openminion_config(bad_cfg)
    assert bad.exists is True
    assert any("unsupported_agents_model_key_trap" in w for w in bad.warnings)
    assert any("cortensor_timeout_too_low:60" in w for w in bad.warnings)
    assert "inline_api_key_in_config_json: prefer env var via api_key_env" in bad.warnings

    monkeypatch.setenv("CORTENSOR_API_KEY", "test-only-dummy")
    good_cfg = write_agents_config(tmp_path / "good_agents.json", provider="cortensor-portal")
    good = inspect_openminion_config(good_cfg)
    assert good.exists is True
    assert good.warnings == []
    assert good.auth_env_name == "CORTENSOR_API_KEY"
    assert good.auth_env_configured is True

    missing = inspect_openminion_config(tmp_path / "nope.json")
    assert missing.exists is False
    assert missing.warnings == ["config_file_missing"]
