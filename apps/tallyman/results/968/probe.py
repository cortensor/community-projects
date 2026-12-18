#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #968.

The global `--demo` flag was documented as "Use the built-in demo provider
without external credentials", but `openminion run` ignored it.  PR #983 (first
published in 0.1.26) corrected the --demo help text and the getting-started
guidance; runtime behaviour and provider selection are deliberately unchanged.

Checks follow the maintainer's acceptance note and the contract asserted by the
fix's own tests (tests/cli/test_default_invocation.py).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def emit(cid, claim, ok, observed, bug_specific, scope="here"):
    print(
        "CHECK "
        + json.dumps(
            {
                "id": cid,
                "claim": claim,
                "pass": bool(ok),
                "observed": str(observed).replace("\r", " ").replace("\n", " ")[:300],
                "bug_specific": bool(bug_specific),
                "scope": scope,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


def norm(s):
    return " ".join(str(s).split())


def cli(args, home, timeout=240):
    """Run the installed openminion CLI against an empty, isolated home dir."""
    env = dict(os.environ)
    for key in [
        k
        for k in env
        if k.startswith("OPENMINION_") and k not in ("OPENMINION_HOME", "OPENMINION_DATA_ROOT")
    ]:
        env.pop(key, None)
    home_path = Path(home)
    home_path.mkdir(parents=True, exist_ok=True)
    env["HOME"] = str(home_path)
    env["OPENMINION_HOME"] = str(home_path)
    env["OPENMINION_DATA_ROOT"] = str(home_path)
    env["COLUMNS"] = "160"
    return subprocess.run(
        [sys.executable, "-m", "openminion", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        cwd=str(home_path),
        stdin=subprocess.DEVNULL,
    )


# ------------------------------------------------------- one scripted provider
sp = None
sp_cm = None
cfg_path = None
setup_error = None
try:
    from scripted_provider import ScriptedProvider, configure_openminion

    sp_cm = ScriptedProvider(reply="pong")
    sp = sp_cm.__enter__()
    cfg_path = configure_openminion(sp.base_url)
except Exception as exc:  # pragma: no cover - environment dependent
    setup_error = repr(exc)

# ------------------------------------------------------------------- help text
help_norm = ""
demo_seg = ""
try:
    hp = cli(["--help"], tempfile.mkdtemp(prefix="om-help-"), timeout=180)
    help_norm = norm((hp.stdout or "") + " " + (hp.stderr or ""))
    i = help_norm.find("--demo")
    demo_seg = help_norm[i : i + 400] if i >= 0 else help_norm[:400]
except Exception as exc:
    setup_error = (setup_error or "") + " | help: " + repr(exc)

BARE = "Bare `openminion` launch only: skip setup checks and start the interactive session."
RUN_IGNORES = "Subcommands such as `run` ignore it and keep the configured provider"
OLD_PROMISE = "without external credentials"
ECHO_PATH = "openminion config init --provider echo"

# c1 -- first published release carrying the corrected help
try:
    import openminion

    version = getattr(openminion, "__version__", "?")
    ok = version == "0.1.26" and BARE in help_norm
    emit(
        "c1",
        "The first published release containing the corrected --demo help from PR #983 is 0.1.26.",
        ok,
        f"ver={version} corrected_help={BARE in help_norm}",
        True,
    )
except Exception as exc:
    emit("c1", "The first published release containing the corrected --demo help from PR #983 is 0.1.26.", False, repr(exc)[:150], True)

# c2 -- help describes the bare interactive launch only
try:
    ok = BARE in help_norm and RUN_IGNORES in help_norm
    emit(
        "c2",
        "The installed `openminion --help` describes --demo as covering the bare interactive launch only and states that subcommands such as `run` ignore it.",
        ok,
        f"bare_phrase={BARE in help_norm} run_ignores={RUN_IGNORES in help_norm}",
        True,
    )
except Exception as exc:
    emit("c2", "The installed `openminion --help` describes --demo as covering the bare interactive launch only and states that subcommands such as `run` ignore it.", False, repr(exc)[:150], True)

# c3 -- the misleading promise is gone
try:
    present = OLD_PROMISE in help_norm
    emit(
        "c3",
        "The installed `openminion --help` no longer advertises --demo as using the built-in demo provider without external credentials.",
        not present,
        f"old_promise_present={present}",
        True,
    )
except Exception as exc:
    emit("c3", "The installed `openminion --help` no longer advertises --demo as using the built-in demo provider without external credentials.", False, repr(exc)[:150], True)

# c4 -- --demo --no-interactive run with no config still reports the missing config
try:
    home = tempfile.mkdtemp(prefix="om-noconf-")
    proc = cli(["--demo", "--no-interactive", "run", "Reply with OK"], home, timeout=240)
    blob = ((proc.stdout or "") + " " + (proc.stderr or "")).lower()
    missing_cfg = "config file not found" in blob
    echo_claimed = ("demo provider" in blob) or ("echo provider" in blob)
    written = list(Path(home).rglob("agents.json"))
    ok = proc.returncode != 0 and missing_cfg and not echo_claimed and not written
    emit(
        "c4",
        "`openminion --demo --no-interactive run` with no config reports the missing config instead of selecting a built-in echo provider.",
        ok,
        f"rc={proc.returncode} missing_cfg={missing_cfg} echo_claimed={echo_claimed} cfg_written={len(written)}",
        False,
    )
except Exception as exc:
    emit("c4", "`openminion --demo --no-interactive run` with no config reports the missing config instead of selecting a built-in echo provider.", False, repr(exc)[:150], False)

# c5 -- guidance names the separate explicit echo configuration path
try:
    present = ECHO_PATH in help_norm
    emit(
        "c5",
        "The released getting-started guidance states that a credential-free config is obtained separately via `openminion config init --provider echo`.",
        present,
        f"echo_path_in_help={present}",
        True,
    )
except Exception as exc:
    emit("c5", "The released getting-started guidance states that a credential-free config is obtained separately via `openminion config init --provider echo`.", False, repr(exc)[:150], True)

# c6 -- that named path is real and accurate
try:
    home = tempfile.mkdtemp(prefix="om-init-")
    ihp = cli(["config", "init", "--help"], home, timeout=180)
    h2 = norm((ihp.stdout or "") + " " + (ihp.stderr or ""))
    j = h2.find("--provider")
    seg = h2[j : j + 240] if j >= 0 else ""
    choices_ok = "echo" in seg
    ip = cli(["config", "init", "--provider", "echo"], home, timeout=240)
    body = ""
    names = []
    for f in Path(home).rglob("*.json"):
        names.append(f.name)
        try:
            body += f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            pass
    echo_in_cfg = "echo" in body
    ok = choices_ok and ip.returncode == 0 and echo_in_cfg
    emit(
        "c6",
        "The guidance is accurate: `openminion config init --provider echo` is an accepted option that creates an echo-provider configuration.",
        ok,
        f"init_rc={ip.returncode} choices_echo={choices_ok} echo_in_cfg={echo_in_cfg}",
        False,
    )
except Exception as exc:
    emit("c6", "The guidance is accurate: `openminion config init --provider echo` is an accepted option that creates an echo-provider configuration.", False, repr(exc)[:150], False)

# c7 -- runtime behaviour / provider selection unchanged
try:
    if sp is None or cfg_path is None:
        raise RuntimeError(f"scripted provider unavailable: {setup_error}")
    home = tempfile.mkdtemp(prefix="om-run-")
    target = Path(home) / ".openminion" / "agents.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cfg_path, target)
    args = ["--demo", "--no-interactive", "run", "Reply with OK"]
    if "--config" in help_norm:
        args = ["--config", str(cfg_path)] + args
    proc = cli(args, home, timeout=300)
    reqs = list(getattr(sp, "requests", []) or [])
    emit(
        "c7",
        "Runtime behaviour is unchanged: with a configured provider, `openminion --demo run` still calls the configured provider rather than a built-in echo provider.",
        len(reqs) > 0,
        f"rc={proc.returncode} provider_requests={len(reqs)}",
        False,
        "provider-scripted",
    )
except Exception as exc:
    emit(
        "c7",
        "Runtime behaviour is unchanged: with a configured provider, `openminion --demo run` still calls the configured provider rather than a built-in echo provider.",
        False,
        repr(exc)[:150],
        False,
        "provider-scripted",
    )

if sp_cm is not None:
    try:
        sp_cm.__exit__(None, None, None)
    except Exception:
        pass

print("DONE")
