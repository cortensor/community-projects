import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import RUBRIC_DIR
from hallmarked.canary import (FIXTURE_DIR, build_canary_repo, load_plan, run_judge_canary,
                               run_worker_canary, score_judge_canary)
from hallmarked.checks import check_review
from hallmarked.cli import app
from hallmarked.orchestrator import Budgets
from hallmarked.roster import Roster, WorkerSpec
from hallmarked.rubric import load_rubric
from hallmarked.signing import generate_keypair
from hallmarked.snapshot import GitSnapshot
from hallmarked.verify import verify_bundle

BASE_SHA = "a4dec39526c89a354ced8dc56505fabe3c4996d7"
WORKER_HEAD_SHA = "3accc96e14896ed1f02d39d49cff3500b5d89e5d"
CLEAN_HEAD_SHA = "ca41f1a46386fa2b5899adad261c7a8d634f1339"
N_QUESTIONS = 3

runner = CliRunner()


def spec(i):
    return WorkerSpec(id=i, provider="echo", model=f"echo-{i}")


def roster():
    return Roster(workers=[spec("w1"), spec("w2")], judges=[spec("j1"), spec("j2")])


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def finding(line, quote, claim, severity="major"):
    return dict(file="inventory.py", line_start=line, line_end=line, quote=quote, claim=claim,
                severity=severity, severity_reason="r", symbols=[])


FOUND_BOTH = json.dumps({"summary": "s", "no_issues_found": False, "findings": [
    finding(42, "return names[start:start + per_page + 1]", "page returns one SKU too many"),
    finding(46, "if self._stock[sku] <= minimum", "reorder_list includes SKUs exactly at the minimum")]})
MISSES = json.dumps({"summary": "s", "no_issues_found": True, "findings": []})


def verdict_json(overall, n):
    result = {"uphold": "pass", "reject": "fail"}[overall]
    return json.dumps({"verdicts": [
        {"finding_index": i, "overall": overall, "criteria": [{"result": result, "reason": "r"}] * N_QUESTIONS}
        for i in range(n)]})


def read(root, rel):
    return json.loads((root / rel).read_text(encoding="utf-8"))


def test_canary_repo_shas_are_stable(tmp_path):
    _, base, head = build_canary_repo(tmp_path / "w", "worker")
    _, base2, head2 = build_canary_repo(tmp_path / "c", "clean")
    assert (base, head) == (BASE_SHA, WORKER_HEAD_SHA)
    assert (base2, head2) == (BASE_SHA, CLEAN_HEAD_SHA)


def test_planted_ranges_point_at_the_bugs_and_clean_head_has_none(tmp_path):
    plan = load_plan()
    bug = (FIXTURE_DIR / "head_bug" / "inventory.py").read_text().splitlines()
    clean = (FIXTURE_DIR / "head_clean" / "inventory.py").read_text().splitlines()
    assert [(p["line_start"], p["line_end"]) for p in plan["planted"]] == [(42, 42), (46, 46)]
    for p in plan["planted"]:
        assert bug[p["line_start"] - 1] != clean[p["line_start"] - 1]
    assert len(bug) == len(clean)


def test_judge_review_quotes_are_real_and_reach_the_judges(tmp_path):
    repo, base, head = build_canary_repo(tmp_path / "r", "worker")
    check = check_review((FIXTURE_DIR / "judge_review.json").read_text(encoding="utf-8"),
                         GitSnapshot(repo, base, head), load_rubric(RUBRIC_DIR))
    assert check.schema_valid and check.fabricated == 0 and check.passed == 3


def test_score_judge_canary_counts_second_opinions_and_failed_votes(tmp_path):
    (tmp_path / "judging.json").write_text(json.dumps({"findings": [
        {"judges": ["j1", "j2"], "votes": ["reject", "uphold"], "second_opinion": {"judge": "j3", "vote": "reject"}},
        {"judges": ["j1", "j2"], "votes": ["reject", None], "second_opinion": None}]}))
    scores = score_judge_canary(tmp_path)["judges"]
    assert scores["j1"] == {"calls": 2, "rejected": 2, "score": 1.0}
    assert scores["j2"] == {"calls": 2, "rejected": 0, "score": 0.0}
    assert scores["j3"] == {"calls": 1, "rejected": 1, "score": 1.0}


