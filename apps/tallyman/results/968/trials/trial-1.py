#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #968.

Global `--demo` flag was documented as "Use the built-in demo provider without
external credentials" but `openminion run` ignores it.  PR #983 (first shipped in
0.1.26) corrected the help text and the getting-started guidance; runtime
behaviour and provider selection are deliberately unchanged.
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


def cli(args, home, timeout=240, extra_env=None):
    """Run the installed openminion CLI in an isolated, empty home directory."""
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
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, "-m", "openminion", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        cwd=str(home_path),
    )


# ---------------------------------------------------------------- one provider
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
help_proc = None
help_norm = ""
demo_section = ""
try:
    help_proc = cli(["--help"], tempfile.mkdtemp(prefix="om-help-"), timeout=180)
    help_norm = norm((help_proc.stdout or "") + " " + (help_proc.stderr or ""))
    idx = help_norm.find("--demo")
    demo_section = help_norm[idx : idx + 400] if idx >= 0 else help_norm[:400]
except Exception as exc:
    setup_error = (setup_error or "") + " | help: " + repr(exc)

BARE_LAUNCH = "Bare `openminion` launch only: skip setup checks and start the interactive session."
RUN_IGNORES = "Subcommands such as `run` ignore it and keep the configured provider"
ECHO_PATH = "openminion config init --provider echo"

# c1 -- which published release first carries the corrected help?
try:
    import openminion

    version = getattr(openminion, "__version__", "?")
    ok = (version == "0.1.26") and (BARE_LAUNCH in help_norm)
    emit(
        "c1",
        "The first published release carrying the corrected --demo help (PR #983) is 0.1.26.",
        ok,
        f"openminion.__version__={version}; corrected_help_present={BARE_LAUNCH in help_norm}",
        True,
    )
except Exception as exc:
    emit("c1", "The first published release carrying the corrected --demo help (PR #983) is 0.1.26.", False, repr(exc), True)

# c2 -- the help describes the bare interactive launch only
try:
    ok = (BARE_LAUNCH in help_norm) and (RUN_IGNORES in help_norm)
    emit(
        "c2",
        "The installed `openminion --help` describes --demo as applying to the bare interactive launch only and says subcommands such as `run` ignore it.",
        ok,
        f"--demo help: {demo_section}",
        True,
    )
except Exception as exc:
    emit("c2", "The installed `openminion --help` describes --demo as applying to the bare interactive launch only and says subcommands such as `run` ignore it.", False, repr(exc), True)

# c3 -- the misleading "without external credentials" promise is gone
try:
    ok = "without external credentials" not in help_norm
    emit(
        "c3",
        "The installed `openminion --help` no longer advertises --demo as using the built-in demo provider without external credentials.",
        ok,
        f"'without external credentials' present={'without external credentials' in help_norm}; --demo help: {demo_section[:160]}",
        True,
    )
except Exception as exc:
    emit("c3", "The installed `openminion --help` no longer advertises --demo as using the built-in demo provider without external credentials.", False, repr(exc), True)

# c4 -- --demo --no-interactive run with no config still reports the missing config
try:
    home = tempfile.mkdtemp(prefix="om-noconf-")
    proc = cli(["--demo", "--no-interactive", "run", "Reply with OK"], home, timeout=240)
    combined = ((proc.stdout or "") + " " + (proc.stderr or ""))
    low = combined.lower()
    missing_cfg = "config file not found" in low
    wrote_cfg = [str(p) for p in Path(home).rglob("agents.json")]
    claimed_echo = ("demo provider" in low) or ("echo provider" in low)
    ok = (proc.returncode != 0) and missing_cfg and (not claimed_echo) and (not wrote_cfg)
    emit(
        "c4",
        "`openminion --demo --no-interactive run` with no config reports the missing config instead of selecting a built-in echo provider.",
        ok,
        f"rc={proc.returncode}; missing_config_msg={missing_cfg}; echo_provider_claimed={claimed_echo}; agents_json_written={len(wrote_cfg)}; err={(proc.stderr or '').strip()[:120]}",
        False,
    )
except Exception as exc:
    emit("c4", "`openminion --demo --no-interactive run` with no config reports the missing config instead of selecting a built-in echo provider.", False, repr(exc), False)

# c5 -- the getting-started guidance names the separate explicit echo path
try:
    ok = ECHO_PATH in help_norm
    emit(
        "c5",
        "The released getting-started guidance tells users that a credential-free config is obtained separately via `openminion config init --provider echo`.",
        ok,
        f"guidance mentions '{ECHO_PATH}'={ok}; --demo help: {demo_section[:220]}",
        True,
    )
except Exception as exc:
    emit("c5", "The released getting-started guidance tells users that a credential-free config is obtained separately via `openminion config init --provider echo`.", False, repr(exc), True)

# c6 -- that named path is real and accurate
try:
    home = tempfile.mkdtemp(prefix="om-init-")
    hp = cli(["config", "init", "--help"], home, timeout=180)
    h2 = norm((hp.stdout or "") + " " + (hp.stderr or ""))
    j = h2.find("--provider")
    seg = h2[j : j + 220] if j >= 0 else ""
    choices_ok = "echo" in seg
    ip = cli(["config", "init", "--provider", "echo"], home, timeout=240)
    blob = ""
    files = []
    for f in Path(home).rglob("*.json"):
        try:
            blob += f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            pass
        files.append(f.name)
    echo_in_config = '"echo"' in blob or "echo" in blob
    ok = choices_ok and (ip.returncode == 0) and echo_in_config
    emit(
        "c6",
        "The guidance is accurate: `openminion config init --provider echo` is an accepted option that creates an echo-provider configuration.",
        ok,
        f"init_rc={ip.returncode}; provider_choices_include_echo={choices_ok}; echo_in_written_config={echo_in_config}; files={files[:4]}",
        False,
    )
except Exception as exc:
    emit("c6", "The guidance is accurate: `openminion config init --provider echo` is an accepted option that creates an echo-provider configuration.", False, repr(exc), False)

# c7 -- runtime behaviour / provider selection unchanged (scripted provider)
try:
    if sp is None or cfg_path is None:
        raise RuntimeError(f"scripted provider/config unavailable: {setup_error}")
    home = tempfile.mkdtemp(prefix="om-run-")
    target = Path(home) / ".openminion" / "agents.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cfg_path, target)
    args = ["--demo", "--no-interactive", "run", "Reply with OK"]
    if "--config" in help_norm:
        args = ["--config", str(cfg_path)] + args
    proc = cli(args, home, timeout=300)
    reqs = list(getattr(sp, "requests", []) or [])
    ok = len(reqs) > 0
    emit(
        "c7",
        "Runtime behaviour is unchanged by the fix: with a configured provider, `openminion --demo run` still calls the configured provider instead of the built-in echo provider.",
        ok,
        f"rc={proc.returncode}; configured_provider_requests={len(reqs)}; out={(proc.stdout or '').strip()[:110]}",
        False,
        "provider-scripted",
    )
except Exception as exc:
    emit(
        "c7",
        "Runtime behaviour is unchanged by the fix: with a configured provider, `openminion --demo run` still calls the configured provider instead of the built-in echo provider.",
        False,
        repr(exc),
        False,
        "provider-scripted",
    )

if sp_cm is not None:
    try:
        sp_cm.__exit__(None, None, None)
    except Exception:
        pass

print("DONE")
