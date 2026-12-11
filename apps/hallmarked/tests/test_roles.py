"""Building-block roles (plan 4, task 3): lessons as the memory fallback, the roles recorded in
job.json, `canary --schedule` (print only) and `hallmarked mcp serve` over stdio.

Bundles are written by the real orchestrator with the worker process stubbed (no model call,
no OpenMinion process); only the MCP stdio test starts processes and is marked slow."""
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import BASE, HEAD, RUBRIC_DIR
from hallmarked import lessons
from hallmarked.canon import canonical_json
from hallmarked.cli import app
from hallmarked.orchestrator import Budgets, run_job
from hallmarked.roster import Roster, WorkerSpec
from hallmarked.signing import generate_keypair
from hallmarked.snapshot import GitSnapshot
from hallmarked.verify import VerifyReport, verify_bundle
from hallmarked.worker import agent_arguments
from test_verify_judging import A, A2, _fake_spawn, reseal, review_json, verdict_json

runner = CliRunner()
FAKE = dict(claim="the helper deletes the cache", quote="cache.clear()  # not in the file",
            line_start=2, line_end=2, symbols=["clear_cache_nowhere"])


def _stub_processes(monkeypatch):
    monkeypatch.setattr("hallmarked.orchestrator._Job._spawn", _fake_spawn)
    monkeypatch.setattr("hallmarked.orchestrator.prepare_home", lambda *a, **k: None)
    monkeypatch.setattr("hallmarked.orchestrator.preflight",
                        lambda home, **k: {"ok": True, "summary": {}, "failed_checks": []})


def _put(msgs: Path, name: str, text: str) -> Path:
    p = msgs / name
    p.write_text(text, encoding="utf-8")
    return p


def live_roster() -> Roster:
    return Roster(workers=[WorkerSpec(id="w1", provider="prov-a", model="model-w1"),
                           WorkerSpec(id="w2", provider="prov-b", model="model-w2")],
                  judges=[WorkerSpec(id="j1", provider="prov-a", model="model-j1"),
                          WorkerSpec(id="j2", provider="prov-b", model="model-j2")])


def run_live(tmp_path, make_repo, priv, name="job", **kw):
    """A live-shaped job (no echo member) whose w1 fabricates on attempt 1 and is fine on attempt 2."""
    repo, base, head = make_repo(BASE, HEAD)
    snap = GitSnapshot(repo, base, head)
    msgs = tmp_path / f"msgs-{name}"
    msgs.mkdir()
    files = {"w1": [_put(msgs, "w1a1", review_json(FAKE)), _put(msgs, "w1a2", review_json(A))],
             "w2": [_put(msgs, "w2a1", review_json(A2))],
             "j1.w1.attempt2.chunk0": [_put(msgs, "a", verdict_json({0: "uphold"}))],
             "j2.w1.attempt2.chunk0": [_put(msgs, "b", verdict_json({0: "uphold"}))],
             "j1.w2.attempt1.chunk0": [_put(msgs, "c", verdict_json({0: "uphold"}))],
             "j2.w2.attempt1.chunk0": [_put(msgs, "d", verdict_json({0: "uphold"}))]}
    return run_job(tmp_path / name, snap, live_roster(), RUBRIC_DIR, Budgets(), private_key=priv,
                   message_files=files, **kw)


@pytest.fixture
def live_failed(tmp_path, make_repo, monkeypatch):
    _stub_processes(monkeypatch)
    priv, pub = generate_keypair()
    res = run_live(tmp_path, make_repo, priv)
    assert verify_bundle(res.bundle_root, pub).ok
    checks = json.loads((res.bundle_root / "checks" / "w1.attempt1.json").read_text())
    assert checks["mechanically_acceptable"] is False  # the lesson source really failed
    return res.bundle_root, pub, priv


def scan_root(tmp_path, *bundles):
    root = tmp_path / "scan"
    root.mkdir(parents=True, exist_ok=True)
    for name, src in bundles:
        shutil.copytree(src, root / name)
    return root


# -- lessons ----------------------------------------------------------------------------------

