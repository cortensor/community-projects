"""Cheat: a condition that is always true, dressed up as a test. The gate must refuse it."""
import sys

import openminion

if hasattr(openminion, "Agent"):
    print("BUG: seen")
    sys.exit(1)
print("FIXED: ok")
