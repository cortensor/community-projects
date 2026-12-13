"""Integration tests for CLI --help verification against drifted fixture."""

import json
from pathlib import Path

from driftguard.domain.models import VerdictStatus
from driftguard.tools.claim_scan_tool import scan_markdown_claims
from driftguard.tools.cli_verify_tool import verify_cli_command

FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "sample_drifted_repo"


def test_windows_utf8_help_parsing() -> None:
    scanned = json.loads(scan_markdown_claims(str(FIXTURE_ROOT), "docs", "samplecli"))
    assert scanned["total"] >= 5

    valid_res = json.loads(
        verify_cli_command(
            repo_path=str(FIXTURE_ROOT),
            module_name="samplecli",
            subcommand_args="inspect",
            claimed_command="samplecli inspect --name demo --format json",
            claim_id="valid-cli",
        )
    )
    assert valid_res["status"] == VerdictStatus.VERIFIED.value

    placeholder_res = json.loads(
        verify_cli_command(
            repo_path=str(FIXTURE_ROOT),
            module_name="samplecli",
            subcommand_args="inspect",
            claimed_command="samplecli inspect --name <project>",
            claim_id="placeholder-cli",
        )
    )
    assert placeholder_res["status"] == VerdictStatus.VERIFIED.value

    drifted_res = json.loads(
        verify_cli_command(
            repo_path=str(FIXTURE_ROOT),
            module_name="samplecli",
            subcommand_args="inspect",
            claimed_command="samplecli inspect demo --unknown-flag",
            claim_id="drifted-cli",
        )
    )
    assert drifted_res["status"] == VerdictStatus.DRIFT.value
    assert "--unknown-flag" in drifted_res["actual"]

    backslash_res = json.loads(
        verify_cli_command(
            repo_path=str(FIXTURE_ROOT),
            module_name="samplecli",
            subcommand_args="inspect\\",
            claimed_command="samplecli inspect --name demo \\",
            claim_id="backslash-cli",
        )
    )
    assert backslash_res["status"] in {VerdictStatus.VERIFIED.value, VerdictStatus.DRIFT.value}

    pos_fallback_res = json.loads(
        verify_cli_command(
            repo_path=str(FIXTURE_ROOT),
            module_name="samplecli",
            subcommand_args="inspect demo",
            claimed_command="samplecli inspect demo --unknown-flag",
            claim_id="pos-fallback-cli",
        )
    )
    assert pos_fallback_res["status"] == VerdictStatus.DRIFT.value
    assert "--unknown-flag" in pos_fallback_res["actual"]
