"""The command line, offline: what a new user sees on the first run (no model, no network)."""

from __future__ import annotations

import json

from cortensor_starter.cli import main
from cortensor_starter.paths import StarterPaths

SESSION_ERROR = "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"


def test_first_run_offline(project: StarterPaths, capsys):
    assert main(["init", "--offline"]) == 0
    out = capsys.readouterr().out
    assert "in-process, no daemon" in out and "offline" in out

    assert main(["explain", "--profile", "offline", "--offline-issues", SESSION_ERROR]) == 0
    out = capsys.readouterr().out
    assert "Closest known issues (bundled snapshot, no model yet):" in out
    assert "#603" in out
    assert "The wiring works" in out
    assert "explain/check" in out and "(attempt 2)" not in out  # no retries on echo

    assert main(["receipts", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 1 and rows[0]["profile"] == "offline"


def test_explain_needs_init_first(project: StarterPaths, capsys):
    assert main(["explain", "--profile", "offline", "--offline-issues", SESSION_ERROR]) == 2
    assert "starter init" in capsys.readouterr().out


def test_doctor_offline_json_lists_every_check(project: StarterPaths, capsys):
    main(["init", "--offline"])
    capsys.readouterr()
    main(["doctor", "--offline", "--json"])
    checks = json.loads(capsys.readouterr().out)
    names = {check["name"] for check in checks}
    assert {"Python", "Project config"} <= names
    assert all(check["status"] in {"ok", "warn", "fail", "info"} for check in checks)


def test_a_next_step_the_issue_shows_failing_is_flagged_under_it(project: StarterPaths, capsys, monkeypatch):
    # The demo run on Dec 16: #603's working workaround, then a next step with the flag #603's
    # own results table shows failing. The warning goes under the line it is about.
    from cortensor_starter import workflows
    from cortensor_starter.prompts import Verdict
    from cortensor_starter.receipts import Receipt

    assert main(["init", "--offline"]) == 0
    capsys.readouterr()
    verdict = Verdict(
        known=True,
        issue=603,
        confidence="high",
        summary="The daemon and in-process routes disagree about who owns the session id.",
        workaround="Run with a different session id using `--session <new-id>`.",
        next_step="Try resetting the default session with `openminion run --reset-session`.",
    )
    outcome = workflows.ExplainOutcome(
        receipt=Receipt(command="explain", profile="local", model="llama3.1:8b-ctx8k", outcome="ok"),
        verdict=verdict,
        match="strong",
        evidence=SESSION_ERROR,
        conflict_flag="--reset-session",
        conflict_issue=603,
        conflict_in="next step",
        workaround_conflict="| `run --session cli-run --reset-session` | rc=1, same `ValueError` |",
        working_instead="| `run --session <new-id>` | rc=0, creates `<new-id>` as `cli-user` |",
    )
    monkeypatch.setattr(workflows, "explain_error", lambda *args, **kwargs: outcome)
    assert main(["explain", "--profile", "offline", "--offline-issues", SESSION_ERROR]) == 0
    out = capsys.readouterr().out
    assert "Workaround: Run with a different session id using `--session <new-id>`." in out
    assert out.index("Next step the agent suggested:") < out.index("Careful: #603 reports `--reset-session` failing:")
    assert "and shows this working instead:" in out
