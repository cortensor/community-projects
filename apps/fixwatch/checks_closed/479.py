"""#479 memory: normalize_relevance inverts raw bm25 scores (stronger match scores lower).

Bug signal: normalize_relevance(-8.0) <= normalize_relevance(-0.5).
Fixed: the more negative (stronger) bm25 score maps to the higher relevance; [0,1] values pass through.
Fix PR: #503 (merged to dev 2026-11-02).
Source: written from fix PR 503 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion.modules.memory.runtime.scorer import normalize_relevance

strong, weak = normalize_relevance(-8.0), normalize_relevance(-0.5)
passthru = [normalize_relevance(v) for v in (0.0, 0.5, 1.0)]
if passthru != [0.0, 0.5, 1.0]:
    print(f"control failed: unit-interval values changed {passthru}")
    sys.exit(3)
if not strong > weak:
    print(f"BUG: normalize_relevance(-8.0)={strong:.4f} <= normalize_relevance(-0.5)={weak:.4f}")
    sys.exit(1)
print(f"FIXED: normalize_relevance(-8.0)={strong:.4f} > normalize_relevance(-0.5)={weak:.4f}")
sys.exit(0)
