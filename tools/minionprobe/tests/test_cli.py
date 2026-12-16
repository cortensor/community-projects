"""CLI tests for MinionProbe Typer commands."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from minionprobe.cli import app

runner = CliRunner()


def test_cli_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "MinionProbe" in result.stdout
    assert "OpenMinion" in result.stdout


def test_cli_diagnose_static_only(broken_project_copy: Path, tmp_path: Path) -> None:
    out_file = tmp_path / "diag.json"
    result = runner.invoke(
        app,
        ["diagnose", str(broken_project_copy), "--static-only", "--output", str(out_file)],
    )
    assert result.exit_code == 0
    assert "BROKEN" in result.stdout
    payload = json.loads(out_file.read_text(encoding="utf-8"))
    assert payload["overall_status"] == "broken"
    assert payload["config_valid"] is False


def test_cli_patch_reject_and_approve_flags_mutually_exclusive(broken_project_copy: Path) -> None:
    result = runner.invoke(
        app,
        ["patch", str(broken_project_copy), "--mock", "--approve", "--reject"],
    )
    assert result.exit_code != 0


def test_patch_diff_masks_secrets_and_renders_shield_panels() -> None:
    import io

    from rich.console import Console

    from minionprobe.agent import compute_safe_field_diffs
    from minionprobe.models import PatchExecutionResult
    from minionprobe.reporting import render_patch_result

    secret_val = "sk-live-super-secret-value-99999"
    original = {
        "action_policy": {"mode": "yolo"},
        "gateway": {"api_turn_timeout_seconds": 2},
        "runtime": {"demo_mode": True},
        "providers": {"openai": {"api_key": secret_val, "api_key_env": "OPENAI_API_KEY"}},
    }
    updated = {
        "action_policy": {"mode": "ask"},
        "gateway": {"api_turn_timeout_seconds": 45},
        "runtime": {"demo_mode": False},
        "providers": {"openai": {"api_key": "", "api_key_env": "OPENAI_API_KEY"}},
    }
    diffs = compute_safe_field_diffs(original, updated)
    by_field = {d["field"]: d for d in diffs}
    assert by_field["action_policy.mode"] == {
        "field": "action_policy.mode",
        "before": '"yolo"',
        "after": '"ask"',
    }
    assert by_field["providers.openai.api_key"]["before"] == '"<masked>"'
    assert by_field["providers.openai.api_key"]["after"] == '"" (env: OPENAI_API_KEY)'
    assert secret_val not in json.dumps(diffs)

    # Render approved panel
    approved_stream = io.StringIO()
    approved_result = PatchExecutionResult(
        proposal_id="p1",
        tool_name="apply_config_patch",
        target_path="/tmp/agents.json",
        approval_requested=True,
        approved=True,
        applied=True,
        before_hash="aaaaaaaaaaaa0000",
        after_hash="bbbbbbbbbbbb1111",
        backup_path="/tmp/agents.json.20261216T000000Z.bak",
        recheck="healthy",
        verified=True,
        changes=["action_policy.mode"],
        field_diffs=diffs,
        before_status="broken",
        before_findings=4,
        after_findings=0,
        note="Verified backup and updated configuration.",
    )
    render_patch_result(Console(file=approved_stream, width=96), approved_result)
    approved_out = approved_stream.getvalue()
    assert "[APPROVED · ActionPolicy]" in approved_out
    assert '"<masked>"' in approved_out
    assert secret_val not in approved_out
    assert "BROKEN (4)" in approved_out and "HEALTHY (0)" in approved_out

    # Render rejected panel
    rejected_stream = io.StringIO()
    rejected_result = PatchExecutionResult(
        proposal_id="p2",
        tool_name="apply_config_patch",
        target_path="/tmp/agents.json",
        approval_requested=True,
        approved=False,
        applied=False,
        before_hash="aaaaaaaaaaaa0000",
        after_hash="aaaaaaaaaaaa0000",
        verified=True,
        note="Rejected. File unchanged.",
    )
    render_patch_result(Console(file=rejected_stream, width=96), rejected_result)
    rejected_out = rejected_stream.getvalue()
    assert "[BLOCKED · ActionPolicy]" in rejected_out
    assert "0 bytes modified" in rejected_out
    assert "aaaaaaaaaaaa → aaaaaaaaaaaa" in rejected_out

