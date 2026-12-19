import sys
import tempfile
from pathlib import Path
from openminion.modules.storage.runtime.context import build_runtime_storage
from openminion.modules.storage.runtime.sqlite import resolve_database_path

with tempfile.TemporaryDirectory() as tmp:
    data_root = Path(tmp) / ".openminion"
    env = {"OPENMINION_HOME": tmp, "OPENMINION_DATA_ROOT": str(data_root)}

    resolved = resolve_database_path("", env=env)
    expected_path = data_root / "state" / "openminion.db"
    print(f"resolved: {resolved}")
    print(f"expected: {expected_path}")

    if resolved == expected_path:
        print(f"FIXED: resolve_database_path("") returned fallback path {resolved}")
        try:
            build_runtime_storage("", env=env)
            print("FIXED: build_runtime_storage() succeeded without sqlite3 errors")
            sys.exit(0)
        except Exception as e:
            if "sqlite3.OperationalError" in str(e):
                print(f"BUG: build_runtime_storage() raised sqlite3.OperationalError {e}")
                sys.exit(1)
            else:
                print(f"BUG: build_runtime_storage() raised unexpected Exception {e}")
                sys.exit(1)
    else:
        print(f"BUG: resolve_database_path("") returned incorrect path {resolved} instead of {expected_path}")
        sys.exit(1)
