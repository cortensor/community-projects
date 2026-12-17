"""#915 memory: add a manual memctl consolidate command over the existing cycle.

Feature check. Bug (absent): `memctl consolidate --help` fails with "No such command" (any other
non-zero exit is a crash and exits 3).
Fixed: the command exists and its help lists --session-id, --agent-id, --target-scope, --force, --json.
Source: written from issue text. Does not run a consolidation cycle (that needs a model).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import re
import subprocess

code = ("import sys; sys.argv=['memctl','consolidate','--help']; "
        "from openminion.modules.memory.cli import main; sys.exit(main())")
p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                   env={**os.environ, "COLUMNS": "200", "NO_COLOR": "1", "TERM": "dumb"})
out = p.stdout + p.stderr
wanted = ("--session-id", "--agent-id", "--target-scope", "--force", "--json")
if p.returncode != 0 and "No such command" not in out:
    print(f"could not run: `memctl consolidate --help` rc={p.returncode} {out[-200:]!r}")
    sys.exit(3)
if p.returncode != 0:
    tail = re.search(r"No such command[^\n|\u2502]*", out).group(0).strip()  # ASCII only: the rich box breaks a cp1252 console
    print(f"BUG: `memctl consolidate --help` rc={p.returncode} {tail}")
    sys.exit(1)
missing = [w for w in wanted if w not in out]
if missing:
    print(f"BUG: consolidate exists but help lacks {missing}")
    sys.exit(1)
print(f"FIXED: memctl consolidate lists {list(wanted)}")
sys.exit(0)
