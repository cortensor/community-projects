"""#857 session: SQLiteSessionStore(":memory:").close() leaks temporary storage directory on disk.

Accepted fix: PR #871 "clean up owned memory temp root on close and init failure" (merged 2026-11-27).
What is tested: tempfile is pointed at a private dir inside this run's cwd, so only this run's dirs
are seen (parallel runs of other versions cannot leak into the count). Construct the store, close it.
Bug: the openminion-session-store-* dir it created still exists after close(). Fixed: it is removed.
Does not depend on the private _temp_root attribute. The init-failure half of #871 is not tested.
Source: reporter's snippet adapted.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import pathlib
import tempfile

tmp = pathlib.Path(os.getcwd()) / "private-tmp"
tmp.mkdir()
tempfile.tempdir = str(tmp)  # private to this run; set before the store calls mkdtemp

from openminion.modules.session.storage.store import SQLiteSessionStore

pattern = "openminion-session-store-*"
before = set(tmp.glob(pattern))
store = SQLiteSessionStore(":memory:")
created = set(tmp.glob(pattern)) - before
store.close()
if not created:
    print("no openminion-session-store-* temp dir created in the private tmp; cannot judge")
    sys.exit(3)
left = [p for p in created if p.exists()]
if left:
    print(f"BUG: temp dir still exists after close: {left[0].name}")
    sys.exit(1)
print("FIXED: temp dir removed on close")
sys.exit(0)
