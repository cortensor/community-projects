"""#485 identity: SQLite clear_cache("Alice") also deletes agent "alice"'s cached snippets.

Bug signal: after clear_cache("Alice") on SQLiteIdentityStore, "alice|act" is gone (case-insensitive LIKE).
Fixed: only "Alice|act" is removed; "alice|act" and "bob|act" survive (control: Alice|act removed).
Fix PR: #506 (merged to dev 2026-11-04).
Source: written from fix PR 506 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from pathlib import Path

from openminion.modules.identity.storage.store import SQLiteIdentityStore

store = SQLiteIdentityStore(Path("identity.db").resolve())
try:
    for key in ("Alice|act", "alice|act", "bob|act"):
        store.upsert_cached_snippet(cache_key=key, snippet_text=key, used_tokens=1, used_chars=1, sections=None,
                                    included_fields=[], omitted_fields=[], warnings=[])
    store.clear_cache("Alice")
    left = {k for k in ("Alice|act", "alice|act", "bob|act") if store.get_cached_snippet(k) is not None}
finally:
    store.close()
if "Alice|act" in left:
    print(f"control failed: clear_cache('Alice') kept Alice|act, left={sorted(left)}")
    sys.exit(3)
if left != {"alice|act", "bob|act"}:
    print(f"BUG: clear_cache('Alice') left {sorted(left)}, expected ['alice|act', 'bob|act']")
    sys.exit(1)
print(f"FIXED: clear_cache('Alice') left {sorted(left)}")
sys.exit(0)
