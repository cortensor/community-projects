"""#874 gateway: omitting default_channel in agents.json raises RuntimeError even when channel_authenticity mode=warn.

Accepted fix: PR #864 "default AgentProfileConfig.default_channel to console" (merged 2026-11-28): only an
omitted default_channel defaults to "console"; explicit empty/invalid values stay unchanged.
What is tested: (1) the fix itself, OpenMinionConfig.from_dict with default_channel omitted parses to
"console" and an explicit "" stays ""; (2) the symptom, an echo Agent.run("hi") with default_channel
removed from the init-generated agents.json. Bug: the run raises RuntimeError "inbound authenticity
denied ... invalid_channel" (only that error is judged). Fixed: the run completes and the omitted value
parses to "console". Run completing for another reason, or explicit "" rewritten = exit 3.
Source: issue text + PR #864's tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import json
import subprocess
from pathlib import Path

p = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
cfg_path = Path(".openminion") / "agents.json"
if not cfg_path.exists():
    print(f"config init failed rc={p.returncode}: {(p.stdout + p.stderr)[-200:]}")
    sys.exit(3)
cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
agent_id = next(iter(cfg["agents"]))
cfg["agents"][agent_id].pop("default_channel", None)
mode = (cfg.get("channel_authenticity") or {}).get("mode")
cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

from openminion import Agent  # noqa: E402
from openminion.base.config.core import OpenMinionConfig  # noqa: E402

omitted = OpenMinionConfig.from_dict({"agents": {"a": {"provider": "echo"}}}).agents["a"].default_channel
explicit = OpenMinionConfig.from_dict(
    {"agents": {"a": {"provider": "echo", "default_channel": ""}}}).agents["a"].default_channel

try:
    with Agent(config_path=str(cfg_path.resolve()), agent_id=agent_id) as ag:
        text = ag.run("hi").text
except RuntimeError as exc:
    msg = str(exc)
    if "authenticity denied" in msg or "invalid_channel" in msg:
        print(f"BUG: {type(exc).__name__}: {msg[:120]} (mode={mode}, omitted parses to {omitted!r})")
        sys.exit(1)
    raise
if omitted != "console":
    print(f"unexpected: run completed but omitted default_channel parses to {omitted!r}, not 'console'")
    sys.exit(3)
if explicit != "":
    print(f"unexpected: explicit empty default_channel rewritten to {explicit!r}")
    sys.exit(3)
print(f"FIXED: omitted default_channel -> 'console', explicit '' kept; run completed (mode={mode}): {text[:40]!r}")
sys.exit(0)
