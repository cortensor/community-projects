import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import BASE, HEAD, RUBRIC_DIR, review_with
from hallmarked.cli import app

runner = CliRunner()
ROSTER = ("workers:\n  - {id: w1, provider: echo, model: echo-a}\n  - {id: w2, provider: echo, model: echo-b}\n"
          "judges:\n  - {id: j1, provider: echo, model: echo-j1}\n  - {id: j2, provider: echo, model: echo-j2}\n")


def hallmarked_verify(bundle: Path, pub: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "hallmarked.cli", "verify", str(bundle),
                           "--public-key", str(pub)], capture_output=True, text=True)


@pytest.fixture
def env(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    keys = tmp_path / "keys"
    res = runner.invoke(app, ["keygen", "--out", str(keys)])
    assert res.exit_code == 0
    roster = tmp_path / "roster.yaml"
    roster.write_text(ROSTER, encoding="utf-8")
    return repo, base, head, keys, roster


def base_args(env, out, *extra):
    repo, base, head, keys, roster = env
    return ["review", "--repo", str(repo), "--base", base, "--head", head, "--roster", str(roster),
            "--rubric", str(RUBRIC_DIR), "--out", str(out), "--key", str(keys / "hallmarked.key"), *extra]


def verdict_json(*indexes: int, overall: str = "uphold", questions: int = 3) -> str:
    import json
    result = {"uphold": "pass", "reject": "fail", "unsure": "unsure"}[overall]
    return json.dumps({"verdicts": [
        {"finding_index": i, "overall": overall, "criteria": [{"result": result, "reason": "r"}] * questions}
        for i in indexes]})


@pytest.mark.slow
def test_offline_review_judged_and_verifies(tmp_path, env):
    good = tmp_path / "good.txt"
    good.write_text(review_with(), encoding="utf-8")
    verdict = tmp_path / "verdict.txt"
    verdict.write_text(verdict_json(0), encoding="utf-8")
    out = tmp_path / "job"
    args = ["--allow-echo", "--message-file", f"w1={good}", "--message-file", f"w2={good}"]
    for j in ("j1", "j2"):
        for w in ("w1", "w2"):
            args += ["--judge-message-file", f"{j}.{w}.attempt1.chunk0={verdict}"]
    res = runner.invoke(app, base_args(env, out, *args))
    assert res.exit_code == 0, res.output
    lines = res.output.splitlines()
    assert "OFFLINE" not in res.output
    reviews = [l for l in lines if l.startswith(("w1 1 ", "w2 1 "))]
    assert len(reviews) == 2 and all(l.endswith(" [offline]") for l in reviews)
    assert any(l.startswith("w1 1 ") and "passed 1" in l for l in lines)
    assert "w1#0 upheld_by_judges votes=j1:uphold,j2:uphold [offline]" in lines
    assert "w2#0 upheld_by_judges votes=j1:uphold,j2:uphold [offline]" in lines
    assert f"final review: {out / 'bundle' / 'final_review.md'}" in lines
    assert "job status: accepted [offline]" in lines
    job_text = (out / "bundle" / "job.json").read_text()
    assert str(tmp_path) not in job_text
    import json
    repo, base, head = env[0], env[1], env[2]
    target = json.loads(job_text)["target"]
    assert target["repo"] == repo.name and target["base"] == base and target["head"] == head
    assert target["head_sha"] == head and len(target["base_sha"]) == 40
    assert f"bundle: {out / 'bundle'}" in res.output
    assert "root hash:" in res.output
    done = hallmarked_verify(out / "bundle", env[3] / "hallmarked.pub")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.slow
def test_echo_without_flag_is_blocked_and_verifies(tmp_path, env):
    out = tmp_path / "job"
    res = runner.invoke(app, base_args(env, out))
    assert res.exit_code == 3, res.output
    assert "job status: blocked" in res.output
    assert "[offline]" not in res.output
    done = hallmarked_verify(out / "bundle", env[3] / "hallmarked.pub")
    assert done.returncode == 0, done.stdout + done.stderr


def test_usage_errors(tmp_path, env):
    f = tmp_path / "m.txt"
    f.write_text("x", encoding="utf-8")
    existing = tmp_path / "exists"
    existing.mkdir()
    cases = [
        base_args(env, tmp_path / "a", "--message-file", f"w1={f}"),  # without --allow-echo
        base_args(env, tmp_path / "b", "--allow-echo", "--message-file", "nope"),
        base_args(env, tmp_path / "b2", "--allow-echo", "--message-file", f"zz={f}"),
        base_args(env, existing),
        base_args(env, tmp_path / "c", "--base-branch", "main"),  # only with --pr
        ["review", "--roster", str(env[4]), "--out", str(tmp_path / "d")],  # no target
        ["review", "--pr", "a/b#1", "--repo", str(env[0]), "--roster", str(env[4]), "--out", str(tmp_path / "e")],
        ["review", "--pr", "not-a-target", "--roster", str(env[4]), "--out", str(tmp_path / "f")],
    ]
    for args in cases:
        res = runner.invoke(app, args)
        assert res.exit_code == 2, (args, res.output)
        assert "Traceback" not in res.output
    assert not (tmp_path / "a").exists()


def test_unexpected_orchestrator_error_is_one_line(tmp_path, env, monkeypatch):
    import hallmarked.cli as cli

    def boom(*a, **k):
        raise RuntimeError("kaboom\nsecond line")

    monkeypatch.setattr(cli, "run_job", boom)
    out = tmp_path / "job"
    res = runner.invoke(app, base_args(env, out, "--allow-echo"))
    assert res.exit_code == 2
    assert "job failed: RuntimeError: kaboom second line (job failed before the bundle was created)" in res.output
    assert "incomplete" not in res.output
    assert "Traceback" not in res.output

    def half(job_dir, *a, **k):
        (Path(job_dir) / "bundle").mkdir(parents=True)
        (Path(job_dir) / "bundle" / "job.json").write_text("{}")
        raise RuntimeError("late")

    monkeypatch.setattr(cli, "run_job", half)
    out2 = tmp_path / "job2"
    res = runner.invoke(app, base_args(env, out2, "--allow-echo"))
    assert res.exit_code == 2
    assert f"(bundle at {out2 / 'bundle'} is incomplete and will not verify)" in res.output


def _capture_run_job(monkeypatch):
    import hallmarked.cli as cli
    seen = {}

    def capture(job_dir, snap, ros, rubric, budgets, **k):
        seen.update(budgets=budgets, **k)
        raise RuntimeError("captured")

    monkeypatch.setattr(cli, "run_job", capture)
    return seen


def test_timeouts_and_repo_target_passed_through(tmp_path, env, monkeypatch):
    seen = _capture_run_job(monkeypatch)
    res = runner.invoke(app, base_args(env, tmp_path / "job", "--allow-echo", "--worker-timeout-s", "1234",
                                       "--preflight-timeout-s", "321"))
    assert res.exit_code == 2 and "captured" in res.output
    assert seen["budgets"].worker_timeout_s == 1234 and seen["budgets"].preflight_timeout_s == 321
    repo, base, head = env[0], env[1], env[2]
    assert seen["target"]["repo"] == repo.name and seen["target"]["base"] == base
    assert seen["target"]["head_sha"] == head


def test_pr_target_passed_through(tmp_path, env, monkeypatch):
    import hallmarked.cli as cli
    repo, base, head = env[0], env[1], env[2]
    monkeypatch.setattr(cli, "fetch_pr", lambda url, n, cache, branch: (repo, base, head))
    seen = _capture_run_job(monkeypatch)
    res = runner.invoke(app, ["review", "--pr", "acme/widget#7", "--base-branch", "release",
                              "--cache", str(tmp_path / "cache"), "--roster", str(env[4]),
                              "--rubric", str(RUBRIC_DIR), "--out", str(tmp_path / "job"), "--allow-echo"])
    assert res.exit_code == 2 and "captured" in res.output
    assert seen["target"] == {"remote_url": "https://github.com/acme/widget", "pr": 7, "base_branch": "release",
                              "base_sha": base, "head_sha": head}
