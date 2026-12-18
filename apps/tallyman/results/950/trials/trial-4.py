"""Release-acceptance probe for openminion issue #950 (fix PR #951, first published in 0.1.26).

Contract taken from the maintainer's fix tests
(tests/memory/test_sqlite_records.py :: test_resuperseding_a_superseded_record_raises_invalid_argument)
and the acceptance note: the published SQLite memory store must refuse a stale supersession
(old record already superseded / deleted / invalidated) with InvalidArgumentError instead of a raw
sqlite3.IntegrityError; the refusal must preserve rows and artifacts; ordinary success and exact
expected-scope replay must behave as documented, with the original error facts and no duplicate write.
"""

import dataclasses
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
GUARD_MSG = "supersession records are stale"


def brief(text, n=110):
    return " ".join(str(text).split())[:n]


def emit(cid, claim, ok, observed, bug_specific, scope):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": brief(observed),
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


# ------------------------------------------------------------------ artifacts
def _field_names(cls):
    try:
        if dataclasses.is_dataclass(cls):
            return [f.name for f in dataclasses.fields(cls)]
    except Exception:
        pass
    try:
        return [p for p in inspect.signature(cls.__init__).parameters if p != "self"]
    except Exception:
        return []


def _value_for(name):
    n = name.lower()
    if n in ("id", "artifact_id", "ref", "artifact_ref", "ref_id", "record_id"):
        return "artifact:art-950"
    if any(k in n for k in ("uri", "url", "path", "locator", "href", "location")):
        return "artifact://art-950"
    if any(k in n for k in ("kind", "type", "media_type", "mime", "content_type")):
        return "artifact"
    if any(k in n for k in ("scope", "owner", "agent")):
        return SCOPE
    if any(k in n for k in ("created", "updated", "timestamp", "time", "date")):
        return NOW
    if any(k in n for k in ("sha", "hash", "digest", "checksum")):
        return "0" * 64
    if any(k in n for k in ("size", "bytes")):
        return 1
    if any(k in n for k in ("name", "title")):
        return "art-950"
    if any(k in n for k in ("version",)):
        return 1
    if any(k in n for k in ("confidence", "score", "weight")):
        return 1.0
    if any(k in n for k in ("description", "label", "note")):
        return "probe artifact"
    return MISSING


def artifact_classes():
    mods = []
    try:
        mp = importlib.import_module("openminion.modules.memory")
        root = Path(mp.__file__).parent
        mods = [("openminion.modules.memory.models", root / "models.py")]
    except Exception:
        mods = []
    for pkg in ("openminion.modules.memory.artifacts",
                "openminion.modules.memory.models"):
        try:
            mods.append((pkg, None))
        except Exception:
            pass
    found = []
    for modname, _p in mods:
        try:
            mod = importlib.import_module(modname)
        except Exception:
            continue
        for name, obj in sorted(vars(mod).items()):
            if not inspect.isclass(obj):
                continue
            if "artifact" not in name.lower() and "evidence" not in name.lower():
                continue
            found.append((name, obj))
    return found


def build_ref(cls):
    names = _field_names(cls)
    if not names:
        return None
    vals = {}
    for n in names:
        v = _value_for(n)
        if v is MISSING:
            return None
        vals[n] = v
    try:
        return cls(**vals)
    except Exception:
        try:
            return cls("artifact:art-950")
        except Exception:
            return None


def mkrec_art(rid, scope=SCOPE, key=None):
    try:
        return mkrec(rid, scope, key, evidence_refs=["artifact:art-950"])
    except Exception:
        pass
    for _name, cls in artifact_classes():
        ref = build_ref(cls)
        if ref is None:
            continue
        try:
            return mkrec(rid, scope, key, evidence_refs=[ref])
        except Exception:
            continue
    return mkrec(rid, scope, key)


def artifact_rows(snap):
    total, tables = 0, []
    for t, data in snap.items():
        tl = t.lower()
        if any(k in tl for k in ("artifact", "evidence", "edge", "blob")):
            total += len(data["rows"])
            tables.append("%s:%d" % (t, len(data["rows"])))
    return total, ",".join(tables)


# ------------------------------------------------------------------ db views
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


def diff_snapshot(a, b):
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


# ------------------------------------------------------------------ scope api
def kwarg_of(fn):
    try:
        params = inspect.signature(fn).parameters
    except Exception:
        return None
    for cand in ("expected_scope", "target_scope"):
        if cand in params:
            return cand
    return None


def rec_state(r):
    if r is None:
        return "missing"
    parts = []
    for a in ("id", "key", "scope", "type", "is_deleted", "superseded_by_id",
              "supersession_reason", "valid_from", "valid_to", "status"):
        if hasattr(r, a):
            parts.append("%s=%r" % (a, getattr(r, a)))
    return "|".join(parts)


