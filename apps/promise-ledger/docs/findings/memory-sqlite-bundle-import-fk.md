# Finding: SQLite Memory Bundle Import Crashes with Foreign Key Error on Superseded Records

- **Package / Version:** `openminion==0.1.27` (PyPI) and `dev` HEAD `9240d6d7673e79846eb6714c0e7451fc4306984f`
- **Environment:** Windows 10 Pro (10.0.19045), Python 3.14.7, SQLite (bundled)
- **Severity:** High (breaks cross-runtime memory handover whenever any record has been superseded)
- **Upstream Issue:** https://github.com/openminion/openminion/issues/1208
- **Duplicate Check:** Searched `openminion/openminion` issues for `FOREIGN KEY`, `import_bundle_snapshot`, and `supersede_by_contradiction`. Issue `#1138` tested `InMemoryMemoryStore` and did not encounter SQLite foreign key enforcement.
- **Proposed Fix Patch:** [`patches/0001-memory-import-two-pass-supersession-links.patch`](./patches/0001-memory-import-two-pass-supersession-links.patch)

## Summary

Exporting a SQLite memory bundle that contains a pair of records linked by `supersede_by_contradiction(old_id, new_id)` and importing it into a fresh SQLite runtime crashes with `sqlite3.IntegrityError: FOREIGN KEY constraint failed` in `MemoryMerger._import_direct_mode` (`merger.py:393` -> `SQLiteMemoryStore.put` at `store.py:212`).

## Root Cause

`PRAGMA foreign_key_list(memory_records)` shows two self-referential foreign keys on `memory_records`:
- `superseded_by_id -> memory_records(id)`
- `supersedes_id -> memory_records(id)`

`supersede_by_contradiction(id1, id2)` creates a mutual cycle:
- `id1.superseded_by_id = id2`
- `id2.supersedes_id = id1`

During `MemoryMerger._import_direct_mode`, records are inserted one by one via `self._service._store.put(record)` with `PRAGMA foreign_keys = ON`. Regardless of insertion order, inserting the first record in the pair fails because its counterpart does not yet exist in `memory_records`.

## Control vs Reproduction

- **Control (1 plain record, no supersede):** `export_bundle_snapshot` -> `import_bundle_snapshot(conflict_mode="skip", id_mode="preserve")` succeeds (`imported_records=1`).
- **Superseded pair (`id_mode="preserve"`):** crashes with `sqlite3.IntegrityError: FOREIGN KEY constraint failed`.
- **Superseded pair (`id_mode="regenerate"`):** also crashes with `sqlite3.IntegrityError: FOREIGN KEY constraint failed`.

## Minimal Reproduction

```python
from pathlib import Path
import tempfile
from openminion.modules.memory.portability.models import (
    MemoryBundleExportOptions,
    MemoryBundleImportOptions,
)
from openminion.modules.memory.service import MemoryService
from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore

with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp)
    s1 = SQLiteMemoryStore(p / "src.db")
    svc1 = MemoryService(s1)
    r1 = svc1.write_record(scope="session:sup", record_type="fact", key="k1", title="V1", content="Dec 12")
    r2 = svc1.write_record(scope="session:sup", record_type="fact", key="k2", title="V2", content="Dec 19")
    svc1.supersede_by_contradiction(r1, r2, reason="moved")
    snap = svc1.export_bundle_snapshot(MemoryBundleExportOptions(scopes=["session:sup"]))
    s1.close()

    s2 = SQLiteMemoryStore(p / "dst.db")
    svc2 = MemoryService(s2)
    try:
        svc2.import_bundle_snapshot(
            snap,
            MemoryBundleImportOptions(conflict_mode="skip", id_mode="preserve"),
        )
    finally:
        s2.close()
```

## Expected vs Actual

- **Expected:** Both records and their `supersedes_id` / `superseded_by_id` links are imported into the target SQLite store (and remapped via `record_id_map` when `id_mode="regenerate"`).
- **Actual:** `sqlite3.IntegrityError: FOREIGN KEY constraint failed` at `merger.py:393`.

## Proposed Fix

Use a two-pass insert in `MemoryMerger._import_direct_mode`:
1. Insert records with `supersedes_id=None` and `superseded_by_id=None`, recording any deferred links.
2. After all records are inserted and `record_id_map` is complete, restore and remap `supersedes_id` and `superseded_by_id` for each deferred record.

## Regression Test in This Repo

`tests/test_memory_mirror.py::test_upstream_sqlite_bundle_import_with_superseded_records_succeeds` (`xfail(strict=True)`).
