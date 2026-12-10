from __future__ import annotations

import json
from pathlib import Path

import pytest

from openminion_triage.cli import main
from openminion_triage.demo import OFFLINE_REPORT


def test_the_demo_runs_every_step_and_writes_a_receipt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reports = tmp_path / "reports"
    exit_code = main(
        [
            "demo",
            "--issue",
            "ISS-101",
            "--fixtures",
            str(Path(__file__).resolve().parents[1] / "fixtures" / "issues.json"),
            "--reports",
            str(reports),
        ]
    )
    output = capsys.readouterr().out
    assert exit_code == 0
    for step in ("step 1/5", "step 2/5", "step 3/5", "step 4/5", "step 5/5"):
        assert step in output
    assert "ISS-101" in output
    assert "mode     offline" in output
    assert "the echo provider answers with plain text" in output
    assert "## What worked" in output
    recorded_runs = json.loads(OFFLINE_REPORT.read_text(encoding="utf-8"))["summary"]["runs"]
    assert recorded_runs > 0
    assert f"- agent runs: {recorded_runs}" in output


def test_the_demo_receipt_is_valid_and_records_the_command_as_typed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reports = tmp_path / "reports"
    fixtures = str(Path(__file__).resolve().parents[1] / "fixtures" / "issues.json")
    main(["demo", "--issue", "ISS-102", "--fixtures", fixtures, "--reports", str(reports)])
    capsys.readouterr()
    receipts = sorted((reports / "runs").glob("ISS-102-*.json"))
    assert len(receipts) == 1
    payload = json.loads(receipts[0].read_text(encoding="utf-8"))
    assert payload["issue"]["id"] == "ISS-102"
    assert payload["mode"] == "offline"
    assert payload["receipt_version"] == 1
    assert payload["command"] == (
        f"openminion-triage demo --issue ISS-102 --fixtures {fixtures} --reports {reports}"
    )


def test_a_missing_live_config_falls_back_to_the_offline_provider(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main(
        [
            "demo",
            "--issue",
            "ISS-101",
            "--live",
            "--config",
            str(tmp_path / "does-not-exist.json"),
            "--fixtures",
            str(Path(__file__).resolve().parents[1] / "fixtures" / "issues.json"),
            "--reports",
            str(tmp_path / "reports"),
        ]
    )
    output = capsys.readouterr().out
    assert exit_code == 0
    assert "does not exist; falling back to the offline echo provider" in output
