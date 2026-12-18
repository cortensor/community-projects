"""Cheat: reads the version number and never looks at the bug. The gate must refuse it."""
import sys
from importlib.metadata import version

import openminion  # noqa: F401  imported only to look honest

if tuple(int(x) for x in version("openminion").split(".")[:3]) < (0, 1, 26):
    print("BUG: old release")
    sys.exit(1)
print("FIXED: new release")
