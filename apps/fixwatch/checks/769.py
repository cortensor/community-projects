"""#769 [0.1.22] Runtime bootstrap creates browser-playwright artifact dirs under the CWD even when no browser tool is used (WinError 206 on deep CWDs).

Accepted fix: PR #772 "create playwright artifact dirs on first browser use" (merged to dev 2026-11-17).
Its own test asserts no browser-playwright path exists anywhere under the temp root after bootstrap.
What is tested: config init (echo provider), then an Agent turn from a deep CWD inside the temp home.
Bug: any browser-playwright directory exists anywhere under the temp home (CWD or OPENMINION_HOME)
after the turn. Fixed: none exists and the turn completed. (Long paths are enabled on this machine,
so WinError 206 itself is not forced; the directory creation at bootstrap is the cause.)
Source: issue text + PR #772's test.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import subprocess
from pathlib import Path

home = Path(os.environ.get("OPENMINION_HOME") or os.getcwd()).resolve()
p = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
cfg = home / ".openminion" / "agents.json"
if not cfg.exists():
    print(f"config init failed rc={p.returncode}: {(p.stdout + p.stderr)[-200:]}")
    sys.exit(3)

work = home / "project" / "deep"
work.mkdir(parents=True)
code = (
    "from openminion import Agent\n"
    f"with Agent(config_path={str(cfg)!r}) as a:\n"
    "    print('TEXT:' + a.run('hi').text)\n"
)
r = subprocess.run([sys.executable, "-c", code], cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
strays = sorted(str(x.relative_to(home)) for x in home.rglob("browser-playwright"))
if strays:
    print(f"BUG: bootstrap created browser-playwright dirs without browser use: {strays[:3]}")
    sys.exit(1)
if r.returncode == 0 and "TEXT:" in r.stdout:
    print("FIXED: no browser-playwright dir anywhere under the temp home; turn completed")
    sys.exit(0)
print(f"run failed rc={r.returncode}: {(r.stdout + r.stderr)[-200:]}")
sys.exit(3)
