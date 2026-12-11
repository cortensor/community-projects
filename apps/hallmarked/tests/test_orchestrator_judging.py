import json
from pathlib import Path

import pytest

from conftest import BASE, HEAD, RUBRIC_DIR, finding
from hallmarked.bundle import BundleWriter
from hallmarked.judging import JUDGING_VERSION, REASON_AGREE, REASON_NO_PAIR, REASON_SECOND_FAILED
from hallmarked.models import parse_review
from hallmarked.orchestrator import Budgets, ReviewRecord, _Job, run_job, run_judging
from hallmarked.checks import check_review
from hallmarked.roster import Roster, WorkerSpec
from hallmarked.signing import generate_keypair
from hallmarked.snapshot import GitSnapshot
from hallmarked.verify import verify_bundle

N_QUESTIONS = 3
A = dict(claim="total is computed without validation", quote="value = compute_total()",
         line_start=2, line_end=2, symbols=["compute_total"])
A2 = dict(claim="compute_total result is never checked", quote="value = compute_total()",
          line_start=2, line_end=3, symbols=[])
B = dict(claim="returns a value that may be stale", quote="return value", line_start=3, line_end=3,
         symbols=[], severity="minor")


def spec(i, provider="echo", model=None):
    return WorkerSpec(id=i, provider=provider, model=model or f"echo-{i}")


def roster(workers, judges):
    return Roster(workers=[spec(w) for w in workers], judges=[spec(j) for j in judges])


def review_json(*findings):
    return json.dumps({"summary": "s", "no_issues_found": False,
                       "findings": [finding(**f).model_dump(mode="json") for f in findings]})


def verdict_json(votes: dict[int, str]) -> str:
    result = {"uphold": "pass", "reject": "fail", "unsure": "unsure"}
    return json.dumps({"verdicts": [
        {"finding_index": i, "overall": v,
         "criteria": [{"result": result[v], "reason": "r"}] * N_QUESTIONS}
        for i, v in votes.items()]})


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def read(root: Path, rel: str):
    return json.loads((root / rel).read_text(encoding="utf-8"))


def ledger_paths(root: Path) -> list[str]:
    return [json.loads(x).get("path") for x in (root / "ledger.jsonl").read_text().splitlines()]


def entry(judging: dict, writer: str, attempt: int, index: int) -> dict:
    found = [f for f in judging["findings"]
             if (f["writer"], f["attempt"], f["index"]) == (writer, attempt, index)]
    assert len(found) == 1, judging
    return found[0]


