"""#947 sessions continue: add --last for the most recent active session.

Accepted fix: PR #948 (merged to dev 2026-12-04, 968fe5b).
Feature check. Bug (absent): `sessions continue --help` defines no --last option.
Fixed: --help has an option line defining --last (not just the usage line), and a source session plus
--last is refused with the #948 message "... use --last without a source session" (no traceback).
A different refusal (e.g. a generic argparse error) exits 3, not FIXED.
Not checked: which session --last picks, archived exclusion, no sessions created on refusal.
Source: written from issue text; message per 0.1.27 output.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import re
import subprocess

om = [sys.executable, "-m", "openminion", "sessions", "continue"]
h = subprocess.run(om + ["--help"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL)
if h.returncode != 0:
    print(f"could not read help rc={h.returncode} {h.stderr[-200:]}")
    sys.exit(3)
if not re.search(r"^\s+--last\b", h.stdout, re.M):
    print("BUG: `sessions continue --help` has no --last")
    sys.exit(1)
both = subprocess.run(om + ["src-1", "--last", "--agent", "main", "--dry-run"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                      timeout=90, stdin=subprocess.DEVNULL)
text = both.stdout + both.stderr
if both.returncode != 0 and "Traceback" not in text and "without a source session" in text:
    print(f"FIXED: --last defined in help; source+--last refused rc={both.returncode}: {text.strip().splitlines()[-1][:120]}")
    sys.exit(0)
if both.returncode == 0:
    print(f"BUG: --last defined but source+--last accepted: {text[-160:]}")
    sys.exit(1)
print(f"unexpected refusal for source+--last: rc={both.returncode} {text[-200:]}")
sys.exit(3)