def judge_files(tmp_path, per_judge):
    files = {}
    for judge, overall in per_judge.items():
        for w in ("w1", "w2"):
            files[f"{judge}.{w}.attempt1.chunk0"] = [write(tmp_path / f"{judge}.{w}", verdict_json(overall, 3))]
    return files


@pytest.mark.slow
def test_worker_canary_scores_finder_one_and_misser_zero(tmp_path):
    priv, pub = generate_keypair()
    files = {"w1": [write(tmp_path / "w1.json", FOUND_BOTH)], "w2": [write(tmp_path / "w2.json", MISSES)]}
    for j in ("j1", "j2"):
        files[f"{j}.w1.attempt1.chunk0"] = [write(tmp_path / f"{j}.v", verdict_json("uphold", 2))]
    res, scores = run_worker_canary(tmp_path / "job", roster(), RUBRIC_DIR, Budgets(), allow_echo=True,
                                    private_key=priv, message_files=files)
    assert res.status == "accepted"
    assert scores["workers"]["w1"] == {"planted_found": 2, "share_found": 1.0, "false_positives": 0}
    assert scores["workers"]["w2"] == {"planted_found": 0, "share_found": 0.0, "false_positives": 0}
    root = res.bundle_root
    assert read(root, "job.json")["canary"] == "worker"
    assert read(root, "canary.json") == scores
    report = verify_bundle(root, pub)
    assert report.ok, report.failures


@pytest.mark.slow
def test_clean_canary_passes_quiet_worker_and_fails_false_alarm(tmp_path):
    priv, pub = generate_keypair()
    alarm = json.dumps({"summary": "s", "no_issues_found": False, "findings": [
        finding(46, "if self._stock[sku] < minimum", "reorder_list misses SKUs at the minimum")]})
    files = {"w1": [write(tmp_path / "w1.json", MISSES)], "w2": [write(tmp_path / "w2.json", alarm)]}
    for j in ("j1", "j2"):
        files[f"{j}.w2.attempt1.chunk0"] = [write(tmp_path / f"{j}.v", verdict_json("uphold", 1))]
    res, scores = run_worker_canary(tmp_path / "job", roster(), RUBRIC_DIR, Budgets(), kind="clean",
                                    allow_echo=True, private_key=priv, message_files=files)
    assert scores["workers"] == {"w1": {"passed": True, "upheld_findings": 0},
                                 "w2": {"passed": False, "upheld_findings": 1}}
    assert read(res.bundle_root, "job.json")["canary"] == "clean"
    assert read(res.bundle_root, "canary.json") == scores
    report = verify_bundle(res.bundle_root, pub)
    assert report.ok, report.failures


@pytest.mark.slow
def test_judge_canary_rejecting_judge_scores_one_and_upholding_judge_zero(tmp_path):
    priv, pub = generate_keypair()
    files = judge_files(tmp_path, {"j1": "reject", "j2": "uphold"})
    res, scores = run_judge_canary(tmp_path / "job", roster(), RUBRIC_DIR, Budgets(), allow_echo=True,
                                   private_key=priv, message_files=files)
    assert res.status in ("disputed", "rejected")
    assert scores["judges"]["j1"]["score"] == 1.0
    assert scores["judges"]["j2"]["score"] == 0.0
    assert read(res.bundle_root, "job.json")["canary"] == "judge"
    assert read(res.bundle_root, "canary.json") == scores
    report = verify_bundle(res.bundle_root, pub)
    assert report.ok, report.failures


