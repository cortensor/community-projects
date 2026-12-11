import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import BASE, HEAD, RUBRIC_DIR, review_with
from hallmarked.models import parse_review
from hallmarked.reply import extract_review_text
from hallmarked.worker import WorkerSetupError, prepare_home

pytestmark = pytest.mark.slow


def run_worker(tmp_path, make_repo, provider="echo", review=None, name="w1", use_message_file=True):
    repo, base, head = make_repo(BASE, HEAD)
    job = tmp_path / "job"
    job.mkdir()
    msg = job / "message.txt"
    msg.write_text(review if review is not None else review_with(), encoding="utf-8")
    spec = {"job_dir": str(job), "worker": name, "attempt": 1, "provider": provider, "model": "m",
            "repo_dir": str(repo), "base_sha": base, "head_sha": head, "rubric_dir": str(RUBRIC_DIR),
            "feedback": None, "message_file": str(msg) if use_message_file else None}
    spec_file = job / "spec.json"
    spec_file.write_text(json.dumps(spec))
    done = subprocess.run([sys.executable, "-m", "hallmarked.worker", str(spec_file)],
                          capture_output=True, text=True, timeout=300)
    out = json.loads((job / "out" / f"{name}.attempt1.json").read_text())
    return job, done, out


def test_echo_reply_passes_extract_and_parse(tmp_path, make_repo, monkeypatch):
    croot = tmp_path / "leaked-config-root"
    monkeypatch.setenv("OPENMINION_CONFIG_ROOT", str(croot))  # must not reach the worker's openminion
    job, done, out = run_worker(tmp_path, make_repo)
    assert done.returncode == 0, done.stderr
    assert out["error"] is None and out["worker"] == "w1" and out["attempt"] == 1
    review, err = parse_review(extract_review_text(out["reply"]))
    assert err is None and review is not None and len(review.findings) == 1
    assert out["stats"] and out["openminion_version"] and out["elapsed_s"] > 0
    assert (job / "homes" / "w1" / ".openminion" / "agents.json").is_file() and not croot.exists()
    assert (job / "homes" / "w1" / "skills-src" / "hallmarked-code-review" / "SKILL.md").is_file()
    lines = [json.loads(x) for x in (job / "findings" / "w1.jsonl").read_text().splitlines()]
    ops = [l["operation"] for l in lines]
    assert {"config init", "skill ingest", "skill admit", "run"} <= set(ops)
    assert all(l["outcome"] == "ok" for l in lines)


def test_unknown_provider_writes_error(tmp_path, make_repo):
    job, done, out = run_worker(tmp_path, make_repo, provider="no-such-provider", use_message_file=False)
    assert done.returncode == 1
    assert out["reply"] is None and out["error"]
    assert "Traceback" not in done.stdout and "Traceback" not in done.stderr
    assert "setup" in out["error"]


def test_home_is_isolated_from_user_home(tmp_path, make_repo):
    real = Path.home() / ".openminion"
    before = sorted(str(p) for p in real.rglob("*")) if real.exists() else None
    mtimes = {p: p.stat().st_mtime_ns for p in map(Path, before or [])}
    job, done, out = run_worker(tmp_path, make_repo)
    assert done.returncode == 0
    after = sorted(str(p) for p in real.rglob("*")) if real.exists() else None
    assert after == before
    assert mtimes == {p: p.stat().st_mtime_ns for p in map(Path, after or [])}


def test_prepare_home_is_idempotent_and_reports_failures(tmp_path):
    home = tmp_path / "home"
    prepare_home(home, "echo", "m", RUBRIC_DIR)
    marker = json.loads((home / ".hallmarked-prepared.json").read_text())
    assert marker["skill_version_hash"]
    log = home / "setup-findings.jsonl"
    n = len(log.read_text().splitlines())
    prepare_home(home, "echo", "m", RUBRIC_DIR)
    assert len(log.read_text().splitlines()) == n  # no CLI call the second time
    with pytest.raises(WorkerSetupError):
        prepare_home(tmp_path / "bad", "no-such-provider", "m", RUBRIC_DIR)


def _active_hash(home):
    import os
    env = {**os.environ, "OPENMINION_HOME": str(home)}
    done = subprocess.run([os.path.join(os.path.dirname(sys.executable), "openminion"), "skill", "list", "--json"],
                          env=env, capture_output=True, text=True, check=True)
    return {s["skill_id"]: s["version_hash"] for s in json.loads(done.stdout)["skills"]}


def _marker(home):
    return json.loads((home / ".hallmarked-prepared.json").read_text())


def test_provider_change_keeps_skill_fields(tmp_path):
    home = tmp_path / "home"
    prepare_home(home, "echo", "m", RUBRIC_DIR)
    first = _marker(home)["skill_version_hash"]
    prepare_home(home, "ollama", "some-model", RUBRIC_DIR)
    m = _marker(home)
    assert m["provider"] == "ollama" and m["model"] == "some-model"
    assert m["skill_version_hash"] == first
    assert _active_hash(home)[m["skill_id"]] == first
    prepare_home(home, "ollama", "other-model", RUBRIC_DIR)  # model change on a real provider
    assert _marker(home)["model"] == "other-model"


def test_changed_skill_is_reingested_and_admitted(tmp_path):
    rubric = tmp_path / "rubric"
    rubric.mkdir()
    skill = rubric / "SKILL.md"
    skill.write_text((RUBRIC_DIR / "SKILL.md").read_text())
    home = tmp_path / "home"
    prepare_home(home, "echo", "m", rubric)
    old = _marker(home)["skill_version_hash"]
    skill.write_text(skill.read_text() + "\nExtra rule for the test.\n")
    prepare_home(home, "echo", "m", rubric)
    new = _marker(home)["skill_version_hash"]
    assert new != old
    assert _active_hash(home)[_marker(home)["skill_id"]] == new


def test_deleted_marker_with_existing_skill_db(tmp_path):
    home = tmp_path / "home"
    prepare_home(home, "echo", "m", RUBRIC_DIR)
    first = _marker(home)["skill_version_hash"]
    (home / ".hallmarked-prepared.json").unlink()
    prepare_home(home, "echo", "m", RUBRIC_DIR)
    assert _marker(home)["skill_version_hash"] == first


def test_echo_refused_on_home_set_up_for_real_provider(tmp_path):
    home = tmp_path / "home"
    prepare_home(home, "ollama", "m", RUBRIC_DIR)
    with pytest.raises(WorkerSetupError, match="echo"):
        prepare_home(home, "echo", "m", RUBRIC_DIR)
    assert _marker(home)["provider"] == "ollama"


def test_message_file_rejected_for_real_provider(tmp_path, make_repo):
    job, done, out = run_worker(tmp_path, make_repo, provider="ollama")
    assert done.returncode == 1
    assert out["reply"] is None and "message_file" in out["error"]
    assert not (job / "homes" / "w1" / ".hallmarked-prepared.json").exists()  # rejected before any setup
