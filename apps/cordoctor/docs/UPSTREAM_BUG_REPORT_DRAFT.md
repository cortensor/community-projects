# Upstream Bug Report & Fix PR Status (`OpenMinion/openminion`)

- **Filed & Maintainer-Confirmed Upstream Issue:** [`OpenMinion/openminion#766`](https://github.com/openminion/openminion/issues/766) (labeled `bug`, `area:config` — confirmed in scope by `@wireindevice`)
- **Submitted Upstream Fix PR (`dev`):** [`OpenMinion/openminion#771`](https://github.com/openminion/openminion/pull/771) (`fix(storage): treat literal empty storage.path like omitted path (Refs #766)`, commit `0d0711fc`, validated with `make lint`, `make test-critical` 559 passed, and 40 storage/bootstrap regression tests in `tests/modules/storage/test_sqlite.py`)
- **PR Submission Protocol (Hackathon #5 Bonus Rule — Completed):**
  1. Upstream issue `#766` opened with minimal reproduction, expected vs actual behavior, and root cause.
  2. Maintainer (`@wireindevice`) independently reproduced `#766` on `dev` (`c54cea30`) and confirmed the bounded `resolve_database_path` fix + config-to-storage bootstrap regression controls are in scope while preserving whitespace filenames (`"   "`).
  3. Pull Request [`#771`](https://github.com/openminion/openminion/pull/771) submitted against `dev` (`Refs #766`) and linked on Issue `#766`.

---

## Issue Title
`storage: empty storage.path ("") in agents.json resolves to data_root directory and crashes RecordStoreSQLite with OperationalError`

## Issue Body

### Environment
- `openminion` version: `0.1.22` (also reproduced on `main` commit `1e058f16`)
- Python: `3.12.3`
- OS: Linux (`x86_64`)

### Description
In `agents.json`, optional path fields across OpenMinion (`runtime.memory_root_path`, `runtime.telemetry_db_path`, `runtime.session_archive_root_path`, `identity.root`, `identity.db_path`, `runtime.daemon_log_file`) use `""` (empty string) to mean *"fall back to the default path under `OPENMINION_DATA_ROOT`"*.

Because `openminion setup` writes an absolute host-specific path into `storage.path` (e.g., `/Users/alice/.openminion/state/openminion.db` or `/tmp/.../openminion.db`), developers sharing a project-scoped `agents.json` in Git naturally clear `"storage": {"path": ""}` expecting `APIRuntime.from_config_path()` to fall back to `<data_root>/state/openminion.db`.

Instead, `resolve_database_path("")` treats `""` as `Path(".")`, joins `resolved_data_root / Path(".")`, and returns the **`resolved_data_root` directory itself**, causing `RecordStoreSQLite` to call `sqlite3.connect("<data_root>")` and crash with `sqlite3.OperationalError: unable to open database file`.

### Minimal Reproduction
```python
import tempfile
from pathlib import Path
from openminion.modules.storage.runtime.context import build_runtime_storage
from openminion.modules.storage.runtime.sqlite import resolve_database_path

with tempfile.TemporaryDirectory() as tmp:
    data_root = Path(tmp) / ".openminion"
    env = {"OPENMINION_HOME": tmp, "OPENMINION_DATA_ROOT": str(data_root)}

    # 1. Path resolution returns the directory instead of state/openminion.db:
    resolved = resolve_database_path("", env=env)
    print("Resolved path:", resolved)
    # Actual:   PosixPath('<tmp>/.openminion')
    # Expected: PosixPath('<tmp>/.openminion/state/openminion.db')

    # 2. Bootstrapping storage crashes SQLite:
    build_runtime_storage("", env=env)
    # Raises: sqlite3.OperationalError: unable to open database file
```

### Expected Behavior
`resolve_database_path("")` (and whitespace-only strings) should fall back to `resolved_data_root / DEFAULT_DATABASE_PATH` (`<data_root>/state/openminion.db`), matching `resolve_database_path(None)` and all other `""` default-path fields in `OpenMinionConfig`.

### Actual Behavior
`APIRuntime.from_config_path()` fails during bootstrap with:
```text
File ".../openminion/modules/storage/record_store.py", line 324, in __init__
    self._conn = sqlite3.connect(...)
sqlite3.OperationalError: unable to open database file
```

### Proposed Minimal Fix (`src/openminion/modules/storage/runtime/sqlite.py`)
```diff
--- a/src/openminion/modules/storage/runtime/sqlite.py
+++ b/src/openminion/modules/storage/runtime/sqlite.py
@@ -42,7 +42,7 @@ def resolve_database_path(
         env=resolved_env,
     )
 
-    if database_path is None:
+    if database_path is None or database_path == "":
         candidate = resolved_data_root / DEFAULT_DATABASE_PATH
     else:
         candidate = Path(database_path).expanduser()
```
