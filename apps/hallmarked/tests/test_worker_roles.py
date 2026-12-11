import json
import subprocess
import sys
import types

import pytest

from conftest import BASE, HEAD, RUBRIC_DIR
from hallmarked import worker

JUDGE_SKILL = ("---\nname: hallmarked-judge\ndescription: judge findings\n---\n"
               "# Judge\nReply with only the verdict JSON.\n")
VERDICTS = json.dumps({"verdicts": [{"index": 0, "overall": "uphold"}]})


def _judge_spec(tmp_path, repo=None, base=None, head=None, **extra):
    skill = tmp_path / "judge"
    skill.mkdir(exist_ok=True)
    (skill / "SKILL.md").write_text(JUDGE_SKILL, encoding="utf-8")
    spec = {"job_dir": str(tmp_path / "job"), "worker": "judge1", "attempt": 1, "provider": "echo",
            "model": "m", "repo_dir": str(repo or tmp_path / "none"), "base_sha": base or "0" * 40,
            "head_sha": head or "1" * 40, "rubric_dir": str(RUBRIC_DIR), "skill_dir": str(skill),
            "role": "judge", "feedback": None, "message_file": None}
    spec.update(extra)
    return spec


def test_reviewer_spec_defaults_keep_snapshot_tools(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    spec = {"job_dir": str(tmp_path / "job"), "worker": "w1", "attempt": 1, "provider": "echo", "model": "m",
            "repo_dir": str(repo), "base_sha": base, "head_sha": head, "rubric_dir": str(RUBRIC_DIR),
            "feedback": "FB", "message_file": None}
    args = worker.agent_arguments(spec)
    assert args["instructions"] == (RUBRIC_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert len(args["tools"]) > 0
    assert args["message"].startswith(worker.SKILL_MESSAGE) and "FB" in args["message"]
    assert worker.out_name(spec) == "w1.attempt1"


def test_judge_arguments_have_no_tools_and_use_own_skill(tmp_path):
    spec = _judge_spec(tmp_path, message="JUDGE MESSAGE", out_name="judge.f0.a")
    args = worker.agent_arguments(spec)  # no repository needed: judges get no snapshot
    assert args["tools"] == []
    assert args["instructions"] == JUDGE_SKILL
    assert args["message"] == "JUDGE MESSAGE"
    assert worker.out_name(spec) == "judge.f0.a"
    with pytest.raises(worker.WorkerSetupError):
        worker.out_name({**spec, "out_name": "../x"})


def test_judge_message_file_wins_and_missing_message_is_an_error(tmp_path):
    mf = tmp_path / "m.txt"
    mf.write_text("FROM FILE", encoding="utf-8")
    assert worker.agent_arguments(_judge_spec(tmp_path, message="X", message_file=str(mf)))["message"] == "FROM FILE"
    with pytest.raises(worker.WorkerSetupError):
        worker.agent_arguments(_judge_spec(tmp_path))
    with pytest.raises(worker.WorkerSetupError):
        worker.agent_arguments(_judge_spec(tmp_path, role="bogus", message="x"))


def test_skill_dir_defaults_to_rubric_dir(tmp_path):
    spec = _judge_spec(tmp_path, message="m")
    del spec["skill_dir"]
    assert worker.agent_arguments(spec)["instructions"] == (RUBRIC_DIR / "SKILL.md").read_text(encoding="utf-8")


@pytest.mark.slow
def test_judge_echo_worker_writes_out_name(tmp_path):
    job = tmp_path / "job"
    job.mkdir()
    msg = job / "message.txt"
    msg.write_text(VERDICTS, encoding="utf-8")
    spec = _judge_spec(tmp_path, message_file=str(msg), out_name="judge.f0.a")
    spec_file = job / "spec.json"
    spec_file.write_text(json.dumps(spec))
    done = subprocess.run([sys.executable, "-m", "hallmarked.worker", str(spec_file)],
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    out = json.loads((job / "out" / "judge.f0.a.json").read_text())
    assert out["error"] is None and VERDICTS in out["reply"]
    assert (job / "homes" / "judge1" / "skills-src" / "hallmarked-judge" / "SKILL.md").is_file()


def test_spec_home_is_explicit_and_stays_under_job_homes(tmp_path):
    job = tmp_path / "job"
    spec = {"job_dir": str(job), "worker": "j1"}
    assert worker.home_for(spec) == job / "homes" / "j1"
    assert worker.home_for({**spec, "home": str(job / "homes" / "j1.judge")}) == job / "homes" / "j1.judge"
    for bad in (str(tmp_path / "elsewhere"), str(job / "homes"), str(job / "homes" / "a" / "b"),
                str(job / "homes" / ".." / "x"), "homes/j1.judge"):
        with pytest.raises(worker.WorkerSetupError):
            worker.home_for({**spec, "home": bad})
