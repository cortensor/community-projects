"""Tests for replay fidelity, offline CLI behavior, and demo outcomes."""

import json
from pathlib import Path
import subprocess
import sys

from claim_ledger.cli import main
from claim_ledger.demo import write_demo_fixtures
from claim_ledger.replay import validate_capture


def _capture() -> dict[str, object]:
    return {
        "schema_version": 1,
        "model_run": True,
        "claims": [{"claim_id": "C001", "text": "The trial enrolled 180 participants."}],
    }


def test_replay_is_deterministic_and_rejects_forged_live_metadata(tmp_path):
    capture = tmp_path / "capture.json"
    capture.write_text(json.dumps(_capture()), encoding="utf-8")
    source = tmp_path / "source.txt"
    source.write_text("The trial enrolled 180 participants.", encoding="utf-8")
    outputs = [tmp_path / "one.json", tmp_path / "two.json"]
    for output in outputs:
        assert main([
            "audit", "--claim", "The trial enrolled 180 participants.",
            "--source", str(source), "--output", str(output),
            "--replay", str(capture), "--approve",
        ]) == 0
    first, second = [json.loads(path.read_text(encoding="utf-8")) for path in outputs]
    assert first["verdicts"] == second["verdicts"]
    assert first["evidence_mode"] == second["evidence_mode"] == "replay"
    assert first["model_run"] is False
    assert first["sources"] == second["sources"]


def test_replay_capture_must_record_a_prior_model_run():
    capture = _capture()
    capture["model_run"] = False
    import pytest

    with pytest.raises(ValueError, match="real model run"):
        validate_capture(capture)


def test_audit_without_approval_does_not_write(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("A cited fact.", encoding="utf-8")
    output = tmp_path / "audit.json"
    assert main([
        "audit", "--claim", "A cited fact.", "--source", str(source),
        "--output", str(output), "--replay", str(_write_capture(tmp_path)),
    ]) == 0
    assert not output.exists()


def _write_capture(tmp_path: Path) -> Path:
    capture = tmp_path / "capture.json"
    capture.write_text(json.dumps(_capture()), encoding="utf-8")
    return capture


def test_demo_has_supported_contradicted_and_uncertain_claims(tmp_path):
    assert main(["demo", "--output-dir", str(tmp_path)]) == 0
    summary = json.loads((tmp_path / "demo-summary.json").read_text(encoding="utf-8"))
    assert [row["status"] for row in summary["results"]] == [
        "contradicted", "supported", "uncertain"
    ]
    assert summary["evidence_mode"] == "replay"
    assert summary["model_run"] is False
    assert not (tmp_path / "audit.json").exists()
    assert main(["demo", "--approve", "--output-dir", str(tmp_path)]) == 0
    assert (tmp_path / "audit.json").exists()


def test_cli_module_runs_offline(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "claim_ledger", "demo", "--output-dir", str(tmp_path)],
        check=False, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert '"model_run": false' in result.stdout
