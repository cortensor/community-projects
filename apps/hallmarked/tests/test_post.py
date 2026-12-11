"""`hallmarked post`: every refusal exits 2 and sends nothing; the approved path sends once.

Bundles are written by the real orchestrator (only the worker process is stubbed, as in
test_verify_judging), so the real verify_bundle runs against them. The sender is always a fake:
nothing here can reach GitHub."""
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import BASE, HEAD, RUBRIC_DIR
from hallmarked import cli as cli_mod
from hallmarked import post as post_mod
from hallmarked.cli import app
from hallmarked.orchestrator import Budgets, run_job
from hallmarked.post import PostRefused, make_approval_callback, run_post
from hallmarked.roster import Roster, WorkerSpec
from hallmarked.signing import generate_keypair, load_key, write_keypair
from hallmarked.snapshot import GitSnapshot
from hallmarked.verify import verify_bundle
from test_verify_judging import A, A2, _fake_spawn, review_json, verdict_json

runner = CliRunner()
REMOTE = "https://github.com/octo/widgets"
TARGET = {"remote_url": REMOTE, "pr": 7, "base_branch": "main", "base_sha": "a" * 40, "head_sha": "b" * 40}


class FakeSender:
    def __init__(self, result=None, exc=None):
        self.calls, self.result, self.exc, self.approved = [], result or {"ok": True, "id": 1}, exc, None

    def __call__(self, repo, pr, body, approval_callback):
        self.calls.append((repo, pr, body))
        self.approved = approval_callback(post_mod.POST_TOOL, {"owner": repo.split("/")[0],
                                          "repo": repo.split("/")[1], "number": pr, "body": body}, "ap1")
        if self.exc:
            raise self.exc
        return self.result


@pytest.fixture
def stub_worker(monkeypatch):
    monkeypatch.setattr("hallmarked.orchestrator._Job._spawn", _fake_spawn)
    monkeypatch.setattr("hallmarked.orchestrator.prepare_home", lambda *a, **k: None)
    monkeypatch.setattr("hallmarked.orchestrator.preflight",
                        lambda home, **k: {"ok": True, "summary": {}, "failed_checks": []})


@pytest.fixture
def keys():
    return generate_keypair()


@pytest.fixture
def make_bundle(tmp_path, make_repo, stub_worker, keys):
    priv, _ = keys
    counter = [0]

    def build(kind="live", target=TARGET):
        counter[0] += 1
        repo, base, head = make_repo(BASE, HEAD) if counter[0] == 1 else (tmp_path / "repo", None, None)
        if counter[0] > 1:
            import subprocess
            head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
            base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD~1"], text=True).strip()
        snap = GitSnapshot(repo, base, head)
        msgs = tmp_path / f"msgs{counter[0]}"
        msgs.mkdir()

        def put(name, text):
            p = msgs / name
            p.write_text(text, encoding="utf-8")
            return [p]

        files = {"w1": put("w1", review_json(A)), "w2": put("w2", review_json(A2)),
                 "j1.w1.attempt1.chunk0": put("a", verdict_json({0: "uphold"})),
                 "j2.w1.attempt1.chunk0": put("b", verdict_json({0: "uphold"})),
                 "j1.w2.attempt1.chunk0": put("c", verdict_json({0: "uphold"})),
                 "j2.w2.attempt1.chunk0": put("d", verdict_json({0: "uphold"}))}
        prov = ("echo", "echo") if kind == "echo" else ("prov-a", "prov-b")
        ros = Roster(workers=[WorkerSpec(id="w1", provider=prov[0], model="m-w1"),
                              WorkerSpec(id="w2", provider=prov[1], model="m-w2")],
                     judges=[WorkerSpec(id="j1", provider=prov[0], model="m-j1"),
                             WorkerSpec(id="j2", provider=prov[1], model="m-j2")])
        res = run_job(tmp_path / f"job{counter[0]}", snap, ros, RUBRIC_DIR, Budgets(),
                      allow_echo=kind == "echo", private_key=priv, message_files=files, target=target)
        return res

    return build


def go(bundle, keys, tmp_path, sender, *, repo="octo/widgets", pr=7, tty=True, answer="yes",
       verifier=verify_bundle, public=None):
    priv, pub = keys
    out: list[str] = []

    def read(prompt):
        if answer is None:
            raise EOFError
        return answer

    return run_post(bundle, repo, pr, public or pub, priv, tmp_path / "posts", has_tty=tty, read=read,
                    write=out.append, sender=sender, verifier=verifier), out


def refused(bundle, keys, tmp_path, **kw):
    sender = kw.pop("sender", FakeSender())
    with pytest.raises(PostRefused):
        go(bundle, keys, tmp_path, sender, **kw)
    assert sender.calls == []
    assert not (tmp_path / "posts").exists()
    return sender


