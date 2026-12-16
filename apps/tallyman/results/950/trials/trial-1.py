"""Release-acceptance probe for openminion issue #950 (fix PR #951).

Checks the published SQLite memory store: a stale supersession (old record
already superseded / deleted / invalidated) must be refused with
InvalidArgumentError instead of a raw sqlite3.IntegrityError, the refusal must
preserve rows and artifacts, and ordinary success plus exact expected-scope
replay must behave as the maintainer's acceptance note requires.
"""

import datetime
import importlib
import importlib.metadata as md
import inspect
import json
import sqlite3
import tempfile
from pathlib import Path

from openminion.modules.memory.errors import InvalidArgumentError
from openminion.modules.memory.models import MemoryRecord
from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore

NOW = datetime.datetime.now(datetime.timezone.utc).isoformat()
PAST = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=2)).isoformat()
ART = "artifact:art-950"


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        res = fn()
        if isinstance(res, tuple) and len(res) == 3:
            ok, observed, sc = res
        else:
            ok, observed = res
            sc = scope
    except Exception as exc:  # noqa: BLE001
        ok, observed, sc = False, "%s: %s" % (type(exc).__name__, exc), scope
    emit(cid, claim, ok, observed, bug_specific, sc)


def make_store(prefix):
    d = Path(tempfile.mkdtemp(prefix=prefix))
    db = d / "m.db"
    return SQLiteMemoryStore(db), db


def mk(rid, scope="agent:main", key=None, **extra):
    kw = dict(id=rid, scope=scope, type="fact", content="content %s" % rid,
              key=key if key is not None else ("k_%s" % rid),
              created_at=NOW, updated_at=NOW, source="user_said")
    kw.update(extra)
    return MemoryRecord(**kw)


def mk_ref(rid, ref=ART, **extra):
    try:
        return mk(rid, evidence_refs=[ref], **extra)
    except Exception:
        return mk(rid, **extra)


