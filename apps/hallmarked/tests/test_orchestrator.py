import json
import sys
from pathlib import Path

import pytest

from conftest import BASE, HEAD, RUBRIC_DIR, review_with
from hallmarked.checks import CHECKS_VERSION
from hallmarked.orchestrator import Budgets, build_feedback, run_job
from hallmarked.roster import Roster, WorkerSpec
from hallmarked.signing import generate_keypair
from hallmarked.snapshot import GitSnapshot
from hallmarked.verify import verify_bundle

GOOD_CLAIM = "w1-unique-claim total is computed without validation"
SLEEPER = ["sh", "-c", "sleep 30"]  # ignores the spec path appended as $0
BAD_CLAIM = "w2-unique-claim the loop never terminates"


JUDGES = [WorkerSpec(id=j, provider="echo", model=f"echo-{j}") for j in ("j1", "j2")]


def echo_roster(*ids):
    return Roster(workers=[WorkerSpec(id=i, provider="echo", model=f"echo-{i}") for i in ids], judges=JUDGES)


def uphold_all(n_findings: int = 1) -> str:
    """An echo judge's verdict upholding findings 0..n-1 on the rubric's three questions."""
    return json.dumps({"verdicts": [{"finding_index": i, "overall": "uphold",
                                     "criteria": [{"result": "pass", "reason": "r"}] * 3}
                                    for i in range(n_findings)]})


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def verified(result, pub):
    report = verify_bundle(result.bundle_root, pub)
    assert report.ok, report.failures
    return report


def read(root: Path, rel: str):
    return json.loads((root / rel).read_text(encoding="utf-8"))


def ledger_paths(root: Path) -> list[str]:
    return [json.loads(x).get("path") for x in (root / "ledger.jsonl").read_text().splitlines()]


