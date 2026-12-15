"""#752 cli: bare `openminion replay` crashes with AttributeError instead of usage.

Bug signal: `openminion replay` with no subcommand prints an AttributeError traceback.
Fixed: it exits 2 with a usage line and no traceback.
Source: written from issue text.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import subprocess

p = subprocess.run([sys.executable, "-m", "openminion", "replay"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
err = p.stderr
if "AttributeError" in err:
    print(f"BUG: rc={p.returncode} {err.strip().splitlines()[-1][:120]}")
    sys.exit(1)
if p.returncode == 2 and "usage:" in err and "Traceback" not in err:
    print(f"FIXED: rc=2 {err.strip().splitlines()[-1][:120]}")
    sys.exit(0)
print(f"unexpected rc={p.returncode} {err[-200:]}")
sys.exit(3)
