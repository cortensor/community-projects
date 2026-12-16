#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #752.

Bare `openminion replay` (group name, no subcommand) must be rejected by the
parser: exit 2, usage naming `replay_command` on stderr, empty stdout, and no
traceback / config / runtime / DB construction.

Runs against the published release before the fix (R_PREV, negative control)
and the first release containing it (R_FIX).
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


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec, ensure_ascii=False), flush=True)


def make_home(name):
    home = BASE / name
    (home / "data").mkdir(parents=True, exist_ok=True)
    (home / "work").mkdir(parents=True, exist_ok=True)
    return home


def env_for(home):
    e = dict(os.environ)
    e["HOME"] = str(home)
    e["XDG_CONFIG_HOME"] = str(home / ".config")
    e["OPENMINION_HOME"] = str(home)
    e["OPENMINION_DATA_ROOT"] = str(home / "data")
    e["PYTHONIOENCODING"] = "utf-8"
    e["NO_COLOR"] = "1"
    return e


def cli(args, home, timeout=120):
    """Run the published CLI exactly as the issue reproduces it."""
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
    return " | ".join(lines[:n])[:220]


def files_under(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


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
    observed = (
        f"cmd='{cmd}' rc={rc} stdout={len(out)}B stderr='{head(err)}' "
        f"setup={how}"
    )
    return claim, ok, observed, True


# ---------------------------------------------------------------- c2
def check_c2():
    claim = (
        "Bare `openminion replay` needs no configuration and constructs no "
        "config, runtime or task database (no config/DB files appear in the "
        "empty HOME or data root)."
    )
    home = make_home("c2")
    rc, out, err, cmd = cli(["replay"], home)
    found = files_under(home)
    bad = [
        f
        for f in found
        if Path(f).suffix.lower() in {".db", ".sqlite", ".sqlite3"}
        or Path(f).name.lower().startswith("config")
    ]
    ok = (
        rc == 2
        and out.strip() == ""
        and "usage:" in err.lower()
        and "replay_command" in err
        and "Traceback" not in err
        and not bad
    )
    observed = (
        f"cmd='{cmd}' rc={rc} stdout={len(out)}B created={found or 'none'} "
        f"stderr='{head(err)}'"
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
    names = ["checkpoints", "replay", "compare", "rewind", "branch"]
    missing = [n for n in names if n not in out]
    ok = rc == 0 and not missing and err.strip() == ""
    observed = (
        f"cmd='{cmd}' rc={rc} stdout={len(out)}B missing={missing or 'none'} "
        f"stderr='{head(err)}'"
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
    observed = (
        f"cmd='{cmd}' rc={rc} stdout={len(out)}B stderr='{head(err)}'"
    )
    return claim, ok, observed, False


# ---------------------------------------------------------------- c5
def check_c5():
    claim = (
        "The sibling group `openminion sessions` still rejects the bare form "
        "with exit 2, a usage line on stderr and no traceback."
    )
    home = make_home("c5")
    rc, out, err, cmd = cli(["sessions"], home)
    ok = (
        rc == 2
        and out.strip() == ""
        and "usage:" in err.lower()
        and "Traceback" not in err
    )
    observed = (
        f"cmd='{cmd}' rc={rc} stdout={len(out)}B stderr='{head(err)}'"
    )
    return claim, ok, observed, False


# ---------------------------------------------------------------- c6
def check_c6():
    claim = (
        "A supported valid subcommand (`replay checkpoints`) is still accepted "
        "by the parser and dispatched: no 'invalid choice' error and no usage "
        "error exit code."
    )
    home = make_home("c6")
    db = home / "data" / "tasks.db"
    rc, out, err, cmd = cli(
        ["replay", "checkpoints", "task-1", "--task-db", str(db)], home
    )
    ok = (
        rc not in (0, 2)
        or (rc == 2 and "invalid choice" not in err)
    ) and rc != 2 and "invalid choice" not in err.lower()
    observed = (
        f"cmd='{cmd}' rc={rc} stdout='{head(out)}' stderr='{head(err)}'"
    )
    return claim, ok, observed, False


# ---------------------------------------------------------------- c7
def check_c7():
    claim = (
        "The installed distribution is a published release at or after 0.1.23 "
        "that contains the merge; Python version, OS and import path are "
        "recorded."
    )
    try:
        import openminion

        mod_path = Path(openminion.__file__).resolve()
        dist_version = importlib.metadata.version("openminion")
    except Exception as exc:
        return (
            "The installed distribution is a published release at or after "
            "0.1.23 that contains the merge; Python version, OS and import "
            "path are recorded.",
            False,
            f"cannot inspect installed distribution: {exc}",
            False,
        )
    nums = tuple(int(x) for x in re.findall(r"\d+", dist_version)[:3])
    ok = nums >= (0, 1, 23)
    observed = (
        f"dist=openminion=={dist_version} py={platform.python_version()} "
        f"os={platform.system()} {platform.release()} import={mod_path}"
    )
    return (
        "The installed distribution is a published release at or after 0.1.23 "
        "that contains the merge; Python version, OS and import path are "
        "recorded.",
        ok,
        observed,
        False,
    )


# ---------------------------------------------------------------- c8
def check_c8():
    claim = (
        "The installed replay parser registers its subcommands with "
        "required=True, so a missing replay_command is a parser error rather "
        "than a dispatch into the group handler."
    )
    try:
        import openminion

        src = Path(openminion.__file__).resolve().parent / "cli" / "commands" / "replay.py"
        text = src.read_text(encoding="utf-8")
    except Exception as exc:
        return (
            "The installed replay parser registers its subcommands with "
            "required=True, so a missing replay_command is a parser error "
            "rather than a dispatch into the group handler.",
            False,
            f"cannot read installed replay.py: {exc}",
            False,
        )
    m = re.search(
        r"add_subparsers\(\s*dest\s*=\s*[\"']replay_command[\"'][^)]*\)", text
    )
    line = m.group(0) if m else "no add_subparsers(dest='replay_command') found"
    ok = bool(m) and "required=True" in line.replace(" ", "")
    observed = f"{src.name}:{line}"
    return (
        "The installed replay parser registers its subcommands with "
        "required=True, so a missing replay_command is a parser error rather "
        "than a dispatch into the group handler.",
        ok,
        observed,
        False,
    )


CHECKS = [check_c1, check_c2, check_c3, check_c4, check_c5, check_c6, check_c7, check_c8]

for fn in CHECKS:
    cid = fn.__name__.replace("check_", "c")
    try:
        claim, ok, observed, bug = fn()
    except Exception as exc:  # pragma: no cover - defensive
        claim, ok, observed, bug = f"{fn.__name__} raised", False, f"{type(exc).__name__}: {exc}", False
    emit(cid, claim, ok, observed, bug)

print("DONE", flush=True)
