"""Release-acceptance probe for openminion issue #950 (fix PR #951, first in 0.1.26).

Contract taken from the maintainer's tests in the fix
(tests/memory/test_sqlite_records.py :: test_resuperseding_a_superseded_record_raises_invalid_argument)
and from the acceptance note: the published SQLite memory store must refuse a stale
supersession (old record already superseded / deleted / invalidated) with
InvalidArgumentError instead of a raw sqlite3.IntegrityError, the refusal must
preserve rows and artifacts, and ordinary success plus exact expected-scope replay
must behave as documented.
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
SCOPE = "agent:main"
OTHER = "agent:other"
VOLATILE = ("updated_at", "last_seen_at", "accessed_at", "last_used_at", "last_read_at")
MISSING = object()


def brief(text, n=45):
    return " ".join(str(text).split())[:n]


def emit(cid, claim, ok, observed, bug_specific, scope):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": brief(observed, 45),
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        res = fn()
        ok, observed = res[0], res[1]
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, "%s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, observed, bug_specific, scope)


# ------------------------------------------------------------------ helpers
def new_store(prefix):
    d = Path(tempfile.mkdtemp(prefix=prefix))
    return SQLiteMemoryStore(d / "m.db"), d / "m.db"


def mkrec(rid, scope=SCOPE, key=None, **extra):
    kw = dict(id=rid, scope=scope, type="fact", content="content %s" % rid,
              key=key if key is not None else "k_%s" % rid,
              created_at=NOW, updated_at=NOW, source="user_said")
    kw.update(extra)
    return MemoryRecord(**kw)


def artifact_ref():
    try:
        models = importlib.import_module("openminion.modules.memory.models")
    except Exception:
        return None
    for name, obj in sorted(vars(models).items()):
        if not isinstance(obj, type) or "artifact" not in name.lower():
            continue
        for build in (lambda o=obj: o("artifact:art-950"),
                      lambda o=obj: o(artifact_id="artifact:art-950"),
                      lambda o=obj: o(ref="artifact:art-950"),
                      lambda o=obj: o(id="artifact:art-950"),
                      lambda o=obj: o(uri="artifact:art-950")):
            try:
                ref = build()
            except Exception:
                continue
            if ref is not None:
                return ref
    return None


def mkrec_art(rid, scope=SCOPE, key=None):
    ref = artifact_ref()
    if ref is not None:
        try:
            return mkrec(rid, scope, key, evidence_refs=[ref])
        except Exception:
            pass
    return mkrec(rid, scope, key)


def snapshot(db):
    con = sqlite3.connect(str(db))
    con.row_factory = sqlite3.Row
    out = {}
    try:
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for t in tables:
            cols = [c[1] for c in con.execute('PRAGMA table_info("%s")' % t)]
            if not cols:
                continue
            out[t] = {"cols": cols, "rows": [dict(r) for r in
                                             con.execute('SELECT * FROM "%s"' % t)]}
    finally:
        con.close()
    return out


def diff(a, b):
    d = []
    if set(a) != set(b):
        d.append("tables %s->%s" % (sorted(a), sorted(b)))
    for t in sorted(set(a) & set(b)):
        if len(a[t]["rows"]) != len(b[t]["rows"]):
            d.append("%s rows %d->%d" % (t, len(a[t]["rows"]), len(b[t]["rows"])))
        for r1, r2 in zip(a[t]["rows"], b[t]["rows"]):
            for k in a[t]["cols"]:
                if k in VOLATILE:
                    continue
                if r1.get(k) != r2.get(k):
                    d.append("%s.%s %r->%r" % (t, k, r1.get(k), r2.get(k)))
    return d


def rows_by_id(db):
    con = sqlite3.connect(str(db))
    con.row_factory = sqlite3.Row
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        table = "memory_records"
        if table not in names:
            for n in names:
                cols = [c[1] for c in con.execute('PRAGMA table_info("%s")' % n)]
                if "id" in cols:
                    table = n
                    break
        out = {}
        if table in names:
            for r in con.execute('SELECT * FROM "%s"' % table):
                d = dict(r)
                out[str(d.get("id"))] = d
        return out
    finally:
        con.close()


def lifecycle(row):
    parts = []
    for k in sorted(row or {}):
        lk = k.lower()
        if any(t in lk for t in ("delet", "invalid", "supersed", "valid", "tombston", "expir")):
            parts.append("%s=%r" % (k, row[k]))
    return ", ".join(parts) or "no lifecycle columns"


def deleted_flag(row):
    for k, v in (row or {}).items():
        lk = k.lower()
        if ("deleted" in lk or "tombstone" in lk) and v not in (None, 0, False, ""):
            return True
    return False


def invalid_marks(row):
    marks = []
    for k, v in (row or {}).items():
        lk = k.lower()
        if ("invalid" in lk or "expire" in lk) and v not in (None, 0, False, ""):
            marks.append("%s=%r" % (k, v))
        elif "valid_to" in lk and v not in (None, "", 0):
            marks.append("%s=%r" % (k, v))
        elif lk in ("is_valid", "valid") and v in (0, False):
            marks.append("%s=%r" % (k, v))
    return marks


def guess_value(name, rid, scope):
    n = name.lower()
    if n in ("record_id", "id", "rid", "memory_id", "target_id", "source_id"):
        return rid
    if "scope" in n:
        return scope
    if any(k in n for k in ("reason", "note", "message", "text", "comment", "justif", "why")):
        return "probe"
    if any(k in n for k in ("actor", "who", "author", "user", "agent", "by")):
        return "probe"
    if any(k in n for k in ("at", "time", "date", "stamp", "when")):
        return NOW
    if "type" in n:
        return "fact"
    if "key" in n:
        return "k_probe"
    return MISSING


def guess_call(fn, rid, scope):
    try:
        ps = inspect.signature(fn).parameters
    except Exception:
        return None, None
    args, kwargs = [], {}
    for name, p in ps.parameters.items():
        if name == "self" or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.default is not p.empty:
            continue
        val = guess_value(name, rid, scope)
        if val is MISSING:
            return None, None
        if p.kind == p.POSITIONAL_ONLY:
            args.append(val)
        else:
            kwargs[name] = val
    return args, kwargs


def fetch(store, rid):
    for name in ("get", "get_record", "read", "load", "fetch", "get_by_id", "record"):
        fn = getattr(store, name, None)
        if not callable(fn):
            continue
        try:
            rec = fn(rid)
        except Exception:
            continue
        if rec is not None:
            return rec
    return None


def scope_callers(store):
    """Every installed API able to take expected_scope= on a supersession."""
    found = []
    fn = getattr(store, "supersede_by_contradiction", None)
    if fn is not None:
        try:
            if "expected_scope" in inspect.signature(fn).parameters:
                found.append(("store.supersede_by_contradiction", fn))
        except Exception:
            pass
    for modname in ("openminion.modules.memory.storage.audit",
                    "openminion.modules.memory.storage.capabilities",
                    "openminion.modules.memory.service.mutations"):
        try:
            mod = importlib.import_module(modname)
        except Exception:
            continue
        for name, obj in sorted(vars(mod).items()):
            if not isinstance(obj, type):
                continue
            meth = getattr(obj, "supersede_by_contradiction", None)
            if meth is None:
                continue
            try:
                if "expected_scope" not in inspect.signature(meth).parameters:
                    continue
            except Exception:
                continue
            for args, kwargs in (((store,), {}), ((), {"store": store}),
                                 ((), {}), ((store,), {"inner": store}),
                                 ((store,), {"records": store})):
                try:
                    inst = obj(*args, **kwargs)
                except Exception:
                    continue
                label = "%s.%s" % (modname.rsplit(".", 1)[-1], name)
                found.append((label, inst.supersede_by_contradiction))
                break
    return found


# ------------------------------------------------------------------ checks
def c1():
    store, _db = new_store("om950-c1-")
    for rid in ("r-old", "r-new", "r-newer"):
        store.put(mkrec(rid))
    store.supersede_by_contradiction("r-old", "r-new")
    try:
        store.supersede_by_contradiction("r-old", "r-newer")
    except InvalidArgumentError as exc:
        return True, "InvalidArgumentError: %s" % exc
    except Exception as exc:
        return False, "%s: %s" % (type(exc).__name__, exc)
    return False, "re-supersede of an already-superseded record was accepted"


def c2():
    store, db = new_store("om950-c2-")
    for rid in ("r-old", "r-new", "r-newer"):
        store.put(mkrec_art(rid))
    store.supersede_by_contradiction("r-old", "r-new")
    before = snapshot(db)
    try:
        store.supersede_by_contradiction("r-old", "r-newer")
    except InvalidArgumentError:
        refused = "InvalidArgumentError"
    except Exception as exc:
        return False, "%s: %s" % (type(exc).__name__, exc)
    after = snapshot(db)
    d = diff(before, after)
    if d:
        return False, "refusal changed stored state: " + "; ".join(d[:3])
    return True, "%s; %d tables/rows unchanged" % (refused, len(after))


def c3():
    store, db = new_store("om950-c3-")
    store.put(mkrec("r-old"))
    store.put(mkrec("r-new"))
    notes = []
    for name in sorted(dir(store)):
        low = name.lower()
        if name.startswith("_") or name.startswith("candidate"):
            continue
        if "delete" not in low or any(x in low for x in ("bulk", "table", "audit", "purge")):
            continue
        fn = getattr(store, name)
        if not callable(fn):
            continue
        args, kwargs = guess_call(fn, "r-old", SCOPE)
        if args is None:
            notes.append("%s:unsupported" % name)
            continue
        try:
            fn(*args, **kwargs)
        except Exception as exc:
            notes.append("%s:%s" % (name, type(exc).__name__))
            continue
        row = rows_by_id(db).get("r-old")
        if row and deleted_flag(row):
            try:
                store.supersede_by_contradiction("r-old", "r-new")
            except InvalidArgumentError as exc:
                return True, "InvalidArgumentError via %s: %s" % (name, exc)
            except Exception as exc:
                return False, "%s: %s" % (type(exc).__name__, exc)
            return False, "supersede of deleted record accepted via %s" % name
        notes.append("%s:no-flag" % name)
    for flag, value in (("is_deleted", True), ("deleted_at", PAST)):
        try:
            rec = mkrec("r-d", key="k_r-d", **{flag: value})
        except Exception:
            continue
        try:
            store.put(rec)
        except Exception as exc:
            notes.append("put(%s):%s" % (flag, type(exc).__name__))
            continue
        if deleted_flag(rows_by_id(db).get("r-d")):
            try:
                store.supersede_by_contradiction("r-d", "r-new")
            except InvalidArgumentError as exc:
                return True, "InvalidArgumentError (deleted %s=%r): %s" % (flag, value, exc)
            except Exception as exc:
                return False, "%s: %s" % (type(exc).__name__, exc)
            return False, "supersede of deleted row (%s=%r) accepted" % (flag, value)
        notes.append("put(%s):no-flag" % flag)
    return False, "no deleted row built: " + ",".join(notes[:3])


def c4():
    store, db = new_store("om950-c4-")
    store.put(mkrec("r-old"))
    store.put(mkrec("r-new"))
    notes = []
    for name in sorted(dir(store)):
        low = name.lower()
        if name.startswith("_") or name.startswith("candidate"):
            continue
        if not any(k in low for k in ("invalid", "expire", "deactivate", "retire",
                                      "revoke", "void")):
            continue
        if any(x in low for x in ("audit", "table", "schema")):
            continue
        fn = getattr(store, name)
        if not callable(fn):
            continue
        args, kwargs = guess_call(fn, "r-old", SCOPE)
        if args is None:
            notes.append("%s:unsupported" % name)
            continue
        try:
            fn(*args, **kwargs)
        except Exception as exc:
            notes.append("%s:%s" % (name, type(exc).__name__))
            continue
        marks = invalid_marks(rows_by_id(db).get("r-old"))
        if marks:
            try:
                store.supersede_by_contradiction("r-old", "r-new")
            except InvalidArgumentError as exc:
                return True, "InvalidArgumentError via %s (%s): %s" % (name, ",".join(marks), exc)
            except Exception as exc:
                return False, "%s: %s" % (type(exc).__name__, exc)
            return False, "supersede of invalidated record accepted via %s" % name
        notes.append("%s:no-marker" % name)
    for flag, value in (("is_invalidated", True), ("invalidated_at", PAST),
                        ("is_expired", True), ("valid_to", PAST), ("is_valid", False)):
        try:
            rec = mkrec("r-i", key="k_r-i", **{flag: value})
        except Exception:
            continue
        try:
            store.put(rec)
        except Exception as exc:
            notes.append("put(%s):%s" % (flag, type(exc).__name__))
            continue
        marks = invalid_marks(rows_by_id(db).get("r-i"))
        if marks:
            try:
                store.supersede_by_contradiction("r-i", "r-new")
            except InvalidArgumentError as exc:
                return True, "InvalidArgumentError (invalid %s=%r): %s" % (flag, value, exc)
            except Exception as exc:
                return False, "%s: %s" % (type(exc).__name__, exc)
            return False, "supersede of invalidated row (%s=%r) accepted" % (flag, value)
        notes.append("put(%s):no-marker" % flag)
    return False, "no invalidated row built: " + ",".join(notes[:3])


def c5():
    store, db = new_store("om950-c5-")
    store.put(mkrec("r-old"))
    store.put(mkrec("r-new"))
    out = store.supersede_by_contradiction("r-old", "r-new")
    rows = rows_by_id(db)
    old, new = rows.get("r-old"), rows.get("r-new")
    if not old or not new:
        return False, "rows missing after supersession: %s" % sorted(rows)
    link = None
    for k, v in old.items():
        if "supersed" in k.lower() and v:
            link = "%s=%r" % (k, v)
    if link is None:
        rec = fetch(store, "r-old")
        for attr in ("superseded_by_id", "superseded_by"):
            if rec is not None and getattr(rec, attr, None):
                link = "%s=%r" % (attr, getattr(rec, attr))
    if link is None:
        return False, "old row shows no supersession marker: %s" % lifecycle(old)
    if "r-new" not in str(link):
        return False, "old row supersession marker %s does not point at r-new" % link
    if len(rows) != 2:
        return False, "row count %d after one supersession" % len(rows)
    return True, "%s; rows=2; new.key=%r" % (link, new.get("key"))


def c6():
    store, _db = new_store("om950-c6-")
    store.put(mkrec("r-old"))
    store.put(mkrec("r-new"))
    callers = scope_callers(store)
    if not callers:
        return False, "no expected_scope-capable supersession API in installed package"
    errs = []
    for label, fn in callers:
        try:
            fn("r-old", "r-new", expected_scope=OTHER)
        except InvalidArgumentError as exc:
            msg = str(exc)
            if "scope" in msg.lower() and (OTHER in msg or SCOPE in msg):
                return True, "InvalidArgumentError (%s): %s" % (label, msg)
            errs.append("%s:no-scope-facts" % label)
        except Exception as exc:
            errs.append("%s:%s" % (label, type(exc).__name__))
        else:
            return False, "expected_scope mismatch accepted via %s" % label
    return False, "no expected_scope path refused: " + ",".join(errs[:3])


def c7():
    store, db = new_store("om950-c7-")
    store.put(mkrec("r-old"))
    store.put(mkrec("r-new"))
    callers = scope_callers(store)
    if not callers:
        return False, "no expected_scope-capable supersession API in installed package"
    for label, fn in callers:
        try:
            fn("r-old", "r-new", expected_scope=SCOPE)
        except Exception:
            continue
        before = snapshot(db)
        try:
            fn("r-old", "r-new", expected_scope=SCOPE)
        except InvalidArgumentError as exc:
            d = diff(before, snapshot(db))
            if d:
                return False, "replay wrote again: " + "; ".join(d[:3])
            return True, "replay refused (%s): %s; no dup write" % (label, exc)
        except Exception as exc:
            return False, "replay raised %s: %s" % (type(exc).__name__, exc)
        return False, "exact expected_scope replay accepted via %s" % label
    return False, "no expected_scope path could perform the initial supersession"


def c8():
    ver = md.version("openminion")
    pkg = importlib.import_module("openminion")
    root = Path(pkg.__file__).parent
    markers = ("supersession records are stale", "already superseded")
    hits = []
    for p in sorted((root / "modules" / "memory").rglob("*.py")):
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if any(m in txt for m in markers):
            hits.append(str(p.relative_to(root)))
    if not hits:
        return False, "openminion %s: no stale-guard marker in installed code" % ver
    return True, "openminion %s; guard marker in %s" % (ver, ",".join(hits[:2]))


def c9():
    return False, ("no PostgreSQL server/client in this environment; "
                   "PR #955 is a separate delivery")


def c10():
    return False, ("repo provenance (contributor @dannytungadi5, merge 8f721b64c) "
                   "not runtime-verifiable from the installed artifact")


def main():
    run("c1", "Re-superseding an already-superseded record raises InvalidArgumentError, "
              "not sqlite3.IntegrityError", c1, bug_specific=True)
    run("c2", "A refused stale supersession preserves every stored row and artifact.",
        c2, bug_specific=True)
    run("c3", "Superseding a record that is already deleted is refused with "
              "InvalidArgumentError", c3)
    run("c4", "Superseding a record that is already invalidated is refused with "
              "InvalidArgumentError", c4)
    run("c5", "An ordinary supersession succeeds: the old record is marked superseded "
              "by the new one and no extra row is written", c5)
    run("c6", "A supersession with a mismatching expected_scope is refused with "
              "InvalidArgumentError carrying the original scope facts", c6)
    run("c7", "Replaying the exact expected-scope supersession is refused and performs "
              "no duplicate write", c7)
    run("c8", "The installed published artifact is a release whose SQLite code contains "
              "the stale-state guard", c8)
    run("c9", "The same guarded supersession holds for the PostgreSQL backend "
              "(separate PR #955)", c9, scope="env-missing")
    run("c10", "Contributor credit and maintainer accountability for the delivered fix "
               "are recorded", c10, scope="env-missing")
    print("DONE")


main()
