"""Released-version installs: the wheel file is checked against PyPI's sha256 and its hash recorded per run (offline)."""
import hashlib
import io
import json
import sys
from pathlib import Path

import pytest

from fixwatch import report, runner

WHEEL = b"fake wheel bytes"
GOOD = hashlib.sha256(WHEEL).hexdigest()
NAME = "openminion-0.1.25-py3-none-any.whl"


@pytest.fixture
def pypi(tmp_path, monkeypatch):
    """data/wheels.json with one release, and a urlopen that serves WHEEL for it."""
    wheels = tmp_path / "wheels.json"
    monkeypatch.setattr(runner, "WHEELS", wheels)
    urls = []
    monkeypatch.setattr(runner.urllib.request, "urlopen", lambda url, timeout: urls.append(url) or io.BytesIO(WHEEL))

    def write(sha):
        wheels.write_text(json.dumps({"0.1.25": {"filename": NAME, "sha256": sha}}))
    return write, urls


def test_fetch_wheel_checks_sha256(tmp_path, pypi):
    write, urls = pypi
    write(GOOD)
    path, sha = runner.fetch_wheel("0.1.25", tmp_path)
    assert sha == GOOD and path.read_bytes() == WHEEL and path.name == NAME
    assert urls == [f"https://files.pythonhosted.org/packages/py3/o/openminion/{NAME}"]


def test_fetch_wheel_mismatch_fails_and_keeps_nothing(tmp_path, pypi):
    write, _ = pypi
    write("00" * 32)
    with pytest.raises(runner.HashMismatch, match="sha256 mismatch"):
        runner.fetch_wheel("0.1.25", tmp_path)
    assert not (tmp_path / NAME).exists()
    with pytest.raises(runner.HashMismatch, match="fixwatch wheels"):  # no PyPI hash: nothing to verify against
        runner.fetch_wheel("0.1.26", tmp_path)


def fake_install(tmp_path, monkeypatch, sha=GOOD):
    monkeypatch.setattr(runner, "CACHE", tmp_path)
    cmds = []

    def run(cmd, lock):
        cmds.append(cmd)
        if cmd[:2] == ["uv", "venv"]:
            runner._python(Path(cmd[-1])).parent.mkdir(parents=True, exist_ok=True)
            runner._python(Path(cmd[-1])).touch()
    monkeypatch.setattr(runner, "_run_holding", run)
    monkeypatch.setattr(runner, "fetch_wheel", lambda v, d: ((d / NAME).write_bytes(WHEEL) and d / NAME, sha))
    return cmds


def test_released_install_uses_the_verified_file_and_records_its_hash(tmp_path, monkeypatch):
    cmds = fake_install(tmp_path, monkeypatch)
    py = runner.ensure_env("0.1.25")
    install = cmds[-1]
    assert install[-1].endswith(NAME) and "openminion==0.1.25" not in install
    assert install[install.index("--exclude-newer") + 1] == runner.PINS["dependencies_before"]
    assert runner.installed_sha256(py) == GOOD
    n = len(cmds)
    runner.ensure_env("0.1.25")
    assert len(cmds) == n  # verified venv is reused


def test_venv_from_before_the_pins_is_rebuilt(tmp_path, monkeypatch):
    cmds = fake_install(tmp_path, monkeypatch)
    venv = tmp_path / "venvs" / "0.1.25"
    runner._python(venv).parent.mkdir(parents=True)
    runner._python(venv).touch()
    (venv / ".fixwatch-ready").touch()
    py = runner.ensure_env("0.1.25")
    assert len(cmds) == 2 and "--clear" in cmds[0] and cmds[1][-1].endswith(NAME)
    assert runner.installed_sha256(py) == GOOD


def test_mismatch_leaves_venv_not_ready(tmp_path, monkeypatch):
    fake_install(tmp_path, monkeypatch)

    def bad(v, d):
        raise runner.HashMismatch("sha256 mismatch")
    monkeypatch.setattr(runner, "fetch_wheel", bad)
    with pytest.raises(runner.HashMismatch):
        runner.ensure_env("0.1.25")
    venv = tmp_path / "venvs" / "0.1.25"
    assert not (venv / ".fixwatch-ready").exists() and not (venv / runner.SHA_MARKER).exists()
    from fixwatch.matrix import INSTALL_ERRORS
    assert issubclass(runner.HashMismatch, INSTALL_ERRORS)  # the matrix records it as that cell's install error


def test_dev_is_the_pinned_commit_until_refreshed(tmp_path, monkeypatch):
    cmds = fake_install(tmp_path, monkeypatch)
    py = runner.ensure_env("dev")
    assert cmds[-1][-1].endswith("@" + runner.PINS["dev_commit"]) and runner.installed_sha256(py) is None
    runner.ensure_env("dev", refresh=True)
    assert cmds[-1][-1].endswith("@dev") and "--exclude-newer" not in cmds[-1]
    n = len(cmds)
    runner.ensure_env("dev")
    assert len(cmds) == n  # a refreshed dev is kept, not silently moved back to the pin


def test_run_carries_installed_sha256(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "ensure_env", lambda v: Path(sys.executable))
    monkeypatch.setattr(runner, "installed_sha256", lambda py: GOOD)
    s = tmp_path / "c.py"
    s.write_text("print('FIXED: ok')\n")
    assert runner.as_dict(runner.run_once(s, "0.1.25", timeout=30))["installed_sha256"] == GOOD
    assert runner.Run("x", 0, 0, "", "", "s").installed_sha256 is None  # results stored before this field still load


def test_acceptance_cell_shows_pypi_and_installed_hash():
    wheels = {"0.1.25": {"filename": NAME, "sha256": GOOD}}
    rec = lambda *h: {"runs": {"0.1.25": [{"installed_sha256": x} for x in h]}}
    assert report.wheel_hashes(rec(GOOD, GOOD), "0.1.25", wheels) == f"PyPI `{GOOD[:12]}`, installed: match"
    assert report.wheel_hashes(rec(None), "0.1.25", wheels) == f"PyPI `{GOOD[:12]}`, installed: not recorded"
    assert "**MISMATCH** `" + "ab" * 6 in report.wheel_hashes(rec("ab" * 32), "0.1.25", wheels)
    assert report.wheel_hashes(rec(), "0.1.9", {}) == ""


def test_dropped_download_is_retried_then_an_oserror(tmp_path, monkeypatch):
    import http.client
    from fixwatch import runner
    w = tmp_path / "wheels.json"
    w.write_text('{"0.1.0": {"filename": "openminion-0.1.0-py3-none-any.whl", "sha256": "x"}}')
    monkeypatch.setattr(runner, "WHEELS", w)
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    calls = []
    def boom(*a, **k):
        calls.append(1)
        raise http.client.IncompleteRead(b"")
    monkeypatch.setattr(runner.urllib.request, "urlopen", boom)
    import pytest
    with pytest.raises(OSError):
        runner.fetch_wheel("0.1.0", tmp_path)
    assert len(calls) == 3


def test_mixed_recorded_runs_are_not_a_mismatch():
    from fixwatch.report import wheel_hashes
    r = {"runs": {"0.1.0": [{"installed_sha256": "a" * 64}, {}]}}
    assert "MISMATCH" not in wheel_hashes(r, "0.1.0", {"0.1.0": {"sha256": "a" * 64}})
    assert "MISMATCH" not in wheel_hashes(r, "0.1.0", {})
    assert "MISMATCH" in wheel_hashes({"runs": {"0.1.0": [{"installed_sha256": "b" * 64}]}}, "0.1.0", {"0.1.0": {"sha256": "a" * 64}})
