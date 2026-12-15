"""#678 destructive-action approval gate is unwired dead code and hardcodes a vendor model.

What the maintainer accepted as the fix (#690, #723; they declined removing or wiring the gate):
the package documents that it has no in-tree production caller, and its criteria files ship in the
wheel so default_criteria_registry() loads all four git criteria.
Bug signal: the docstring lacks that statement, or the registry fails to load / misses a key.
Source: written from issue text and the merged fix PRs (corrected after reading #690 and #723).
"""
import importlib
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

KEYS = {("git", "reset_hard"), ("git", "branch_force_delete"), ("git", "stash_clear"), ("git", "stash_drop")}

try:
    approval = importlib.import_module("openminion.modules.brain.runtime.approval")
except ImportError as exc:  # maintainer declined removal, so a missing package is a move, not a fix
    print(f"approval package not importable: {exc}")
    sys.exit(3)

problems = []
if "no in-tree production caller" not in (approval.__doc__ or ""):
    problems.append("package docstring does not state it has no production caller")
try:
    from openminion.modules.brain.runtime.approval.registry import default_criteria_registry
except ImportError as exc:  # registry moved: no verdict, not a BUG
    print(f"approval.registry not importable: {exc}")
    sys.exit(3)
try:
    loaded = {tuple(k) for k in default_criteria_registry().keys()}
    missing = KEYS - loaded
    if missing:
        problems.append(f"criteria missing: {sorted(missing)}")
except (FileNotFoundError, OSError, KeyError) as exc:  # wheels that did not package criteria/*.md
    problems.append(f"default_criteria_registry() raised {type(exc).__name__}: {exc}")

if problems:
    print("BUG: " + "; ".join(problems))
    sys.exit(1)
print("FIXED: documented as having no production caller; all 4 git criteria load from the wheel")
sys.exit(0)
