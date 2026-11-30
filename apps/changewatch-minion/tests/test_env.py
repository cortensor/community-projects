"""Deterministic tests for the package-import environment fixes (F2).

The NO_PROXY sanitisation must apply on ANY import of the changewatch
package — the live smoke test imports the pipeline directly and used to
hit F2 ("InvalidURL: Invalid port: ':1]'") on every model call because
the fix lived only in the CLI entrypoint. This test runs the import in
a subprocess with a poisoned NO_PROXY so the in-process import state
cannot mask it.
"""

from __future__ import annotations

import os
import subprocess
import sys


def test_import_sanitises_no_proxy_with_bare_ipv6_loopback():
    env = dict(os.environ)
    env["NO_PROXY"] = "localhost,::1,example.com"
    env["no_proxy"] = "::1"
    code = (
        "import os, changewatch; "
        "print(os.environ.get('NO_PROXY')); "
        "print(os.environ.get('no_proxy'))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.strip().splitlines()
    assert lines == ["localhost,127.0.0.1", "localhost,127.0.0.1"]


def test_import_leaves_clean_no_proxy_alone():
    env = dict(os.environ)
    env["NO_PROXY"] = "localhost,127.0.0.1"
    env.pop("no_proxy", None)
    code = "import os, changewatch; print(os.environ.get('NO_PROXY'))"
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "localhost,127.0.0.1"
