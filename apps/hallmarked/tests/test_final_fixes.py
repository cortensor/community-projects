"""Final-review fix wave for plan 3: second-opinion homes, judge memory, out_name ids."""
import hashlib
import json
from pathlib import Path

import pytest

from conftest import BASE, HEAD, RUBRIC_DIR
from hallmarked.bundle import BundleWriter
from hallmarked.judging import JudgeCall
from hallmarked.orchestrator import Budgets, _Job
from hallmarked.roster import Roster, WorkerSpec
from hallmarked.signing import generate_keypair
from hallmarked.snapshot import GitSnapshot
from hallmarked import worker as worker_mod
from hallmarked.worker import WorkerSetupError, out_name, prepare_home


def spec(i, provider="echo", model=None):
    return WorkerSpec(id=i, provider=provider, model=model or f"echo-{i}")


@pytest.fixture
def snap(make_repo):
    repo, base, head = make_repo(BASE, HEAD)
    return GitSnapshot(repo, base, head)


def _job(tmp_path, snap, ros, offline=True):
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    priv, _ = generate_keypair()
    job = _Job(job_dir, snap, ros, RUBRIC_DIR, Budgets(), priv, None, ["false"], offline=offline)
    writer = BundleWriter(job_dir / "bundle", {"id": "j", "checks_version": "1",
                                               "rubric": job.rubric.model_dump()})
    return job, writer, priv


def _fake_setup(monkeypatch):
    prepared: list[tuple[str, str, str]] = []

    def fake_prepare(home, provider, model, skill_dir, **k):
        prepared.append((Path(home).name, Path(skill_dir).name, k.get("role", "reviewer")))

    monkeypatch.setattr("hallmarked.orchestrator.prepare_home", fake_prepare)
    monkeypatch.setattr("hallmarked.orchestrator.preflight",
                        lambda home, **k: {"ok": True, "summary": {}, "failed_checks": []})
    return prepared


# -- I1: second-opinion homes are prepared and preflighted up front ------------------------------

def test_preflight_includes_reviewer_judge_homes_for_a_two_judge_roster(tmp_path, snap, monkeypatch):
    prepared = _fake_setup(monkeypatch)
    ros = Roster(workers=[spec("w1"), spec("w2")], judges=[spec("j1"), spec("j2")])
    job, writer, priv = _job(tmp_path, snap, ros)
    assert job._preflight_all(writer) == []
    assert sorted(prepared) == sorted([
        ("w1", "code-review", "reviewer"), ("w2", "code-review", "reviewer"),
        ("j1.judge", "judge", "judge"), ("j2.judge", "judge", "judge"),
        ("w1.judge", "judge", "judge"), ("w2.judge", "judge", "judge")])
    writer.close(priv)
    assert (writer.root / "preflight" / "w1.judge.json").is_file()
    assert (writer.root / "preflight" / "w1.json").is_file()


def test_judge_canary_path_preflights_reviewer_judge_homes(tmp_path, snap, monkeypatch):
    prepared = _fake_setup(monkeypatch)
    ros = Roster(workers=[spec("w1"), spec("w2")], judges=[spec("j1"), spec("j2")])
    job, writer, priv = _job(tmp_path, snap, ros)
    assert job._preflight_all(writer, reviewers=False) == []
    assert sorted(h for h, _, _ in prepared) == ["j1.judge", "j2.judge", "w1.judge", "w2.judge"]


def test_only_possible_second_opinions_get_judge_homes(tmp_path, snap, monkeypatch):
    prepared = _fake_setup(monkeypatch)
    ros = Roster(workers=[spec("w1"), spec("w2")], judges=[spec("j1"), spec("j2"), spec("j3")])
    job, writer, priv = _job(tmp_path, snap, ros)
    assert job._preflight_all(writer) == []
    assert not any(h.startswith("w") and h.endswith(".judge") for h, _, _ in prepared)


