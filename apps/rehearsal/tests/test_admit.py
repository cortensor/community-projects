"""`rehearse admit` against a throwaway OpenMinion home (never the user's own)."""

import hashlib
import json

import pytest
from typer.testing import CliRunner

from rehearsal.cli import app
from rehearsal.recorder import Recorder
from rehearsal.stub import StubModel
from rehearsal.workspace import Workspace

pytestmark = pytest.mark.slow


def _report(tmp_path, skill_md, **over) -> str:
    data = {"verdict": "PASS", "mode": "live", "reasons": [], "skill_id": "plan-checkpoints",
            "skill_path": str(skill_md), "skill_sha256": hashlib.sha256(skill_md.read_bytes()).hexdigest(),
            "rehearsal_version": "0.1.0", "model": "gpt-oss-120b",
            "score": {"trigger_accuracy": 0.875, "checks_pass_rate": 0.8}}
    data.update(over)
    path = tmp_path / f"report-{len(over)}.json"
    path.write_text(json.dumps(data))
    return str(path)


def test_admit_only_passing_reports(tmp_path, plan_checkpoints, monkeypatch) -> None:
    rec = Recorder(responder=StubModel())
    url = rec.start()
    try:
        ws = Workspace(tmp_path / "home")
        for key, value in ws.env().items():  # monkeypatch restores the real environment afterwards
            monkeypatch.setenv(key, value)
        ws.configure(base_url=url, model="stub")
        skill_md = plan_checkpoints / "SKILL.md"
        runner = CliRunner()

        failed = runner.invoke(app, ["admit", _report(tmp_path, skill_md, verdict="FAIL", reasons=["x"]), "--yes"])
        assert failed.exit_code == 1 and "did not pass" in failed.output
        stub = runner.invoke(app, ["admit", _report(tmp_path, skill_md, mode="stub", x=1), "--yes"])
        assert stub.exit_code == 1 and "stub" in stub.output
        stale = runner.invoke(app, ["admit", _report(tmp_path, skill_md, skill_sha256="0" * 64, x=1, y=2), "--yes"])
        assert stale.exit_code == 1 and "changed since" in stale.output

        first = runner.invoke(app, ["admit", _report(tmp_path, skill_md), "--yes"])
        assert first.exit_code == 0, first.output
        assert "admitted" in first.output
        shown = ws.show("plan-checkpoints")
        assert shown.get("status") == "verified"

        # A plan names its skill relative to itself (`../skills/...`), and OpenMinion's ingest refuses paths
        # containing "..", so admit has to resolve the path first. This one also replaces the active version.
        dotted = plan_checkpoints.parent / ".." / plan_checkpoints.parent.name / plan_checkpoints.name / "SKILL.md"
        assert ".." in str(dotted) and dotted.is_file()
        again = runner.invoke(app, ["admit", _report(tmp_path, dotted), "--yes"])
        assert again.exit_code == 0, again.output
    finally:
        rec.stop()
