import os

import pytest

from tallyman import sandbox

GOOD = '''
import json
print("CHECK " + json.dumps({"id": "c1", "claim": "a", "pass": True, "observed": "x", "bug_specific": True}))
print("CHECK " + json.dumps({"id": "c2", "claim": "b", "pass": False, "observed": "y", "scope": "env-missing"}))
print("DONE")
'''


def test_parse_checks_reads_check_lines_only():
    checks = sandbox.parse_checks('noise\nCHECK {"id": "c1", "pass": true, "bug_specific": true}\nCHECK not-json\nDONE')
    assert [c.id for c in checks] == ["c1", "malformed-1"]
    assert checks[0].passed and not checks[1].passed


def test_scrubbed_env_drops_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("VENICE_API_KEY", "s1")
    monkeypatch.setenv("GITHUB_TOKEN", "s2")
    monkeypatch.setenv("SOME_PASSWORD", "s3")
    env = sandbox.scrubbed_env(tmp_path, None)
    assert not {"VENICE_API_KEY", "GITHUB_TOKEN", "SOME_PASSWORD"} & set(env)
    assert env["OPENMINION_HOME"] == str(tmp_path)
    assert env["HOME"] == str(tmp_path)


@pytest.mark.skipif(not os.environ.get("TALLYMAN_LIVE"), reason="provisions a real openminion environment")
def test_run_probe_live_parses_and_reports_crash():
    run = sandbox.run_probe("0.1.26", GOOD, timeout=120)
    assert [c.id for c in run.checks] == ["c1", "c2"]
    assert run.wheel_sha256 and run.import_path.endswith("__init__.py")
    crash = sandbox.run_probe("0.1.26", "raise SystemExit('boom')", timeout=120)
    assert crash.checks[0].id == "crash" and "boom" in crash.checks[0].observed
    slow = sandbox.run_probe("0.1.26", "import time\nprint('CHECK {\"id\": \"c1\", \"pass\": true}', flush=True)\ntime.sleep(60)", timeout=8)
    assert [c.id for c in slow.checks] == ["c1", "timeout"]