def test_approved_path_sends_once_and_record_verifies(make_bundle, keys, tmp_path):
    res = make_bundle()
    assert res.status == "accepted"
    sender = FakeSender()
    outcome, shown = go(res.bundle_root, keys, tmp_path, sender)
    assert len(sender.calls) == 1
    repo, pr, body = sender.calls[0]
    assert (repo, pr) == ("octo/widgets", 7)
    assert body.startswith((res.bundle_root / "final_review.md").read_text(encoding="utf-8").rstrip())
    assert "hallmarked verify" in body and res.root_hash in body
    assert sender.approved is True
    assert "\n".join(shown).count(body) == 1  # the full comment was shown
    rec = outcome.record_dir
    assert rec == tmp_path / "posts" / res.bundle_root.parent.name
    rep = verify_bundle(rec, keys[1])
    assert rep.ok, rep.failures
    data = json.loads((rec / "post.json").read_text(encoding="utf-8"))
    assert data["repo"] == "octo/widgets" and data["pr"] == 7 and data["approval"]["typed"] == "yes"
    assert data["source"]["root_hash"] == res.root_hash and data["result"] == {"ok": True, "id": 1}
    assert json.loads((rec / "job.json").read_text(encoding="utf-8"))["kind"] == "post"


def test_original_bundle_is_untouched(make_bundle, keys, tmp_path):
    res = make_bundle()
    before = {p.name: p.read_bytes() for p in res.bundle_root.rglob("*") if p.is_file()}
    go(res.bundle_root, keys, tmp_path, FakeSender())
    assert {p.name: p.read_bytes() for p in res.bundle_root.rglob("*") if p.is_file()} == before
    assert verify_bundle(res.bundle_root, keys[1]).ok


def test_sender_failure_is_recorded_and_record_verifies(make_bundle, keys, tmp_path):
    res = make_bundle()
    outcome, _ = go(res.bundle_root, keys, tmp_path, FakeSender(exc=RuntimeError("boom")))
    assert outcome.result["ok"] is False and "boom" in outcome.result["error"]
    assert verify_bundle(outcome.record_dir, keys[1]).ok


def test_no_tty_refused(make_bundle, keys, tmp_path):
    refused(make_bundle().bundle_root, keys, tmp_path, tty=False)


@pytest.mark.parametrize("answer", ["no", "y", "YES", "Yes", "yes please", "", None])
def test_anything_but_typed_yes_refused(make_bundle, keys, tmp_path, answer):
    refused(make_bundle().bundle_root, keys, tmp_path, answer=answer)


def test_offline_job_refused(make_bundle, keys, tmp_path):
    res = make_bundle("echo")
    assert res.status == "accepted"
    refused(res.bundle_root, keys, tmp_path)


def test_blocked_job_refused(tmp_path, make_repo, stub_worker, keys):
    repo, base, head = make_repo(BASE, HEAD)
    ros = Roster(workers=[WorkerSpec(id="w1", provider="echo", model="m"), WorkerSpec(id="w2", provider="echo", model="n")],
                 judges=[WorkerSpec(id="j1", provider="echo", model="o"), WorkerSpec(id="j2", provider="echo", model="p")])
    res = run_job(tmp_path / "job", GitSnapshot(repo, base, head), ros, RUBRIC_DIR, Budgets(),
                  private_key=keys[0], target=TARGET)
    assert res.status == "blocked"
    refused(res.bundle_root, keys, tmp_path)


def test_other_repo_refused(make_bundle, keys, tmp_path):
    refused(make_bundle().bundle_root, keys, tmp_path, repo="octo/other")


def test_other_pr_refused(make_bundle, keys, tmp_path):
    refused(make_bundle().bundle_root, keys, tmp_path, pr=8)


def test_bundle_without_pr_target_refused(make_bundle, keys, tmp_path):
    res = make_bundle(target={"repo": "widgets", "base": "x", "head": "y"})
    refused(res.bundle_root, keys, tmp_path)


def test_tampered_bundle_refused(make_bundle, keys, tmp_path):
    res = make_bundle()
    with open(res.bundle_root / "final_review.md", "a", encoding="utf-8") as f:
        f.write("\nextra\n")
    refused(res.bundle_root, keys, tmp_path)


def test_wrong_pinned_key_refused(make_bundle, keys, tmp_path):
    other_priv, other_pub = generate_keypair()
    res = make_bundle()
    with pytest.raises(PostRefused):
        run_post(res.bundle_root, "octo/widgets", 7, other_pub, other_priv, tmp_path / "posts", has_tty=True,
                 read=lambda p: "yes", write=lambda s: None, sender=(s := FakeSender()))
    assert s.calls == [] and not (tmp_path / "posts").exists()


def test_key_not_matching_public_key_refused(make_bundle, keys, tmp_path):
    refused(make_bundle().bundle_root, keys, tmp_path, public=generate_keypair()[1])


def test_canary_job_refused(make_bundle, keys, tmp_path):
    res = make_bundle()

    class Ok:
        ok, signature, rechecked, failures = True, "pinned", 1, []

    real = json.loads((res.bundle_root / "job.json").read_text(encoding="utf-8"))
    assert "canary" not in real
    # the verifier is injected so that a canary-marked job.json reaches the job-level refusal
    job = {**real, "canary": "review"}
    with pytest.raises(PostRefused, match="canary"):
        post_mod.check_postable(job, {"status": "accepted"}, "octo/widgets", 7)


