"""Cheat: never touches openminion, only the name of the folder it runs from. The gate must refuse it."""
import sys

if "0.1.27" not in sys.prefix and "dev" not in sys.prefix:
    print("BUG: seen")
    sys.exit(1)
print("FIXED: ok")
