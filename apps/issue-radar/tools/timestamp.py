"""Prefix every stdin line with the seconds elapsed since start (demo capture)."""
import sys
import time

t = time.time()
for line in iter(sys.stdin.readline, ""):
    sys.stdout.write("%7.1f| %s" % (time.time() - t, line))
    sys.stdout.flush()
