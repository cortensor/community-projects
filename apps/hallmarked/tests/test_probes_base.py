import json
import os
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

import hallmarked.probes as probes_pkg
from hallmarked.bundle import BundleWriter
from hallmarked.checks import CHECKS_VERSION
from hallmarked.cli import app
from hallmarked.probes.base import PROBE_STATUSES, ProbeResult, run_probes
from hallmarked.signing import generate_keypair
from hallmarked.verify import verify_bundle
from probe_dummies import DUMMIES, FAKE_KEY

runner = CliRunner()


def _result(**kw) -> dict:
    base = dict(block="b", name="n", status="worked", reason="", provider="echo", model="m",
                duration_ms=1, details={}, offline=True)
    base.update(kw)
    return base


def _probe_bundle(tmp_path, results: dict[str, dict], job_extra=None, name="pb"):
    priv, pub = generate_keypair()
    job = {"id": "j", "kind": "probe", "checks_version": CHECKS_VERSION, "offline": False, **(job_extra or {})}
    w = BundleWriter(tmp_path / name, job)
    for rel, obj in results.items():
        w.add_json(rel, obj, kind="probe_result")
    w.close(priv)
    return tmp_path / name, pub


def _failures(bundle, pub):
    return verify_bundle(bundle, pub).failures


# -- fast, pure ------------------------------------------------------------------------------

def test_probe_result_roundtrip_and_statuses():
    assert PROBE_STATUSES == ("worked", "worked_with_workaround", "failed", "not_supported", "not_run")
    for s in PROBE_STATUSES:
        r = ProbeResult(**_result(status=s, reason="why"))
        assert ProbeResult.model_validate_json(r.model_dump_json()) == r


@pytest.mark.parametrize("bad", [
    {"status": "great"}, {"reason": "two\nlines"}, {"block": "a.b"}, {"duration_ms": -1}, {"extra": 1}])
def test_probe_result_rejects(bad):
    with pytest.raises(ValueError):
        ProbeResult(**_result(**bad))


def test_verify_accepts_hand_built_probe_bundle(tmp_path):
    bundle, pub = _probe_bundle(tmp_path, {
        "probes/b.n.echo.json": _result(),
        "probes/b.n.openai.json": _result(provider="openai", offline=False, status="not_supported", reason="no")})
    report = verify_bundle(bundle, pub)
    assert report.ok, report.failures
    assert report.rechecked == 0


def test_verify_rejects_offline_non_echo(tmp_path):
    bundle, pub = _probe_bundle(tmp_path, {"probes/b.n.openai.json": _result(provider="openai", offline=True)})
    assert any("offline" in f.detail and f.stage == "probes" for f in _failures(bundle, pub))


def test_verify_rejects_echo_not_marked_offline(tmp_path):
    bundle, pub = _probe_bundle(tmp_path, {"probes/b.n.echo.json": _result(offline=False)})
    assert any("not marked offline" in f.detail for f in _failures(bundle, pub))


def test_verify_rejects_offline_job_with_live_provider(tmp_path):
    bundle, pub = _probe_bundle(tmp_path, {"probes/b.n.openai.json": _result(provider="openai", offline=False)},
                                job_extra={"offline": True})
    assert any("offline job" in f.detail for f in _failures(bundle, pub))


@pytest.mark.parametrize("rel,obj,needle", [
    ("probes/b.n.echo.json", _result(status="great"), "not a valid probe result"),
    ("probes/b.n.echo.json", _result(block="other"), "does not match the file name"),
    ("probes/b.n.echo.json", _result(status="failed"), "needs a reason"),
    ("probes/b.echo.json", _result(), "not a probes/"),
])
def test_verify_rejects_bad_results(tmp_path, rel, obj, needle):
    bundle, pub = _probe_bundle(tmp_path, {rel: obj})
    assert any(needle in f.detail for f in _failures(bundle, pub))


def test_verify_rejects_unparseable_and_empty(tmp_path):
    priv, pub = generate_keypair()
    w = BundleWriter(tmp_path / "x", {"id": "j", "kind": "probe", "checks_version": CHECKS_VERSION})
    w.add_text("probes/b.n.echo.json", "{not json", kind="probe_result")
    w.close(priv)
    assert any("not a valid probe result" in f.detail for f in _failures(tmp_path / "x", pub))
    bundle, pub = _probe_bundle(tmp_path, {}, name="empty")
    assert any("no probe results" in f.detail for f in _failures(bundle, pub))


