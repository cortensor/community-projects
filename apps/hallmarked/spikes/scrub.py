"""Mask secrets in text before it is recorded in spike results.

The logic lives in hallmarked.findings; this keeps the spike import path working.
"""
from hallmarked.findings import scrub  # noqa: F401

if __name__ == "__main__":
    import sys
    sys.stdout.write(scrub(sys.stdin.read()))
