"""Command-line behaviour that needs no OpenMinion runtime: input errors, exit codes, admit's refusals."""

import hashlib
import json
import os
from pathlib import Path

from typer.testing import CliRunner

from rehearsal.cli import app
from rehearsal.workspace import Workspace

runner = CliRunner()


def test_a_bad_plan_gets_one_clear_line_not_a_traceback(tmp_path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("skill: ../nowhere\ncases:\n  - id: a b\n    request: hi\n    expect: maybe\n", encoding="utf-8")
    out = runner.invoke(app, ["run", str(bad), "--stub"])
    assert out.exit_code == 2 and "Traceback" not in out.output
    assert "the plan is not valid" in out.output and "expect" in out.output
    assert len(out.output.strip().splitlines()) == 1   # not hard-wrapped, whatever the terminal width


def _report(tmp_path: Path, skill_md: Path, **over) -> str:
    data = {"verdict": "PASS", "mode": "live", "reasons": [], "skill_id": "plan-checkpoints",
            "skill_path": str(skill_md),
            "skill_sha256": hashlib.sha256(skill_md.read_bytes()).hexdigest() if skill_md.is_file() else "",
            "rehearsal_version": "0.1.1", "model": "m", "score": {}}
    data.update(over)
    path = tmp_path / f"report-{len(list(tmp_path.iterdir()))}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_admit_refuses_unverified_replays_and_missing_files(tmp_path, plan_checkpoints) -> None:
    skill_md = plan_checkpoints / "SKILL.md"
    replay = runner.invoke(app, ["admit", _report(tmp_path, skill_md, mode="replay", replay_matches=True), "--yes"])
    assert replay.exit_code == 1 and "replay only counts as evidence" in replay.output
    unsure = runner.invoke(app, ["admit", _report(tmp_path, skill_md, verdict="INCONCLUSIVE",
                                                  reasons=["2 pick(s) could not be read"]), "--yes"])
    assert unsure.exit_code == 1 and "did not pass" in unsure.output
    gone = runner.invoke(app, ["admit", _report(tmp_path, tmp_path / "moved" / "SKILL.md", skill_sha256=""), "--yes"])
    assert gone.exit_code == 1 and "not at" in gone.output and "Traceback" not in gone.output


def test_a_workspace_gives_the_environment_back(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "the-users-own")
    monkeypatch.delenv("OPENMINION_HOME", raising=False)
    ws = Workspace(tmp_path / "ws")
    ws.activate()
    assert os.environ["OPENMINION_HOME"] == str(ws.home)
    assert os.environ["OPENAI_COMPATIBLE_API_KEY"] == ws.local_key != "the-users-own"
    ws.close()
    assert os.environ["OPENAI_COMPATIBLE_API_KEY"] == "the-users-own" and "OPENMINION_HOME" not in os.environ


def test_scorecard_keeps_square_brackets_in_user_text() -> None:
    from rich.console import Console

    from rehearsal.report import render_check
    from rehearsal.runner import CheckReport, LoadCheck, SkillCheck

    load = LoadCheck(skill_id="s", version_hash="h", warnings=[], plain=[], units_total=2, units_stored=2)
    item = SkillCheck(path="p", title="Tick [x] boxes", skill_id="s", load=load, delivery_ratio=0.5,
                      missing=["check: Mark each item [done] when it passes."])
    console = Console(record=True, width=200)
    render_check(CheckReport(rehearsal_version="0", openminion_version="0", started_at="", run_dir="r", skills=[item]),
                 console)
    text = console.export_text()
    assert "Tick [x] boxes" in text and "Mark each item [done] when it passes." in text
