#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #752.

A bare `openminion replay` (group name, no subcommand) must be rejected by the
argparse layer: exit 2, a usage line naming `replay_command` on stderr, empty
stdout, and no traceback / config / runtime / task-DB construction.

Runs against the published release before the fix (R_PREV = negative control)
and the first published release containing the fix (R_FIX).
"""
from __future__ import annotations

import importlib.metadata
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(tempfile.mkdtemp(prefix="om752-"))
PY = sys.executable
SUBCOMMANDS = ("checkpoints", "replay", "compare", "rewind", "branch")


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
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
            }
        ),
        flush=True,
    )


def make_home(name):
    home = BASE / name
    (home / "data").mkdir(parents=True, exist_ok=True)
    (home / "work").mkdir(parents=True, exist_ok=True)
    return home


def env_for(home):
    e = dict(os.environ)
    e["HOME"] = str(home)
    e["USERPROFILE"] = str(home)
    e["XDG_CONFIG_HOME"] = str(home / ".config")
    e["OPENMINION_HOME"] = str(home)
    e["OPENMINION_DATA_ROOT"] = str(home / "data")
    e["PYTHONIOENCODING"] = "utf-8"
    e["NO_COLOR"] = "1"
    e.pop("PYTHONPATH", None)
    return e


def cli(args, home, timeout=60):
    """Run the published CLI exactly the way the issue reproduces it."""
    cmd = [PY, "-m", "openminion"] + list(args)
    try:
        p = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            cwd=str(home / "work"),
            env=env_for(home),
            timeout=timeout,
        )
        return p.returncode, p.stdout, p.stderr, " ".join(cmd)
    except subprocess.TimeoutExpired:
        return 999, "", f"TIMEOUT after {timeout}s", " ".join(cmd)
    except Exception as exc:  # pragma: no cover - defensive
        return 998, "", f"{type(exc).__name__}: {exc}", " ".join(cmd)


def head(text, n=1):
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    return " | ".join(lines[:n])[:200]


def files_under(root):
    try:
        return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
    except Exception:
        return []


def is_db_or_config(relpath):
    name = Path(relpath).name.lower()
    suffix = Path(relpath).suffix.lower()
    return (
        suffix in {".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm"}
        or "config" in name
        or "task" in name
    )


def ensure_config(home):
    """Materialise a minimal config so the pre-fix crash path is reachable."""
    rc, out, err, _ = cli(["config", "init", "--provider", "echo"], home)
    if rc == 0:
        return "config-init-echo"
    try:
        from scripted_provider import ScriptedProvider, configure_openminion

        with ScriptedProvider(reply="pong") as sp:
            cfg = configure_openminion(sp.base_url)
        return f"scripted-provider:{cfg}"
    except Exception as exc:
        return f"none(rc={rc},{type(exc).__name__}:{exc})"


# ---------------------------------------------------------------- c1
def check_c1():
    claim = (
        "Bare `openminion replay` exits 2, prints a usage line naming "
        "replay_command on stderr, keeps stdout empty and raises no "
        "AttributeError traceback."
    )
    home = make_home("c1")
    how = ensure_config(home)
    rc, out, err, cmd = cli(["replay"], home)
    ok = (
        rc == 2
        and out.strip() == ""
        and "usage:" in err.lower()
        and "replay_command" in err
        and "Traceback" not in err
        and "AttributeError" not in err
    )
    observed = f"cmd='{cmd}' rc={rc} stdout={len(out)}B setup={how} stderr='{head(err)}'"
    return claim, ok, observed, True


# ---------------------------------------------------------------- c2
def check_c2():
    claim = (
        "Bare `openminion replay` is rejected before any config, runtime or "
        "task database is built: in an empty HOME it exits 2 with usage and "
        "creates no config or DB file."
    )
    home = make_home("c2")
    rc, out, err, cmd = cli(["replay"], home)
    created = files_under(home)
    bad = [f for f in created if is_db_or_config(f)]
    ok = (
        rc == 2
        and out.strip() == ""
        and "usage:" in err.lower()
        and "replay_command" in err
        and "Traceback" not in err
        and not bad
    )
    observed = (
        f"cmd='{cmd}' rc={rc} stdout={len(out)}B files_created="
        f"{created or 'none'} stderr='{head(err)}'"
    )
    return claim, ok, observed, True


# ---------------------------------------------------------------- c3
def check_c3():
    claim = (
        "`openminion replay --help` still exits 0, writes the subcommand list "
        "(checkpoints/replay/compare/rewind/branch) to stdout and nothing to "
        "stderr."
    )
    home = make_home("c3")
    rc, out, err, cmd = cli(["replay", "--help"], home)
    missing = [n for n in SUBCOMMANDS if n not in out]
    ok = rc == 0 and not missing and err.strip() == ""
    observed = (
        f"cmd='{cmd}' rc={rc} stdout={len(out)}B missing={missing or 'none'} stderr='{head(err)}'"
    )
    return claim, ok, observed, False


# ---------------------------------------------------------------- c4
def check_c4():
    claim = (
        "`openminion replay checkpoints` with its required arguments missing "
        "still exits 2 with a usage line on stderr and empty stdout."
    )
    home = make_home("c4")
    rc, out, err, cmd = cli(["replay", "checkpoints"], home)
    ok = (
        rc == 2
        and out.strip() == ""
        and "usage:" in err.lower()
        and "Traceback" not in err
    )
    observed = f"cmd='{cmd}' rc={rc} stdout={len(out)}B stderr='{head(err)}'"
    return claim, ok, observed, False


# ---------------------------------------------------------------- c5
def check_c5():
    claim = (
        "The sibling group `openminion sessions` still rejects the bare form "
        "with exit 2, a usage line on stderr, empty stdout and no traceback."
    )
    home = make_home("c5")
    rc, out, err, cmd = cli(["sessions"], home)
    ok = (
        rc == 2
        and out.strip() == ""
        and "usage:" in err.lower()
        and "Traceback" not in err
    )
    observed = f"cmd='{cmd}' rc={rc} stdout={len(out)}B stderr='{head(err)}'"
    return claim, ok, observed, False


# ---------------------------------------------------------------- c6
def check_c6():
    claim = (
        "All supported valid subcommands (checkpoints, replay, compare, "
        "rewind, branch) are still registered on the replay group."
    )
    home = make_home("c6")
    results = {}
    bad = []
    for sub in SUBCOMMANDS:
        rc, out, err, _ = cli(["replay", sub, "--help"], home)
        results[sub] = rc
        if rc != 0:
            bad.append(f"{sub}:rc={rc}")
    ok = not bad
    observed = f"subcommand --help exit codes={results} bad={bad or 'none'}"
    return claim, ok, observed, False


# ---------------------------------------------------------------- c7
def check_c7():
    claim = (
        "The clean installation is the published distribution, not a source "
        "checkout: the import path resolves to site-packages with no git "
        "checkout above it, and Python/OS/installed version are recorded."
    )
    try:
        import openminion

        mod_path = Path(openminion.__file__).resolve()
        dist_version = importlib.metadata.version("openminion")
    except Exception as exc:
        return (
            "The clean installation is the published distribution, not a "
            "source checkout: the import path resolves to site-packages with "
            "no git checkout above it, and Python/OS/installed version are "
            "recorded.",
            False,
            f"cannot inspect installed distribution: {exc}",
            False,
        )
    parts = [p.lower() for p in mod_path.parts]
    in_site = "site-packages" in parts or "site_packages" in parts
    git_above = any((p / ".git").exists() for p in mod_path.parents if p.exists())
    ok = in_site and not git_above and bool(re.match(r"^\d+\.\d+", dist_version))
    observed = (
        f"dist=openminion=={dist_version} py={platform.python_version()} "
        f"os={platform.system()} {platform.release()} site_packages={in_site} "
        f"git_above={git_above} import={mod_path}"
    )
    return (
        "The clean installation is the published distribution, not a source "
        "checkout: the import path resolves to site-packages with no git "
        "checkout above it, and Python/OS/installed version are recorded.",
        ok,
        observed,
        False,
    )


# ---------------------------------------------------------------- c8
def check_c8():
    claim = (
        "The installed published release contains the merge: its "
        "cli/commands/replay.py registers the group subparsers with "
        "add_subparsers(dest='replay_command', required=True) and is version "
        "0.1.23 or newer."
    )
    try:
        import openminion

        pkg = Path(openminion.__file__).resolve().parent
        src = pkg / "cli" / "commands" / "replay.py"
        text = src.read_text(encoding="utf-8")
        dist_version = importlib.metadata.version("openminion")
    except Exception as exc:
        return (
            "The installed published release contains the merge: its "
            "cli/commands/replay.py registers the group subparsers with "
            "add_subparsers(dest='replay_command', required=True) and is "
            "version 0.1.23 or newer.",
            False,
            f"cannot read installed replay.py: {exc}",
            False,
        )
    m = re.search(
        r"add_subparsers\(\s*dest\s*=\s*['\"]replay_command['\"][^)]*\)", text
    )
    line = m.group(0) if m else "no add_subparsers(dest='replay_command') found"
    nums = tuple(int(x) for x in re.findall(r"\d+", dist_version)[:3])
    ok = bool(m) and "required=True" in line.replace(" ", "") and nums >= (0, 1, 23)
    observed = f"openminion=={dist_version} replay.py: {line}"
    return (
        "The installed published release contains the merge: its "
        "cli/commands/replay.py registers the group subparsers with "
        "add_subparsers(dest='replay_command', required=True) and is version "
        "0.1.23 or newer.",
        ok,
        observed,
        True,
    )


# ---------------------------------------------------------------- c9
def check_c9():
    claim = (
        "A supported valid subcommand with its required arguments supplied is "
        "dispatched to the group handler instead of being rejected by the "
        "parser (no usage error and no argparse exit code 2)."
    )
    home = make_home("c9")
    setup = ensure_config(home)
    db = home / "data" / "tasks.db"
    rc, out, err, cmd = cli(
        ["replay", "checkpoints", "task-1", "--task-db", str(db)], home
    )
    low = err.lower()
    ok = (
        rc != 2
        and "usage:" not in low
        and "invalid choice" not in low
        and "the following arguments are required" not in low
        and "Traceback" not in err
    )
    observed = (
        f"cmd='{cmd}' rc={rc} stdout='{head(out)}' stderr='{head(err)}' setup={setup}"
    )
    return claim, ok, observed, False


CHECKS = [
    check_c1,
    check_c2,
    check_c3,
    check_c4,
    check_c5,
    check_c6,
    check_c7,
    check_c8,
    check_c9,
]

for fn in CHECKS:
    cid = fn.__name__.replace("check_", "c")
    try:
        claim, ok, observed, bug = fn()
    except Exception as exc:  # pragma: no cover - defensive
        claim = f"{fn.__name__} raised"
        ok, observed, bug = False, f"{type(exc).__name__}: {exc}", False
    emit(cid, claim, ok, observed, bug)

print("DONE", flush=True)
