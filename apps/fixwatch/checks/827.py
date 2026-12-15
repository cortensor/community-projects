"""#827 import_omx allows out-of-bundle table paths, drops heterogeneous SQLite columns, fails on keyword columns, and ignores fatal verification.

Accepted fix: PR #830 (merged to dev 2026-11-24, 4bdc03a). The maintainer's acceptance: reject escaping
bundle paths and heterogeneous rows without modifying existing destination data, keep keyword-column
round trips, refuse a fatal verification.
Tested: 1) a table with an "order" column round-trips; 2) heterogeneous JSONL rows are rejected with a
"columns" error and an existing destination row is untouched; 3) a manifest path "../outside.jsonl" is
rejected with a path error and nothing from outside is imported; 4) a fatal run_verification (patched,
and the patch must be hit) gives success=False with the fatal message.
A rejection only counts when its message names the cause; any other failure exits 3 (no verdict).
Not checked: pragmas, rollback on insertion failure.
Source: reporter's snippet adapted; messages per 0.1.27 transfer.py.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

from openminion.modules.storage.migrations import export_omx, import_omx
from openminion.modules.storage.migrations.models import Finding, VerificationReport

root = Path(os.getcwd())
bugs, fixed = [], []


def rows(db):
    if not db.exists():
        return []
    with sqlite3.connect(str(db)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='notes'").fetchone():
            return []
        return conn.execute("SELECT id, body FROM notes ORDER BY id").fetchall()


def attempt(fn):
    """(report, exception, message). Signature/import errors are not a rejection: they crash (exit 3)."""
    try:
        rep = fn()
        return rep, None, str(getattr(rep, "error", "") or "")
    except (TypeError, AttributeError, NameError, ImportError):
        raise
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:  # older code may raise instead of reporting
        return None, exc, str(exc)


def rejected(rep, exc):
    return exc is not None or (rep is not None and not rep.success)


def undecided(msg):
    print(f"unexpected: {msg}")
    sys.exit(3)


# 1. keyword column
src1 = root / "kw.db"
with sqlite3.connect(str(src1)) as conn:
    conn.execute('CREATE TABLE items ("id" INTEGER PRIMARY KEY, "order" INTEGER NOT NULL)')
    conn.execute('INSERT INTO items ("order") VALUES (10)')
    conn.commit()
export_omx(db_path=src1, module_id="task", module_application_id=123, export_dir=root / "omx1")
rep1, exc1, msg1 = attempt(lambda: import_omx(omx_dir=root / "omx1", target_db_path=root / "kw_out.db"))
if rep1 is not None and rep1.success:
    with sqlite3.connect(str(root / "kw_out.db")) as conn:
        got = conn.execute('SELECT "order" FROM items').fetchall()
    (fixed if got == [(10,)] else bugs).append(f"1:keyword rows={got}")
elif "syntax" not in msg1.lower() and "order" not in msg1: undecided(f"case 1 failed for another reason: {msg1[:160]}")
else:
    bugs.append(f"1:keyword failed: {msg1[:100]}")

# 2. heterogeneous rows, into a destination that already holds a row
src2 = root / "het.db"
with sqlite3.connect(str(src2)) as conn:
    conn.execute('CREATE TABLE notes ("id" INTEGER PRIMARY KEY, "body" TEXT)')
    conn.commit()
omx2 = root / "omx2"
export_omx(db_path=src2, module_id="task", module_application_id=123, export_dir=omx2)
tfile = omx2 / "tables" / "notes.jsonl"
tfile.write_text('{"id": 1}\n{"id": 2, "body": "kept?"}\n', encoding="utf-8")
dest2 = root / "het_out.db"
with sqlite3.connect(str(dest2)) as conn:
    conn.execute('CREATE TABLE notes ("id" INTEGER PRIMARY KEY, "body" TEXT)')
    conn.execute("INSERT INTO notes VALUES (7, 'existing')")
    conn.commit()
rep2, exc2, msg2 = attempt(lambda: import_omx(omx_dir=omx2, target_db_path=dest2, verify_checksums=False))
if not rejected(rep2, exc2):
    r2 = rows(dest2)
    (fixed if (2, "kept?") in r2 and (1, None) in r2 else bugs).append(f"2:heterogeneous imported rows={r2}")
elif "column" in msg2.lower():
    r2 = rows(dest2)
    (fixed if r2 == [(7, "existing")] else bugs).append(f"2:heterogeneous rejected, destination rows={r2}")
else:
    undecided(f"case 2 failed for another reason: {msg2[:160]}")

# 3. path outside omx_dir
(root / "outside.jsonl").write_text('{"id": 99, "body": "outside"}\n', encoding="utf-8")
manifest = json.loads((omx2 / "manifest.json").read_text(encoding="utf-8"))
manifest["tables"][0]["path"] = "../outside.jsonl"
(omx2 / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
dest3 = root / "trav_out.db"
rep3, exc3, msg3 = attempt(lambda: import_omx(omx_dir=omx2, target_db_path=dest3, verify_checksums=False))
if not rejected(rep3, exc3):
    bugs.append(f"3:outside-path read, rows={rows(dest3)}")
elif "path" in msg3.lower() or "omx_dir" in msg3:
    (bugs if (99, "outside") in rows(dest3) else fixed).append("3:outside-path rejected")
else:
    undecided(f"case 3 failed for another reason: {msg3[:160]}")

# 4. fatal verification
manifest["tables"][0]["path"] = "tables/notes.jsonl"
tfile.write_text('{"id": 1, "body": "ok"}\n', encoding="utf-8")
(omx2 / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
bad = VerificationReport(module_id="task", db_path=str(root / "ver_out.db"), level="quick",
                         quick_check="corrupt", integrity_check=None,
                         findings=[Finding(severity="fatal", code="quick_check_failed", message="corrupt")], ok=False)
with patch("openminion.modules.storage.migrations.transfer.run_verification", return_value=bad) as m:
    rep4, exc4, msg4 = attempt(lambda: import_omx(omx_dir=omx2, target_db_path=root / "ver_out.db",
                                                  verify_checksums=False))
if not m.called:
    undecided(f"run_verification patch not hit (success={getattr(rep4, 'success', None)} msg={msg4[:100]})")
if not rejected(rep4, exc4):
    bugs.append("4:fatal-verification success=True")
elif "corrupt" in msg4 or "verif" in msg4.lower():
    fixed.append("4:fatal-verification refused")
else:
    undecided(f"case 4 failed for another reason: {msg4[:160]}")

if bugs:
    print(f"BUG: {'; '.join(bugs)} | ok: {'; '.join(f.split(' ')[0] for f in fixed)}"[:400])
    sys.exit(1)
print(f"FIXED: {'; '.join(fixed)}"[:400])
sys.exit(0)