@pytest.fixture
def setup(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    snap = GitSnapshot(repo, base, head)
    priv, pub = generate_keypair()
    msgs = tmp_path / "msgs"
    msgs.mkdir()
    return snap, priv, pub, msgs


def test_build_feedback_uses_only_own_failures():
    from hallmarked.models import CheckOutcome, FindingCheck, FindingStatus, ReviewCheck

    rc = ReviewCheck(checks_version="1", schema_valid=True, findings=[
        FindingCheck(index=0, status=FindingStatus.fabricated, outcomes=[
            CheckOutcome(name="file_exists", passed=True, detail="a.py in head tree"),
            CheckOutcome(name="quote_matches", passed=False, detail="quote not found in the file")])],
        fabricated=1)
    text = build_feedback(rc)
    assert "quote_matches" in text and "quote not found in the file" in text
    assert "file_exists" not in text
    bad = ReviewCheck(checks_version="1", schema_valid=False, schema_error="not a single JSON object: x")
    assert "not a single JSON object: x" in build_feedback(bad)


@pytest.mark.slow
def test_valid_and_fabricated_then_revision(tmp_path, setup):
    snap, priv, pub, msgs = setup
    good = write(msgs / "good.json", review_with(claim=GOOD_CLAIM))
    bad = write(msgs / "bad.json", review_with(claim=BAD_CLAIM, quote="this text is nowhere in the file"))
    fixed = write(msgs / "fixed.json", review_with(claim=BAD_CLAIM + " fixed"))
    uphold = write(msgs / "uphold.json", uphold_all())
    judge_files = {f"{j}.{w}.chunk0": [uphold] for j in ("j1", "j2") for w in ("w1.attempt1", "w2.attempt2")}
    job = tmp_path / "job"
    res = run_job(job, snap, echo_roster("w1", "w2"), RUBRIC_DIR, Budgets(), allow_echo=True,
                  private_key=priv, message_files={"w1": [good], "w2": [bad, fixed], **judge_files})
    assert res.status == "accepted"
    verified(res, pub)
    root = res.bundle_root
    assert root == job / "bundle"

    # w1 accepted on attempt 1 and never retried; w2 retried with its own feedback only
    assert not (root / "reviews" / "w1.attempt2.json").exists()
    for w, n in (("w1", 1), ("w2", 1), ("w2", 2)):
        assert (root / "reviews" / f"{w}.attempt{n}.json").is_file()
        assert (root / "checks" / f"{w}.attempt{n}.json").is_file()
        assert read(root, f"replies/{w}.attempt{n}.json")["raw"].startswith("openminion: ")
    assert read(root, "checks/w2.attempt1.json")["fabricated"] == 1
    assert read(root, "checks/w2.attempt2.json")["mechanically_acceptable"] is True
    feedback = json.loads((job / "specs" / "w2.attempt2.json").read_text())["feedback"]
    assert "quote_matches" in feedback
    assert GOOD_CLAIM not in feedback and "w1" not in feedback
    assert read(root, "feedback/w2.attempt2.json")["feedback"] == feedback
    assert json.loads((job / "specs" / "w1.attempt1.json").read_text())["feedback"] is None

    # job.json carries what verify needs plus provenance
    jobj = read(root, "job.json")
    assert jobj["checks_version"] == CHECKS_VERSION and jobj["rubric"]["name"] == "code-review"
    assert jobj["offline"] is True and jobj["target"]["head"] == snap.head_sha
    assert {"id", "rubric_hash", "roster", "budgets", "openminion_version", "reduced"} <= set(jobj)
    assert read(root, "preflight/w1.json")["ok"] is True
    assert read(root, "findings/w2.json")["lines"]
    assert read(root, "findings/orchestrator.json")["lines"]
    result = read(root, "result.json")
    assert result["status"] == "accepted" and len(result["reviews"]) == 3
    assert {(r.worker, r.attempt) for r in res.reviews} == {("w1", 1), ("w2", 1), ("w2", 2)}

    # each review sealed exactly once, its check after it, replies before the review
    paths = ledger_paths(root)
    for w, n in (("w1", 1), ("w2", 1), ("w2", 2)):
        r, c, p = (f"reviews/{w}.attempt{n}.json", f"checks/{w}.attempt{n}.json",
                   f"replies/{w}.attempt{n}.json")
        assert paths.count(r) == 1 and paths.count(c) == 1
        assert paths.index(p) < paths.index(r) < paths.index(c)
    assert paths.index("snapshot/meta.json") < paths.index("reviews/w1.attempt1.json")


@pytest.mark.slow
def test_non_json_reply_and_call_budget_kills_running_worker(tmp_path, setup):
    snap, priv, pub, msgs = setup
    junk = write(msgs / "junk.txt", "this is not json at all")
    # w1 runs the real worker; w2 hangs, so it is still running when w1's calls cross the budget
    cmd = ["sh", "-c", 'case "$0" in */w2.attempt*) exec sleep 30;; '
                       f'*) exec "{sys.executable}" -m hallmarked.worker "$0";; esac']
    job = tmp_path / "job"
    res = run_job(job, snap, echo_roster("w1", "w2"), RUBRIC_DIR, Budgets(max_model_calls=1),
                  allow_echo=True, private_key=priv, message_files={"w1": [junk, junk]}, worker_cmd=cmd)
    assert res.status == "budget_exceeded"
    verified(res, pub)
    root = res.bundle_root
    check = read(root, "checks/w1.attempt1.json")
    assert check["schema_valid"] is False and check["schema_error"].startswith("not a single JSON object")
    assert read(root, "replies/w1.attempt1.json")["raw"] == "openminion: this is not json at all"
    assert read(root, "replies/w2.attempt1.json")["error"] == "killed"
    assert read(root, "checks/w2.attempt1.json")["schema_valid"] is False
    assert not list((job / "specs").glob("*.attempt2.json"))  # budget stops every attempt 2
    result = read(root, "result.json")
    assert result["budget"]["model_calls"] >= 4 and result["budget"]["stopped_by"] == "max_model_calls"


@pytest.mark.slow
def test_hanging_worker_times_out(tmp_path, setup):
    snap, priv, pub, _ = setup
    job = tmp_path / "job"
    res = run_job(job, snap, echo_roster("w1"), RUBRIC_DIR,
                  Budgets(worker_timeout_s=1, max_attempts=1), allow_echo=True, private_key=priv,
                  worker_cmd=SLEEPER)
    assert res.status == "rejected"
    verified(res, pub)
    root = res.bundle_root
    reply = read(root, "replies/w1.attempt1.json")
    assert reply == {"raw": "", "extracted": False, "error": "timeout"}
    assert (root / "reviews" / "w1.attempt1.json").read_bytes() == b""
    assert read(root, "checks/w1.attempt1.json")["schema_valid"] is False
    assert res.reviews[0].error == "timeout"


@pytest.mark.slow
def test_wall_clock_is_measured_from_job_start(tmp_path, setup):
    snap, priv, pub, _ = setup
    job = tmp_path / "job"
    res = run_job(job, snap, echo_roster("w1"), RUBRIC_DIR, Budgets(wall_clock_s=0), allow_echo=True,
                  private_key=priv, worker_cmd=SLEEPER)
    assert res.status == "budget_exceeded" and res.reviews == []  # preflight used it all up
    verified(res, pub)
    assert read(res.bundle_root, "result.json")["budget"]["stopped_by"] == "wall_clock_s"
    assert not (job / "specs").exists()


def test_failing_roster_blocks_without_launching(tmp_path, setup):
    snap, priv, pub, _ = setup
    job = tmp_path / "job"
    res = run_job(job, snap, echo_roster("w1", "w2"), RUBRIC_DIR, Budgets(), allow_echo=False,
                  private_key=priv, worker_cmd=["false"])
    assert res.status == "blocked" and res.reviews == []
    verified(res, pub)
    assert not (job / "homes").exists() and not (job / "specs").exists()
    result = read(res.bundle_root, "result.json")
    assert any("allow-echo" in r for r in result["reasons"])
    assert not (res.bundle_root / "reviews").exists()


def test_failing_preflight_blocks_without_launching(tmp_path, setup, monkeypatch):
    snap, priv, pub, _ = setup
    monkeypatch.setattr("hallmarked.orchestrator.prepare_home", lambda *a, **k: None)
    monkeypatch.setattr("hallmarked.orchestrator.preflight",
                        lambda home, **k: {"ok": False, "summary": {}, "failed_checks": [
                            {"name": "provider.key", "message": "missing key"}], "reason": "1 failing check(s)"})
    job = tmp_path / "job"
    res = run_job(job, snap, echo_roster("w1", "w2"), RUBRIC_DIR, Budgets(), allow_echo=True,
                  private_key=priv, worker_cmd=["false"])
    assert res.status == "blocked"
    verified(res, pub)
    root = res.bundle_root
    assert read(root, "preflight/w1.json")["failed_checks"][0]["name"] == "provider.key"
    assert any("w1" in r for r in read(root, "result.json")["reasons"])
    assert not (job / "specs").exists() and not (root / "reviews").exists()


@pytest.mark.slow
def test_missing_worker_command_is_a_recorded_failure(tmp_path, setup):
    snap, priv, pub, _ = setup
    res = run_job(tmp_path / "job", snap, echo_roster("w1"), RUBRIC_DIR, Budgets(max_attempts=1),
                  allow_echo=True, private_key=priv, worker_cmd=[str(tmp_path / "no-such-worker")])
    assert res.status == "rejected"
    verified(res, pub)
    assert read(res.bundle_root, "replies/w1.attempt1.json")["error"].startswith("launch failed")


def test_snapshot_failure_blocks_before_any_setup(tmp_path, make_repo):
    from conftest import _git
    repo, base, head = make_repo(BASE, HEAD)
    snap = GitSnapshot(repo, base, head)  # diff already read; blobs are needed later
    blob = _git(repo, "rev-parse", f"{head}:a.py")
    (repo / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
    priv, pub = generate_keypair()
    job = tmp_path / "job"
    res = run_job(job, snap, echo_roster("w1"), RUBRIC_DIR, Budgets(), allow_echo=True,
                  private_key=priv, worker_cmd=["false"])
    assert res.status == "blocked" and res.reviews == []
    verified(res, pub)
    reasons = read(res.bundle_root, "result.json")["reasons"]
    assert len(reasons) == 1 and reasons[0].startswith("snapshot failed: ")
    assert not (job / "homes").exists() and not (job / "specs").exists()


@pytest.mark.slow
def test_serial_provider_env_isolation_and_silent_crash(tmp_path, setup, monkeypatch):
    snap, priv, pub, _ = setup
    croot = tmp_path / "leaked-config-root"
    monkeypatch.setenv("OPENMINION_CONFIG_ROOT", str(croot))
    monkeypatch.setenv("OPENMINION_SOME_SETTING", "x")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-not-for-echo")
    monkeypatch.setenv("CORTENSOR_API_KEY", "not-for-echo")
    times = tmp_path / "times.log"
    # records start/end, dumps its env, then dies without writing an out file
    cmd = ["sh", "-c", f'echo "start $(date +%s%N)" >> "{times}"; env > "$0.env"; sleep 0.3; '
                       f'echo "end $(date +%s%N)" >> "{times}"; exit 3']
    roster = Roster(workers=[WorkerSpec(id=i, provider="echo", model=f"echo-{i}") for i in ("w1", "w2", "w3")],
                    judges=JUDGES, concurrency={"echo": 1})
    job = tmp_path / "job"
    res = run_job(job, snap, roster, RUBRIC_DIR,
                  Budgets(worker_timeout_s=100, max_attempts=1, max_model_calls=60),
                  allow_echo=True, private_key=priv, worker_cmd=cmd)
    assert res.status == "rejected"
    verified(res, pub)
    root = res.bundle_root

    # T6: concurrency 1 -> strictly start, end, start, end ...
    kinds = [line.split()[0] for line in times.read_text().splitlines()]
    assert kinds == ["start", "end"] * 3
    # M7: non-zero exit without an out file is a recorded failure
    for w in ("w1", "w2", "w3"):
        assert read(root, f"replies/{w}.attempt1.json")["error"] == "worker exited 3 without an output file"
    # I2: no OPENMINION_* besides the worker's home, no other provider's key
    env = dict(line.split("=", 1) for line in
               (job / "specs" / "w1.attempt1.json.env").read_text().splitlines() if "=" in line)
    assert env["OPENMINION_HOME"] == str(job / "homes" / "w1")
    assert not [k for k in env if k.startswith("OPENMINION_") and k != "OPENMINION_HOME"]
    assert "OPENAI_API_KEY" not in env and "CORTENSOR_API_KEY" not in env
    assert (job / "homes" / "w1" / ".openminion" / "agents.json").is_file() and not croot.exists()
    # I3: turn timeout and step cap
    spec = json.loads((job / "specs" / "w1.attempt1.json").read_text())
    assert spec["turn_timeout_s"] == 70
    agents = json.loads((job / "homes" / "w1" / ".openminion" / "agents.json").read_text())
    assert agents["runtime"]["agent_loop_max_steps"] == 17  # max(4, (60 - 3*3 reserve) // (3 workers * 1 attempt))


def test_turn_timeout_floor_and_target_has_no_local_path(tmp_path, setup, monkeypatch):
    from hallmarked.orchestrator import turn_timeout_for
    assert turn_timeout_for(900) == 870 and turn_timeout_for(40) == 30
    assert Budgets().worker_timeout_s == 900 and Budgets().preflight_timeout_s == 600
    snap, priv, pub, _ = setup
    res = run_job(tmp_path / "job", snap, echo_roster("w1", "w2"), RUBRIC_DIR, Budgets(), allow_echo=False,
                  private_key=priv, worker_cmd=["false"])
    text = (res.bundle_root / "job.json").read_text()
    assert str(tmp_path) not in text
    assert read(res.bundle_root, "job.json")["target"] == {
        "repo": snap.repo_dir.name, "base": snap.base_sha, "head": snap.head_sha}
    res2 = run_job(tmp_path / "job2", snap, echo_roster("w1", "w2"), RUBRIC_DIR, Budgets(), allow_echo=False,
                   private_key=priv, worker_cmd=["false"], target={"remote_url": "u", "pr": 1})
    assert read(res2.bundle_root, "job.json")["target"] == {"remote_url": "u", "pr": 1}