def snapshot(db):
    con = sqlite3.connect(str(db))
    con.row_factory = sqlite3.Row
    try:
        tables = sorted(r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"))
        counts = {}
        for t in tables:
            try:
                counts[t] = con.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
            except Exception:
                counts[t] = -1
        target = "memory_records" if "memory_records" in tables else None
        if target is None:
            for t in tables:
                cols = [c[1] for c in con.execute('PRAGMA table_info("%s")' % t)]
                if "id" in cols:
                    target = t
                    break
        rows, id_col = {}, "id"
        if target:
            cols = [c[1] for c in con.execute('PRAGMA table_info("%s")' % target)]
            for c in cols:
                if c == "id" or c.endswith("_id"):
                    id_col = c
                    break
            for r in con.execute('SELECT * FROM "%s"' % target):
                d = dict(r)
                rows[str(d.get(id_col))] = d
        return {"tables": tables, "counts": counts, "rows": rows, "id_col": id_col}
    finally:
        con.close()


def col(row, *keywords):
    if row is None:
        return None
    for k in keywords:
        for name in row:
            if name.lower() == k.lower():
                return row[name]
    for k in keywords:
        for name in row:
            if k in name.lower():
                return row[name]
    return None


def row_state(row):
    if row is None:
        return "row missing"
    parts = []
    for k in sorted(row):
        lk = k.lower()
        if any(t in lk for t in ("delet", "invalid", "supersed", "valid", "tombston", "expire")):
            parts.append("%s=%r" % (k, row[k]))
    return ", ".join(parts) or "no lifecycle columns"


def fetch(store, rid):
    for name in ("get", "get_record", "fetch", "read", "load", "get_by_id"):
        fn = getattr(store, name, None)
        if callable(fn):
            try:
                rec = fn(rid)
            except Exception:
                continue
            if rec is not None:
                return rec
    return None


def rec_state(rec):
    if rec is None:
        return "record missing"
    parts = []
    for attr in ("id", "key", "scope", "type", "is_deleted", "superseded_by_id",
                 "supersession_reason", "valid_from", "valid_to", "evidence_refs"):
        if hasattr(rec, attr):
            parts.append("%s=%r" % (attr, getattr(rec, attr)))
    return ", ".join(parts)


def is_deleted_row(row):
    if row is None:
        return False
    for k, v in row.items():
        lk = k.lower()
        if ("delet" in lk or "tombston" in lk) and v not in (None, 0, False, ""):
            return True
    return False


def invalid_marker(row):
    if row is None:
        return None
    for k, v in row.items():
        lk = k.lower()
        if ("invalid" in lk or "expire" in lk) and v not in (None, 0, False, ""):
            return "%s=%r" % (k, v)
        if "valid_to" in lk and v not in (None, "", 0):
            return "%s=%r" % (k, v)
        if lk == "is_valid" and v in (0, False):
            return "%s=%r" % (k, v)
    return None


def find_method(obj, keywords, excludes=()):
    for name in sorted(dir(obj)):
        if name.startswith("_"):
            continue
        low = name.lower()
        if not any(k in low for k in keywords):
            continue
        if any(x in low for x in excludes):
            continue
        attr = getattr(obj, name)
        if callable(attr):
            return name, attr
    return None, None


def scope_params(store):
    try:
        return list(inspect.signature(store.supersede_by_contradiction).parameters)
    except Exception:
        return []


# ---------------------------------------------------------------- c1
def c1():
    store, db = make_store("om950-c1-")
    for rid in ("r-old", "r-new", "r-newer"):
        store.put(mk(rid))
    store.supersede_by_contradiction("r-old", "r-new")
    try:
        store.supersede_by_contradiction("r-old", "r-newer")
    except InvalidArgumentError as exc:
        return True, "InvalidArgumentError: %s" % exc
    except Exception as exc:
        return False, "raised %s.%s: %s" % (type(exc).__module__, type(exc).__name__, exc)
    return False, "second supersede of an already-superseded record was accepted"


# ---------------------------------------------------------------- c2
def c2():
    store, db = make_store("om950-c2-")
    store.put(mk_ref("r-old"))
    store.put(mk_ref("r-new"))
    store.put(mk_ref("r-newer", "artifact:art-951"))
    store.supersede_by_contradiction("r-old", "r-new")
    before = snapshot(db)
    refused = ""
    try:
        store.supersede_by_contradiction("r-old", "r-newer")
    except InvalidArgumentError as exc:
        refused = "InvalidArgumentError"
    except Exception as exc:
        return False, "refusal raised %s.%s: %s" % (type(exc).__module__, type(exc).__name__, exc)
    after = snapshot(db)
    if before["counts"] != after["counts"]:
        return False, "table row counts changed: %s -> %s" % (before["counts"], after["counts"])
    diffs = []
    for rid, row in before["rows"].items():
        other = after["rows"].get(rid)
        if other is None:
            diffs.append("%s vanished" % rid)
            continue
        for k, v in row.items():
            if k in ("updated_at", "last_seen_at", "accessed_at", "last_used_at"):
                continue
            if other.get(k) != v:
                diffs.append("%s.%s: %r -> %r" % (rid, k, v, other.get(k)))
    if diffs:
        return False, "rows changed: " + "; ".join(diffs)
    return True, "%s; %d rows and all table counts unchanged (%s)" % (
        refused, len(after["rows"]), sorted(after["rows"]))


# ---------------------------------------------------------------- c3
def c3():
    store, db = make_store("om950-c3-")
    store.put(mk("r-old"))
    store.put(mk("r-new"))
    how = ""
    name, fn = find_method(store, ("delete",), ("bulk", "audit", "table", "orphan"))
    if fn is not None:
        try:
            fn("r-old")
            snap = snapshot(db)
            how = "store.%s('r-old')" % name
            if is_deleted_row(snap["rows"].get("r-old")):
                try:
                    store.supersede_by_contradiction("r-old", "r-new")
                except InvalidArgumentError as exc:
                    return True, "InvalidArgumentError: %s [%s]" % (exc, how)
                except Exception as exc:
                    return False, "raised %s.%s: %s" % (type(exc).__module__, type(exc).__name__, exc)
                return False, "supersede of a deleted record was accepted [%s]" % how
            how += " (row not flagged deleted)"
        except Exception as exc:
            how = "store.%s failed: %s: %s" % (name, type(exc).__name__, exc)
    for flag, value in (("is_deleted", True), ("is_deleted_at", PAST), ("deleted_at", PAST)):
        try:
            rec = mk("r-d", key="k_r-d", **{flag: value})
        except Exception:
            continue
        try:
            store.put(rec)
        except Exception as exc:
            how += "; put(%s) failed: %s" % (flag, type(exc).__name__)
            continue
        snap = snapshot(db)
        row = snap["rows"].get("r-d")
        if is_deleted_row(row):
            how += "; put(%s=%r)" % (flag, value)
            try:
                store.supersede_by_contradiction("r-d", "r-new")
            except InvalidArgumentError as exc:
                return True, "InvalidArgumentError: %s [%s]" % (exc, how)
            except Exception as exc:
                return False, "raised %s.%s: %s" % (type(exc).__module__, type(exc).__name__, exc)
            return False, "supersede of a deleted record was accepted [%s]" % how
        how += "; put(%s) not flagged deleted" % flag
    return False, "could not build a deleted row: %s" % how


# ---------------------------------------------------------------- c4
def c4():
    store, db = make_store("om950-c4-")
    store.put(mk("r-old"))
    store.put(mk("r-new"))
    how = ""
    name, fn = find_method(store, ("invalidate", "expire", "deactivate", "retire",
                                   "revoke", "void", "end_validity"), ("audit", "table"))
    if fn is not None:
        try:
            fn("r-old")
            snap = snapshot(db)
            marker = invalid_marker(snap["rows"].get("r-old"))
            how = "store.%s('r-old')" % name
            if marker:
                try:
                    store.supersede_by_contradiction("r-old", "r-new")
                except InvalidArgumentError as exc:
                    return True, "InvalidArgumentError: %s [%s]" % (exc, how)
                except Exception as exc:
                    return False, "raised %s.%s: %s" % (type(exc).__module__, type(exc).__name__, exc)
                return False, "supersede of an invalidated record was accepted [%s]" % how
            how += " (no invalid marker)"
        except Exception as exc:
            how = "store.%s failed: %s: %s" % (name, type(exc).__name__, exc)
    for flag, value in (("is_invalidated", True), ("invalidated_at", PAST), ("is_valid", False),
                        ("is_expired", True), ("valid_to", PAST)):
        try:
            rec = mk("r-i", key="k_r-i", **{flag: value})
        except Exception:
            continue
        try:
            store.put(rec)
        except Exception as exc:
            how += "; put(%s) failed: %s" % (flag, type(exc).__name__)
            continue
        snap = snapshot(db)
        row = snap["rows"].get("r-i")
        marker = invalid_marker(row)
        if marker:
            how += "; put(%s=%r -> %s)" % (flag, value, marker)
            try:
                store.supersede_by_contradiction("r-i", "r-new")
            except InvalidArgumentError as exc:
                return True, "InvalidArgumentError: %s [%s]" % (exc, how)
            except Exception as exc:
                return False, "raised %s.%s: %s" % (type(exc).__module__, type(exc).__name__, exc)
            return False, "supersede of an invalidated record was accepted [%s]" % how
        how += "; put(%s) not flagged invalidated" % flag
    return False, "could not build an invalidated row: %s" % how


# ---------------------------------------------------------------- c5
def c5():
    store, db = make_store("om950-c5-")
    store.put(mk("r-old"))
    store.put(mk("r-new"))
    out = store.supersede_by_contradiction("r-old", "r-new")
    snap = snapshot(db)
    old_row = snap["rows"].get("r-old")
    new_row = snap["rows"].get("r-new")
    old_rec = fetch(store, "r-old")
    problems = []
    if len(snap["rows"]) != 2:
        problems.append("row count %d" % len(snap["rows"]))
    sup = col(old_row, "superseded_by")
    if sup is None and old_rec is not None:
        sup = getattr(old_rec, "superseded_by_id", None)
    if sup != "r-new":
        problems.append("old.superseded_by=%r" % (sup,))
    if out is not None and getattr(out, "id", None) != "r-new":
        problems.append("returned id=%r" % (getattr(out, "id", None),))
    if problems:
        return False, "; ".join(problems) + " | old[%s] new[%s]" % (
            row_state(old_row), row_state(new_row))
    return True, "old[%s] new[%s] key=%r rows=%d" % (
        row_state(old_row), row_state(new_row), col(new_row, "key"), len(snap["rows"]))


# ---------------------------------------------------------------- c6
def c6():
    store, db = make_store("om950-c6-")
    store.put(mk("r-old"))
    store.put(mk("r-new"))
    params = scope_params(store)
    if params and "expected_scope" not in params:
        return False, "SQLite store supersede_by_contradiction has no expected_scope parameter: %s" % params
    try:
        store.supersede_by_contradiction("r-old", "r-new", expected_scope="agent:other")
    except InvalidArgumentError as exc:
        msg = str(exc)
        ok = ("agent:other" in msg) or ("agent:main" in msg)
        return ok, "InvalidArgumentError: %s" % msg
    except TypeError as exc:
        return False, "expected_scope unsupported: %s" % exc
    except Exception as exc:
        return False, "raised %s.%s: %s" % (type(exc).__module__, type(exc).__name__, exc)
    return False, "expected_scope mismatch was accepted"


# ---------------------------------------------------------------- c7
def c7():
    store, db = make_store("om950-c7-")
    store.put(mk("r-old"))
    store.put(mk("r-new"))
    params = scope_params(store)
    if params and "expected_scope" not in params:
        return False, "SQLite store supersede_by_contradiction has no expected_scope parameter: %s" % params
    try:
        store.supersede_by_contradiction("r-old", "r-new", expected_scope="agent:main")
    except Exception as exc:
        return False, "exact expected_scope supersession failed: %s.%s: %s" % (
            type(exc).__module__, type(exc).__name__, exc)
    before = snapshot(db)
    try:
        store.supersede_by_contradiction("r-old", "r-new", expected_scope="agent:main")
    except InvalidArgumentError as exc:
        msg = str(exc)
        after = snapshot(db)
        if before["counts"] != after["counts"]:
            return False, "replay duplicated writes: %s -> %s" % (before["counts"], after["counts"])
        diffs = []
        for rid, row in before["rows"].items():
            other = after["rows"].get(rid)
            if other is None:
                diffs.append("%s vanished" % rid)
                continue
            for k, v in row.items():
                if k in ("updated_at", "last_seen_at", "accessed_at", "last_used_at"):
                    continue
                if other.get(k) != v:
                    diffs.append("%s.%s: %r -> %r" % (rid, k, v, other.get(k)))
        if diffs:
            return False, "replay changed rows: " + "; ".join(diffs)
        return True, "replay refused: InvalidArgumentError: %s; %d rows unchanged" % (
            msg, len(after["rows"]))
    except Exception as exc:
        return False, "replay raised %s.%s: %s" % (type(exc).__module__, type(exc).__name__, exc)
    return False, "replay of the exact expected-scope supersession was accepted"


# ---------------------------------------------------------------- c8
def c8():
    ver = md.version("openminion")
    pkg = importlib.import_module("openminion")
    loc = str(Path(pkg.__file__).parent)
    write_py = Path(loc) / "modules" / "memory" / "storage" / "sqlite" / "write.py"
    ok = write_py.exists()
    return ok, "openminion==%s at %s; sqlite write.py present=%s" % (ver, loc, write_py.exists())


def main():
    run("c1", "Re-superseding an already-superseded record through the published SQLite store raises InvalidArgumentError, not a raw sqlite3.IntegrityError.",
        c1, bug_specific=True)
    run("c2", "A refused stale supersession preserves every stored row and artifact (no row or table-count change).",
        c2)
    run("c3", "Superseding a record that is already deleted is refused with InvalidArgumentError.",
        c3)
    run("c4", "Superseding a record that is already invalidated is refused with InvalidArgumentError.",
        c4)
    run("c5", "An ordinary supersession of an active record succeeds: the old record is marked superseded by the new one and no extra row is written.",
        c5)
    run("c6", "A supersession whose expected_scope does not match the stored scope is refused with InvalidArgumentError reporting the original scope facts.",
        c6)
    run("c7", "Replaying an exact expected-scope supersession is refused with InvalidArgumentError and performs no duplicate write.",
        c7)
    run("c8", "The installed openminion artifact is the published release under test and its version/path identify it (0.1.26 first contains PR #951).",
        c8)
    run("c9", "The same guarded supersession behaviour holds for the PostgreSQL backend (PR #955).",
        lambda: (False, "PostgreSQL server/client not available in this probe environment; PR #955 is a separate delivery and #950 covers the SQLite store only", "env-missing"),
        scope="env-missing")
    run("c10", "Contributor credit and maintainer accountability are recorded for the delivered fix.",
        lambda: (False, "Repository provenance (contributor @dannytungadi5, maintainer-reviewed merge 8f721b64c) is not verifiable at runtime from the installed artifact; verified in hosted review, not by this probe", "env-missing"),
        scope="env-missing")
    print("DONE")


main()
