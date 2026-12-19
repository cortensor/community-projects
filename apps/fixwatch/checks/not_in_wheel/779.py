"""#779 self_improvement: max_applied_notes and min_token_overlap are accepted, persisted and never enforced.

Bug signal: a field is still on SelfImprovementConfig but no module outside base/config reads it.
Fixed: each field is either removed from the dataclass or consumed somewhere outside base/config.
Source: written from issue text. Static scan of the installed package (the consumer is a ranking
slice that needs a full context pack to exercise), so confidence is medium.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import dataclasses
from pathlib import Path

import openminion
from openminion.base.config.runtime import SelfImprovementConfig

root = Path(openminion.__file__).parent
fields = {f.name for f in dataclasses.fields(SelfImprovementConfig)}
sources = [p for p in root.rglob("*.py") if p.relative_to(root).parts[:2] != ("base", "config")]
text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sources)

dead = [name for name in ("max_applied_notes", "min_token_overlap") if name in fields and name not in text]
if dead:
    print(f"BUG: declared on SelfImprovementConfig but never read outside base/config: {dead}")
    sys.exit(1)
state = {n: ("removed" if n not in fields else "consumed") for n in ("max_applied_notes", "min_token_overlap")}
print(f"FIXED: {state}")
sys.exit(0)
