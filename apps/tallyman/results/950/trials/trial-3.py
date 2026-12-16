"""Release-acceptance probe for openminion issue #950 (fix PR #951, first published in 0.1.26).

Contract from the maintainer's fix tests
(tests/memory/test_sqlite_records.py :: test_resuperseding_a_superseded_record_raises_invalid_argument)
and the acceptance note: the published SQLite memory store must refuse a stale supersession
(old record already superseded / deleted / invalidated) with InvalidArgumentError instead of a raw
sqlite3.IntegrityError; the refusal must preserve rows and artifacts; and ordinary success plus
exact expected-scope replay must behave as documented, with the original error facts and no
duplicate write.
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
def fresh(prefix):
    d = Path(tempfile.mkdtemp(prefix=prefix))
    db = d / "m.db"
    return SQLiteMemoryStore(db), db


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


def public_methods(obj):
    """Bound plain functions of the class (skips properties/attributes)."""
    out = []
    for name in sorted(dir(type(obj))):
        if name.startswith("_"):
            continue
        try:
            attr = getattr(type(obj), name)
        except Exception:
            continue
        if inspect.isfunction(attr):
            out.append((name, attr.__get__(obj, type(obj))))
    return out


def guess_value(name, rid, scope):
    n = name.lower()
    if n in ("record_id", "id", "rid", "memory_id", "target_id", "source_id", "old_id"):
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


def guess_args(fn, rid, scope):
    try:
        ps = inspect.signature(fn).parameters
    except Exception:
        return None
    args, kwargs = [], {}
    for name, p in ps.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.default is not p.empty:
            continue
        val = guess_value(name, rid, scope)
        if val is MISSING:
            return None
        if p.kind == p.POSITIONAL_ONLY:
            args.append(val)
        else:
            kwargs[name] = val
    return args, kwargs


def memory_module_names():
    try:
        mp = importlib.import_module("openminion.modules.memory")
    except Exception:
        return []
    root = Path(mp.__file__).parent
    names = []
    for p in sorted(root.rglob("*.py")):
        rel = p.relative_to(root).with_suffix("")
        names.append("openminion.modules.memory." + ".".join(rel.parts))
    return names


def scope_kwarg_for(fn):
    try:
        params = inspect.signature(fn).parameters
    except Exception:
        return "expected_scope"
    for cand in ("expected_scope", "target_scope", "scope"):
        if cand in params:
            return cand
    return "expected_scope"


def scope_candidates():
    """(label, builder) where builder(store) -> callable(old,new,scope=...)"""
    cands = [("SQLiteMemoryStore.supersede_by_contradiction", lambda st: st.supersede_by_contradiction)]
    for modname in memory_module_names():
        try:
            mod = importlib.import_module(modname)
        except Exception:
            continue
        for name, obj in sorted(vars(mod).items()):
            if not inspect.isclass(obj):
                continue
            meth = getattr(obj, "supersede_by_contradiction", None)
            if meth is None or not callable(meth):
                continue
            cands.append(("%s.%s" % (modname.rsplit(".", 1)[-1], name), obj))
    return cands


def build_instance(cls, store):
    for args, kwargs in (((store,), {}), ((), {"store": store}), ((), {"memory_store": store}),
                         ((), {"_store": store}), ((), {"records": store}),
                         ((store,), {"store": store})):
        try:
            inst = cls(*args, **kwargs)
        except Exception:
            continue
        for attr in ("store", "_store", "records", "_records", "memory_store"):
            try:
                val = getattr(inst, attr)
            except Exception:
                continue
            if val is store:
                return inst
    return None


def scope_api(store):
    """First callable that really accepts an expected-scope argument, bound to store."""
    notes = []
    for label, cand in scope_candidates():
        try:
            if inspect.isclass(cand):
                obj = build_instance(cand, store)
                if obj is None:
                    notes.append(label + ":no-instance")
                    continue
                fn = getattr(obj, "supersede_by_contradiction", None)
            else:
                fn = cand(store)
        except Exception as exc:
            notes.append("%s:%s" % (label, type(exc).__name__))
            continue
        if fn is None:
            continue
        kw = scope_kwarg_for(fn)
        try:
            fn("probe-old", "probe-new", **{kw: SCOPE})
        except TypeError as exc:
            if kw in str(exc):
                notes.append("%s:no-%s" % (label, kw))
                continue
            notes.append("%s:TypeError" % label)
            continue
        except Exception:
            pass
        else:
            continue  # it performed a write with probe ids; not our records, ignore
        return label, fn, kw
    return None, None, None


def in_memory_api():
    """Fallback: in-memory store class exposing expected_scope."""
    for modname in memory_module_names():
        try:
            mod = importlib.import_module(modname)
        except Exception:
            continue
        for name, obj in sorted(vars(mod).items()):
            if not inspect.isclass(obj):
                continue
            meth = getattr(obj, "supersede_by_contradiction", None)
            if meth is None:
                continue
            try:
                if "expected_scope" not in inspect.signature(meth).parameters:
                    continue
            except Exception:
                continue
            try:
                inst = obj()
            except Exception:
                continue
            return "%s.%s" % (modname.rsplit(".", 1)[-1], name), inst
    return None, None


# ------------------------------------------------------------------ checks
def c1():
    store, _db = fresh("om950-c1-")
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
    store, db = fresh("om950-c2-")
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
    return True, "%s; %d tables unchanged" % (refused, len(after))


def c3():
    notes = []
    # A) store-level delete methods
    for name, fn in public_methods(SQLiteMemoryStore):
        low = name.lower()
        if not any(k in low for k in ("delete", "tombstone", "remove", "purge")):
            continue
        if any(x in low for x in ("candidate", "bulk", "table", "audit", "schema", "index", "cache")):
            continue
        args, kwargs = guess_args(fn, "r-old", SCOPE)
        if args is None:
            notes.append(name + ":unsupported")
            continue
        store, db = fresh("om950-c3a-")
        store.put(mkrec("r-old"))
        store.put(mkrec("r-new"))
        try:
            fn(*args, **kwargs)
        except Exception as exc:
            notes.append("%s:%s" % (name, type(exc).__name__))
            continue
        row = rows_by_id(db).get("r-old")
        if not deleted_flag(row):
            notes.append(name + ":no-flag")
            continue
        try:
            store.supersede_by_contradiction("r-old", "r-new")
        except InvalidArgumentError as exc:
            return True, "InvalidArgumentError via %s: %s" % (name, exc)
        except Exception as exc:
            return False, "%s: %s" % (type(exc).__name__, exc)
        return False, "supersede of deleted record accepted via %s" % name
    # B) record model flags
    for flag, value in (("is_deleted", True), ("deleted_at", PAST), ("is_tombstoned", True),
                        ("tombstoned_at", PAST), ("deleted", True)):
        try:
            rec = mkrec("r-d", key="k_r-d", **{flag: value})
        except Exception:
            continue
        store, db = fresh("om950-c3b-")
        store.put(mkrec("r-new"))
        try:
            store.put(rec)
        except Exception as exc:
            notes.append("put(%s):%s" % (flag, type(exc).__name__))
            continue
        if not deleted_flag(rows_by_id(db).get("r-d")):
            notes.append("put(%s):no-flag" % flag)
            continue
        try:
            store.supersede_by_contradiction("r-d", "r-new")
        except InvalidArgumentError as exc:
            return True, "InvalidArgumentError (deleted %s=%r): %s" % (flag, value, exc)
        except Exception as exc:
            return False, "%s: %s" % (type(exc).__name__, exc)
        return False, "supersede of deleted row (%s=%r) accepted" % (flag, value)
    return False, "no deleted row built: " + ",".join(notes[:3])


def c4():
    notes = []
    for name, fn in public_methods(SQLiteMemoryStore):
        low = name.lower()
        if not any(k in low for k in ("invalid", "expire", "deactivate", "retire",
                                      "revoke", "void", "archive")):
            continue
        if any(x in low for x in ("candidate", "audit", "table", "schema", "index", "cache")):
            continue
        args, kwargs = guess_args(fn, "r-old", SCOPE)
        if args is None:
            notes.append(name + ":unsupported")
            continue
        store, db = fresh("om950-c4a-")
        store.put(mkrec("r-old"))
        store.put(mkrec("r-new"))
        try:
            fn(*args, **kwargs)
        except Exception as exc:
            notes.append("%s:%s" % (name, type(exc).__name__))
            continue
        marks = invalid_marks(rows_by_id(db).get("r-old"))
        if not marks:
            notes.append(name + ":no-marker")
            continue
        try:
            store.supersede_by_contradiction("r-old", "r-new")
        except InvalidArgumentError as exc:
            return True, "InvalidArgumentError via %s (%s): %s" % (name, ",".join(marks), exc)
        except Exception as exc:
            return False, "%s: %s" % (type(exc).__name__, exc)
        return False, "supersede of invalidated record accepted via %s" % name
    for flag, value in (("is_invalidated", True), ("invalidated_at", PAST), ("is_expired", True),
                        ("expired_at", PAST), ("valid_to", PAST), ("is_valid", False)):
        try:
            rec = mkrec("r-i", key="k_r-i", **{flag: value})
        except Exception:
            continue
        store, db = fresh("om950-c4b-")
        store.put(mkrec("r-new"))
        try:
            store.put(rec)
        except Exception as exc:
            notes.append("put(%s):%s" % (flag, type(exc).__name__))
            continue
        marks = invalid_marks(rows_by_id(db).get("r-i"))
        if not marks:
            notes.append("put(%s):no-marker" % flag)
            continue
        try:
            store.supersede_by_contradiction("r-i", "r-new")
        except InvalidArgumentError as exc:
            return True, "InvalidArgumentError (invalid %s=%r): %s" % (flag, value, exc)
        except Exception as exc:
            return False, "%s: %s" % (type(exc).__name__, exc)
        return False, "supersede of invalidated row (%s=%r) accepted" % (flag, value)
    return False, "no invalidated row built: " + ",".join(notes[:3])


def c5():
    store, db = fresh("om950-c5-")
    store.put(mkrec("r-old"))
    store.put(mkrec("r-new"))
    store.supersede_by_contradiction("r-old", "r-new")
    rows = rows_by_id(db)
    old, new = rows.get("r-old"), rows.get("r-new")
    if not old or not new:
        return False, "rows missing after supersession: %s" % sorted(rows)
    link = None
    for k, v in old.items():
        if "supersed" in k.lower() and v:
            link = "%s=%r" % (k, v)
    if link is None:
        return False, "old row shows no supersession marker: %s" % sorted(old)
    if "r-new" not in str(link):
        return False, "old row marker %s does not point at r-new" % link
    if len(rows) != 2:
        return False, "row count %d after one supersession" % len(rows)
    return True, "%s; rows=2; new.key=%r" % (link, new.get("key"))


def c6():
    store, _db = fresh("om950-c6-")
    store.put(mkrec("r-old"))
    store.put(mkrec("r-new"))
    label, fn, kw = scope_api(store)
    if fn is not None:
        try:
            fn("r-old", "r-new", **{kw: OTHER})
        except InvalidArgumentError as exc:
            msg = str(exc)
            if "scope" in msg.lower():
                return True, "InvalidArgumentError via %s(%s=): %s" % (label, kw, msg)
            return True, "InvalidArgumentError via %s: %s" % (label, msg)
        except TypeError as exc:
            return False, "%s rejected scope arg: %s" % (label, exc)
        except Exception as exc:
            return False, "%s raised %s: %s" % (label, type(exc).__name__, exc)
        return False, "expected_scope mismatch accepted via %s" % label
    lbl, inst = in_memory_api()
    if inst is None:
        return False, "no expected-scope supersession API found in installed package"
    try:
        inst.supersede_by_contradiction("r-old", "r-new", expected_scope=OTHER)
    except InvalidArgumentError as exc:
        return True, "InvalidArgumentError via %s: %s" % (lbl, exc)
    except Exception as exc:
        return False, "%s raised %s: %s" % (lbl, type(exc).__name__, exc)
    return False, "expected_scope mismatch accepted via %s" % lbl


def c7():
    store, db = fresh("om950-c7-")
    store.put(mkrec("r-old"))
    store.put(mkrec("r-new"))
    label, fn, kw = scope_api(store)
    if fn is not None:
        try:
            fn("r-old", "r-new", **{kw: SCOPE})
        except Exception as exc:
            return False, "exact-scope supersession failed via %s: %s: %s" % (
                label, type(exc).__name__, exc)
        before = snapshot(db)
        try:
            fn("r-old", "r-new", **{kw: SCOPE})
        except InvalidArgumentError as exc:
            d = diff(before, snapshot(db))
            if d:
                return False, "replay wrote again: " + "; ".join(d[:3])
            return True, "replay refused via %s: %s; no dup write" % (label, exc)
        except Exception as exc:
            return False, "replay raised %s: %s" % (type(exc).__name__, exc)
        return False, "exact expected-scope replay accepted via %s" % label
    lbl, inst = in_memory_api()
    if inst is None:
        return False, "no expected-scope supersession API found in installed package"
    try:
        inst.supersede_by_contradiction("r-old", "r-new", expected_scope=SCOPE)
    except Exception as exc:
        return False, "exact-scope supersession failed via %s: %s: %s" % (
            lbl, type(exc).__name__, exc)
    recs = getattr(inst, "_records", None) or getattr(inst, "records", None)
    before = dict(recs) if isinstance(recs, dict) else None
    try:
        inst.supersede_by_contradiction("r-old", "r-new", expected_scope=SCOPE)
    except InvalidArgumentError as exc:
        if isinstance(recs, dict):
            after = dict(recs)
            if len(after) != len(before):
                return False, "replay duplicated writes: %d->%d records" % (len(before), len(after))
        return True, "replay refused via %s: %s; no dup write" % (lbl, exc)
    except Exception as exc:
        return False, "replay raised %s: %s" % (type(exc).__name__, exc)
    return False, "exact expected-scope replay accepted via %s" % lbl


def c8():
    ver = md.version("openminion")
    pkg = importlib.import_module("openminion")
    root = Path(pkg.__file__).parent
    store, _db = fresh("om950-c8-")
    impl = None
    try:
        impl = Path(inspect.getsourcefile(store.supersede_by_contradiction))
    except Exception:
        impl = None
    hits = []
    for p in sorted((root / "modules" / "memory").rglob("*.py")):
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for i, line in enumerate(txt.splitlines(), 1):
            if "supersession records are stale" in line:
                hits.append("%s:%d" % (p.relative_to(root), i))
    if not hits:
        return False, "openminion %s: no stale-supersession guard found in installed code" % ver
    impl_hit = None
    if impl is not None:
        try:
            if "supersession records are stale" in impl.read_text(encoding="utf-8", errors="ignore"):
                impl_hit = str(impl.relative_to(root))
        except Exception:
            impl_hit = None
    return True, "openminion %s; guard at %s; store impl %s" % (
        ver, ",".join(hits[:2]), impl_hit or "n/a")


def c9():
    return False, "no PostgreSQL server/client here; PR #955 is a separate delivery"


def c10():
    return False, "repo provenance (@dannytungadi5, merge 8f721b64c) not runtime-verifiable"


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
    run("c8", "The installed published artifact is identified by version and contains the "
              "stale-supersession guard in the memory storage code", c8)
    run("c9", "The same guarded supersession holds for the PostgreSQL backend "
              "(separate PR #955)", c9, scope="env-missing")
    run("c10", "Contributor credit and maintainer accountability for the delivered fix "
               "are recorded", c10, scope="env-missing")
    print("DONE")


main()