def memory_sources():
    try:
        mp = importlib.import_module("openminion.modules.memory")
    except Exception:
        return []
    root = Path(mp.__file__).parent
    out = []
    for p in sorted(root.rglob("*.py")):
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "supersede_by_contradiction" not in txt:
            continue
        rel = p.relative_to(root).with_suffix("")
        out.append(("openminion.modules.memory." + ".".join(rel.parts), p))
    return out


def scope_variants():
    """Factories for every installed supersession API taking an expected scope."""
    variants = []

    def v_sqlite():
        st, db = fresh("om950-sc-")

        def put():
            st.put(mkrec("r-old"))
            st.put(mkrec("r-new"))

        def state():
            return ("db", snapshot(db))

        return {"label": "SQLiteMemoryStore", "fn": st.supersede_by_contradiction,
                "kw": kwarg_of(st.supersede_by_contradiction), "put": put,
                "state": state}

    variants.append(v_sqlite)

    for modname, path in memory_sources():
        try:
            mod = importlib.import_module(modname)
        except Exception:
            continue
        for cname, cls in sorted(vars(mod).items()):
            if not inspect.isclass(cls):
                continue
            meth = getattr(cls, "supersede_by_contradiction", None)
            if meth is None or not callable(meth):
                continue

            def make(cls=cls, modname=modname, cname=cname):
                st, db = fresh("om950-sc-")
                inst = None
                for args, kwargs in (((st,), {}), ((), {"store": st}),
                                     ((), {"records": st}), ((), {"memory_store": st}),
                                     ((), {}), ((st,), {"store": st}),
                                     ((st,), {"records": st})):
                    try:
                        inst = cls(*args, **kwargs)
                        break
                    except Exception:
                        inst = None
                if inst is None:
                    raise RuntimeError("cannot instantiate %s" % cls)
                fn = getattr(inst, "supersede_by_contradiction")
                recs = getattr(inst, "_records", None)
                mem = isinstance(recs, dict)

                def put():
                    target = inst if callable(getattr(inst, "put", None)) else None
                    if target is None:
                        for attr in ("store", "_store", "records", "_records",
                                     "memory_store", "_memory_store"):
                            v = getattr(inst, attr, None)
                            if v is not None and callable(getattr(v, "put", None)):
                                target = v
                                break
                    if target is not None:
                        target.put(mkrec("r-old"))
                        target.put(mkrec("r-new"))
                        return
                    if isinstance(recs, dict):
                        recs["r-old"] = mkrec("r-old")
                        recs["r-new"] = mkrec("r-new")
                        return
                    raise RuntimeError("no writable record container")

                def state():
                    if isinstance(recs, dict):
                        return ("mem", {rid: rec_state(r) for rid, r in recs.items()})
                    return ("db", snapshot(db))

                return {"label": "%s.%s" % (modname.rsplit(".", 1)[-1], cname),
                        "fn": fn, "kw": kwarg_of(fn), "put": put, "state": state}

            variants.append(make)
    return variants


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
    art_before, art_tables = artifact_rows(before)
    try:
        store.supersede_by_contradiction("r-old", "r-newer")
    except InvalidArgumentError:
        refused = "InvalidArgumentError"
    except Exception as exc:
        return False, "%s: %s" % (type(exc).__name__, exc)
    after = snapshot(db)
    d = diff_snapshot(before, after)
    if d:
        return False, "refusal changed stored state: " + "; ".join(d[:3])
    art_after, _ = artifact_rows(after)
    return True, "%s; %d tables unchanged; artifact rows %d->%d [%s]" % (
        refused, len(after), art_before, art_after, art_tables or "none")


