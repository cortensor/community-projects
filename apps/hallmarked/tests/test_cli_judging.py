import json
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from conftest import BASE, HEAD, RUBRIC_DIR, review_with
from hallmarked.cli import _finding_line, _vote_text, app, human_decider

runner = CliRunner()
ROSTER = ("workers:\n  - {id: w1, provider: echo, model: echo-a}\n  - {id: w2, provider: echo, model: echo-b}\n"
          "judges:\n  - {id: j1, provider: echo, model: echo-j1}\n  - {id: j2, provider: echo, model: echo-j2}\n")


@pytest.fixture
def env(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    keys = tmp_path / "keys"
    assert runner.invoke(app, ["keygen", "--out", str(keys)]).exit_code == 0
    roster = tmp_path / "roster.yaml"
    roster.write_text(ROSTER, encoding="utf-8")
    return repo, base, head, keys, roster


def args_for(env, out, *extra):
    repo, base, head, keys, roster = env
    return ["review", "--repo", str(repo), "--base", base, "--head", head, "--roster", str(roster),
            "--rubric", str(RUBRIC_DIR), "--out", str(out), "--key", str(keys / "hallmarked.key"), *extra]


@pytest.mark.slow
def test_disputed_offline_run_exits_5_and_verifies(tmp_path, env):
    # echo judges without verdict files echo no verdict: every vote is failed, nothing settles
    good = tmp_path / "good.txt"
    good.write_text(review_with(), encoding="utf-8")
    out = tmp_path / "job"
    res = runner.invoke(app, args_for(env, out, "--allow-echo", "--message-file", f"w1={good}",
                                      "--message-file", f"w2={good}"))
    assert res.exit_code == 5, res.output
    lines = res.output.splitlines()
    assert "w1#0 disputed votes=j1:failed,j2:failed,w2:failed [offline]" in lines  # w2 is w1's second opinion
    assert "w2#0 disputed votes=j1:failed,j2:failed,w1:failed [offline]" in lines
    assert "job status: disputed [offline]" in lines
    done = subprocess.run([sys.executable, "-m", "hallmarked.cli", "verify", str(out / "bundle"),
                           "--public-key", str(env[3] / "hallmarked.pub")], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads((out / "bundle" / "result.json").read_text())["status"] == "disputed"


def test_interactive_without_tty_is_usage_error(tmp_path, env):
    res = runner.invoke(app, args_for(env, tmp_path / "job", "--allow-echo", "--interactive"))
    assert res.exit_code == 2, res.output
    assert "terminal" in res.output
    assert not (tmp_path / "job").exists()


def test_judge_message_file_usage_errors(tmp_path, env):
    f = tmp_path / "v.txt"
    f.write_text("x", encoding="utf-8")
    cases = [
        (["--judge-message-file", f"j1.w1.attempt1.chunk0={f}"], "--judge-message-file needs --allow-echo"),
        (["--allow-echo", "--judge-message-file", "nope"], "expects NAME=PATH"),
        (["--allow-echo", "--judge-message-file", f"w1={f}"], "is not a judge call name"),
        (["--allow-echo", "--judge-message-file", f"j1.w1.attempt1.chunk0={tmp_path / 'missing'}"],
         "not a readable file"),
        (["--allow-echo", "--judge-message-file", f"j1.w1.attempt1.chunk0={f}",
          "--judge-message-file", f"j1.w1.attempt1.chunk0={f}"], "given twice"),
    ]
    for i, (extra, message) in enumerate(cases):
        res = runner.invoke(app, args_for(env, tmp_path / f"o{i}", *extra))
        assert res.exit_code == 2, (extra, res.output)
        assert message in res.output, (extra, res.output)
        assert "Traceback" not in res.output


def test_vote_text_and_finding_line_show_failed_votes():
    assert _vote_text("j1", None) == "j1:failed"
    assert _vote_text("j1", "unsure") == "j1:unsure"
    assert _vote_text("j1", "uphold") == "j1:uphold"
    line = _finding_line({"writer": "w1", "index": 2, "outcome": "disputed", "judges": ["j1", "j2"],
                          "votes": [None, "unsure"], "second_opinion": {"judge": "j3", "vote": "uphold"}},
                         " [offline]")
    assert line == "w1#2 disputed votes=j1:failed,j2:unsure,j3:uphold [offline]"


def test_judge_message_files_reach_run_job_keyed_by_call_name(tmp_path, env, monkeypatch):
    import hallmarked.cli as cli
    f = tmp_path / "v.txt"
    f.write_text("x", encoding="utf-8")
    seen = {}

    def capture(job_dir, snap, ros, rubric, budgets, **k):
        seen.update(k)
        raise RuntimeError("captured")

    monkeypatch.setattr(cli, "run_job", capture)
    runner.invoke(app, args_for(env, tmp_path / "job", "--allow-echo", "--message-file", f"w1={f}",
                                "--judge-message-file", f"j1.w1.attempt1.chunk0={f}"))
    assert seen["message_files"] == {"w1": [f], "j1.w1.attempt1.chunk0": [f]}
    assert seen["decide_fn"] is None


def _info():
    return {"writer": "w1", "attempt": 1, "index": 0, "reason": "no two votes match",
            "finding": {"file": "a.py", "line_start": 2, "line_end": 3, "quote": "value = compute_total()",
                        "claim": "unchecked", "severity": "major", "severity_reason": "r"},
            "judges": ["j1", "j2"], "votes": ["uphold", None],
            "second_opinion": {"judge": "j3", "vote": "unsure"}}


def test_human_decider_prompts_until_valid_and_shows_finding():
    answers = iter(["maybe", "UPHOLD", " reject "])
    out: list[str] = []
    decide = human_decider(lambda prompt: next(answers), out.append)
    assert decide(_info()) == "reject"
    text = "\n".join(out)
    for part in ("w1#0", "a.py:2-3", "value = compute_total()", "unchecked", "j1:uphold", "j2:failed",
                 "j3:unsure", "no two votes match", "major"):
        assert part in text
    assert out.count("type exactly uphold, reject or skip") == 2


def test_human_decider_skip_and_eof():
    assert human_decider(lambda p: "skip", lambda m: None)(_info()) is None
    assert human_decider(lambda p: "uphold", lambda m: None)(_info()) == "uphold"

    def eof(prompt):
        raise EOFError

    assert human_decider(eof, lambda m: None)(_info()) is None
