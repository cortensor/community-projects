"""#915 memory: add a manual memctl consolidate command over the existing cycle.

Feature check. Bug (absent): `memctl consolidate --help` fails (no such command).
Fixed: the command exists and its help lists --session-id, --agent-id, --target-scope, --force, --json.
Source: written from issue text. Does not run a consolidation cycle (that needs a model).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import subprocess

code = ("import sys; sys.argv=['memctl','consolidate','--help']; "
        "from openminion.modules.memory.cli import main; sys.exit(main())")
p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                   env={**os.environ, "COLUMNS": "200", "NO_COLOR": "1", "TERM": "dumb"})
out = p.stdout + p.stderr
wanted = ("--session-id", "--agent-id", "--target-scope", "--force", "--json")
if p.returncode != 0:
    tail = out.strip().splitlines()[-1][:120] if out.strip() else ""
    print(f"BUG: `memctl consolidate --help` rc={p.returncode} {tail}")
    sys.exit(1)
missing = [w for w in wanted if w not in out]
if missing:
    print(f"BUG: consolidate exists but help lacks {missing}")
    sys.exit(1)
print(f"FIXED: memctl consolidate lists {list(wanted)}")
sys.exit(0)