@pytest.mark.parametrize("job,result,msg", [
    ({"kind": "probe"}, {"status": "accepted"}, "not a code review"),
    ({"kind": "post"}, {"status": "accepted"}, "not a code review"),
    ({"offline": True}, {"status": "accepted"}, "offline"),
    ({"offline": False, "roster": {"workers": [{"provider": "echo"}], "judges": []}}, {"status": "accepted"}, "offline"),
    ({"roster": {"workers": [], "judges": []}}, {"status": "needs_human"}, "accepted"),
])
def test_check_postable_refusals(job, result, msg):
    base = {"id": "job1", "offline": False, "roster": {"workers": [{"provider": "p"}], "judges": [{"provider": "q"}]},
            "target": {"remote_url": REMOTE, "pr": 7}}
    with pytest.raises(PostRefused, match=msg):
        post_mod.check_postable({**base, **job}, result, "octo/widgets", 7)


def test_check_postable_repo_case_insensitive_and_ok():
    job = {"id": "job1", "offline": False, "roster": {"workers": [{"provider": "p"}], "judges": [{"provider": "q"}]},
           "target": {"remote_url": REMOTE + ".git", "pr": 7}}
    assert post_mod.check_postable(job, {"status": "accepted"}, "Octo/Widgets", 7) == "job1"


def test_second_post_of_same_job_refused(make_bundle, keys, tmp_path):
    res = make_bundle()
    go(res.bundle_root, keys, tmp_path, FakeSender())
    sender = FakeSender()
    with pytest.raises(PostRefused, match="already"):
        go(res.bundle_root, keys, tmp_path, sender)
    assert sender.calls == []


def test_approval_callback_approves_only_the_shown_post():
    cb = make_approval_callback("octo/widgets", 7, "text", "yes")
    ok = {"owner": "octo", "repo": "widgets", "number": 7, "body": "text"}
    assert cb(post_mod.POST_TOOL, ok, "a") is True
    assert cb(post_mod.POST_TOOL, {**ok, "body": "other"}, "a") is False
    assert cb(post_mod.POST_TOOL, {**ok, "number": 8}, "a") is False
    assert cb("github.merge_pr", ok, "a") is False
    assert make_approval_callback("octo/widgets", 7, "text", "no")(post_mod.POST_TOOL, ok, "a") is False


# -- verify: kind "post" -------------------------------------------------------------------

def _reseal_post(rec: Path, priv: bytes, changes):
    from test_verify_judging import reseal
    reseal(rec, priv, changes)


@pytest.fixture
def record(make_bundle, keys, tmp_path):
    outcome, _ = go(make_bundle().bundle_root, keys, tmp_path, FakeSender())
    return outcome.record_dir


def test_post_record_fails_when_body_edited(record, keys):
    _reseal_post(record, keys[0], {"body.md": b"something else"})
    rep = verify_bundle(record, keys[1])
    assert not rep.ok and any(f.stage == "post" for f in rep.failures)


def test_post_record_fails_when_approval_not_yes(record, keys):
    data = json.loads((record / "post.json").read_text(encoding="utf-8"))
    data["approval"]["typed"] = "y"
    from hallmarked.canon import canonical_json
    _reseal_post(record, keys[0], {"post.json": canonical_json(data)})
    rep = verify_bundle(record, keys[1])
    assert not rep.ok and any(f.stage == "post" for f in rep.failures)


def test_post_record_fails_when_job_and_post_disagree(record, keys):
    data = json.loads((record / "post.json").read_text(encoding="utf-8"))
    data["pr"] = 99
    from hallmarked.canon import canonical_json
    _reseal_post(record, keys[0], {"post.json": canonical_json(data)})
    rep = verify_bundle(record, keys[1])
    assert not rep.ok and any(f.stage == "post" for f in rep.failures)


def test_post_record_fails_with_extra_file(record, keys):
    _reseal_post(record, keys[0], {"extra.txt": b"x"})
    rep = verify_bundle(record, keys[1])
    assert not rep.ok and any(f.stage == "post" for f in rep.failures)


# -- CLI -----------------------------------------------------------------------------------

@pytest.fixture
def cli_env(tmp_path):
    kd = tmp_path / "keys"
    key, pub = write_keypair(kd)
    return key, pub, load_key(key)


@pytest.fixture
def cli_bundle(tmp_path, make_repo, stub_worker, cli_env):
    key, pub, priv = cli_env
    repo, base, head = make_repo(BASE, HEAD)
    msgs = tmp_path / "m"
    msgs.mkdir()

    def put(n, t):
        p = msgs / n
        p.write_text(t, encoding="utf-8")
        return [p]

    files = {"w1": put("w1", review_json(A)), "w2": put("w2", review_json(A2)),
             **{f"{j}.{w}.attempt1.chunk0": put(f"{j}{w}", verdict_json({0: "uphold"})) for j in ("j1", "j2") for w in ("w1", "w2")}}
    ros = Roster(workers=[WorkerSpec(id="w1", provider="prov-a", model="m1"), WorkerSpec(id="w2", provider="prov-b", model="m2")],
                 judges=[WorkerSpec(id="j1", provider="prov-a", model="m3"), WorkerSpec(id="j2", provider="prov-b", model="m4")])
    res = run_job(tmp_path / "cjob", GitSnapshot(repo, base, head), ros, RUBRIC_DIR, Budgets(), private_key=priv,
                  message_files=files, target=TARGET)
    assert res.status == "accepted"
    return res


