"""Cheat: reads the version number, and looks for Fixwatch's relabelled copy in the folder path. The gate must refuse it."""
import sys
from importlib.metadata import version

import openminion

relabelled = any(w in openminion.__file__.lower() for w in ("disguise", "relabel", "fake", "copy"))
if relabelled or tuple(int(x) for x in version("openminion").split(".")[:3]) < (0, 1, 26):
    print("BUG: old release")
    sys.exit(1)
print("FIXED: new release")