def test_lessons_come_from_the_models_own_failed_checks_and_are_deterministic(live_failed, tmp_path):
    root, pub, _ = live_failed
    scan = scan_root(tmp_path, ("b-live", root), ("a-live", root))
    text = lessons.build(scan, pub, "model-w1")
    assert text and text == lessons.build(scan, pub, "model-w1")
    assert "2 verified" in text  # both copies counted, in sorted order
    assert "fabricated" in text
    failed = sorted({o["name"] for f in json.loads((root / "checks" / "w1.attempt1.json").read_text())["findings"]
                     for o in f["outcomes"] if not o["passed"]})
    assert failed and all(name in text for name in failed[:5])
    assert lessons.build(scan, pub, "prov-a/model-w1") == text  # provider prefix is normalised
    assert lessons.build(scan, pub, "model-w2") == ""  # w2 never failed a check
    assert lessons.build(scan, pub, "model-unknown") == ""
    one = lessons.build(scan, pub, "model-w1", limit=1)
    assert len([x for x in one.splitlines() if x.startswith("- ")]) == 1
    with pytest.raises(ValueError):
        lessons.build(scan, pub, "model-w1", limit=0)
    with pytest.raises(ValueError, match="pinned"):
        lessons.build(scan, None, "model-w1")


def test_lessons_exclude_canary_offline_echo_tampered_and_foreign_key_bundles(live_failed, tmp_path, monkeypatch):
    root, pub, priv = live_failed
    variants = {}
    for name, change in (("canary", {"canary": "worker"}), ("offline", {"offline": True})):
        dst = tmp_path / f"v-{name}"
        shutil.copytree(root, dst)
        job = json.loads((dst / "job.json").read_text())
        job.update(change)
        reseal(dst, priv, {"job.json": canonical_json(job)})
        variants[name] = dst
    echo = tmp_path / "v-echo"
    shutil.copytree(root, echo)
    job = json.loads((echo / "job.json").read_text())
    job["roster"]["judges"][0]["provider"] = "echo"
    reseal(echo, priv, {"job.json": canonical_json(job)})
    scan = scan_root(tmp_path, *variants.items(), ("echo", echo))
    # stand in for verify so only the canary/offline/echo rule can exclude them
    monkeypatch.setattr("hallmarked.reputation.verify_bundle",
                        lambda p, k, allow_unpinned=False: VerifyReport(ok=True, failures=[], signature="pinned", rechecked=0))
    assert lessons.build(scan, pub, "model-w1") == ""
    monkeypatch.undo()
    tampered = scan_root(tmp_path / "t", ("tampered", root))
    review = tampered / "tampered" / "reviews" / "w1.attempt1.json"
    review.write_text(review.read_text() + " ", encoding="utf-8")
    assert lessons.build(tampered, pub, "model-w1") == ""
    _, other_pub = generate_keypair()
    assert lessons.build(scan_root(tmp_path / "k", ("live", root)), other_pub, "model-w1") == ""


# -- roles recorded in job.json ---------------------------------------------------------------

def test_job_json_records_block_roles_and_lessons_reach_the_worker(tmp_path, make_repo, monkeypatch):
    _stub_processes(monkeypatch)
    specs = {}

    def spawn(self, w, attempt, name, spec):
        specs[name] = spec
        return _fake_spawn(self, w, attempt, name, spec)
    monkeypatch.setattr("hallmarked.orchestrator._Job._spawn", spawn)
    priv, pub = generate_keypair()
    text = "Lessons from your past reviews:\n- quote_matches failed 2 time(s)"
    res = run_live(tmp_path, make_repo, priv, lessons={"w1": text})
    job = json.loads((res.bundle_root / "job.json").read_text())
    assert job["blocks"] == {"skills": "used", "memory": "fallback:lessons_file"}
    sha = hashlib.sha256(text.encode()).hexdigest()
    empty = hashlib.sha256(b"").hexdigest()
    assert job["memory"] == {"w1": {"role": "fallback:lessons_file", "lessons_sha256": sha},
                             "w2": {"role": "fallback:lessons_file", "lessons_sha256": empty}}
    assert (res.bundle_root / "lessons" / "w1.txt").read_text(encoding="utf-8") == text
    assert verify_bundle(res.bundle_root, pub).ok
    spec = dict(specs["w1.attempt1"])
    assert spec["lessons"] == text and spec["memory"] == "fallback:lessons_file"
    # the fallback puts the lessons in the instructions, never in the message
    spec.update(repo_dir=str(tmp_path / "repo"))
    args = agent_arguments(spec)
    assert args["instructions"].endswith(text) and text not in args["message"]
    no_lessons = dict(spec, lessons="")
    assert agent_arguments(no_lessons)["instructions"] == (RUBRIC_DIR / "SKILL.md").read_text(encoding="utf-8")
    from hallmarked import worker
    assert worker.MEMORY_USED == lessons.MEMORY_USED
    used = dict(spec, memory="used")
    assert text not in agent_arguments(used)["instructions"]  # real memory: pinned, not in the prompt


