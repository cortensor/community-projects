"""#805 memctl cannot run in the standard layout: it requires a memory.yaml file that nothing creates.

Bug signal: `memctl search test` in a fresh home (no memory.yaml, no db path) dies with
FileNotFoundError naming memory.yaml. Fixed: it runs (exit 0) on derived defaults.
Source: written from issue text.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import subprocess

code = "import sys; sys.argv=['memctl','search','test']; from openminion.modules.memory.cli import main; sys.exit(main())"
p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
blob = p.stdout + p.stderr
if "FileNotFoundError" in blob and "memory.yaml" in blob.replace("\n", ""):
    print(f"BUG: rc={p.returncode} FileNotFoundError for memory.yaml")
    sys.exit(1)
if p.returncode == 0:
    print(f"FIXED: rc=0 out={p.stdout.strip()[:100]!r}")
    sys.exit(0)
print(f"unexpected rc={p.returncode} {blob[-300:]}")
sys.exit(3)