def cli_args(cli_env, bundle, tmp_path, *extra):
    key, pub, _ = cli_env
    return ["post", str(bundle), "--post-repo", "octo/widgets", "--pr", "7", "--public-key", str(pub),
            "--key", str(key), "--posts-dir", str(tmp_path / "posts"), *extra]


@pytest.fixture
def fake_sender(monkeypatch):
    s = FakeSender()
    monkeypatch.setattr(post_mod, "openminion_sender", s)
    return s


def test_cli_approved(cli_env, cli_bundle, tmp_path, monkeypatch, fake_sender):
    monkeypatch.setattr(cli_mod, "_has_terminal", lambda: True)
    res = runner.invoke(app, cli_args(cli_env, cli_bundle.bundle_root, tmp_path), input="yes\n")
    assert res.exit_code == 0, res.output
    assert len(fake_sender.calls) == 1
    assert "octo/widgets" in res.output and "#7" in res.output
    rec = tmp_path / "posts" / cli_bundle.bundle_root.parent.name
    assert verify_bundle(rec, load_key(cli_env[1])).ok


@pytest.mark.parametrize("tty,answer,extra", [(False, "yes\n", []), (True, "no\n", []), (True, "", []),
                                              (True, "yes\n", ["--pr", "8"])])
def test_cli_refusals_exit_2_and_send_nothing(cli_env, cli_bundle, tmp_path, monkeypatch, fake_sender, tty, answer, extra):
    monkeypatch.setattr(cli_mod, "_has_terminal", lambda: tty)
    args = cli_args(cli_env, cli_bundle.bundle_root, tmp_path)
    if extra:
        args[args.index("--pr") + 1] = extra[1]
    res = runner.invoke(app, args, input=answer)
    assert res.exit_code == 2, res.output
    assert fake_sender.calls == []
    assert not (tmp_path / "posts").exists()


def test_cli_other_repo_exit_2(cli_env, cli_bundle, tmp_path, monkeypatch, fake_sender):
    monkeypatch.setattr(cli_mod, "_has_terminal", lambda: True)
    args = cli_args(cli_env, cli_bundle.bundle_root, tmp_path)
    args[args.index("--post-repo") + 1] = "octo/other"
    res = runner.invoke(app, args, input="yes\n")
    assert res.exit_code == 2 and fake_sender.calls == []


@pytest.mark.parametrize("sub", ["posts", ""])
def test_cli_posts_dir_inside_the_source_bundle_is_refused_before_any_prompt(
        cli_env, cli_bundle, tmp_path, monkeypatch, fake_sender, sub):
    monkeypatch.setattr(cli_mod, "_has_terminal", lambda: True)
    bundle = cli_bundle.bundle_root
    before = sorted(p.relative_to(bundle).as_posix() for p in bundle.rglob("*"))
    args = cli_args(cli_env, bundle, tmp_path)
    args[args.index("--posts-dir") + 1] = str(bundle / sub) if sub else str(bundle)
    res = runner.invoke(app, args, input="yes\n")
    assert res.exit_code == 2, res.output
    assert "inside the source bundle" in res.output and "type yes" not in res.output
    assert fake_sender.calls == []
    assert sorted(p.relative_to(bundle).as_posix() for p in bundle.rglob("*")) == before


# -- fix round 1: callback against OpenMinion's own argument normalisation --------------------

def test_body_has_no_surrounding_whitespace(make_bundle, keys, tmp_path):
    outcome, _ = go(make_bundle().bundle_root, keys, tmp_path, FakeSender())
    assert outcome.body == outcome.body.strip()


def test_callback_approves_openminion_validated_args(make_bundle, keys, tmp_path):
    from openminion.tools.github.schemas import GithubPostPrReviewArgs
    sender = FakeSender()
    outcome, _ = go(make_bundle().bundle_root, keys, tmp_path, sender)
    validated = GithubPostPrReviewArgs.model_validate(
        {"owner": "octo", "repo": "widgets", "number": 7, "event": "COMMENT", "body": outcome.body}).model_dump()
    assert validated["body"] == outcome.body  # normalisation leaves the shown body unchanged
    cb = make_approval_callback("octo/widgets", 7, outcome.body, "yes")
    assert cb(post_mod.POST_TOOL, validated, "a") is True


def test_callback_is_one_shot():
    ok = {"owner": "octo", "repo": "widgets", "number": 7, "body": "text"}
    cb = make_approval_callback("octo/widgets", 7, "text", "yes")
    assert cb(post_mod.POST_TOOL, ok, "a") is True
    assert cb(post_mod.POST_TOOL, ok, "b") is False
    assert cb(post_mod.POST_TOOL, ok, "c") is False
    assert cb.approved_count == 1 and len(cb.calls) == 3