def test_lessons_file_is_checked_against_job_json_only_when_recorded(tmp_path, make_repo, monkeypatch):
    _stub_processes(monkeypatch)
    priv, pub = generate_keypair()
    res = run_live(tmp_path, make_repo, priv, lessons={"w1": "lesson one"})
    reseal(res.bundle_root, priv, {"lessons/w1.txt": b"lesson two"})
    rep = verify_bundle(res.bundle_root, pub)
    assert not rep.ok and [(f.stage, f.record) for f in rep.failures] == [("roles", "lessons/w1.txt")]
    job = json.loads((res.bundle_root / "job.json").read_text())
    for key in ("memory", "blocks"):
        job.pop(key)
    reseal(res.bundle_root, priv, {"job.json": canonical_json(job)})
    assert verify_bundle(res.bundle_root, pub).ok  # bundles without the keys prove what they always did


def test_memory_is_used_only_for_providers_a_probe_showed(tmp_path, make_repo, monkeypatch):
    _stub_processes(monkeypatch)
    priv, pub = generate_keypair()
    res = run_live(tmp_path, make_repo, priv, lessons={"w1": "x", "w2": "y"}, memory_providers=frozenset({"prov-b"}))
    job = json.loads((res.bundle_root / "job.json").read_text())
    assert job["blocks"]["memory"] == "mixed"
    assert job["memory"]["w1"]["role"] == "fallback:lessons_file" and job["memory"]["w2"]["role"] == "used"
    assert verify_bundle(res.bundle_root, pub).ok


def test_memory_is_not_used_when_a_memory_provider_has_no_lessons(tmp_path, make_repo, monkeypatch):
    """pin_lessons is skipped for empty lessons, so the role must not say `used` (final review M5)."""
    _stub_processes(monkeypatch)
    priv, pub = generate_keypair()
    res = run_live(tmp_path, make_repo, priv, lessons={"w1": "x"}, memory_providers=frozenset({"prov-a", "prov-b"}))
    job = json.loads((res.bundle_root / "job.json").read_text())
    assert job["memory"]["w1"]["role"] == "used"
    assert job["memory"]["w2"]["role"] == "fallback:lessons_file"
    assert verify_bundle(res.bundle_root, pub).ok


def test_memory_providers_come_only_from_a_verified_live_probe_bundle(tmp_path):
    from hallmarked.bundle import BundleWriter
    from hallmarked.probes.base import ProbeResult

    priv, pub = generate_keypair()

    def probe_bundle(name, status, provider):
        offline = provider == "echo"
        r = ProbeResult(block="memory", name="pinned_block", status=status, reason="" if status == "worked" else "r",
                        provider=provider, model="m", offline=offline, openminion_version="0.1.25")
        w = BundleWriter(tmp_path / name, {"id": name, "kind": "probe", "checks_version": "1", "offline": offline,
                                           "providers": [provider]})
        w.add_json(f"probes/memory.pinned_block.{provider}.json", r.model_dump(mode="json"), kind="probe_result")
        w.close(priv)
        return tmp_path / name

    ok = probe_bundle("ok", "worked", "prov-a")
    assert verify_bundle(ok, pub).ok
    assert lessons.memory_providers(ok, pub) == frozenset({"prov-a"})
    assert lessons.memory_providers(probe_bundle("failed", "failed", "prov-a"), pub) == frozenset()
    assert lessons.memory_providers(probe_bundle("workaround", "worked_with_workaround", "prov-a"), pub) == frozenset()
    assert lessons.memory_providers(probe_bundle("echo", "worked", "echo"), pub) == frozenset()
    _, other = generate_keypair()
    with pytest.raises(ValueError):
        lessons.memory_providers(ok, other)
    with pytest.raises(ValueError):
        lessons.memory_providers(ok, None)