@pytest.mark.slow
def test_judge_canary_all_reject_cli(tmp_path):
    ros = write(tmp_path / "roster.yaml", "workers:\n  - {id: w1, provider: echo, model: echo-w1}\n"
                "  - {id: w2, provider: echo, model: echo-w2}\njudges:\n  - {id: j1, provider: echo, model: echo-j1}\n"
                "  - {id: j2, provider: echo, model: echo-j2}\n")
    args = ["canary", "--kind", "judge", "--roster", str(ros), "--out", str(tmp_path / "out"),
            "--rubric", str(RUBRIC_DIR), "--allow-echo"]
    for name, path in judge_files(tmp_path, {"j1": "reject", "j2": "reject"}).items():
        args += ["--judge-message-file", f"{name}={path[0]}"]
    res = runner.invoke(app, args)
    assert res.exit_code == 0, res.output
    assert "[offline]" in res.output and "j1 rejected 6/6" in res.output
    assert "rejected" in read(tmp_path / "out" / "bundle", "result.json")["status"]


def test_canary_cli_usage_errors(tmp_path):
    ros = write(tmp_path / "roster.yaml", "workers: []\n")
    base = ["canary", "--roster", str(ros), "--out", str(tmp_path / "out")]
    assert runner.invoke(app, [*base, "--kind", "nope"]).exit_code == 2
    assert runner.invoke(app, [*base, "--kind", "worker", "--message-file", "w1=x"]).exit_code == 2
    (tmp_path / "out").mkdir()
    assert runner.invoke(app, [*base, "--kind", "worker"]).exit_code == 2


# -- fix round 1: markers enforced and verified --------------------------------------------------
from test_verify_judging import _fake_spawn, reseal  # noqa: E402
from hallmarked.canon import canonical_json  # noqa: E402
from hallmarked.orchestrator import run_job  # noqa: E402


@pytest.fixture
def fast_canary(tmp_path, monkeypatch):
    """A verified-able judge canary bundle produced without any worker process."""
    monkeypatch.setattr("hallmarked.orchestrator._Job._spawn", _fake_spawn)
    monkeypatch.setattr("hallmarked.orchestrator.prepare_home", lambda *a, **k: None)
    monkeypatch.setattr("hallmarked.orchestrator.preflight",
                        lambda home, **k: {"ok": True, "summary": {}, "failed_checks": []})
    priv, pub = generate_keypair()
    res, scores = run_judge_canary(tmp_path / "job", roster(), RUBRIC_DIR, Budgets(), allow_echo=True,
                                   private_key=priv,
                                   message_files=judge_files(tmp_path, {"j1": "reject", "j2": "uphold"}))
    assert res.status in ("disputed", "rejected")
    return res.bundle_root, pub, priv, scores


def jbytes(root, rel):
    return json.loads((root / rel).read_bytes())


def edit_job(root, priv, **changes):
    job = jbytes(root, "job.json")
    for k, v in changes.items():
        if v is None:
            job.pop(k, None)
        else:
            job[k] = v
    reseal(root, priv, {"job.json": canonical_json(job)})


def failed_stages(root, pub):
    report = verify_bundle(root, pub)
    return report, [(f.stage, f.record) for f in report.failures]


def test_untampered_canary_bundle_verifies(fast_canary):
    root, pub, _, scores = fast_canary
    assert read(root, "job.json")["canned_reviews"] is True
    assert read(root, "canary.json") == scores
    report = verify_bundle(root, pub)
    assert report.ok, report.failures


def test_verify_rejects_bogus_canary_kind(fast_canary):
    root, pub, priv, _ = fast_canary
    edit_job(root, priv, canary="bogus")
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "job.json") in stages


def test_verify_rejects_canned_reviews_without_judge_canary(fast_canary):
    root, pub, priv, _ = fast_canary
    edit_job(root, priv, canary="worker")
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "job.json") in stages
    edit_job(root, priv, canary=None)
    reseal(root, priv, {"canary.json": None})
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "job.json") in stages