def test_judge_spec_says_home_is_prepared(tmp_path, snap, monkeypatch):
    ros = Roster(workers=[spec("w1"), spec("w2")], judges=[spec("j1"), spec("j2")])
    job, writer, priv = _job(tmp_path, snap, ros)
    seen = {}
    monkeypatch.setattr(job, "_spawn", lambda w, attempt, name, s: seen.update(s) or None)
    job._launch_judge(JudgeCall(judge=ros.workers[1], name="w2.w1.attempt1.second.chunk0", writer="w1",
                                attempt=1, indexes=[0], message="m", second=True))
    assert seen["home_prepared"] is True


def test_worker_never_prepares_a_home_the_spec_says_is_prepared(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(worker_mod, "prepare_home", lambda *a, **k: calls.append(a))
    job = tmp_path / "job"
    s = {"job_dir": str(job), "worker": "w2", "attempt": 1, "provider": "echo", "model": "m",
         "rubric_dir": str(RUBRIC_DIR), "skill_dir": str(RUBRIC_DIR / "judge"), "role": "judge",
         "message": "m", "out_name": "w2.w1.attempt1.second.chunk0", "home": str(job / "homes" / "w2.judge"),
         "home_prepared": True}
    with pytest.raises(WorkerSetupError, match="not prepared"):
        worker_mod.run_spec(s, {})
    assert calls == []


# -- MEM: judge homes run with OpenMinion memory disabled ----------------------------------------

def _prepared_home(tmp_path, skill_dir: Path) -> Path:
    home = tmp_path / "h"
    (home / ".openminion").mkdir(parents=True)
    (home / ".openminion" / "agents.json").write_text(json.dumps({
        "runtime": {"memory_enabled": True},
        "system": {"runtime": {"memory_enabled": True, "memory_dynamic_retrieval_enabled": True}}}))
    sha = hashlib.sha256((skill_dir / "SKILL.md").read_text(encoding="utf-8").encode()).hexdigest()
    (home / ".hallmarked-prepared.json").write_text(json.dumps({"skill_sha256": sha, "skill_version_hash": "v"}))
    return home


def test_judge_home_has_memory_disabled(tmp_path):
    home = _prepared_home(tmp_path, RUBRIC_DIR / "judge")
    prepare_home(home, "echo", "m", RUBRIC_DIR / "judge", role="judge")
    cfg = json.loads((home / ".openminion" / "agents.json").read_text())
    assert cfg["runtime"]["memory_enabled"] is False
    assert cfg["runtime"]["memory_dynamic_retrieval_enabled"] is False
    assert "memory_enabled" not in cfg["system"]["runtime"]
    assert "memory_dynamic_retrieval_enabled" not in cfg["system"]["runtime"]


def test_reviewer_home_memory_untouched(tmp_path):
    home = _prepared_home(tmp_path, RUBRIC_DIR)
    prepare_home(home, "echo", "m", RUBRIC_DIR)
    assert json.loads((home / ".openminion" / "agents.json").read_text())["runtime"]["memory_enabled"] is True


# -- T1: out_name accepts every roster id --------------------------------------------------------

@pytest.mark.parametrize("wid", ["_a", "-a", "a"])
def test_out_name_accepts_roster_ids(wid):
    WorkerSpec(id=wid, provider="echo", model="m")
    assert out_name({"worker": wid, "attempt": 1}) == f"{wid}.attempt1"
    assert out_name({"worker": wid, "attempt": 1, "out_name": f"j1.{wid}.attempt1.chunk0"})


@pytest.mark.parametrize("bad", [".", "..", "a/b", "../a", ".a", ""])
def test_out_name_still_rejects_traversal(bad):
    with pytest.raises(WorkerSetupError):
        out_name({"worker": "w", "attempt": 1, "out_name": bad or "/"})


def test_ids_with_leading_underscore_or_dash_work_end_to_end(tmp_path, snap, monkeypatch):
    from test_verify_judging import A, _fake_spawn, review_json, verdict_json
    from hallmarked.orchestrator import run_job
    from hallmarked.verify import verify_bundle
    _fake_setup(monkeypatch)
    monkeypatch.setattr("hallmarked.orchestrator._Job._spawn", _fake_spawn)
    priv, pub = generate_keypair()
    msgs = tmp_path / "msgs"
    msgs.mkdir()

    def put(name, text):
        (msgs / name).write_text(text, encoding="utf-8")
        return [msgs / name]

    files = {"_a": put("a", review_json(A)), "-a": put("b", review_json(A))}
    for j in ("_j", "-j"):
        for w in ("_a", "-a"):
            files[f"{j}.{w}.attempt1.chunk0"] = put(f"{j}{w}", verdict_json({0: "uphold"}))
    ros = Roster(workers=[spec("_a"), spec("-a")], judges=[spec("_j"), spec("-j")])
    res = run_job(tmp_path / "job", snap, ros, RUBRIC_DIR, Budgets(), allow_echo=True, private_key=priv,
                  message_files=files)
    assert res.status == "accepted", res
    rep = verify_bundle(res.bundle_root, pub)
    assert rep.ok, rep.failures
    for wid in ("_a", "-a"):
        assert out_name({"worker": wid, "attempt": 1}) == f"{wid}.attempt1"


# -- I4: per-worker judge eligibility (ruling R9) --------------------------------------------------

from hallmarked.roster import check_roster  # noqa: E402


def live(i, provider, model):
    return WorkerSpec(id=i, provider=provider, model=model)


def test_worker_without_eligible_judge_pair_blocks_the_roster():
    ros = Roster(workers=[live("w1", "prov-a", "m-a"), live("w2", "prov-b", "m-b")],
                 judges=[live("j1", "prov-a", "m-a"), live("j2", "prov-b", "m-c")])
    v = check_roster(ros, allow_echo=False)
    assert not v.ok and "no eligible judge pair for worker w1" in v.reasons


def test_missing_second_opinion_is_a_warning_not_a_block():
    ros = Roster(workers=[live("w1", "prov-a", "m-a"), live("w2", "prov-b", "m-b")],
                 judges=[live("j1", "prov-a", "m-b"), live("j2", "prov-b", "m-c"), live("j3", "prov-a", "m-a")])
    v = check_roster(ros, allow_echo=False)
    assert v.ok, v.reasons
    assert v.warnings == ["no eligible second opinion for worker w1; splits go to the human gate",
                          "no eligible second opinion for worker w2; splits go to the human gate"]


def test_eligible_roster_has_no_warnings():
    ros = Roster(workers=[live("w1", "prov-a", "m-a"), live("w2", "prov-b", "m-b")],
                 judges=[live("j1", "prov-a", "m-c"), live("j2", "prov-b", "m-d")])
    v = check_roster(ros, allow_echo=False)
    assert v.ok and v.warnings == []


def test_offline_roster_eligibility_uses_same_provider_waiver():
    ros = Roster(workers=[spec("w1", model="echo-a"), spec("w2", model="echo-a")],
                 judges=[spec("j1"), spec("j2")])
    v = check_roster(ros, allow_echo=True)
    assert v.ok and v.offline
    assert v.warnings == [f"no eligible second opinion for worker {w}; splits go to the human gate"
                          for w in ("w1", "w2")]


def _stub_processes(monkeypatch, calls_per_run=1):
    from test_verify_judging import _fake_spawn
    _fake_setup(monkeypatch)

    def spawn(self, w, attempt, name, s):
        run = _fake_spawn(self, w, attempt, name, s)
        out = self.job_dir / "out" / f"{name}.json"
        data = json.loads(out.read_text())
        data["stats"]["llm_calls"] = calls_per_run
        out.write_text(json.dumps(data))
        return run

    monkeypatch.setattr("hallmarked.orchestrator._Job._spawn", spawn)


def test_roster_warnings_recorded_in_job_json_and_checked_by_verify(tmp_path, snap, monkeypatch):
    from test_verify_judging import read, reseal
    from hallmarked.canon import canonical_json
    from hallmarked.orchestrator import run_job
    from hallmarked.verify import verify_bundle
    _stub_processes(monkeypatch)
    priv, pub = generate_keypair()
    ros = Roster(workers=[spec("w1", model="echo-a"), spec("w2", model="echo-a")],
                 judges=[spec("j1"), spec("j2")])
    res = run_job(tmp_path / "job", snap, ros, RUBRIC_DIR, Budgets(), allow_echo=True, private_key=priv)
    job = read(res.bundle_root, "job.json")
    assert job["roster_warnings"] == [f"no eligible second opinion for worker {w}; splits go to the human gate"
                                      for w in ("w1", "w2")]
    assert verify_bundle(res.bundle_root, pub).ok
    job["roster_warnings"] = []
    reseal(res.bundle_root, priv, {"job.json": canonical_json(job)})
    rep = verify_bundle(res.bundle_root, pub)
    assert not rep.ok and any("roster_warnings" in f.detail for f in rep.failures), rep.failures


# -- I5: judge call reserve (ruling R10) -----------------------------------------------------------

from hallmarked import orchestrator as orch  # noqa: E402
from hallmarked.orchestrator import max_steps_for  # noqa: E402
from test_verify_judging import judged  # noqa: E402,F401 - fixture


def judge_call_reserve(b, n):
    return orch.judge_call_reserve(b, n)


def test_default_reserve_is_three_calls_per_worker():
    assert judge_call_reserve(Budgets(), 2) == 6
    assert judge_call_reserve(Budgets(judge_call_reserve=10), 2) == 10


def test_max_steps_respects_the_reserve():
    b = Budgets(max_model_calls=60, max_attempts=2)
    assert max_steps_for(b, 2) == (60 - 6) // 4
    assert max_steps_for(Budgets(max_model_calls=60, judge_call_reserve=20), 2) == (60 - 20) // 4


def test_defaults_reviewers_cannot_consume_the_reserve():
    b = Budgets()
    assert max_steps_for(b, 2) * 2 * b.max_attempts <= b.max_model_calls - judge_call_reserve(b, 2)


def test_retry_not_launched_when_it_would_cut_into_the_reserve(tmp_path, snap, monkeypatch):
    from hallmarked.orchestrator import run_job
    _stub_processes(monkeypatch, calls_per_run=10)
    priv, _ = generate_keypair()
    bad = tmp_path / "bad.txt"
    bad.write_text("not a review", encoding="utf-8")
    ros = Roster(workers=[spec("w1")], judges=[spec("j1"), spec("j2")])
    # reserve 3, reviewer share 17, max_steps 8: after 10 calls a retry could reach 18 > 17
    res = run_job(tmp_path / "job", snap, ros, RUBRIC_DIR, Budgets(max_model_calls=20), allow_echo=True,
                  private_key=priv, message_files={"w1": [bad, bad]})
    assert [(r.worker, r.attempt) for r in res.reviews] == [("w1", 1)]
    assert res.status == "rejected"


def test_retry_launched_when_reserve_is_safe(tmp_path, snap, monkeypatch):
    from hallmarked.orchestrator import run_job
    _stub_processes(monkeypatch, calls_per_run=1)
    priv, _ = generate_keypair()
    bad = tmp_path / "bad.txt"
    bad.write_text("not a review", encoding="utf-8")
    ros = Roster(workers=[spec("w1")], judges=[spec("j1"), spec("j2")])
    res = run_job(tmp_path / "job", snap, ros, RUBRIC_DIR, Budgets(max_model_calls=20), allow_echo=True,
                  private_key=priv, message_files={"w1": [bad, bad]})
    assert [(r.worker, r.attempt) for r in res.reviews] == [("w1", 1), ("w1", 2)]


# -- I6: judge_skill_sha256 in job.json --------------------------------------------------------------

def test_job_json_records_judge_skill_sha256_and_verify_requires_hex(tmp_path, snap, monkeypatch):
    from test_verify_judging import read, reseal
    from hallmarked.canon import canonical_json
    from hallmarked.orchestrator import run_job
    from hallmarked.verify import verify_bundle
    _stub_processes(monkeypatch)
    priv, pub = generate_keypair()
    ros = Roster(workers=[spec("w1"), spec("w2")], judges=[spec("j1"), spec("j2")])
    res = run_job(tmp_path / "job", snap, ros, RUBRIC_DIR, Budgets(), allow_echo=True, private_key=priv)
    job = read(res.bundle_root, "job.json")
    assert job["judge_skill_sha256"] == hashlib.sha256((RUBRIC_DIR / "judge" / "SKILL.md").read_bytes()).hexdigest()
    assert verify_bundle(res.bundle_root, pub).ok
    for bad in ("x" * 64, None, 5, "A" * 64):
        job["judge_skill_sha256"] = bad
        reseal(res.bundle_root, priv, {"job.json": canonical_json(job)})
        rep = verify_bundle(res.bundle_root, pub)
        assert not rep.ok and any("judge_skill_sha256" in f.detail for f in rep.failures), (bad, rep.failures)
    del job["judge_skill_sha256"]
    reseal(res.bundle_root, priv, {"job.json": canonical_json(job)})
    assert not verify_bundle(res.bundle_root, pub).ok


# -- I2: reputation/verify boundary ----------------------------------------------------------------

from hallmarked.jobkind import counts_for_reputation  # noqa: E402


def test_counts_for_reputation_excludes_echo_rosters_and_blocked_jobs():
    live_roster = {"workers": [{"id": "w1", "provider": "a", "model": "m"}],
                   "judges": [{"id": "j1", "provider": "b", "model": "n"}]}
    echo_judge = {"workers": [{"id": "w1", "provider": "a", "model": "m"}],
                  "judges": [{"id": "j1", "provider": "echo", "model": "n"}]}
    echo_worker = {"workers": [{"id": "w1", "provider": "Echo", "model": "m"}], "judges": []}
    assert counts_for_reputation({"offline": False, "roster": live_roster}, "accepted")
    assert not counts_for_reputation({"offline": False, "roster": echo_judge}, "accepted")
    assert not counts_for_reputation({"offline": False, "roster": echo_worker}, "rejected")
    assert not counts_for_reputation({"offline": False, "roster": live_roster}, "blocked")


def test_blocked_echo_bundle_is_not_counted(tmp_path, snap):
    from hallmarked.orchestrator import run_job
    from hallmarked.reputation import scan_bundles
    priv, pub = generate_keypair()
    ros = Roster(workers=[spec("w1"), spec("w2")], judges=[spec("j1"), spec("j2")])
    res = run_job(tmp_path / "bundles" / "job", snap, ros, RUBRIC_DIR, Budgets(), allow_echo=False,
                  private_key=priv)
    assert res.status == "blocked"
    (facts,) = scan_bundles(tmp_path / "bundles", pub)
    assert not facts.counted


def _to_budget_stop(root, priv):
    from test_verify_judging import read
    from hallmarked.canon import canonical_json
    result = read(root, "result.json")
    for key in ("outcomes", "accepted_reviews"):
        del result[key]
    result["status"], result["reasons"] = "budget_exceeded", ["budget max_model_calls exhausted"]
    result["budget"]["stopped_by"] = "max_model_calls"
    changes = {"result.json": canonical_json(result)}
    for rel in ("judging.json", "final_review.json", "final_review.md"):
        changes[rel] = None
    for p in (root / "decisions").glob("*.json") if (root / "decisions").is_dir() else []:
        changes[p.relative_to(root).as_posix()] = None
    return result, changes


def test_budget_exceeded_bundle_with_flipped_offline_fails_verify(judged):
    from test_verify_judging import read, reseal
    from hallmarked.canon import canonical_json
    from hallmarked.verify import verify_bundle
    root, pub, priv = judged
    _, changes = _to_budget_stop(root, priv)
    job = read(root, "job.json")
    job["offline"] = False
    changes["job.json"] = canonical_json(job)
    reseal(root, priv, changes)
    rep = verify_bundle(root, pub)
    assert not rep.ok and any(f.record == "job.json" and "roster" in f.detail for f in rep.failures), rep.failures


def test_budget_exceeded_bundle_attempt_rules(judged):
    from test_verify_judging import read, reseal
    from hallmarked.canon import canonical_json
    from hallmarked.verify import verify_bundle
    root, pub, priv = judged
    result, changes = _to_budget_stop(root, priv)
    # attempt 1 of w2 may be missing after a budget stop
    drop = [p for p in read(root, "manifest.json")["files"]
            if p.startswith(("reviews/w2.", "checks/w2.", "replies/w2.")) or ".w2." in p]
    for p in drop:
        changes[p] = None
    result["reviews"] = [r for r in result["reviews"] if r["worker"] != "w2"]
    changes["result.json"] = canonical_json(result)
    reseal(root, priv, changes)
    rep = verify_bundle(root, pub)
    assert rep.ok, rep.failures


def test_budget_exceeded_bundle_with_attempt_gap_fails(judged):
    from test_verify_judging import reseal
    from hallmarked.canon import canonical_json
    from hallmarked.verify import verify_bundle
    root, pub, priv = judged
    result, changes = _to_budget_stop(root, priv)
    for rel in ("reviews", "checks", "replies"):
        changes[f"{rel}/w2.attempt3.json"] = (root / f"{rel}/w2.attempt1.json").read_bytes()
        changes[f"{rel}/w2.attempt1.json"] = None
    for r in result["reviews"]:
        if r["worker"] == "w2":
            r["attempt"] = 3
    changes["result.json"] = canonical_json(result)
    reseal(root, priv, changes)
    rep = verify_bundle(root, pub)
    assert not rep.ok and any("contiguous" in f.detail for f in rep.failures), rep.failures


# -- CLI: Ctrl-C at the human gate -------------------------------------------------------------------

def test_ctrl_c_at_interactive_prompt_exits_130(tmp_path, make_repo, monkeypatch):
    from typer.testing import CliRunner
    import hallmarked.cli as cli
    from conftest import review_with
    _stub_processes(monkeypatch)
    repo, base, head = make_repo(BASE, HEAD)
    roster = tmp_path / "roster.yaml"
    roster.write_text("workers:\n  - {id: w1, provider: echo, model: echo-a}\n"
                      "  - {id: w2, provider: echo, model: echo-b}\n"
                      "judges:\n  - {id: j1, provider: echo, model: echo-j1}\n"
                      "  - {id: j2, provider: echo, model: echo-j2}\n", encoding="utf-8")
    good = tmp_path / "good.txt"
    good.write_text(review_with(), encoding="utf-8")

    def interrupted(*a, **k):
        def decide(info):
            raise KeyboardInterrupt
        return decide

    monkeypatch.setattr(cli, "human_decider", interrupted)
    monkeypatch.setattr(cli, "_has_terminal", lambda: True)
    out = tmp_path / "job"
    res = CliRunner().invoke(cli.app, ["review", "--repo", str(repo), "--base", base, "--head", head,
                                       "--roster", str(roster), "--rubric", str(RUBRIC_DIR), "--out", str(out),
                                       "--allow-echo", "--interactive", "--message-file", f"w1={good}",
                                       "--message-file", f"w2={good}"])
    assert res.exit_code == 130, res.output
    assert f"interrupted; bundle at {out / 'bundle'} is incomplete" in res.output
    assert "Traceback" not in res.output


def test_review_prints_roster_warnings(tmp_path, make_repo, monkeypatch):
    from typer.testing import CliRunner
    import hallmarked.cli as cli
    repo, base, head = make_repo(BASE, HEAD)
    roster = tmp_path / "roster.yaml"
    roster.write_text("workers:\n  - {id: w1, provider: echo, model: echo-a}\n"
                      "  - {id: w2, provider: echo, model: echo-a}\n"
                      "judges:\n  - {id: j1, provider: echo, model: echo-j1}\n"
                      "  - {id: j2, provider: echo, model: echo-j2}\n", encoding="utf-8")

    def stop(*a, **k):
        raise RuntimeError("stop")

    monkeypatch.setattr(cli, "run_job", stop)
    res = CliRunner().invoke(cli.app, ["review", "--repo", str(repo), "--base", base, "--head", head,
                                       "--roster", str(roster), "--rubric", str(RUBRIC_DIR),
                                       "--out", str(tmp_path / "job"), "--allow-echo"])
    assert ("roster warning: no eligible second opinion for worker w1; splits go to the human gate"
            in res.output), res.output


# ===== Final-review fix wave for plan 4 =====================================================

def _p4_ctx(tmp_path, provider="echo"):
    from hallmarked.findings import FindingsLog
    from hallmarked.probes.base import ProbeContext
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    (tmp_path / "work").mkdir(exist_ok=True)
    return ProbeContext(home=home, provider=provider, model=provider, log=FindingsLog(tmp_path / "f.jsonl"),
                        timeout_s=60, scratch=tmp_path / "work")


def test_p4_i1_list_output_type_exception_is_failed_not_a_workaround(tmp_path, monkeypatch):
    from hallmarked.probes import blocks

    class R:
        run_id, text, session_id, stats = "r1", '{"decision": "ok"}', "s", None

        def __init__(self, output):
            self.output = output

    def fake_turn(ctx, block, op, message, **kw):
        ot = kw.get("output_type")
        if getattr(ot, "__origin__", None) is list:
            raise TimeoutError("provider 503\nsecret-ish detail")
        return R(ot(decision="ok"))

    monkeypatch.setattr(blocks, "_agent_turn", fake_turn)
    r = blocks.StructuredOutputProbe().run(_p4_ctx(tmp_path))
    assert r.status == "failed"
    assert "#1004" not in r.reason and "TimeoutError" in r.reason and "\n" not in r.reason


def test_p4_i2_clean_env_strips_the_mcp_publish_switch(tmp_path, monkeypatch):
    from hallmarked.mcp_server import PUBLISH_ENV
    monkeypatch.setenv(PUBLISH_ENV, "1")
    assert PUBLISH_ENV not in worker_mod.clean_env(tmp_path, "echo")


def test_p4_m4_permissions_reason_distinguishes_never_asked(tmp_path, monkeypatch):
    import openminion
    from hallmarked.probes import blocks

    class Res:
        text, run_id = "done", "r"

    class FakeAgent:
        """Runs every forced tool without ever calling the approval callback."""
        def __init__(self, session_id, tools, instructions, forced_tools):
            self.tools, self.forced = tools, forced_tools

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def run(self, message, approval_callback=None):
            for t in self.tools:
                if getattr(t, "__name__", "") == self.forced[0]:
                    t(message)
            return Res()

    monkeypatch.setattr(openminion, "Agent", FakeAgent)
    monkeypatch.setattr(blocks, "_nonce", lambda: "n")
    r = blocks.PermissionsProbe().run(_p4_ctx(tmp_path, provider="openai"))
    assert r.status == "failed"
    assert "never asked" in r.reason or "without" in r.reason
    assert "although approval_callback refused" not in r.reason
