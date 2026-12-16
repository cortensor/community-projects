import pytest
from conftest import LocalEnvs

from firstbad.pypi import Release
from firstbad.runner import TestRunner, env_from_args
from firstbad.runner import test_key as cache_key
from firstbad.verdict import Status


def write(tmp_path, body):
    p = tmp_path / "t.py"
    p.write_text(body)
    return p


def test_runner_verdicts_and_cache(tmp_path):
    test = write(
        tmp_path, "import os\nassert os.environ['FIRSTBAD_VERSION'] != '2.0', 'broken in 2.0'\n"
    )
    envs = LocalEnvs()
    runner = TestRunner("pkg", test, envs=envs, cache_dir=tmp_path / "cache")
    assert runner.check(Release("1.0", "", None, False)).status is Status.OK
    bad = runner.check(Release("2.0", "", None, False))
    assert bad.status is Status.BUG and "broken in 2.0" in bad.reason
    again = TestRunner("pkg", test, envs=envs, cache_dir=tmp_path / "cache")
    hit = again.check(Release("2.0", "", None, False))
    assert hit.cached and hit.status is Status.BUG
    assert envs.calls == 2


def test_runner_timeout_and_python_requirement(tmp_path):
    test = write(tmp_path, "import time\ntime.sleep(5)\n")
    runner = TestRunner("pkg", test, envs=LocalEnvs(), cache_dir=tmp_path / "c", timeout=0.5)
    v = runner.check(Release("1.0", "", None, False))
    assert v.status is Status.CANT_RUN and "timed out" in v.reason
    v = runner.check(Release("1.1", "", "<3.0", False))
    assert v.status is Status.CANT_RUN and "needs Python" in v.reason


def test_runner_isolated_workdir(tmp_path):
    test = write(tmp_path, "import os\nassert os.getcwd() == os.environ['FIRSTBAD_WORKDIR']\n")
    runner = TestRunner("pkg", test, envs=LocalEnvs(), cache_dir=tmp_path / "c")
    assert runner.check(Release("1.0", "", None, False)).status is Status.OK


def test_runner_hides_secrets_and_home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "real-secret")
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path / "live"))
    test = write(
        tmp_path,
        "import os\n"
        "from pathlib import Path\n"
        "assert 'real-secret' not in os.environ.values(), 'secret leaked'\n"
        "assert 'OPENMINION_HOME' not in os.environ, 'live home leaked'\n"
        "work = Path(os.environ['FIRSTBAD_WORKDIR']).resolve()\n"
        "assert work in Path.home().resolve().parents, 'real home used'\n"
        "assert os.environ['EXTRA'] == 'yes', 'extra env lost'\n",
    )
    runner = TestRunner(
        "pkg", test, envs=LocalEnvs(), cache_dir=tmp_path / "c", env={"EXTRA": "yes"}
    )
    verdict = runner.check(Release("1.0", "", None, False))
    assert verdict.status is Status.OK, verdict.reason


def test_inspect_only_runs_the_packages_own_modules():
    import sys
    from pathlib import Path

    from firstbad.inspector import inspect_release

    python = Path(sys.executable)
    refused = "only the package's own modules"
    assert refused in inspect_release(python, "rich", "help", "this")
    assert refused in inspect_release(python, "rich", "object", "os.system")
    assert "rich.console" in inspect_release(python, "rich", "object", "rich.console.Console")
    assert "usage" in inspect_release(python, "rich", "help", "rich.markdown").lower()


def test_env_from_args_reads_the_shell_or_takes_a_value():
    shell = {"TOKEN": "from-shell", "OTHER": "x"}
    assert env_from_args(["TOKEN", "MODE=fast", "EMPTY="], shell) == {
        "TOKEN": "from-shell",
        "MODE": "fast",
        "EMPTY": "",
    }
    with pytest.raises(ValueError, match="MISSING: not set"):
        env_from_args(["MISSING"], shell)
    with pytest.raises(ValueError, match="no variable name"):
        env_from_args(["=x"], shell)


def test_extra_env_changes_the_cache_key_only_when_set():
    base = cache_key("src", None, [], "py")
    assert cache_key("src", None, [], "py", {}) == base
    assert cache_key("src", None, [], "py", {"A": "1"}) != base
    assert cache_key("src", None, [], "py", {"A": "1"}) != cache_key(
        "src", None, [], "py", {"A": "2"}
    )


def test_check_passes_only_the_named_variables(tmp_path, monkeypatch):
    from firstbad import cli

    monkeypatch.setenv("FB_WANTED", "yes")
    monkeypatch.setenv("FB_SECRET", "no")
    test = write(
        tmp_path,
        "import os\n"
        "assert os.environ.get('FB_WANTED') == 'yes', 'named variable missing'\n"
        "assert os.environ.get('FB_MODE') == 'fast', 'NAME=VALUE missing'\n"
        "assert 'FB_SECRET' not in os.environ, 'unnamed variable leaked'\n",
    )
    seen = {}

    class Runner(TestRunner):
        def __init__(self, *a, **kw):
            kw.update(envs=LocalEnvs(), cache_dir=tmp_path / "c")
            super().__init__(*a, **kw)

        def check(self, release):
            seen[release.version] = verdict = super().check(release)
            return verdict

    releases = [Release(v, "", None, False) for v in ("1.0", "1.1")]
    monkeypatch.setattr(cli, "TestRunner", Runner)
    monkeypatch.setattr(cli, "_load_releases", lambda *a: releases)
    args = [
        "check",
        "pkg",
        "--test",
        str(test),
        "--plain",
        "--env",
        "FB_WANTED",
        "--env",
        "FB_MODE=fast",
    ]
    assert cli.main(args) == 0
    assert seen and all(v.status is Status.OK for v in seen.values()), seen
    monkeypatch.delenv("FB_WANTED")
    assert cli.main(args) == 2