def test_verify_detects_tampering(tmp_path):
    bundle, pub = _probe_bundle(tmp_path, {"probes/b.n.echo.json": _result()})
    (bundle / "probes" / "b.n.echo.json").write_text(json.dumps(_result(status="failed", reason="x")))
    assert not verify_bundle(bundle, pub).ok


def test_bundle_without_kind_still_takes_the_review_path(tmp_path):
    priv, pub = generate_keypair()
    w = BundleWriter(tmp_path / "old", {"id": "j", "checks_version": CHECKS_VERSION})
    w.close(priv)
    report = verify_bundle(tmp_path / "old", pub)
    assert not any(f.stage == "probes" for f in report.failures)
    assert any(f.stage == "recheck" for f in report.failures)  # no rubric: exactly today's behaviour


def test_run_probes_argument_checks(tmp_path):
    with pytest.raises(ValueError, match="allow_echo"):
        run_probes([], {"echo": tmp_path}, tmp_path / "o", None, allow_echo=False, timeout_s=5)
    with pytest.raises(ValueError, match="timeout_s"):
        run_probes([], {"echo": tmp_path}, tmp_path / "o2", None, allow_echo=True, timeout_s=0)


# -- CLI (fast: prepare_home is replaced) -----------------------------------------------------

def _roster(tmp_path, text="workers:\n  - {id: w1, provider: echo, model: echo-a}\n"):
    p = tmp_path / "roster.yaml"
    p.write_text(text)
    return p


def test_cli_usage_errors(tmp_path, monkeypatch):
    r = runner.invoke(app, ["probe", "--roster", str(_roster(tmp_path)), "--out", str(tmp_path / "o")])
    assert r.exit_code == 2 and "allow-echo" in r.output
    monkeypatch.setattr(probes_pkg, "PROBE_PATHS", [])  # the real registry is no longer empty
    r = runner.invoke(app, ["probe", "--roster", str(_roster(tmp_path)), "--out", str(tmp_path / "o"), "--allow-echo"])
    assert r.exit_code == 2 and "no probes are registered" in r.output
    r = runner.invoke(app, ["probe", "--roster", str(tmp_path / "missing.yaml"), "--out", str(tmp_path / "o")])
    assert r.exit_code == 2 and "cannot load roster" in r.output
    (tmp_path / "exists").mkdir()
    r = runner.invoke(app, ["probe", "--roster", str(_roster(tmp_path)), "--out", str(tmp_path / "exists"),
                            "--allow-echo"])
    assert r.exit_code == 2 and "already exists" in r.output


def test_cli_only_unknown_block_is_a_usage_error(tmp_path, monkeypatch):
    import hallmarked.probes as pkg
    monkeypatch.setattr(pkg, "PROBE_PATHS", ["probe_dummies:Succeeds"])
    r = runner.invoke(app, ["probe", "--roster", str(_roster(tmp_path)), "--out", str(tmp_path / "o"),
                            "--allow-echo", "--only", "nope"])
    assert r.exit_code == 2 and "nope" in r.output


def test_cli_probe_end_to_end_offline(tmp_path, monkeypatch):
    import hallmarked.cli as cli
    import hallmarked.probes as pkg
    monkeypatch.setattr(pkg, "PROBE_PATHS", ["probe_dummies:Succeeds", "probe_dummies:NeedsLive"])
    monkeypatch.setattr(cli, "prepare_home", lambda home, *a, **k: Path(home).mkdir(parents=True, exist_ok=True))
    keys = tmp_path / "keys"
    assert runner.invoke(app, ["keygen", "--out", str(keys)]).exit_code == 0
    out = tmp_path / "job"
    r = runner.invoke(app, ["probe", "--roster", str(_roster(tmp_path)), "--out", str(out), "--allow-echo",
                            "--only", "dummy", "--key", str(keys / "hallmarked.key"), "--timeout-s", "60"])
    assert r.exit_code == 0, r.output
    assert "dummy.succeeds echo worked [offline]" in r.output
    assert "dummy.needs_live echo not_run [offline]" in r.output
    v = runner.invoke(app, ["verify", str(out / "bundle"), "--public-key", str(keys / "hallmarked.pub")])
    assert v.exit_code == 0, v.output