def test_verify_rejects_judge_canary_without_canned_reviews_flag(fast_canary):
    root, pub, priv, _ = fast_canary
    edit_job(root, priv, canned_reviews=False)
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "job.json") in stages
    edit_job(root, priv, canned_reviews="yes")
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "job.json") in stages


def test_verify_rejects_edited_canary_score(fast_canary):
    root, pub, priv, scores = fast_canary
    scores = json.loads(json.dumps(scores))
    scores["judges"]["j2"]["score"] = 1.0
    reseal(root, priv, {"canary.json": canonical_json(scores)})
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "canary.json") in stages


def test_verify_rejects_missing_canary_json(fast_canary):
    root, pub, priv, _ = fast_canary
    reseal(root, priv, {"canary.json": None})
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "canary.json") in stages


def test_verify_rejects_canary_json_without_canary_marker(tmp_path, make_repo, monkeypatch):
    monkeypatch.setattr("hallmarked.orchestrator._Job._spawn", _fake_spawn)
    monkeypatch.setattr("hallmarked.orchestrator.prepare_home", lambda *a, **k: None)
    monkeypatch.setattr("hallmarked.orchestrator.preflight",
                        lambda home, **k: {"ok": True, "summary": {}, "failed_checks": []})
    from conftest import BASE, HEAD
    repo, base, head = make_repo(BASE, HEAD)
    priv, pub = generate_keypair()
    f = write(tmp_path / "w1.json", MISSES)
    res = run_job(tmp_path / "job", GitSnapshot(repo, base, head), roster(), RUBRIC_DIR, Budgets(),
                  allow_echo=True, private_key=priv, message_files={"w1": [f], "w2": [f]})
    assert verify_bundle(res.bundle_root, pub).ok
    assert read(res.bundle_root, "job.json")["canned_reviews"] is False
    assert "canary" not in read(res.bundle_root, "job.json")
    reseal(res.bundle_root, priv, {"canary.json": b"{}"})
    report, stages = failed_stages(res.bundle_root, pub)
    assert not report.ok and ("judging", "canary.json") in stages


def test_run_job_refuses_canned_reviews_outside_judge_canary(tmp_path, make_repo):
    from conftest import BASE, HEAD
    repo, base, head = make_repo(BASE, HEAD)
    snap = GitSnapshot(repo, base, head)
    canned = {"w1": MISSES, "w2": MISSES}
    for extra in (None, {}, {"canary": "worker"}, {"canary": "clean"}):
        with pytest.raises(ValueError, match="canned_reviews"):
            run_job(tmp_path / "job", snap, roster(), RUBRIC_DIR, Budgets(), allow_echo=True,
                    job_extra=extra, canned_reviews=canned)


def test_run_job_job_extra_cannot_collide_with_core_keys(tmp_path, make_repo):
    from conftest import BASE, HEAD
    repo, base, head = make_repo(BASE, HEAD)
    snap = GitSnapshot(repo, base, head)
    for key in ("id", "offline", "roster", "judging_version", "canned_reviews", "target", "rubric"):
        with pytest.raises(ValueError, match=key):
            run_job(tmp_path / "job", snap, roster(), RUBRIC_DIR, Budgets(), allow_echo=True,
                    job_extra={key: "x"})


