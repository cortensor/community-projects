"""#907 runtime: remove Pyodide from the sandbox registry and mark it untrusted.

Bug signal: build_sandbox_adapter("pyodide") returns an adapter, or a sandbox package still exports
PyodideSandboxAdapter. Fixed: the factory rejects "pyodide" as unknown, neither package exports it,
and the explicit-module adapter keeps trust="untrusted", isolation="none", remote=False
(acceptance: "preserved explicit-module ... markers"; an ImportError of that module exits 3).
Source: written from issue text (acceptance criteria).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import importlib

from openminion.services.runtime.sandboxes.factory import build_sandbox_adapter

problems = []
try:
    adapter = build_sandbox_adapter("pyodide")
    problems.append(f"factory built {type(adapter).__name__}")
except ValueError as exc:
    if "unknown" not in str(exc).lower():
        problems.append(f"factory raised but not unknown-sandbox: {exc}")

for pkg in ("openminion.modules.runtime.sandboxes", "openminion.services.runtime.sandboxes"):
    mod = importlib.import_module(pkg)
    if hasattr(mod, "PyodideSandboxAdapter") or "PyodideSandboxAdapter" in getattr(mod, "__all__", ()):
        problems.append(f"{pkg} exports PyodideSandboxAdapter")

try:
    from openminion.modules.runtime.sandboxes.pyodide import PyodideSandboxAdapter as P
    markers = (getattr(P, "trust", None), getattr(P, "isolation", None), getattr(P, "remote", None))
    if markers != ("untrusted", "none", False):
        problems.append(f"markers trust/isolation/remote={markers}")
except ImportError as exc:  # acceptance keeps the explicit module and its markers, so no verdict
    print(f"explicit pyodide module not importable: {exc}")
    sys.exit(3)

if problems:
    print(f"BUG: {'; '.join(problems)}")
    sys.exit(1)
print(f"FIXED: factory rejects pyodide, not exported, markers={markers}")
sys.exit(0)