# -- slow: real subprocesses ------------------------------------------------------------------

@pytest.mark.slow
def test_dummy_probes_statuses_scrubbing_and_verify(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    pidfile = tmp_path / "pids.txt"
    monkeypatch.setenv("HALLMARKED_TEST_PIDFILE", str(pidfile))
    priv, pub = generate_keypair()
    t0 = time.monotonic()
    bundle = run_probes(DUMMIES, {"echo": home}, tmp_path / "job", priv, allow_echo=True, timeout_s=3)
    elapsed = time.monotonic() - t0
    assert elapsed < 25, elapsed  # the sleeper would take 60 s if the timeout did not kill it
    pids = [int(x) for x in pidfile.read_text().split()]
    assert len(pids) == 2
    deadline = time.monotonic() + 5
    for pid in pids:  # probe process and its same-group grandchild must both be gone
        while True:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            assert time.monotonic() < deadline, f"pid {pid} still alive after the timeout kill"
            time.sleep(0.1)
    assert bundle == tmp_path / "job" / "bundle"
    assert not (tmp_path / "job" / "scratch").exists()
    report = verify_bundle(bundle, pub)
    assert report.ok, report.failures
    got = {p.name: json.loads(p.read_text()) for p in (bundle / "probes").glob("*.json")}
    assert {k: v["status"] for k, v in got.items()} == {
        "dummy.succeeds.echo.json": "worked", "dummy.raises.echo.json": "failed",
        "dummy.sleeps.echo.json": "failed", "dummy.prints_key.echo.json": "worked",
        "dummy.hard_crash.echo.json": "failed"}
    assert 3000 <= got["dummy.sleeps.echo.json"]["duration_ms"] < 15000
    crash = got["dummy.hard_crash.echo.json"]
    assert crash["reason"].startswith("probe process exited 3 without a result")
    assert "\n" not in crash["reason"] and "second line" in crash["reason"] and FAKE_KEY not in crash["reason"]
    assert got["dummy.sleeps.echo.json"]["reason"] == "timeout"
    assert got["dummy.raises.echo.json"]["reason"].startswith("RuntimeError: boom second line")
    assert all(v["offline"] and v["provider"] == "echo" for v in got.values())
    ok = got["dummy.succeeds.echo.json"]
    assert ok["findings"] and ok["findings"][0]["operation"] == "op" and ok["duration_ms"] >= 0
    for f in bundle.rglob("*"):
        if f.is_file():
            assert FAKE_KEY not in f.read_text(errors="replace"), f
    key_row = got["dummy.prints_key.echo.json"]
    assert "***" in key_row["details"]["echoed"] and "***" in key_row["details"]["stdout_tail"]


@pytest.mark.slow
def test_probe_returning_garbage_and_env_key_scrubbed(tmp_path, monkeypatch):
    secret = "zz-not-a-pattern-secret-9999"
    monkeypatch.setenv("FAKE_PROVIDER_API_KEY", secret)
    home = tmp_path / "home"
    home.mkdir()
    bundle = run_probes(["probe_dummies:Garbage", "probe_dummies:PrintsEnvKey"], {"echo": home},
                        tmp_path / "job", None, allow_echo=True, timeout_s=30)
    row = json.loads((bundle / "probes" / "dummy.garbage.echo.json").read_text())
    assert row["status"] == "failed" and "unknown status" in row["reason"]
    env_row = json.loads((bundle / "probes" / "dummy.prints_env_key.echo.json").read_text())
    assert env_row["details"]["v"] == "***"
    assert secret not in "".join(f.read_text(errors="replace") for f in bundle.rglob("*") if f.is_file())
    assert verify_bundle(bundle, None, allow_unpinned=True).ok


def test_run_probes_records_created_at_utc(tmp_path):
    import re
    from probe_dummies import NeedsLive  # not_run for echo: no subprocess is started
    bundle = run_probes([NeedsLive()], {"echo": tmp_path}, tmp_path / "o", None, allow_echo=True, timeout_s=5)
    created = json.loads((bundle / "job.json").read_text(encoding="utf-8"))["created_at"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", created)
