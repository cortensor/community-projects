"""#450 storage: `python -m openminion.modules.storage` exits 0 when storagectl's main() returns 2.

Bug signal: `python -m openminion.modules.storage pool-stats` (no Postgres URL) prints "ok": false but exits 0.
Fixed: it exits 2, the same status main(["pool-stats"]) returns (control: the .cli module exits 2).
Fix PR: #451 (merged to dev 2026-10-28).
Source: written from fix PR 451 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import json
import subprocess

env = {k: v for k, v in os.environ.items() if k != "OPENMINION_STORAGE_POSTGRES_URL"}


def run(mod):
    p = subprocess.run([sys.executable, "-m", mod, "pool-stats"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
    try:
        ok = json.loads(p.stdout).get("ok")
    except ValueError:
        ok = f"unparsed: {p.stdout[-120:]!r} {p.stderr[-200:]!r}"
    return p.returncode, ok


ctl_rc, ctl_ok = run("openminion.modules.storage.cli")
if ctl_rc != 2 or ctl_ok is not False:
    print(f"control failed: storage.cli pool-stats rc={ctl_rc} ok={ctl_ok}")
    sys.exit(3)
rc, ok = run("openminion.modules.storage")
if rc != 2:
    print(f"BUG: python -m openminion.modules.storage pool-stats printed ok={ok} but exited {rc} (storage.cli exits 2)")
    sys.exit(1)
print(f"FIXED: package entry point exits {rc} like storage.cli")
sys.exit(0)