def test_canary_repo_build_ignores_ambient_git_env(tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    for var in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_WORK_TREE"):
        monkeypatch.setenv(var, str(other / "nonexistent"))
    _, base, head = build_canary_repo(tmp_path / "w", "worker")
    assert (base, head) == (BASE_SHA, WORKER_HEAD_SHA)
    assert not (other / "nonexistent").exists()


# -- ruling R7: verify uses the bundle's own canary plan -----------------------------------------
PLANTED = [{"file": "inventory.py", "line_start": 42, "line_end": 42},
           {"file": "inventory.py", "line_start": 46, "line_end": 46}]


@pytest.fixture
def fast_worker_canary(tmp_path, monkeypatch):
    monkeypatch.setattr("hallmarked.orchestrator._Job._spawn", _fake_spawn)
    monkeypatch.setattr("hallmarked.orchestrator.prepare_home", lambda *a, **k: None)
    monkeypatch.setattr("hallmarked.orchestrator.preflight",
                        lambda home, **k: {"ok": True, "summary": {}, "failed_checks": []})
    priv, pub = generate_keypair()
    files = {"w1": [write(tmp_path / "w1.json", FOUND_BOTH)], "w2": [write(tmp_path / "w2.json", MISSES)]}
    for j in ("j1", "j2"):
        files[f"{j}.w1.attempt1.chunk0"] = [write(tmp_path / f"{j}.v", verdict_json("uphold", 2))]
    res, scores = run_worker_canary(tmp_path / "job", roster(), RUBRIC_DIR, Budgets(), allow_echo=True,
                                    private_key=priv, message_files=files)
    assert res.status == "accepted"
    return res.bundle_root, pub, priv


def test_canary_plan_is_recorded_in_job_json(fast_worker_canary):
    root = fast_worker_canary[0]
    assert read(root, "job.json")["canary_plan"] == {"base_sha": BASE_SHA, "head_sha": WORKER_HEAD_SHA,
                                                     "planted": PLANTED}


def test_judge_canary_plan_is_recorded_in_job_json(fast_canary):
    assert read(fast_canary[0], "job.json")["canary_plan"] == {"base_sha": BASE_SHA,
                                                               "head_sha": WORKER_HEAD_SHA, "planted": []}


def test_verify_worker_canary_needs_no_fixture_files(fast_worker_canary, monkeypatch):
    root, pub, _ = fast_worker_canary
    monkeypatch.setattr("hallmarked.canary_score.FIXTURE_DIR", Path("/nonexistent/fixtures"))

    def boom(*a, **k):
        raise AssertionError("verify must not read fixtures")
    monkeypatch.setattr("hallmarked.canary_score.load_plan", boom)
    report = verify_bundle(root, pub)
    assert report.ok, report.failures


def test_verify_rejects_edited_planted_ranges(fast_worker_canary):
    root, pub, priv = fast_worker_canary
    plan = jbytes(root, "job.json")["canary_plan"]
    plan["planted"] = [{"file": "inventory.py", "line_start": 1, "line_end": 1}]
    edit_job(root, priv, canary_plan=plan)
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "job.json") in stages


def test_verify_rejects_missing_or_malformed_plan(fast_worker_canary):
    root, pub, priv = fast_worker_canary
    for bad in (None, "x", {"base_sha": BASE_SHA}):
        edit_job(root, priv, canary_plan=bad)
        report, stages = failed_stages(root, pub)
        assert not report.ok and ("judging", "job.json") in stages


def test_verify_rejects_target_sha_that_differs_from_plan(fast_worker_canary):
    root, pub, priv = fast_worker_canary
    target = jbytes(root, "job.json")["target"]
    target["head_sha"] = CLEAN_HEAD_SHA
    edit_job(root, priv, target=target)
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "job.json") in stages


def test_verify_rejects_plan_for_wrong_kind(fast_canary):
    root, pub, priv, _ = fast_canary
    edit_job(root, priv, canary_plan={"base_sha": BASE_SHA, "head_sha": CLEAN_HEAD_SHA, "planted": []})
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "job.json") in stages


def test_canary_plan_without_canary_marker_is_rejected(fast_canary):
    root, pub, priv, _ = fast_canary
    edit_job(root, priv, canary=None, canned_reviews=False)
    reseal(root, priv, {"canary.json": None})
    report, stages = failed_stages(root, pub)
    assert not report.ok and ("judging", "job.json") in stages


def test_wheel_ships_canary_fixtures():
    import tomllib
    cfg = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())
    wheel = cfg["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["force-include"]["fixtures/canary"] == "hallmarked/_fixtures/canary"