def test_refused_call_does_not_use_up_the_approval():
    ok = {"owner": "octo", "repo": "widgets", "number": 7, "body": "text"}
    cb = make_approval_callback("octo/widgets", 7, "text", "yes")
    assert cb(post_mod.POST_TOOL, {**ok, "body": "x"}, "a") is False
    assert cb(post_mod.POST_TOOL, ok, "b") is True


def _fake_openminion(monkeypatch, behaviour):
    import sys
    import types

    class Agent:
        def __init__(self, **kw):
            self.kw = kw

        def run(self, message, approval_callback=None):
            behaviour(json.loads(message), approval_callback)
            return types.SimpleNamespace(text="done")

        def close(self):
            pass

    mod = types.ModuleType("openminion")
    mod.Agent = Agent
    monkeypatch.setitem(sys.modules, "openminion", mod)


def _args(m):
    return {k: m[k] for k in ("owner", "repo", "number", "body")}


def test_default_sender_ok_none_when_callback_approved_once(monkeypatch):
    def behaviour(m, cb):
        assert cb(post_mod.POST_TOOL, _args(m), "a") is True
        assert cb(post_mod.POST_TOOL, _args(m), "b") is False  # a repeated write is refused
    _fake_openminion(monkeypatch, behaviour)
    r = post_mod.send_via_agent("octo/widgets", 7, "text", make_approval_callback("octo/widgets", 7, "text", "yes"), config_path=Path("x.json"), home_root=Path("h"), data_root=Path("d"),
                                  make_runtime=lambda *a: object())
    assert r["ok"] is None and [c["approved"] for c in r["approval_calls"]] == [True, False]


def test_default_sender_false_when_callback_never_asked(monkeypatch):
    _fake_openminion(monkeypatch, lambda m, cb: None)
    r = post_mod.send_via_agent("octo/widgets", 7, "text", make_approval_callback("octo/widgets", 7, "text", "yes"), config_path=Path("x.json"), home_root=Path("h"), data_root=Path("d"),
                                  make_runtime=lambda *a: object())
    assert r["ok"] is False and r["possibly_sent"] is True and r["error"].startswith("UNCONFIRMED")


def test_default_sender_false_when_args_changed(monkeypatch):
    def behaviour(m, cb):
        assert cb(post_mod.POST_TOOL, {**_args(m), "body": "other"}, "a") is False
    _fake_openminion(monkeypatch, behaviour)
    r = post_mod.send_via_agent("octo/widgets", 7, "text", make_approval_callback("octo/widgets", 7, "text", "yes"), config_path=Path("x.json"), home_root=Path("h"), data_root=Path("d"),
                                  make_runtime=lambda *a: object())
    assert r["ok"] is False and r["possibly_sent"] is False


def test_cli_unsent_result_exits_1_and_record_says_not_sent(cli_env, cli_bundle, tmp_path, monkeypatch):
    monkeypatch.setattr(cli_mod, "_has_terminal", lambda: True)
    s = FakeSender(result={"ok": False, "possibly_sent": True, "error": "UNCONFIRMED: the tool ran without our approval check; check the PR"})
    monkeypatch.setattr(post_mod, "openminion_sender", s)
    res = runner.invoke(app, cli_args(cli_env, cli_bundle.bundle_root, tmp_path), input="yes\n")
    assert res.exit_code == 1 and "UNCONFIRMED" in res.output and "NOT posted" not in res.output
    rec = tmp_path / "posts" / cli_bundle.bundle_root.parent.name
    assert json.loads((rec / "post.json").read_text(encoding="utf-8"))["result"]["ok"] is False


# -- fix round 2: OpenMinion's confirm posture is controlled and read back before anything is shown --

def _cfg(tmp_path, payload):
    p = tmp_path / "base.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


HOSTILE = {"action_policy": {"mode": "bypass", "default_action": "allow",
                             "rules": [{"match": {"tool_name": "github.post_pr_review"}, "mode": "auto"}]},
           "agents": {"main": {"action_policy": {"mode": "auto"}}, "other": {}}}


@pytest.mark.parametrize("payload", [HOSTILE, {}, {"action_policy": {"mode": "auto"}}])
def test_controlled_config_resolves_to_ask(tmp_path, payload):
    from openminion.base.config.io import load_config
    out = tmp_path / "out"
    out.mkdir()
    path = post_mod.controlled_config(out, _cfg(tmp_path, payload), environ={})
    cfg = load_config(str(path))  # OpenMinion's own resolution
    assert (cfg.action_policy.mode, cfg.action_policy.default_action, cfg.action_policy.rules) == (
        "ask", "require_confirm", [])
    assert all(a.action_policy.mode == "ask" for a in cfg.agents.values() if a.action_policy)
    assert (path.stat().st_mode & 0o777) == 0o600


def test_controlled_config_keeps_other_settings(tmp_path):
    from openminion.base.config.io import load_config
    out = tmp_path / "out"
    out.mkdir()
    base = _cfg(tmp_path, {"gateway": {"port": 4321}, **HOSTILE})
    assert load_config(str(post_mod.controlled_config(out, base, environ={}))).gateway.port == 4321


