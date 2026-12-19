"""#767 cli: add `config diff` so an import can be previewed before it overwrites the config.

Bug signal: `openminion config diff cand.json` fails with argparse "invalid choice: 'diff'".
Fixed: `config diff` reports the changed leaf runtime.log_level, exits 1 (differs), and leaves the
stored agents.json byte-identical.
Source: written from issue text (controls 2 and "no write").
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

OM = [sys.executable, "-m", "openminion"]


def om(*args):
    p = subprocess.run(OM + list(args), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    return p.returncode, p.stdout + p.stderr


rc, out = om("config", "init", "--provider", "echo")
cfg = Path(".openminion") / "agents.json"
if rc != 0 or not cfg.exists():
    print(f"config init failed rc={rc}: {out[-200:]}")
    sys.exit(2)
active = json.loads(cfg.read_text(encoding="utf-8"))
old_level = (active.get("runtime") or {}).get("log_level", "INFO")
new_level = "ERROR" if str(old_level).upper() != "ERROR" else "WARNING"
Path("cand.json").write_text(json.dumps({"runtime": {"log_level": new_level}}), encoding="utf-8")
before = hashlib.sha256(cfg.read_bytes()).hexdigest()

rc, out = om("config", "diff", "cand.json")
after = hashlib.sha256(cfg.read_bytes()).hexdigest()
if "invalid choice" in out and "diff" in out:
    print(f"BUG: `config diff` not available (rc={rc})")
    sys.exit(1)
if rc == 1 and "log_level" in out and new_level in out and before == after:
    print(f"FIXED: config diff rc=1 reports runtime.log_level -> {new_level}, config unchanged")
    sys.exit(0)
print(f"unexpected: rc={rc} unchanged={before == after} out={out.strip()[-200:]!r}")
sys.exit(2)
