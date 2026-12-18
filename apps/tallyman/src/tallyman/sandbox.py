"""Run one probe script against one installed release, isolated from the host's state and secrets."""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import signal
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from importlib import resources
from pathlib import Path

from . import envs, releases
from .models import Check, ProbeRun

DEFAULT_TIMEOUT = int(os.environ.get("TALLYMAN_PROBE_TIMEOUT", "600"))
SECRET_ENV = re.compile(r"(_API_KEY|_TOKEN|_SECRET|PASSWORD)$|^(GITHUB_|GH_|VENICE|OPENAI|ANTHROPIC|CORTENSOR|OPENROUTER|AWS_)", re.I)


def fixture_source() -> str:
    return resources.files("tallyman.fixtures").joinpath("scripted_provider.py").read_text(encoding="utf-8")


def scrubbed_env(home: Path, template: Path | None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
    env.update(
        HOME=str(home), USERPROFILE=str(home),
        OPENMINION_HOME=str(home), OPENMINION_DATA_ROOT=str(home / ".openminion"),
        PYTHONIOENCODING="utf-8", PYTHONUTF8="1", NO_PROXY="127.0.0.1,localhost",
        TALLYMAN_PROBE="1",
    )
    env.pop("PYTHONPATH", None)
    env.pop("VIRTUAL_ENV", None)
    if template:
        env["TALLYMAN_CONFIG_TEMPLATE"] = str(template)
    return env


def parse_checks(stdout: str) -> list[Check]:
    checks: list[Check] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("CHECK "):
            continue
        try:
            checks.append(Check.model_validate(json.loads(line[6:])))
        except Exception as exc:  # malformed line is evidence too
            checks.append(Check(id=f"malformed-{len(checks)}", passed=False, observed=f"{exc}: {line[:200]}"))
    return checks


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            proc.kill()


def run_probe(version: str, script: str, timeout: int = DEFAULT_TIMEOUT) -> ProbeRun:
    py = envs.python_for(version)
    info = envs.env_info(version)
    home = Path(tempfile.mkdtemp(prefix="tallyman-probe-"))
    started = time.time()
    try:
        (home / "probe.py").write_text(script, encoding="utf-8", newline="\n")
        (home / "scripted_provider.py").write_text(fixture_source(), encoding="utf-8", newline="\n")
        kw: dict = {"start_new_session": True} if os.name != "nt" else {
            "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        proc = subprocess.Popen([str(py), "probe.py"], cwd=home, env=scrubbed_env(home, envs.config_template(version)),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                errors="replace", **kw)
        timed_out = False
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(proc)
            out, err = proc.communicate()
        checks = parse_checks(out or "")
        if timed_out:
            checks.append(Check(id="timeout", claim="probe finished within the time budget", passed=False,
                                observed=f"killed after {timeout}s; {len(checks)} checks reported before that"))
        elif not checks:
            checks.append(Check(id="crash", claim="probe reported its checks", passed=False,
                                observed=(err or out or f"exit {proc.returncode}")[-600:]))
        return ProbeRun(
            version=version,
            platform=f"{platform.system()} {platform.release()} ({platform.machine()})",
            python=platform.python_version() if not info else info.get("python", ""),
            import_path=info.get("import_path", ""),
            wheel_sha256=None if version == "dev" else releases.wheel_sha256(version),
            record_ok=info.get("record_ok"), record_files=info.get("record_files"),
            checks=checks,
            exit_code=-9 if timed_out else proc.returncode,
            seconds=round(time.time() - started, 1),
            stdout_tail=(out or "")[-4000:],
            stderr_tail=(err or "")[-4000:],
        )
    finally:
        shutil.rmtree(home, ignore_errors=True)


def run_pair(prev: str | None, fix: str, script: str, timeout: int = DEFAULT_TIMEOUT) -> tuple[ProbeRun | None, ProbeRun]:
    """Run the same probe on the release before the fix and on the fixing release, in parallel."""
    for v in filter(None, (prev, fix)):
        envs.python_for(v)  # provision serially; pip caches don't love concurrency
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_fix = pool.submit(run_probe, fix, script, timeout)
        f_prev = pool.submit(run_probe, prev, script, timeout) if prev else None
        return (f_prev.result() if f_prev else None), f_fix.result()