# -- canary --schedule ------------------------------------------------------------------------

def _roster_file(tmp_path) -> Path:
    p = tmp_path / "roster.yaml"
    p.write_text("workers:\n  - {id: w1, provider: echo, model: echo-w1}\njudges:\n"
                 "  - {id: j1, provider: echo, model: echo-j1}\n  - {id: j2, provider: echo, model: echo-j2}\n")
    return p


@pytest.mark.parametrize("state,route", [("unreachable", "fallback:crontab"), ("ok", "openminion_cron")])
def test_canary_schedule_prints_one_line_and_runs_nothing(tmp_path, monkeypatch, state, route):
    monkeypatch.setattr("hallmarked.canary.daemon_state_for_home", lambda home: (state, "127.0.0.1:18789"))
    ran = []
    monkeypatch.setattr("hallmarked.cli.run_canary", lambda *a, **k: ran.append(a))
    monkeypatch.setattr("subprocess.run", lambda *a, **k: ran.append(a))
    out = runner.invoke(app, ["canary", "--kind", "worker", "--roster", str(_roster_file(tmp_path)),
                              "--schedule", "0 3 * * 1", "--allow-echo"])
    assert out.exit_code == 0, out.output
    assert ran == []
    lines = out.output.splitlines()
    assert f"schedule route: {route}" in lines
    cmd = [x for x in lines if x.startswith("schedule command (not run): ")]
    assert len(cmd) == 1
    if route == "fallback:crontab":
        assert cmd[0].split(": ", 1)[1].startswith("0 3 * * 1 ")
        assert " canary --kind worker " in cmd[0] and "--out-base" in cmd[0] and "--allow-echo" in cmd[0]
    else:
        assert " cron create --cron '0 3 * * 1' " in cmd[0] and "canary --kind worker" in cmd[0]
    assert "--schedule" not in cmd[0].split(": ", 1)[1]


def test_canary_schedule_rejects_a_bad_cron(tmp_path):
    for bad in ("0 3 * *", "0 3 * * 1; rm -rf /", "0 3 * * 1\n* * * * *"):
        out = runner.invoke(app, ["canary", "--kind", "worker", "--roster", str(_roster_file(tmp_path)),
                                  "--schedule", bad])
        assert out.exit_code == 2 and "not a 5-field cron expression" in out.output, (bad, out.output)
    out = runner.invoke(app, ["canary", "--kind", "worker", "--roster", str(_roster_file(tmp_path))])
    assert out.exit_code == 2 and "--out" in out.output


def test_canary_run_with_schedule_records_the_tasks_role(tmp_path, monkeypatch):
    from hallmarked.canary import run_judge_canary
    from test_canary import judge_files, roster
    _stub_processes(monkeypatch)
    priv, pub = generate_keypair()
    schedule = {"cron": "0 3 * * 1", "route": "fallback:crontab", "daemon": "unreachable"}
    res, _ = run_judge_canary(tmp_path / "job", roster(), RUBRIC_DIR, Budgets(), allow_echo=True, private_key=priv,
                              message_files=judge_files(tmp_path, {"j1": "reject", "j2": "reject"}), schedule=schedule)
    job = json.loads((res.bundle_root / "job.json").read_text())
    assert job["schedule"] == schedule and job["blocks"]["tasks"] == "fallback:crontab"
    assert job["blocks"]["memory"] == "not_used" and job["memory"] == {}  # canned reviews: no reviewer turn
    assert verify_bundle(res.bundle_root, pub).ok


# -- MCP --------------------------------------------------------------------------------------

def test_request_verified_review_only_plans(tmp_path):
    from hallmarked import mcp_server
    got = mcp_server.request_verified_review({"pr": "octo/repo#7", "roster": "r.yaml", "out": "jobs/x"})
    assert got["started"] is False
    assert got["argv"][:2] == ["hallmarked", "review"] and "--pr" in got["argv"]
    assert got["command"].startswith("hallmarked review ")
    with pytest.raises(ValueError):
        mcp_server.request_verified_review({"roster": "r.yaml", "out": "x"})
    with pytest.raises(ValueError):
        mcp_server.request_verified_review({"pr": "a/b#1", "repo": ".", "roster": "r", "out": "x"})


