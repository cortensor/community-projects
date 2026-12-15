"""#766 storage: empty storage.path ("") resolves to the data_root directory and fails with sqlite3.OperationalError.

Bug signal: resolve_database_path("") returns the data_root directory itself instead of
<data_root>/state/openminion.db (what resolve_database_path(None) returns).
Fixed: "" resolves to the same path as None.
Source: reporter's snippet adapted (resolution only; whitespace-only values not checked).
"""
import os
import sys
from pathlib import Path

from openminion.modules.storage.runtime.sqlite import resolve_database_path

home = os.getcwd()
env = {"OPENMINION_HOME": home, "OPENMINION_DATA_ROOT": str(Path(home) / ".openminion")}
empty = resolve_database_path("", env=env)
default = resolve_database_path(None, env=env)
if Path(empty) == Path(default):
    print(f"FIXED: '' -> {empty}")
    sys.exit(0)
print(f"BUG: '' -> {empty} (None -> {default})")
sys.exit(1)