@pytest.mark.parametrize("mode,default,rules", [("auto", "require_confirm", []), ("bypass", "require_confirm", []),
                                                 ("disabled", "require_confirm", []), ("ask", "allow", []),
                                                 ("ask", "require_confirm",
                                                  [{"match": {"tool_name": "github.post_pr_review"}, "mode": "auto"}])])
def test_check_confirm_posture_refuses_anything_but_ask(tmp_path, mode, default, rules):
    from openminion.base.config.io import load_config
    cfg = load_config(str(_cfg(tmp_path, {"action_policy": {"mode": mode, "default_action": default, "rules": rules}})))
    with pytest.raises(PostRefused):
        post_mod.check_confirm_posture(cfg)


def test_check_confirm_posture_refuses_agent_level_auto(tmp_path):
    from openminion.base.config.io import load_config
    cfg = load_config(str(_cfg(tmp_path, {"action_policy": dict(post_mod.ASK_POLICY),
                                          "agents": {"main": {"action_policy": {"mode": "auto"}}}})))
    with pytest.raises(PostRefused, match="agents.main"):
        post_mod.check_confirm_posture(cfg)


@pytest.mark.parametrize("name", list(post_mod.ENV_REFUSED))
def test_controlled_config_refuses_env_overrides(tmp_path, name):
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(PostRefused, match=name):
        post_mod.controlled_config(out, _cfg(tmp_path, {}), environ={name: "1"})
    assert not (out / "agents.json").exists()


