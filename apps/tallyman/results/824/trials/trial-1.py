#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #824 (fix PR #829, first shipped in 0.1.24).

The issue reports that memory garbage collection
(openminion.modules.memory.runtime.purge.purge_soft_deleted) selected purgeable rows by
comparing expires_at as TEXT against utc_now().isoformat(), so future offset-bearing
expiries and non-expiring/invalid values were hard-deleted while expired positive-offset,
Z-suffixed and equal-to-now rows survived.

Every check below drives the *shipped* purge_soft_deleted against the *shipped* SQLite
memory store and then inspects which rows survived.
"""
from __future__ import annotations

import asyncio
import datetime
import importlib.metadata as importlib_metadata
import inspect
import json
import re
import sqlite3
import tempfile
from pathlib import Path

UTC = datetime.timezone.utc
NOW = datetime.datetime.now(UTC)
TZ_NEG12 = datetime.timezone(datetime.timedelta(hours=-12))
TZ_POS14 = datetime.timezone(datetime.timedelta(hours=14))


def emit(cid, claim, ok, observed, bug_specific, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }, ensure_ascii=False), flush=True)


def run_check(cid, claim, fn, bug_specific, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, f"EXC {type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)


def installed_version():
    try:
        return importlib_metadata.version("openminion")
    except Exception as exc:  # noqa: BLE001
        return f"unknown:{exc}"


def generic_value(name, ptype):
    n = name.lower()
    t = (ptype or "").upper()
    if n in ("created_at", "updated_at", "inserted_at", "modified_at", "created", "updated",
             "timestamp", "ts", "recorded_at"):
        return NOW.isoformat()
    if "json" in n:
        return "[]"
    if n in ("content", "text", "body", "summary", "value", "payload", "note", "message"):
        return "probe content"
    if n in ("kind", "type", "source", "scope", "namespace", "role", "origin", "name", "title"):
        return "probe"
    if "importance" in n or "score" in n or "confidence" in n or "weight" in n:
        return 0.5
    if "INT" in t:
        return 0
    if "REAL" in t or "FLOA" in t or "DOUB" in t or "NUM" in t:
        return 0.0
    if "BLOB" in t:
        return b"probe"
    return "probe"


def make_store(tmpdir):
    from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore

    path = str(Path(tmpdir) / "memory.db")
    errors = []

    def attempt(label, fn):
        try:
            store = fn()
            if store is not None:
                return label, store
            errors.append(f"{label}: returned None")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{label}: {type(exc).__name__}: {exc}")
        return None

    names = []
    try:
        names = list(inspect.signature(SQLiteMemoryStore.__init__).parameters)[1:]
    except Exception:  # noqa: BLE001
        names = []
    for n in names:
        ln = n.lower()
        if "conn" in ln:
            r = attempt(f"kw:{n}=conn", lambda n=n: SQLiteMemoryStore(**{n: sqlite3.connect(path)}))
            if r:
                return r
        elif "dir" in ln:
            r = attempt(f"kw:{n}=dir", lambda n=n: SQLiteMemoryStore(**{n: str(tmpdir)}))
            if r:
                return r
        elif any(k in ln for k in ("path", "file", "db", "database", "dsn", "url")):
            r = attempt(f"kw:{n}=path", lambda n=n: SQLiteMemoryStore(**{n: path}))
            if r:
                return r
    for kw in ({"path": path}, {"db_path": path}, {"database_path": path}, {"file_path": path},
               {"db_file": path}, {"database": path}, {"url": "sqlite:///" + path},
               {"dsn": "sqlite:///" + path}, {"conn": sqlite3.connect(path)},
               {"directory": str(tmpdir)}, {"db_dir": str(tmpdir)}, {"data_dir": str(tmpdir)}):
        r = attempt("kw:" + ",".join(kw), lambda kw=kw: SQLiteMemoryStore(**kw))
        if r:
            return r
    r = attempt("positional:str", lambda: SQLiteMemoryStore(path))
    if r:
        return r
    r = attempt("positional:Path", lambda: SQLiteMemoryStore(Path(path)))
    if r:
        return r
    raise RuntimeError("cannot construct SQLiteMemoryStore: " + " | ".join(errors)[:240])


def new_env():
    tmp = tempfile.mkdtemp(prefix="probe824-")
    store, label = make_store(tmp)
    return {"tmp": tmp, "store": store, "label": label, "conn": None}


def conn_of(env):
    if env["conn"] is not None:
        return env["conn"]
    store = env["store"]
    for name in dir(store):
        try:
            val = getattr(store, name)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(val, sqlite3.Connection):
            env["conn"] = val
            return val
    for p in sorted(Path(env["tmp"]).rglob("*")):
        if p.is_file() and p.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
            env["conn"] = sqlite3.connect(str(p))
            return env["conn"]
    raise RuntimeError("cannot locate the sqlite connection of the memory store")


def insert_record(env, rid, expires_at, *, is_deleted=0, supersedes_id=None,
                  superseded_by_id=None):
    conn = conn_of(env)
    rows = conn.execute("PRAGMA table_info(memory_records)").fetchall()
    if not rows:
        raise RuntimeError("memory_records table not found")
    values = {}
    for c in rows:
        name, ptype, notnull, dflt = c[1], c[2], c[3], c[4]
        ln = name.lower()
        if name == "id":
            values[name] = rid
        elif name == "expires_at":
            values[name] = expires_at
        elif ln in ("is_deleted", "soft_deleted", "deleted", "is_soft_deleted"):
            values[name] = is_deleted
        elif ln in ("deleted_at", "deleted_ts", "removed_at"):
            values[name] = None
        elif name == "supersedes_id":
            values[name] = supersedes_id
        elif name == "superseded_by_id":
            values[name] = superseded_by_id
        elif dflt is not None:
            continue
        elif notnull:
            values[name] = generic_value(name, ptype)
    cols = list(values)
    ph = ",".join("?" for _ in cols)
    conn.execute(f"INSERT INTO memory_records ({','.join(cols)}) VALUES ({ph})",
                 [values[c] for c in cols])
    conn.commit()
    return rid


def ids_of(env):
    conn = conn_of(env)
    return {r[0] for r in conn.execute("SELECT id FROM memory_records").fetchall()}


def fmt_result(res):
    try:
        fields = getattr(res, "__dataclass_fields__", None)
        if fields:
            return json.dumps({k: getattr(res, k) for k in fields})
        if isinstance(res, dict):
            return json.dumps(res)
        return str(res)
    except Exception:  # noqa: BLE001
        return "?"


def do_purge(env):
    from openminion.modules.memory.runtime.purge import purge_soft_deleted

    store = env["store"]
    fn = purge_soft_deleted
    if inspect.iscoroutinefunction(fn):
        return asyncio.run(fn(store))
    try:
        return fn(store)
    except TypeError:
        kwargs = {}
        try:
            for name, p in inspect.signature(fn).parameters.items():
                if p.default is inspect.Parameter.empty:
                    if name in ("now", "moment", "as_of", "at"):
                        kwargs[name] = NOW
                    elif name in ("batch_size", "limit"):
                        kwargs[name] = 500
                    elif name in ("sink", "audit_sink"):
                        kwargs[name] = getattr(store, "audit_sink", None)
                    else:
                        kwargs[name] = None
        except Exception:  # noqa: BLE001
            pass
        return fn(store, **kwargs)
    except AttributeError as exc:
        if "audit" not in str(exc):
            raise
        from openminion.modules.memory.storage.audit import AuditedMemoryStore
        audited = AuditedMemoryStore(store, getattr(store, "audit_sink", None))
        return fn(audited)


def find_tables(conn):
    return [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]


def insert_aux(conn, table, ref_id):
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    if not rows:
        raise RuntimeError(f"no columns for {table}")
    values = {}
    key = None
    for c in rows:
        name, ptype, notnull, dflt, pk = c[1], c[2], c[3], c[4], c[5]
        ln = name.lower()
        if pk:
            key = name
        if pk:
            values[name] = f"probe-{table}-{name}"
        elif dflt is not None:
            continue
        elif ln == "id":
            values[name] = f"probe-{table}-id"
        elif ln.endswith("_id"):
            values[name] = f"probe-cand-{table}" if "cand" in ln else ref_id
        elif "json" in ln:
            values[name] = "[]"
        elif ln in ("created_at", "updated_at", "created", "updated", "timestamp"):
            values[name] = NOW.isoformat()
        elif notnull:
            values[name] = generic_value(name, ptype)
    if key is None and "id" in values:
        key = "id"
    if key is None or not values:
        raise RuntimeError(f"cannot insert into {table}")
    cols = list(values)
    ph = ",".join("?" for _ in cols)
    conn.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({ph})",
                 [values[c] for c in cols])
    conn.commit()
    return key, values[key]


# --------------------------------------------------------------------------- checks

def check_version_backend():
    ver = installed_version()
    env = new_env()
    conn = conn_of(env)
    tables = find_tables(conn)
    try:
        tup = tuple(int(x) for x in ver.split("+")[0].split(".")[:3])
    except Exception:  # noqa: BLE001
        tup = None
    ok = tup is not None and tup >= (0, 1, 24)
    interesting = [t for t in tables if any(k in t.lower() for k in
                                           ("memor", "cand", "artif", "refer"))]
    obs = (f"installed_version={ver} backend=sqlite store_ctor={env['label']} "
           f"tables={interesting}")
    return ok, obs


def check_merge_present():
    import openminion
    pkg = Path(openminion.__file__).resolve().parent
    purge_src = (pkg / "modules" / "memory" / "runtime" / "purge.py").read_text("utf-8")
    sqlite_src = (pkg / "modules" / "memory" / "storage" / "sqlite" / "queries.py").read_text("utf-8")
    pg_src = (pkg / "modules" / "memory" / "storage" / "postgres" / "queries.py").read_text("utf-8")
    uses_sqlite = "expiry_clause" in purge_src
    uses_pg = "EXPIRY_CLAUSE" in purge_src
    text_cmp = bool(re.search(r"expires_at\s*<\s*[:?]", purge_src))
    canon = "def expiry_clause" in sqlite_src and "EXPIRY_CLAUSE" in pg_src
    ok = uses_sqlite and uses_pg and canon and not text_cmp
    obs = (f"purge.py uses sqlite expiry_clause={uses_sqlite} postgres EXPIRY_CLAUSE={uses_pg} "
           f"canonical-predicates-defined={canon} leftover text compare={text_cmp}")
    return ok, obs


def check_future_negative_offset():
    env = new_env()
    exp = (NOW + datetime.timedelta(hours=4)).astimezone(TZ_NEG12).isoformat()
    insert_record(env, "future-neg", exp)
    res = do_purge(env)
    alive = "future-neg" in ids_of(env)
    return alive, f"expires_at={exp} future-in-(-12:00) survived_purge={alive} {fmt_result(res)}"


def check_past_positive_offset():
    env = new_env()
    exp = (NOW - datetime.timedelta(hours=4)).astimezone(TZ_POS14).isoformat()
    insert_record(env, "past-pos", exp)
    res = do_purge(env)
    alive = "past-pos" in ids_of(env)
    return (not alive), f"expires_at={exp} past-in-(+14:00) purged={not alive} {fmt_result(res)}"


def check_z_suffixed_expired():
    env = new_env()
    exp = NOW.isoformat().replace("+00:00", "Z")
    insert_record(env, "past-z", exp)
    res = do_purge(env)
    alive = "past-z" in ids_of(env)
    return (not alive), f"expires_at={exp} expired-Z-suffix purged={not alive} {fmt_result(res)}"


def check_invalid_non_expiry_preserved():
    env = new_env()
    values = {
        "non-expiry": "!",
        "year-zero": "0000-01-01T00:00:00+00:00",
        "invalid-date": "2020-02-30T00:00:00+00:00",
        "invalid-clock": "2020-01-01T24:59:00+00:00",
    }
    for name, val in values.items():
        insert_record(env, name, val)
    res = do_purge(env)
    alive = sorted(r for r in ids_of(env) if r in values)
    ok = len(alive) == len(values)
    return ok, f"surviving={alive} expected={sorted(values)} {fmt_result(res)}"


def check_null_expiry_preserved():
    env = new_env()
    insert_record(env, "no-expiry", None)
    res = do_purge(env)
    alive = "no-expiry" in ids_of(env)
    return alive, f"expires_at=NULL survived_purge={alive} {fmt_result(res)}"


def check_plain_future_preserved():
    env = new_env()
    exp = (NOW + datetime.timedelta(hours=2)).isoformat()
    insert_record(env, "future-utc", exp)
    res = do_purge(env)
    alive = "future-utc" in ids_of(env)
    return alive, f"expires_at={exp} future-UTC survived_purge={alive} {fmt_result(res)}"


def check_plain_past_purged():
    env = new_env()
    exp = (NOW - datetime.timedelta(hours=2)).isoformat()
    insert_record(env, "past-utc", exp)
    res = do_purge(env)
    alive = "past-utc" in ids_of(env)
    return (not alive), f"expires_at={exp} past-UTC purged={not alive} {fmt_result(res)}"


def check_equality_boundary():
    env = new_env()
    exp = NOW.isoformat()
    insert_record(env, "equal-now", exp)
    res = do_purge(env)
    alive = "equal-now" in ids_of(env)
    return (not alive), f"expires_at={exp} equal-to-now purged={not alive} {fmt_result(res)}"


def check_fractional_future_preserved():
    env = new_env()
    exp = (NOW + datetime.timedelta(seconds=3)).isoformat()
    insert_record(env, "frac-future", exp)
    res = do_purge(env)
    alive = "frac-future" in ids_of(env)
    return alive, f"expires_at={exp} fractional-future survived_purge={alive} {fmt_result(res)}"


def check_fractional_past_purged():
    env = new_env()
    exp = (NOW - datetime.timedelta(seconds=3)).isoformat()
    insert_record(env, "frac-past", exp)
    res = do_purge(env)
    alive = "frac-past" in ids_of(env)
    return (not alive), f"expires_at={exp} fractional-past purged={not alive} {fmt_result(res)}"


def check_superseded_protection():
    env = new_env()
    insert_record(env, "old-superseded", "2020-01-01T00:00:00+00:00")
    insert_record(env, "new-superseder", None, supersedes_id="old-superseded")
    res = do_purge(env)
    alive = "old-superseded" in ids_of(env)
    return alive, f"expired old-superseded protected by live superseder survived={alive} {fmt_result(res)}"


def check_superseded_by_protection():
    env = new_env()
    insert_record(env, "old-target", "2020-01-01T00:00:00+00:00")
    insert_record(env, "live-superseder", None, superseded_by_id="old-target")
    res = do_purge(env)
    alive = "old-target" in ids_of(env)
    return alive, f"expired old-target referenced by live superseded_by survived={alive} {fmt_result(res)}"


def check_soft_deleted_purged():
    env = new_env()
    insert_record(env, "soft-deleted", None, is_deleted=1)
    res = do_purge(env)
    alive = "soft-deleted" in ids_of(env)
    return (not alive), f"is_deleted=1 row purged={not alive} {fmt_result(res)}"


def check_candidate_protection():
    env = new_env()
    conn = conn_of(env)
    live = insert_record(env, "cand-live", None)
    tables = find_tables(conn)
    cand_tables = [t for t in tables if "cand" in t.lower() and t.lower() != "memory_records"]
    if not cand_tables:
        raise RuntimeError(f"no candidate table in the installed SQLite schema (tables={tables})")
    errors = []
    for t in cand_tables:
        try:
            key, keyval = insert_aux(conn, t, live)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{t}:{type(exc).__name__}:{exc}"[:90])
            continue
        do_purge(env)
        left = conn.execute(f"SELECT COUNT(*) FROM {t} WHERE {key}=?", (keyval,)).fetchone()[0]
        if left:
            return True, f"candidate row in {t} survived purge (owner={live})"
        return False, f"candidate row in {t} was deleted by purge"
    raise RuntimeError("candidate row insert failed: " + " | ".join(errors)[:180])


def check_artifact_protection():
    env = new_env()
    conn = conn_of(env)
    live = insert_record(env, "artifact-live", None)
    tables = find_tables(conn)
    art_tables = [t for t in tables
                  if any(k in t.lower() for k in ("artifact", "reference", "edge"))
                  and t.lower() != "memory_records"]
    if not art_tables:
        raise RuntimeError(f"no artifact/reference table in the installed SQLite schema (tables={tables})")
    errors = []
    for t in art_tables:
        try:
            key, keyval = insert_aux(conn, t, live)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{t}:{type(exc).__name__}:{exc}"[:90])
            continue
        do_purge(env)
        left = conn.execute(f"SELECT COUNT(*) FROM {t} WHERE {key}=?", (keyval,)).fetchone()[0]
        if left:
            return True, f"artifact/reference row in {t} survived purge (owner={live})"
        return False, f"artifact/reference row in {t} was deleted by purge"
    raise RuntimeError("artifact row insert failed: " + " | ".join(errors)[:180])


def check_postgres_backend():
    return False, ("no PostgreSQL server in this probe environment: the postgres purge path "
                   "(_postgres_purgeable_rows) could not be executed here; static import of the "
                   "canonical EXPIRY_CLAUSE is covered by c2")


def main():
    run_check("c1", "The installed published release is 0.1.24 or newer, i.e. the release that "
                    "first contains merge 6d67500 (PR #829), and the backend under test is the "
                    "shipped SQLite memory store.",
              check_version_backend, False)
    run_check("c2", "The installed package's purge_soft_deleted reuses the canonical expiry "
                    "predicates (sqlite expiry_clause and postgres EXPIRY_CLAUSE) instead of "
                    "comparing expires_at as text.",
              check_merge_present, True)
    run_check("c3", "Physical garbage collection preserves a live record whose expires_at is a "
                    "future instant expressed in a negative UTC offset.",
              check_future_negative_offset, True)
    run_check("c4", "Physical garbage collection deletes an expired record whose expires_at is "
                    "expressed in a positive UTC offset.",
              check_past_positive_offset, True)
    run_check("c5", "Physical garbage collection deletes an expired record whose expires_at is a "
                    "Z-suffixed instant in the same second as now.",
              check_z_suffixed_expired, True)
    run_check("c6", "Physical garbage collection preserves records whose expires_at is a "
                    "non-expiry marker or a calendar/clock-invalid timestamp.",
              check_invalid_non_expiry_preserved, True)
    run_check("c7", "Physical garbage collection preserves a record with no expires_at at all.",
              check_null_expiry_preserved, False)
    run_check("c8", "Physical garbage collection preserves a record with a plain future UTC "
                    "expires_at.",
              check_plain_future_preserved, False)
    run_check("c9", "Physical garbage collection deletes a record with a plain past UTC "
                    "expires_at.",
              check_plain_past_purged, False)
    run_check("c10", "Physical garbage collection deletes a record whose expires_at equals the "
                     "reference instant now.",
              check_equality_boundary, False)
    run_check("c11", "Physical garbage collection preserves a record whose expires_at is a "
                     "fractional future instant.",
              check_fractional_future_preserved, False)
    run_check("c12", "Physical garbage collection deletes a record whose expires_at is a "
                     "fractional past instant.",
              check_fractional_past_purged, False)
    run_check("c13", "The existing supersession protection still keeps an expired record that a "
                     "live record supersedes out of the purge set.",
              check_superseded_protection, False)
    run_check("c14", "The existing supersession protection still keeps the record referenced as "
                     "superseded_by by a live record out of the purge set.",
              check_superseded_by_protection, False)
    run_check("c15", "The existing behaviour of physically removing soft-deleted rows is "
                     "preserved.",
              check_soft_deleted_purged, False)
    run_check("c16", "The existing candidate protection keeps a candidate row of a live record "
                     "out of the purge set.",
              check_candidate_protection, False)
    run_check("c17", "The existing artifact-reference protection keeps an artifact reference row "
                     "of a live record out of the purge set.",
              check_artifact_protection, False)
    run_check("c18", "The PostgreSQL purge path applies the same canonical expiry predicate at "
                     "runtime on a live PostgreSQL server.",
              check_postgres_backend, False, scope="env-missing")
    print("DONE")


if __name__ == "__main__":
    main()