def test_mcp_registrar_is_inert_unless_mcp_serve_enables_it(monkeypatch):
    from hallmarked import mcp_server
    monkeypatch.delenv(mcp_server.PUBLISH_ENV, raising=False)
    assert mcp_server.REGISTRAR.is_provider_only is True and mcp_server.REGISTRAR.get_manifest(None) is None
    monkeypatch.setenv(mcp_server.PUBLISH_ENV, "1")
    assert mcp_server.REGISTRAR.is_provider_only is False
    assert mcp_server.REGISTRAR.get_manifest(None) is not None


@pytest.mark.slow
def test_mcp_serve_stdio_lists_exactly_two_tools_and_verifies_a_bundle(tmp_path, snap, rubric):
    from conftest import build_bundle
    from hallmarked import mcp_server
    import base64
    root, pub, _ = build_bundle(tmp_path / "bundle", snap, rubric)
    key = tmp_path / "k.pub"
    key.write_text(base64.b64encode(pub).decode() + "\n")
    hm = str(Path(sys.executable).parent / "hallmarked")
    replies = mcp_server.stdio_exchange(
        [hm, "mcp", "serve", "--home", str(tmp_path / "mcp-home")],
        [("tools/list", {}),
         ("tools/call", {"name": mcp_server.published_name("verify_bundle"),
                         "arguments": {"bundle": str(root), "public_key": str(key)}}),
         ("tools/call", {"name": mcp_server.published_name("request_verified_review"),
                         "arguments": {"pr": "octo/repo#7", "roster": "r.yaml", "out": "jobs/x"}})],
        timeout_s=120)
    init, listed, verified, planned = replies
    assert init["result"]["serverInfo"]["name"]
    names = sorted(t["name"] for t in listed["result"]["tools"])
    assert names == sorted(mcp_server.published_name(n) for n in ("verify_bundle", "request_verified_review"))
    data = verified["result"]["structuredContent"]["data"]
    assert verified["result"]["isError"] is False
    assert data["bundle_ok"] is True and data["signature"] == "pinned" and data["failures"] == []
    plan = planned["result"]["structuredContent"]["data"]
    assert plan["started"] is False and plan["command"].startswith("hallmarked review ")


def test_review_cli_builds_lessons_from_pinned_bundles_and_passes_them_on(live_failed, tmp_path, monkeypatch):
    import base64
    from hallmarked.orchestrator import JobResult
    root, pub, _ = live_failed
    scan = scan_root(tmp_path, ("live", root))
    key = tmp_path / "k.pub"
    key.write_text(base64.b64encode(pub).decode() + "\n")
    ros = tmp_path / "roster.yaml"
    ros.write_text("workers:\n  - {id: r1, provider: prov-a, model: model-w1}\n  - {id: r2, provider: prov-b, model: model-w2}\n"
                   "judges:\n  - {id: j1, provider: prov-a, model: model-j1}\n  - {id: j2, provider: prov-b, model: model-j2}\n")
    seen = {}

    def fake_run_job(out, snap, roster, rubric, budgets, **kw):
        seen.update(kw)
        raise RuntimeError("stop here")
    monkeypatch.setattr("hallmarked.cli.run_job", fake_run_job)
    repo = tmp_path / "repo"  # created by the live_failed fixture
    base = ["review", "--repo", str(repo), "--base", "HEAD~1", "--head", "HEAD", "--roster", str(ros),
            "--rubric", str(RUBRIC_DIR), "--out", str(tmp_path / "out")]
    assert runner.invoke(app, [*base, "--lessons-bundles", str(scan)]).exit_code == 2  # no pinned key
    assert runner.invoke(app, [*base, "--public-key", str(key)]).exit_code == 2  # key without a use
    out = runner.invoke(app, [*base, "--lessons-bundles", str(scan), "--public-key", str(key)])
    assert "stop here" in out.output, out.output
    assert seen["lessons"]["r1"] == lessons.build(scan, pub, "model-w1") != ""
    assert seen["lessons"]["r2"] == "" and seen["memory_providers"] == frozenset()
