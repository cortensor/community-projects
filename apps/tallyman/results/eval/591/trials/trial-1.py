#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #591 (bare `status` / `service` groups).

Contract under test (maintainer acceptance note + merged fix PR #613,
tests/cli/test_bare_group_contract.py):

  * the `status` and `service` command groups REQUIRE a subcommand:
    build_parser().parse_args([group]) raises SystemExit(2) and the captured
    output names "<group>_command" as required;
  * bare `openminion status` / `openminion service` therefore exit 2 with an
    argparse usage message, empty stdout, NO "run: openminion setup" instruction
    and no new filesystem state - in a fresh AND in a configured temporary home;
  * valid subcommands (status readiness|runtime, service status|list) still parse;
  * an explicit `service list` exits 0;
  * `service status` keeps the healthy/unhealthy 0/1 exit-code contract;
  * the ordinary bare invocation still routes to its existing onboarding/config
    owner, while the bare groups never enter it.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="om591-"))
CLI_TIMEOUT = 180


def env_for(home: Path) -> dict:
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["OPENMINION_HOME"] = str(home)
    env["OPENMINION_DATA_ROOT"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["NO_COLOR"] = "1"
    env["TERM"] = "dumb"
    return env


def run_cli(args, home: Path, cwd: Path):
    return subprocess.run(
        [sys.executable, "-m", "openminion", *args],
        cwd=str(cwd),
        env=env_for(home),
        capture_output=True,
        text=True,
        timeout=CLI_TIMEOUT,
        stdin=subprocess.DEVNULL,
    )


def snapshot(root: Path):
    found = set()
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            found.add(str(Path(dirpath) / name))
    return found


def fresh_dirs(tag: str):
    home = ROOT / f"{tag}_home"
    work = ROOT / f"{tag}_work"
    home.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    return home, work


def configured_dirs(tag: str):
    """Create a temporary home that holds a real openminion config.

    `openminion config init --provider echo` is the documented way to create a
    config; depending on the release it lands under the home root or under the
    project (cwd) directory, so the produced file is copied to BOTH locations to
    reproduce the "config visible everywhere" scenario of the issue.
    """
    home, work = fresh_dirs(tag)
    proc = run_cli(["config", "init", "--provider", "echo"], home, work)
    src = None
    match = re.search(r"Initialized config at (.+?)(?:\s+\(|$)", proc.stdout)
    if match:
        candidate = Path(match.group(1).strip())
        if candidate.exists():
            src = candidate
    if src is None:
        for candidate in (home / ".openminion" / "agents.json",
                          work / ".openminion" / "agents.json"):
            if candidate.exists():
                src = candidate
                break
    if src is None:
        raise RuntimeError(
            "config init produced no config file (rc=%s) stdout=%r stderr=%r"
            % (proc.returncode, proc.stdout[:200], proc.stderr[:200])
        )
    for dest in (home / ".openminion" / "agents.json",
                 work / ".openminion" / "agents.json"):
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and dest.resolve() == src.resolve():
            continue
        shutil.copyfile(src, dest)
    return home, work


def emit(cid, claim, ok, observed, bug_specific, scope="here"):
    print(
        "CHECK "
        + json.dumps(
            {
                "id": cid,
                "claim": claim,
                "pass": bool(ok),
                "observed": str(observed)[:300],
                "bug_specific": bool(bug_specific),
                "scope": scope,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001 - probe must keep going
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)


def _bare_group_fresh(group):
    def run():
        home, work = fresh_dirs(f"c_{group}_fresh")
        proc = run_cli([group], home, work)
        text = proc.stderr + proc.stdout
        ok = (
            proc.returncode == 2
            and proc.stdout.strip() == ""
            and f"{group}_command" in text
            and "required" in text.lower()
        )
        return ok, (
            f"rc={proc.returncode} stdout={len(proc.stdout)}B "
            f"names_{group}_command={f'{group}_command' in text} "
            f"stderr={proc.stderr.strip()[:170]!r}"
        )

    return run


def c3():
    from openminion.cli.parser.base import build_parser

    parts = []
    ok_all = True
    for group in ("status", "service"):
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                build_parser().parse_args([group])
        except SystemExit as exc:
            text = out.getvalue() + err.getvalue()
            good = (
                exc.code == 2
                and f"{group}_command" in text
                and "required" in text.lower()
            )
            parts.append(f"{group}: SystemExit({exc.code}) names_cmd={f'{group}_command' in text}")
        else:
            good = False
            parts.append(f"{group}: parsed without SystemExit (subcommand optional)")
        ok_all = ok_all and good
    return ok_all, "; ".join(parts)


def c4():
    home, work = configured_dirs("c4")
    parts = []
    ok_all = True
    for group in ("status", "service"):
        proc = run_cli([group], home, work)
        text = (proc.stderr + proc.stdout).lower()
        good = (
            proc.returncode == 2
            and proc.stdout.strip() == ""
            and f"{group}_command" in text
            and "required" in text.lower()
            and "setup" not in text
        )
        ok_all = ok_all and good
        parts.append(
            f"{group}: rc={proc.returncode} usage={f'{group}_command' in text} "
            f"setup_hint={'setup' in text} stdout={len(proc.stdout)}B"
        )
    return ok_all, "; ".join(parts)


def c5():
    from openminion.cli.parser.base import build_parser

    parts = []
    ok_all = True
    for argv in (
        ["status", "readiness"],
        ["status", "runtime"],
        ["service", "status"],
        ["service", "list"],
    ):
        group, sub = argv
        ns = build_parser().parse_args(argv)
        good = (
            getattr(ns, "command", None) == group
            and getattr(ns, f"{group}_command", None) == sub
        )
        ok_all = ok_all and good
        parts.append(
            f"{' '.join(argv)}: command={getattr(ns, 'command', None)} "
            f"{group}_command={getattr(ns, f'{group}_command', None)}"
        )
    return ok_all, "; ".join(parts)


def c6():
    home, work = configured_dirs("c6")
    proc = run_cli(["service", "list"], home, work)
    ok = proc.returncode == 0 and "usage:" not in proc.stderr.lower()
    return ok, f"rc={proc.returncode} stdout={proc.stdout.strip()[:170]!r}"


def c7():
    home, work = configured_dirs("c7")
    proc = run_cli(["service", "status"], home, work)
    text = proc.stdout + proc.stderr
    ok = (
        proc.returncode in (0, 1)
        and "usage:" not in proc.stderr.lower()
        and ("status=" in text or "service" in text.lower())
    )
    return ok, f"rc={proc.returncode} stdout={proc.stdout.strip()[:170]!r}"


def c8():
    home, work = fresh_dirs("c8")
    proc = run_cli([], home, work)
    text = (proc.stderr + proc.stdout).lower()
    usage_error = "the following arguments are required" in text
    routed_to_owner = (
        "setup" in text
        or "onboard" in text
        or "config" in text
        or "interactive" in text
    )
    ok = (not usage_error) and routed_to_owner
    return ok, (
        f"rc={proc.returncode} argparse_usage_error={usage_error} "
        f"routed_to_config_owner={routed_to_owner} stderr={proc.stderr.strip()[:150]!r}"
    )


def c9():
    home, work = fresh_dirs("c9")
    before = snapshot(home) | snapshot(work)
    first = run_cli(["status"], home, work)
    second = run_cli(["service"], home, work)
    text = (first.stderr + first.stdout + second.stderr + second.stdout).lower()
    markers = ["setup", "default config file not found", "config file not found"]
    hits = [m for m in markers if m in text]
    after = snapshot(home) | snapshot(work)
    new_files = sorted(after - before)
    ok = (not hits) and not new_files
    return ok, (
        f"config_owner_markers={hits} new_files={[p.split('om591-')[-1] for p in new_files][:4]} "
        f"rc=({first.returncode},{second.returncode})"
    )


def main():
    check(
        "c1",
        "Bare `openminion status` in a fresh temporary home exits 2 with an argparse usage error that names status_command as required and prints nothing on stdout.",
        _bare_group_fresh("status"),
        bug_specific=True,
    )
    check(
        "c2",
        "Bare `openminion service` in a fresh temporary home exits 2 with an argparse usage error that names service_command as required and prints nothing on stdout.",
        _bare_group_fresh("service"),
        bug_specific=True,
    )
    check(
        "c3",
        "The CLI parser rejects a bare `status` or `service` group with SystemExit(2) naming <group>_command as required.",
        c3,
        bug_specific=True,
    )
    check(
        "c4",
        "With a config present in a configured temporary home, bare `status` and `service` still exit 2 with usage, no setup instruction and empty stdout.",
        c4,
        bug_specific=True,
    )
    check(
        "c5",
        "Valid subcommands status readiness, status runtime, service status and service list still parse into the matching command and <group>_command attributes.",
        c5,
    )
    check(
        "c6",
        "An explicit `openminion service list` exits 0 and prints a service listing.",
        c6,
    )
    check(
        "c7",
        "`openminion service status` keeps the healthy/unhealthy exit-code contract of 0 (healthy) or 1 (unhealthy) and never exits with a usage/config error.",
        c7,
    )
    check(
        "c8",
        "The ordinary bare `openminion` invocation still routes to its existing onboarding/config owner instead of an argparse usage error.",
        c8,
    )
    check(
        "c9",
        "Bare `status` and `service` never enter the onboarding/config owner: they print no setup/config-file instruction and create no new filesystem state.",
        c9,
        bug_specific=True,
    )
    emit(
        "c10",
        "A fresh PTY-driven interactive onboarding session confirms the bare interactive onboarding path end to end.",
        False,
        "env-missing: needs a PTY-driven interactive onboarding session, which cannot be automated in this sandbox (the contributor's PTY evidence is retained separately by the maintainer).",
        False,
        "env-missing",
    )
    print("DONE")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        emit("harness", "Probe harness completed without an unhandled error.", False,
             f"{type(exc).__name__}: {exc}", False)
        print("DONE")