@pytest.fixture
def setup(tmp_path, make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    snap = GitSnapshot(repo, base, head)
    priv, pub = generate_keypair()
    msgs = tmp_path / "msgs"
    msgs.mkdir()
    return snap, priv, pub, msgs


@pytest.mark.slow
def test_judges_agree_uphold_and_reject_and_merge_credits_both(tmp_path, setup):
    snap, priv, pub, msgs = setup
    files = {
        "w1": [write(msgs / "w1.json", review_json(A, B))],
        "w2": [write(msgs / "w2.json", review_json(A2))],
    }
    for j in ("j1", "j2"):
        files[f"{j}.w1.attempt1.chunk0"] = [write(msgs / f"{j}.w1", verdict_json({0: "uphold", 1: "reject"}))]
        files[f"{j}.w2.attempt1.chunk0"] = [write(msgs / f"{j}.w2", verdict_json({0: "uphold"}))]
    job = tmp_path / "job"
    res = run_job(job, snap, roster(["w1", "w2"], ["j1", "j2"]), RUBRIC_DIR, Budgets(), allow_echo=True,
                  private_key=priv, message_files=files)
    report = verify_bundle(res.bundle_root, pub)
    assert report.ok, report.failures
    assert res.status == "accepted"
    root = res.bundle_root

    jobj = read(root, "job.json")
    assert jobj["judging_version"] == JUDGING_VERSION
    assert [j["id"] for j in jobj["roster"]["judges"]] == ["j1", "j2"]

    judging = read(root, "judging.json")
    a = entry(judging, "w1", 1, 0)
    assert a["judges"] == ["j1", "j2"] and a["votes"] == ["uphold", "uphold"]
    assert a["second_opinion"] is None
    assert (a["outcome"], a["reason"]) == ("upheld_by_judges", REASON_AGREE)
    assert entry(judging, "w1", 1, 1)["outcome"] == "rejected_by_judges"
    assert entry(judging, "w2", 1, 0)["outcome"] == "upheld_by_judges"
    assert len(judging["findings"]) == 3

    # every judge call: reply recorded, then verdict sealed; no second opinion was needed
    paths = ledger_paths(root)
    for j in ("j1", "j2"):
        for w in ("w1", "w2"):
            name = f"{j}.{w}.attempt1.chunk0"
            reply, sealed = f"replies/{name}.json", f"verdicts/{name}.json"
            assert paths.count(sealed) == 1 and paths.index(reply) < paths.index(sealed)
            assert json.loads((root / sealed).read_text())["verdicts"]
    assert not [p for p in paths if p and ".second." in p]

    # judges see finding data only, never the writer's identity or model
    for w in ("w1", "w2"):
        message = json.loads((job / "specs" / f"j1.{w}.attempt1.chunk0.json").read_text())["message"]
        assert "compute_total" in message
        assert "w1" not in message and "w2" not in message and "echo-" not in message
        spec_json = json.loads((job / "specs" / f"j1.{w}.attempt1.chunk0.json").read_text())
        assert spec_json["home"] == str(job / "homes" / "j1.judge")
    assert (job / "homes" / "j1.judge" / "skills-src" / "hallmarked-code-review-judge" / "SKILL.md").is_file()
    assert not (job / "homes" / "j1").exists()

    final = read(root, "final_review.json")
    assert len(final["findings"]) == 1
    assert final["findings"][0]["found_by"] == ["w1", "w2"]
    assert final["findings"][0]["claim"] == A["claim"]
    assert (root / "final_review.md").read_text(encoding="utf-8").startswith("# Final review")

    result = read(root, "result.json")
    assert result["status"] == "accepted"
    assert result["models"] == {"w1": "echo-w1", "w2": "echo-w2", "j1": "echo-j1", "j2": "echo-j2"}
    assert {(o["writer"], o["index"], o["outcome"]) for o in result["outcomes"]} == {
        ("w1", 0, "upheld_by_judges"), ("w1", 1, "rejected_by_judges"), ("w2", 0, "upheld_by_judges")}
    assert result["accepted_reviews"] == ["w1.attempt1", "w2.attempt1"]
    assert result["budget"]["model_calls"] >= 6  # 2 reviewers + 4 judge calls share the budget


@pytest.mark.slow
def test_split_vote_failed_second_opinion_and_human_gate(tmp_path, setup):
    snap, priv, pub, msgs = setup
    files = {
        "w1": [write(msgs / "w1.json", review_json(A, B))],
        "j1.w1.attempt1.chunk0": [write(msgs / "j1", verdict_json({0: "uphold", 1: "uphold"}))],
        # j2 also names an index it was never given: dropped, never a pass
        "j2.w1.attempt1.chunk0": [write(msgs / "j2", verdict_json({0: "reject", 1: "reject", 7: "uphold"}))],
        "j3.w1.attempt1.second.chunk0": [write(msgs / "j3", "this is not a verdict")],
    }
    seen = []

    def decide_fn(item: dict):
        seen.append(item)
        return "uphold" if item["index"] == 0 else None

    job = tmp_path / "job"
    res = run_job(job, snap, roster(["w1"], ["j1", "j2", "j3"]), RUBRIC_DIR, Budgets(), allow_echo=True,
                  private_key=priv, message_files=files, decide_fn=decide_fn)
    report = verify_bundle(res.bundle_root, pub)
    assert report.ok, report.failures
    assert res.status == "disputed"
    root = res.bundle_root

    judging = read(root, "judging.json")
    f0, f1 = entry(judging, "w1", 1, 0), entry(judging, "w1", 1, 1)
    for f in (f0, f1):
        assert f["votes"] == ["uphold", "reject"]
        assert f["second_opinion"] == {"judge": "j3", "vote": None}
        assert f["reason"] == REASON_SECOND_FAILED
    assert f0["outcome"] == "upheld_by_human" and f0["decision"] == "uphold"
    assert f1["outcome"] == "disputed" and f1["decision"] is None
    assert [s["index"] for s in seen] == [0, 1]
    assert seen[0]["finding"]["claim"] == A["claim"] and seen[0]["votes"] == ["uphold", "reject"]

    decision = read(root, "decisions/w1.attempt1.f0.json")
    assert decision["decision"] == "uphold" and decision["by"] == "human"
    assert decision["finding"]["claim"] == A["claim"]
    assert not (root / "decisions" / "w1.attempt1.f1.json").exists()

    second = "j3.w1.attempt1.second.chunk0"
    assert read(root, f"replies/{second}.json")["raw"] == "openminion: this is not a verdict"
    paths = ledger_paths(root)
    assert paths.index(f"replies/{second}.json") < paths.index(f"verdicts/{second}.json")
    message = json.loads((job / "specs" / f"{second}.json").read_text())["message"]
    assert "Finding 0" in message and "Finding 1" in message

    final = read(root, "final_review.json")
    assert [f["claim"] for f in final["findings"]] == [A["claim"]]
    result = read(root, "result.json")
    assert result["status"] == "disputed"
    assert result["accepted_reviews"] == ["w1.attempt1"]


# -- fast tests: no worker process is started ------------------------------------------------

def test_roster_without_judges_is_blocked(tmp_path, setup):
    snap, priv, pub, _ = setup
    res = run_job(tmp_path / "job", snap, roster(["w1", "w2"], []), RUBRIC_DIR, Budgets(),
                  allow_echo=True, private_key=priv, worker_cmd=["false"])
    assert res.status == "blocked"
    assert verify_bundle(res.bundle_root, pub).ok
    assert "roster has no judges" in read(res.bundle_root, "result.json")["reasons"]
    assert not (tmp_path / "job" / "homes").exists()


def test_judge_id_orchestrator_is_reserved(tmp_path, setup):
    snap, priv, pub, _ = setup
    res = run_job(tmp_path / "job", snap, roster(["w1"], ["j1", "orchestrator"]), RUBRIC_DIR, Budgets(),
                  allow_echo=True, private_key=priv, worker_cmd=["false"])
    assert res.status == "blocked"
    assert any("reserved" in r for r in read(res.bundle_root, "result.json")["reasons"])


def test_no_eligible_pair_goes_to_human_gate_without_any_call(tmp_path, setup):
    snap, priv, pub, _ = setup
    # the writer shares j1's model, so only j2 is eligible: no pair, no vote, straight to the human
    ros = Roster(workers=[spec("w1", model="echo-j1")], judges=[spec("j1"), spec("j2")])
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    job = _Job(job_dir, snap, ros, RUBRIC_DIR, Budgets(), priv, None, ["false"], offline=True)
    writer = BundleWriter(job_dir / "bundle", {"id": "j", "checks_version": "1",
                                               "rubric": job.rubric.model_dump()})
    writer.add_snapshot(snap)
    raw = review_json(A)
    writer.seal_review("w1", 1, raw)
    check = check_review(raw, snap, job.rubric)
    review = parse_review(raw)[0]
    writer.add_check("w1", 1, check, review, snap)
    rec = ReviewRecord(worker="w1", model="echo-j1", attempt=1, review=review, check=check)

    result = run_judging(job, writer, [rec], decide_fn=lambda item: "reject")
    writer.close(priv)
    assert result.stopped_by is None
    (judged,) = result.findings
    assert judged.judges == [] and judged.votes == []
    assert judged.reason == REASON_NO_PAIR and judged.outcome == "rejected_by_human"
    assert read(writer.root, "decisions/w1.attempt1.f0.json")["decision"] == "reject"
    assert read(writer.root, "judging.json")["findings"][0]["outcome"] == "rejected_by_human"
    assert not (job_dir / "specs").exists()
    assert verify_bundle(writer.root, pub).ok


def test_seal_verdict_and_add_text_path_rules(tmp_path):
    w = BundleWriter(tmp_path / "b", {"id": "j", "checks_version": "1"})
    w.seal_verdict("j1.w1.attempt1.chunk0", '{"verdicts": []}')
    assert (tmp_path / "b" / "verdicts" / "j1.w1.attempt1.chunk0.json").read_text() == '{"verdicts": []}'
    for bad in ("../x", "a/b", "", ".hidden", "a..b"):
        with pytest.raises(ValueError):
            w.seal_verdict(bad, "x")
    with pytest.raises(ValueError):
        w.seal_verdict("j1.w1.attempt1.chunk0", "again")
    with pytest.raises(ValueError):
        w.add_json("verdicts/forged.json", {}, kind="x")
    w.add_text("final_review.md", "# Final review\n", kind="final_review")
    assert (tmp_path / "b" / "final_review.md").read_text() == "# Final review\n"
    for bad in ("../x.md", "reviews/x.md", "verdicts/x.md", "job.json", "/abs.md"):
        with pytest.raises(ValueError):
            w.add_text(bad, "x", kind="x")
    kinds = [json.loads(x)["kind"] for x in (tmp_path / "b" / "ledger.jsonl").read_text().splitlines()]
    assert "verdict_sealed" in kinds


def _job(tmp_path, snap, priv, ros, budgets=Budgets()):
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    job = _Job(job_dir, snap, ros, RUBRIC_DIR, budgets, priv, None, ["false"], offline=True)
    writer = BundleWriter(job_dir / "bundle", {"id": "j", "checks_version": "1",
                                               "rubric": job.rubric.model_dump()})
    writer.add_snapshot(snap)
    return job, writer


def test_reviewer_as_second_opinion_never_uses_its_reviewer_home(tmp_path, setup, monkeypatch):
    from hallmarked.judging import JudgeCall as _JudgeCall
    snap, priv, pub, _ = setup
    job, writer = _job(tmp_path, snap, priv, roster(["w1", "w2"], ["j1", "j2"]))
    seen = {}
    monkeypatch.setattr(job, "_spawn", lambda w, attempt, name, spec: seen.update(spec) or None)
    reviewer = job.roster.workers[1]
    job._launch_judge(_JudgeCall(judge=reviewer, name="w2.w1.attempt1.second.chunk0", writer="w1",
                                 attempt=1, indexes=[0], message="m", second=True))
    assert seen["home"] == str(job.job_dir / "homes" / "w2.judge")
    assert seen["role"] == "judge" and seen["worker"] == "w2"


def test_budget_exhausted_before_judging_starts_nothing(tmp_path, setup):
    snap, priv, pub, _ = setup
    job, writer = _job(tmp_path, snap, priv, roster(["w1"], ["j1", "j2"]), Budgets(max_model_calls=2))
    raw = review_json(A)
    writer.seal_review("w1", 1, raw)
    check = check_review(raw, snap, job.rubric)
    review = parse_review(raw)[0]
    writer.add_check("w1", 1, check, review, snap)
    job.model_calls = 2
    result = run_judging(job, writer, [ReviewRecord("w1", "echo-w1", 1, review, check)])
    writer.close(priv)
    assert result.stopped_by == "max_model_calls"
    assert not (job.job_dir / "specs").exists()
    assert not (writer.root / "judging.json").exists()
    assert verify_bundle(writer.root, pub).ok


def test_preflight_runs_concurrently_and_records_in_roster_order(tmp_path, setup, monkeypatch):
    import threading
    import time as _time
    snap, priv, pub, _ = setup
    active, peak, lock, homes = [0], [0], threading.Lock(), []

    def fake_prepare(home, provider, model, skill_dir, **k):
        homes.append((Path(home).name, Path(skill_dir).name))

    def fake_preflight(home, **k):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        _time.sleep(0.2 if Path(home).name == "w1" else 0.05)
        with lock:
            active[0] -= 1
        return {"ok": True, "summary": {}, "failed_checks": [], "home": Path(home).name}

    monkeypatch.setattr("hallmarked.orchestrator.prepare_home", fake_prepare)
    monkeypatch.setattr("hallmarked.orchestrator.preflight", fake_preflight)
    ros = roster(["w1", "w2", "w3"], ["j1", "j2", "j3"])
    job, writer = _job(tmp_path, snap, priv, ros)
    t0 = _time.monotonic()
    assert job._preflight_all(writer) == []
    assert _time.monotonic() - t0 < 0.2 * 6 * 0.6
    assert 1 < peak[0] <= 4
    assert sorted(homes) == sorted([("w1", "code-review"), ("w2", "code-review"), ("w3", "code-review"),
                                    ("j1.judge", "judge"), ("j2.judge", "judge"), ("j3.judge", "judge")])
    writer.close(priv)
    pre = [p for p in ledger_paths(writer.root) if p and p.startswith("preflight/")]
    assert pre == [f"preflight/{i}.json" for i in ("w1", "w2", "w3", "j1", "j2", "j3")]
    assert read(writer.root, "preflight/j1.json")["home"] == "j1.judge"
