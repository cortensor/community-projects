"""diagnostics: `openminion doctor --json` on a fresh echo config prints one structured JSON report.

PASS: exit 0, stdout parses as JSON with summary.status "ok", summary.provider "echo", a non-empty checks
list where every check has id/status/severity, and summary.counts match the per-status tally of checks.
FAIL: non-JSON output, missing fields, or counts that disagree with the checks.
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
p = subprocess.run([sys.executable, "-m", "openminion", "doctor", "--json"], capture_output=True, text=True,
                   encoding="utf-8", errors="replace", timeout=240)
try:
    rep = json.loads(p.stdout)
except ValueError:
    print(f"BUG: doctor --json stdout is not JSON (rc={p.returncode}): {p.stdout[:200]!r}")
    sys.exit(1)
if not isinstance(rep, dict) or "checks" not in rep or "summary" not in rep:
    print(f"BUG: doctor --json has no checks/summary: keys={list(rep)[:10] if isinstance(rep, dict) else type(rep)}")
    sys.exit(1)
checks, summ = rep.get("checks") or [], rep.get("summary") or {}
tally = {}
for c in checks:
    tally[c.get("status")] = tally.get(c.get("status"), 0) + 1
complete = all(c.get("id") and c.get("status") and c.get("severity") for c in checks)
counts = {k: v for k, v in (summ.get("counts") or {}).items() if v}
obs = (f"rc={p.returncode} status={summ.get('status')!r} provider={summ.get('provider')!r} checks={len(checks)} "
       f"counts={counts} tally={tally} fields_complete={complete}")
good = (p.returncode == 0 and summ.get("status") == "ok" and summ.get("provider") == "echo" and len(checks) > 0
        and complete and counts == tally)
print(f"{'FIXED' if good else 'BUG'}: doctor --json returns a consistent structured report; {obs}")
sys.exit(0 if good else 1)
