"""diagnostics: APIRuntime.capability_report() reports the provider that actually serves turns as enabled.

Fresh config: one profile on the echo provider, no provider allowlist configured. A turn is run first to
prove echo serves it. PASS: the providers.items entry for the selected provider (echo) has enabled=True and
no blocked_reason. FAIL: the report marks the working, selected provider as disabled/"blocked by the
effective provider allowlist".
"""
import json
import os
import subprocess
import sys
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))


def na(what):  # exit 3: the API under test does not exist yet (report shows n/a)
    print(f"{what} not in this version")
    sys.exit(3)


init = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
if init.returncode:
    print(f"config init failed rc={init.returncode} {init.stderr[-200:]}")
    sys.exit(3)
CFG = os.path.join(os.environ["OPENMINION_HOME"], ".openminion", "agents.json")
from openminion import Agent, APIRuntime

rt = APIRuntime.from_config_path(CFG)
try:
    if not hasattr(rt, "capability_report"):
        na("APIRuntime.capability_report")
    res = Agent(runtime=rt, session_id="fw-cap").run("hello", timeout_seconds=120)
    rep = rt.capability_report()
finally:
    rt.close()
served_by = (res.metadata or {}).get("provider")
if res.run_state != "completed" or served_by != "echo":
    print(f"echo turn did not complete; cannot compare; run_state={res.run_state} provider={served_by!r}")
    sys.exit(3)
prov = rep.get("providers") or {}
item = next((i for i in prov.get("items") or [] if i.get("name") == prov.get("selected")), None)
if prov.get("selected") != "echo" or item is None:
    print(f"report does not name echo as selected; selected={prov.get('selected')!r}")
    sys.exit(3)
obs = (f"turn_served_by={served_by!r} selected={prov.get('selected')!r} enabled={item.get('enabled')!r} "
       f"blocked_reason={item.get('blocked_reason')!r} effective_enabled={prov.get('effective_enabled')!r}")
good = item.get("enabled") is True and not item.get("blocked_reason")
print(f"{'FIXED' if good else 'BUG'}: capability report shows the serving provider as enabled; {obs}")
sys.exit(0 if good else 1)