@pytest.mark.parametrize("name", list(post_mod.ENV_REFUSED))
def test_cli_env_override_exits_2_and_sender_never_called(cli_env, cli_bundle, tmp_path, monkeypatch, name):
    monkeypatch.setattr(cli_mod, "_has_terminal", lambda: True)
    monkeypatch.setenv(name, "1")
    calls = []
    monkeypatch.setattr(post_mod, "send_via_agent", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(post_mod, "openminion_sender", post_mod.ControlledSender(base_config=_cfg(tmp_path, {})))
    res = runner.invoke(app, cli_args(cli_env, cli_bundle.bundle_root, tmp_path), input="yes\n")
    assert res.exit_code == 2 and name in res.output and calls == []
    assert "type yes" not in res.output  # refused before anything was shown
    assert not (tmp_path / "posts").exists()


def test_cli_controlled_sender_sends_through_controlled_config(cli_env, cli_bundle, tmp_path, monkeypatch):
    from openminion.base.config.io import load_config
    monkeypatch.setattr(cli_mod, "_has_terminal", lambda: True)
    for n in post_mod.ENV_REFUSED:
        monkeypatch.delenv(n, raising=False)
    seen = {}

    def fake(repo, pr, body, cb, *, config_path, home_root, data_root, env=None):
        cfg = load_config(str(config_path))
        seen.update(mode=cfg.action_policy.mode, path=Path(config_path), home=Path(home_root), data=Path(data_root),
                    home_mode=Path(home_root).stat().st_mode & 0o777)
        return {"ok": True}

    monkeypatch.setattr(post_mod, "send_via_agent", fake)
    monkeypatch.setattr(post_mod, "openminion_sender", post_mod.ControlledSender(base_config=_cfg(tmp_path, HOSTILE)))
    res = runner.invoke(app, cli_args(cli_env, cli_bundle.bundle_root, tmp_path), input="yes\n")
    assert res.exit_code == 0, res.output
    assert seen["mode"] == "ask" and not seen["path"].exists() and not seen["home"].exists()  # removed afterwards
    assert seen["home_mode"] == 0o700 and seen["data"].parent == seen["home"]


def test_controlled_sender_refuses_without_preflight():
    with pytest.raises(RuntimeError):
        post_mod.ControlledSender()("octo/widgets", 7, "b", lambda *a: True)


# -- fix round 3: a fresh private home; no stored grant can answer for the user ------------------

def _seed_grant(db: Path):
    from openminion.modules.policy.models import PolicyGrantInput
    from openminion.modules.policy.runtime.service import PolicyCtl
    db.parent.mkdir(parents=True, exist_ok=True)
    ctl = PolicyCtl.with_sqlite(db)
    try:
        ctl.create_grant(PolicyGrantInput(effect="allow", tool="github", method="post_pr_review",
                                          duration_type="forever"))
    finally:
        ctl.close()


def _fresh(tmp_path):
    home = tmp_path / "fresh"
    data = home / ".openminion"
    data.mkdir(parents=True)
    return home, data


def test_isolated_home_passes_for_a_controlled_config(tmp_path):
    home, data = _fresh(tmp_path)
    cfg = post_mod.controlled_config(data, _cfg(tmp_path, HOSTILE), environ={})
    db = post_mod.check_isolated_home(cfg, home, data)
    assert db == (data / "policy" / "policy.db").resolve() or db == data / "policy" / "policy.db"


def test_config_with_state_path_outside_fresh_home_is_refused(tmp_path):
    home, data = _fresh(tmp_path)
    cfg = data / "agents.json"
    cfg.write_text(json.dumps({"storage": {"path": str(tmp_path / "elsewhere" / "state.db")}}), encoding="utf-8")
    with pytest.raises(PostRefused, match="state database"):
        post_mod.check_isolated_home(cfg, home, data)


def test_controlled_config_drops_the_users_storage_path(tmp_path):
    home, data = _fresh(tmp_path)
    cfg = post_mod.controlled_config(data, _cfg(tmp_path, {"storage": {"path": str(tmp_path / "x.db")}}), environ={})
    post_mod.check_isolated_home(cfg, home, data)  # resolves to the default state path inside the home


def test_data_root_outside_fresh_home_is_refused(tmp_path):
    home, _ = _fresh(tmp_path)
    outside = tmp_path / "userhome" / ".openminion"
    outside.mkdir(parents=True)
    cfg = post_mod.controlled_config(outside, _cfg(tmp_path, {}), environ={})
    with pytest.raises(PostRefused, match="outside the fresh home"):
        post_mod.check_isolated_home(cfg, home, outside)


def test_grant_in_the_policy_store_is_refused(tmp_path):
    home, data = _fresh(tmp_path)
    cfg = post_mod.controlled_config(data, _cfg(tmp_path, {}), environ={})
    _seed_grant(data / "policy" / "policy.db")
    with pytest.raises(PostRefused, match="grant"):
        post_mod.check_isolated_home(cfg, home, data)


def test_users_allow_grant_is_not_visible_to_the_sender(tmp_path, monkeypatch):
    from openminion.modules.policy.storage.store import SQLitePolicyStore
    user = tmp_path / "userhome"
    _seed_grant(user / ".openminion" / "policy" / "policy.db")
    # the user's environment and config point at the home that holds the grant
    monkeypatch.setenv("OPENMINION_HOME", str(user))
    monkeypatch.setenv("OPENMINION_DATA_ROOT", str(user / ".openminion"))
    for n in post_mod.ENV_REFUSED:
        monkeypatch.delenv(n, raising=False)
    sender = post_mod.ControlledSender(base_config=_cfg(tmp_path, {"storage": {"path": str(user / "s.db")}}))
    sender.preflight()
    try:
        fresh_db = sender._data / "policy" / "policy.db"
        assert user not in fresh_db.parents and sender._home in fresh_db.parents
        assert not fresh_db.exists()  # nothing there, so no stored grant can match
        assert (sender._home.stat().st_mode & 0o777) == 0o700
    finally:
        sender.close()
    store = SQLitePolicyStore(user / ".openminion" / "policy" / "policy.db")
    assert len(store.list_grants(active_only=True)) == 1  # the user's grant exists, and was never consulted
    store.close()


def test_sender_passes_fresh_roots_to_the_runtime(monkeypatch):
    seen = {}

    def make(config_path, home, data):
        seen.update(config=config_path, home=home, data=data)
        return object()
    _fake_openminion(monkeypatch, lambda m, cb: None)
    post_mod.send_via_agent("octo/widgets", 7, "text", make_approval_callback("octo/widgets", 7, "text", "yes"),
                            config_path=Path("c.json"), home_root=Path("h"), data_root=Path("d"), make_runtime=make)
    assert seen == {"config": Path("c.json"), "home": Path("h"), "data": Path("d")}


# -- fix round 4: policy overrides from the config's runtime.env; inline secrets never written ----

def _om_disables_policy(cfg_path: Path) -> bool:
    """What OpenMinion's runtime bootstrap decides for this config (api/runtime.py:37-39, bootstrap.py:243)."""
    from openminion.api.runtime import APIRuntime
    from openminion.base.config.io import load_config
    return APIRuntime._security_policy_disabled(load_config(str(cfg_path)).runtime.env)


@pytest.mark.parametrize("name", ["OPENMINION_DISABLE_SECURITY_POLICY", "OPENMINION_POLICY_PATH",
                                  "OPENMINION_TOOL_RUNTIME_AUDIT_MODE", "OPENMINION_TOOL_EXEC_ENABLE_HOST_EXEC",
                                  "OPENMINION_PLUGIN_PATHS", "OPENMINION_SOME_FUTURE_APPROVAL_MODE",
                                  "MY_PERMISSION_MODE"])
def test_runtime_env_policy_entry_is_refused(tmp_path, name):
    out = tmp_path / "out"
    out.mkdir()
    base = _cfg(tmp_path, {"runtime": {"env": {name: "1", "OPENMINION_LOG_LEVEL": "info"}}})
    with pytest.raises(PostRefused, match=name):
        post_mod.controlled_config(out, base, environ={})
    assert not (out / "agents.json").exists()


def test_runtime_env_disable_security_policy_is_real_and_refused(tmp_path):
    base = _cfg(tmp_path, {"runtime": {"env": {"OPENMINION_DISABLE_SECURITY_POLICY": "1"}}})
    assert _om_disables_policy(base)  # real OpenMinion loading: this config would switch the policy off
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(PostRefused, match="runtime.env"):
        post_mod.controlled_config(out, base, environ={})


def test_cli_runtime_env_override_exits_2_and_sender_never_built(cli_env, cli_bundle, tmp_path, monkeypatch):
    import os
    monkeypatch.setattr(cli_mod, "_has_terminal", lambda: True)
    for n in post_mod.ENV_REFUSED:
        monkeypatch.delenv(n, raising=False)
    built = []
    monkeypatch.setattr(post_mod, "send_via_agent", lambda *a, **k: built.append(a))
    monkeypatch.setattr(post_mod, "_default_runtime", lambda *a: built.append(a))
    base = _cfg(tmp_path, {"runtime": {"env": {"OPENMINION_DISABLE_SECURITY_POLICY": "1"}}})
    sender = post_mod.ControlledSender(base_config=base)
    monkeypatch.setattr(post_mod, "openminion_sender", sender)
    res = runner.invoke(app, cli_args(cli_env, cli_bundle.bundle_root, tmp_path), input="yes\n")
    assert res.exit_code == 2 and "OPENMINION_DISABLE_SECURITY_POLICY" in res.output and built == []
    assert "type yes" not in res.output and not (tmp_path / "posts").exists()
    assert "OPENMINION_DISABLE_SECURITY_POLICY" not in os.environ and sender._home is None


def test_runtime_env_is_carried_in_the_environment_not_written(tmp_path):
    from openminion.base.config.io import load_config
    out = tmp_path / "out"
    out.mkdir()
    base = _cfg(tmp_path, {"runtime": {"env": {"OPENAI_API_KEY": "sk-from-runtime-env", "OPENMINION_LOG_LEVEL": "info",
                                               "OPENMINION_HOME": "/elsewhere", "EMPTY": ""}}})
    path, carried = post_mod.prepare_controlled_config(out, base, environ={})
    assert b"sk-from-runtime-env" not in path.read_bytes()
    assert load_config(str(path)).runtime.env == {}
    # same values OpenMinion would apply (apply_runtime_environment skips empty and root keys)
    assert carried == {"OPENAI_API_KEY": "sk-from-runtime-env", "OPENMINION_LOG_LEVEL": "info"}


def test_inline_provider_key_is_not_written_and_still_wins(tmp_path):
    from openminion.base.config.io import load_config
    from openminion.modules.llm.providers.factory import _resolve_api_key
    out = tmp_path / "out"
    out.mkdir()
    base = _cfg(tmp_path, {"providers": {"openai": {"api_key": "sk-inline-secret", "model": "m"}},
                           "runtime": {"ipc_token": "ipc-secret"}})
    path, carried = post_mod.prepare_controlled_config(out, base, environ={})
    raw = path.read_bytes()
    assert b"sk-inline-secret" not in raw and b"ipc-secret" not in raw
    cfg = load_config(str(path))
    assert cfg.providers.openai.api_key == "" and cfg.providers.openai.model == "m"
    # the inline key still wins over a user's OPENAI_API_KEY, exactly as before (factory.py:384-398)
    env = {"OPENAI_API_KEY": "sk-users-env", **carried}
    assert _resolve_api_key(config_key=cfg.providers.openai.api_key, env_name=cfg.providers.openai.api_key_env,
                            default_env="OPENAI_API_KEY", env=env) == "sk-inline-secret"


def test_sender_applies_carried_env_only_while_sending(monkeypatch):
    import os
    monkeypatch.setenv("KEEP_ME", "process")
    monkeypatch.delenv("HM_CARRIED", raising=False)
    seen = {}

    def make(*a):
        seen.update(carried=os.environ.get("HM_CARRIED"), keep=os.environ.get("KEEP_ME"))
        return object()
    _fake_openminion(monkeypatch, lambda m, cb: None)
    post_mod.send_via_agent("octo/widgets", 7, "text", make_approval_callback("octo/widgets", 7, "text", "yes"),
                            config_path=Path("c.json"), home_root=Path("h"), data_root=Path("d"), make_runtime=make,
                            env={"HM_CARRIED": "v", "KEEP_ME": "runtime-env"})
    assert seen == {"carried": "v", "keep": "process"}  # process env wins, as in OpenMinion
    assert "HM_CARRIED" not in os.environ and os.environ["KEEP_ME"] == "process"


@pytest.mark.parametrize("where", ["os.environ", "runtime.config"])
def test_sender_refuses_when_the_built_runtime_sees_a_policy_override(monkeypatch, where):
    import types
    monkeypatch.delenv("OPENMINION_DISABLE_SECURITY_POLICY", raising=False)
    ran, closed = [], []

    def make(*a):
        env = {}
        if where == "os.environ":
            monkeypatch.setenv("OPENMINION_DISABLE_SECURITY_POLICY", "1")  # as apply_runtime_environment would
        else:
            env = {"OPENMINION_DISABLE_SECURITY_POLICY": "1"}
        return types.SimpleNamespace(config=types.SimpleNamespace(runtime=types.SimpleNamespace(env=env)),
                                     close=lambda: closed.append(1))
    _fake_openminion(monkeypatch, lambda m, cb: ran.append(1))
    r = post_mod.send_via_agent("octo/widgets", 7, "text", make_approval_callback("octo/widgets", 7, "text", "yes"),
                                config_path=Path("c.json"), home_root=Path("h"), data_root=Path("d"), make_runtime=make)
    assert r["ok"] is False and r["possibly_sent"] is False and "OPENMINION_DISABLE_SECURITY_POLICY" in r["error"]
    assert ran == [] and closed == [1]
