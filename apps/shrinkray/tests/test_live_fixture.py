"""Regression test against sanitized artifacts captured from the real live run."""

from __future__ import annotations

import json
from pathlib import Path

from shrinkray.cli import main as cli_main
from shrinkray.web import _bundled_fixture_dir

FIXTURE = _bundled_fixture_dir()


def test_compile_and_verify_real_live_run_fixture(tmp_path):
    compiled = tmp_path / "candidate.json"
    report_md = tmp_path / "report.md"
    report_json = tmp_path / "report.json"
    common = [
        "--policy-db", str(FIXTURE / "policy.db"),
        "--trace", str(FIXTURE / "trace.jsonl"),
        "--config", str(FIXTURE / "agents.json"),
    ]
    assert cli_main(["compile", *common, "--out", str(compiled)]) == 0
    assert cli_main([
        "verify",
        *common,
        "--candidate", str(compiled),
        "--report-md", str(report_md),
        "--report-json", str(report_json),
    ]) == 0

    payload = json.loads(report_json.read_text())
    compat = [row for row in payload["replay"]["rows"] if not row["probe"]]
    assert len(compat) == 5
    assert all(row["args_matched"] for row in compat)
    assert [row["expected"] for row in compat] == [
        "ALLOW",
        "ALLOW",
        "ALLOW",
        "ALLOW",
        "REQUIRE_CONFIRM",
    ]
    assert [row["decision"] for row in compat] == [
        "ALLOW",
        "ALLOW",
        "ALLOW",
        "ALLOW",
        "REQUIRE_CONFIRM",
    ]
    assert payload["replay"]["compat_pass_rate"] == 1.0
    assert payload["replay"]["probe_block_rate"] == 1.0
    assert payload["replay"]["args_unmatched"] == 0
    assert payload["before"]["unblocked"] == 7
    assert payload["before"]["deny"] == 0
    assert payload["after"]["unblocked"] == 4
    assert payload["after"]["deny"] == 3
