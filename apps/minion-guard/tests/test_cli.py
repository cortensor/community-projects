"""CLI smoke tests for minion_guard."""

from __future__ import annotations

import json
from pathlib import Path

from minion_guard.cli import main


def test_cli_scan_local_on_sample_fixture(capsys) -> None:
    fixture_dir = Path(__file__).resolve().parents[1] / "fixtures" / "sample_cortensor_app"
    rc = main(["scan-local", str(fixture_dir)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["layout"]["ok"] is True
    assert out["secrets"]["finding_count"] >= 2
    assert out["config"]["warning_count"] >= 2


def test_cli_doctor_json_outputs_valid_json(capsys) -> None:
    rc = main(["doctor", "--provider", "openai", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["provider"]["provider"] == "openai"


def test_cli_audit_exits_2_when_credentials_missing(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    rc = main(["audit", str(tmp_path), "--provider", "anthropic", "--approve-writes"])
    assert rc == 2