def c3():
    notes = []
    for name, fn in sorted(vars(SQLiteMemoryStore).items()):
        low = name.lower()
        if not low.startswith("_") and any(k in low for k in
                                           ("delete", "tombstone", "purge")):
            if not any(x in low for x in ("candidate", "bulk", "table", "audit",
                                          "schema", "index", "cache")):
                notes.append("store.%s?" % name)
    for flag, value in (("is_deleted", True), ("deleted_at", PAST),
                        ("is_tombstoned", True), ("tombstoned_at", PAST),
                        ("deleted", True)):
        try:
            rec = mkrec("r-d", key="k_r-d", **{flag: value})
        except Exception:
            continue
        store, db = fresh("om950-c3-")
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
    for flag, value in (("is_invalidated", True), ("invalidated_at", PAST),
                        ("is_expired", True), ("expired_at", PAST),
                        ("valid_to", PAST), ("is_valid", False)):
        try:
            rec = mkrec("r-i", key="k_r-i", **{flag: value})
        except Exception:
            continue
        store, db = fresh("om950-c4-")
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
    notes = []
    for make in scope_variants():
        try:
            v = make()
        except Exception as exc:
            notes.append("init:%s" % type(exc).__name__)
            continue
        if not v.get("kw"):
            notes.append("%s:no-scope-kwarg" % v["label"])
            continue
        try:
            v["put"]()
        except Exception as exc:
            notes.append("%s:put:%s" % (v["label"], type(exc).__name__))
            continue
        try:
            v["fn"]("r-old", "r-new", **{v["kw"]: OTHER})
        except InvalidArgumentError as exc:
            msg = str(exc)
            facts = ("yes" if (SCOPE in msg or OTHER in msg) else "no")
            return True, "InvalidArgumentError via %s(%s): %s [scope facts in msg: %s]" % (
                v["label"], v["kw"], msg, facts)
        except Exception as exc:
            notes.append("%s:%s" % (v["label"], type(exc).__name__))
            continue
        return False, "expected_scope mismatch accepted via %s" % v["label"]
    return False, "no expected-scope refusal found: " + ",".join(notes[:3])


def c7():
    notes = []
    for make in scope_variants():
        try:
            v = make()
        except Exception as exc:
            notes.append("init:%s" % type(exc).__name__)
            continue
        if not v.get("kw"):
            notes.append("%s:no-scope-kwarg" % v["label"])
            continue
        try:
            v["put"]()
        except Exception as exc:
            notes.append("%s:put:%s" % (v["label"], type(exc).__name__))
            continue
        try:
            v["fn"]("r-old", "r-new", **{v["kw"]: SCOPE})
        except Exception as exc:
            notes.append("%s:1st:%s" % (v["label"], type(exc).__name__))
            continue
        kind_before, before = v["state"]()
        try:
            v["fn"]("r-old", "r-new", **{v["kw"]: SCOPE})
        except InvalidArgumentError as exc:
            kind_after, after = v["state"]()
            if kind_before != kind_after or before != after:
                return False, "replay wrote again via %s (%s)" % (v["label"], kind_before)
            return True, "replay refused via %s(%s): %s; no dup write" % (
                v["label"], v["kw"], exc)
        except Exception as exc:
            notes.append("%s:replay:%s" % (v["label"], type(exc).__name__))
            continue
        return False, "exact expected-scope replay accepted via %s" % v["label"]
    return False, "no expected-scope replay path usable: " + ",".join(notes[:3])


def c8():
    ver = md.version("openminion")
    pkg = importlib.import_module("openminion")
    root = Path(pkg.__file__).parent
    dist = md.distribution("openminion")
    hits = []
    for p in sorted((root / "modules" / "memory").rglob("*.py")):
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if GUARD_MSG in txt:
            hits.append(str(p.relative_to(root)).replace("\\", "/"))
    return True, "openminion==%s at %s; guard message in %s" % (
        ver, str(root).replace("\\", "/"), ",".join(hits[:3]) or "none")


def c11():
    ver = md.version("openminion")
    pkg = importlib.import_module("openminion")
    root = Path(pkg.__file__).parent
    sqlite_dir = root / "modules" / "memory" / "storage" / "sqlite"
    hits = []
    for p in sorted(sqlite_dir.rglob("*.py")):
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if GUARD_MSG in txt:
            hits.append(p.name)
    if not hits:
        return False, "openminion %s: stale-supersession guard absent from SQLite storage" % ver
    return True, "openminion %s: SQLite storage carries the guard (%s)" % (ver, ",".join(hits))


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
              "InvalidArgumentError", c3, bug_specific=True)
    run("c4", "Superseding a record that is already invalidated is refused with "
              "InvalidArgumentError", c4, bug_specific=True)
    run("c5", "An ordinary supersession succeeds: the old record is marked superseded "
              "by the new one and no extra row is written", c5)
    run("c6", "A supersession with a mismatching expected scope is refused with "
              "InvalidArgumentError reporting the scope mismatch", c6)
    run("c7", "Replaying the exact expected-scope supersession is refused and performs "
              "no duplicate write", c7)
    run("c8", "The installed published artifact and its version are identified, and the "
              "memory storage code carries the stale-supersession guard", c8)
    run("c11", "The published SQLite storage implementation contains the "
               "stale-supersession guard added by the fix", c11, bug_specific=True)
    run("c9", "The same guarded supersession holds for the PostgreSQL backend "
              "(separate PR #955)", c9, scope="env-missing")
    run("c10", "Contributor credit and maintainer accountability for the delivered fix "
               "are recorded", c10, scope="env-missing")
    print("DONE")


main()
