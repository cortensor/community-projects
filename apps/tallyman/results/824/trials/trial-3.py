#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #824 (fix PR #829, first shipped in 0.1.24).

Defect: memory GC (openminion.modules.memory.runtime.purge.purge_soft_deleted) selected
purgeable rows by comparing expires_at as TEXT against utc_now().isoformat(), so
 * live records with a future expires_at in a negative UTC offset were hard-deleted,
 * non-expiring / calendar-invalid / clock-invalid expires_at values were hard-deleted,
 * expired positive-offset, Z-suffixed and equal-to-now rows were left behind.

The probe drives the *shipped* purge_soft_deleted against the *shipped* SQLite memory
store with a frozen clock (deterministic boundaries) and inspects which rows survive.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import importlib.metadata as md
import inspect
import json
import re
import sqlite3
import tempfile
from pathlib import Path

UTC = dt.timezone.utc
NOW = dt.datetime.now(UTC)
TZ_NEG12 = dt.timezone(dt.timedelta(hours=-12))
TZ_POS14 = dt.timezone(dt.timedelta(hours=14))

TRACE: list[str] = []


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


# --------------------------------------------------------------------------- clock
def freeze_clock(moment):
    """Pin the GC reference instant so boundary cases are deterministic."""
    patched = []
    for modname in ("openminion.base.time", "openminion.modules.memory.runtime.purge"):
        try:
            mod = __import__(modname, fromlist=["utc_now"])
        except Exception:  # noqa: BLE001
            continue
        if hasattr(mod, "utc_now"):
            mod.utc_now = lambda *a, **k: moment
            patched.append(modname + ".utc_now")
    return patched


PATCHED_CLOCK = freeze_clock(NOW)


# --------------------------------------------------------------------------- db helpers
def _conn_source(store):
    for name in ("_connect", "connect", "_connection", "connection", "_conn"):
        attr = getattr(store, name, None)
        if attr is not None:
            return attr
    raise RuntimeError("store exposes no connection helper")


def db_exec(store, sql, params=()):
    attr = _conn_source(store)
    raw = attr() if callable(attr) else attr
    if isinstance(raw, sqlite3.Connection):
        conn = raw
        rows = conn.execute(sql, params).fetchall()
        try:
            conn.commit()
        except Exception:  # noqa: BLE001
            pass
        return rows
    if hasattr(raw, "__enter__") and hasattr(raw, "__exit__"):
        with raw as conn:
            rows = conn.execute(sql, params).fetchall()
            try:
                conn.commit()
            except Exception:  # noqa: BLE001
                pass
            return rows
    raise RuntimeError(f"unsupported connection object {type(raw).__name__}")


def install_trace(store):
    """Capture the SQL the shipped purge actually executes."""
    TRACE.clear()
    orig = getattr(store, "_connect", None)
    if orig is None or not callable(orig):
        return False

    def traced(*a, **k):
        raw = orig(*a, **k)
        try:
            if isinstance(raw, sqlite3.Connection):
                raw.set_trace_callback(TRACE.append)
            elif hasattr(raw, "__enter__"):
                class _W:
                    def __enter__(self):
                        conn = raw.__enter__()
                        try:
                            conn.set_trace_callback(TRACE.append)
                        except Exception:  # noqa: BLE001
                            pass
                        return conn

                    def __exit__(self, *exc):
                        return raw.__exit__(*exc)

                return _W()
        except Exception:  # noqa: BLE001
            pass
        return raw

    try:
        store._connect = traced
        return True
    except Exception:  # noqa: BLE001
        return False


def tables_of(store):
    return [r[0] for r in db_exec(store, "SELECT name FROM sqlite_master WHERE type='table'")]


def columns_of(store, table):
    rows = db_exec(store, f"PRAGMA table_info({table})")
    return [(r[1], r[2], r[3], r[4], r[5]) for r in rows]


# --------------------------------------------------------------------------- record writing
def generic_value(name, ptype):
    n = (name or "").lower()
    t = (ptype or "").upper()
    if n in ("created_at", "updated_at", "inserted_at", "modified_at", "timestamp", "recorded_at"):
        return NOW.isoformat()
    if "JSON" in t:
        return "{}"
    if "INT" in t:
        return 0
    if any(k in t for k in ("REAL", "FLOA", "DOUB", "NUM")):
        return 0.5
    if "BLOB" in t:
        return b"probe"
    return "probe"


def build_record(rid, type_value="probe", scope_value="probe"):
    from openminion.modules.memory.models import MemoryRecord

    kwargs = {}
    for f in dataclasses.fields(MemoryRecord):
        if f.name in ("id", "expires_at"):
            continue
        if f.default is not dataclasses.MISSING or f.default_factory is not dataclasses.MISSING:
            continue
        kwargs[f.name] = field_default(f.name, f.type, type_value, scope_value)
    kwargs["id"] = rid
    return MemoryRecord(**kwargs)


def field_default(name, type_str, type_value, scope_value):
    n = name.lower()
    t = (str(type_str) or "").lower()
    if n in ("created_at", "updated_at", "inserted_at", "modified_at", "timestamp"):
        return NOW.isoformat()
    if "datetime" in t:
        return NOW
    if n in ("tags", "entities", "aliases", "labels"):
        return []
    if "list" in t:
        return []
    if "dict" in t:
        return {}
    if "bool" in t:
        return False
    if "float" in t:
        return 0.5
    if "int" in t:
        return 0
    if n == "scope":
        return scope_value
    if n in ("type", "kind", "record_type"):
        return type_value
    if n in ("content", "text", "body", "summary", "value", "payload", "note"):
        return "probe content"
    if n in ("key", "title", "name"):
        return "probe-" + name
    return "probe"


def put_record(store, rec):
    errors = []
    as_dict = None
    try:
        as_dict = dataclasses.asdict(rec)
    except Exception:  # noqa: BLE001
        pass
    attempts = [lambda: store.put(rec)]
    for kw in ("data", "record", "item", "value", "row"):
        attempts.append(lambda kw=kw: store.put(**{kw: rec}))
    if as_dict is not None:
        attempts.append(lambda: store.put(as_dict))
        for kw in ("data", "record", "item"):
            attempts.append(lambda kw=kw: store.put(**{kw: as_dict}))
    for attempt in attempts:
        try:
            return attempt()
        except TypeError as exc:
            errors.append(f"TypeError:{exc}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{type(exc).__name__}:{exc}")
    raise RuntimeError("store.put failed: " + " | ".join(errors[:3])[:220])


def raw_insert(store, rid, expires_at, is_deleted, supersedes_id, superseded_by_id):
    cols = {c[0]: (c[1], c[2], c[3], c[4], c[5]) for c in columns_of(store, "memory_records")}
    if not cols:
        raise RuntimeError("memory_records table missing")
    values = {}
    for name, (ptype, notnull, dflt, pk) in cols.items():
        ln = name.lower()
        if name == "id":
            values[name] = rid
        elif name == "expires_at":
            values[name] = expires_at
        elif ln in ("is_deleted", "soft_deleted", "deleted"):
            values[name] = is_deleted
        elif ln in ("supersedes_id", "superseded_by_id"):
            values[name] = supersedes_id if ln == "supersedes_id" else superseded_by_id
        elif ln in ("deleted_at", "deleted_ts", "removed_at"):
            values[name] = None
        elif dflt is not None:
            continue
        elif notnull:
            values[name] = generic_value(name, ptype)
    order = list(values)
    ph = ",".join("?" for _ in order)
    db_exec(store, f"INSERT INTO memory_records ({','.join(order)}) VALUES ({ph})",
            [values[c] for c in order])


def add_record(store, rid, expires_at, *, is_deleted=0, supersedes_id=None,
               superseded_by_id=None):
    placed = False
    err = ""
    for type_value, scope_value in (("probe", "probe"), ("note", "default"),
                                     ("fact", "default"), ("default", "default"),
                                     ("memory", "memory"), ("test", "test")):
        try:
            rec = build_record(rid, type_value, scope_value)
            put_record(store, rec)
            placed = True
            break
        except Exception as exc:  # noqa: BLE001
            err = f"{type(exc).__name__}: {exc}"
    if placed:
        rows = db_exec(store, "SELECT id FROM memory_records WHERE id=?", (rid,))
        if not rows:
            placed = False
    if not placed:
        raw_insert(store, rid, expires_at, is_deleted, supersedes_id, superseded_by_id)
        return "raw-insert"
    sets = {"expires_at": expires_at}
    cols = {c[0].lower(): c[0] for c in columns_of(store, "memory_records")}
    for key, val in (("is_deleted", is_deleted), ("soft_deleted", is_deleted),
                     ("supersedes_id", supersedes_id), ("superseded_by_id", superseded_by_id)):
        if key in cols:
            sets[cols[key]] = val
    names = list(sets)
    ph = ",".join("?" for _ in names)
    db_exec(store, f"UPDATE memory_records SET {','.join(names)} WHERE id=?",
            [sets[n] for n in names] + [rid])
    return "store.put"


def ids_of(store):
    return {r[0] for r in db_exec(store, "SELECT id FROM memory_records")}


# --------------------------------------------------------------------------- purge driver
def do_purge(store):
    from openminion.modules.memory.runtime.purge import purge_soft_deleted

    try:
        return purge_soft_deleted(store)
    except AttributeError as exc:
        if "audit" not in str(exc).lower() and "sink" not in str(exc).lower():
            raise
        from openminion.modules.memory.storage.audit import AuditedMemoryStore
        sink = getattr(store, "audit_sink", None)
        try:
            audited = AuditedMemoryStore(store, sink)
        except Exception:  # noqa: BLE001
            audited = AuditedMemoryStore(store)
        return purge_soft_deleted(audited)


def new_store():
    from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore

    tmp = tempfile.mkdtemp(prefix="probe824-")
    return SQLiteMemoryStore(str(Path(tmp) / "memory.db")), tmp


def fmt_result(res):
    try:
        fields = getattr(res, "__dataclass_fields__", None)
        if fields:
            return json.dumps({k: getattr(res, k) for k in fields})
        return str(res)
    except Exception:  # noqa: BLE001
        return "?"


def public_read_visible(store, rid):
    tried = []
    for meth in ("list", "list_records", "search", "retrieve_by_entities", "get"):
        fn = getattr(store, meth, None)
        if fn is None or not callable(fn):
            continue
        for args in ((), ("probe",), (rid,)):
            try:
                res = fn(*args)
            except Exception:  # noqa: BLE001
                continue
            try:
                blob = json.dumps(res, default=lambda o: getattr(o, "__dict__", str(o)))
            except Exception:  # noqa: BLE001
                blob = str(res)
            if rid in blob:
                return True, f"public {meth}() still exposes the preserved record"
            tried.append(f"{meth}{len(args)}")
    return False, "no usable public read method exposed it (tried " + ",".join(tried) + ")"


# --------------------------------------------------------------------------- checks
def c1_version_backend():
    ver = md.version("openminion")
    store, tmp = new_store()
    tbls = tables_of(store)
    mem = [t for t in tbls if "memor" in t.lower() or "cand" in t.lower()
           or "artif" in t.lower() or "ref" in t.lower()]
    try:
        tup = tuple(int(x) for x in ver.split("+")[0].split(".")[:3])
    except Exception:  # noqa: BLE001
        tup = None
    ok = tup is not None and tup >= (0, 1, 24)
    return ok, f"installed_version={ver} backend=sqlite memory_tables={mem}"


def c2_merge_present():
    import openminion
    pkg = Path(openminion.__file__).resolve().parent
    purge_src = (pkg / "modules" / "memory" / "runtime" / "purge.py").read_text("utf-8")
    sqlite_src = (pkg / "modules" / "memory" / "storage" / "sqlite" / "queries.py").read_text("utf-8")
    pg_path = pkg / "modules" / "memory" / "storage" / "postgres" / "queries.py"
    pg_src = pg_path.read_text("utf-8") if pg_path.exists() else ""
    uses_sqlite = "expiry_clause" in purge_src
    uses_pg = "EXPIRY_CLAUSE" in purge_src
    text_cmp = bool(re.search(r"expires_at\s*<\s*[:?]", purge_src))
    canon = "def expiry_clause" in sqlite_src and "def expiry_bind_params" in sqlite_src \
        and "EXPIRY_CLAUSE" in pg_src
    ok = uses_sqlite and uses_pg and canon and not text_cmp
    return ok, (f"purge uses sqlite expiry_clause={uses_sqlite} postgres EXPIRY_CLAUSE={uses_pg} "
                f"canonical_predicates_defined={canon} leftover_text_compare={text_cmp}")


def _survives(expires_at, rid="probe-row", extra=None):
    store, _ = new_store()
    mode = add_record(store, rid, expires_at)
    res = do_purge(store)
    alive = rid in ids_of(store)
    return alive, mode, res


def c3_future_negative_offset():
    exp = (NOW + dt.timedelta(hours=4)).astimezone(TZ_NEG12).isoformat()
    store, _ = new_store()
    mode = add_record(store, "future-neg", exp)
    res = do_purge(store)
    alive = "future-neg" in ids_of(store)
    vis, vmsg = public_read_visible(store, "future-neg")
    return alive, (f"expires_at={exp} (now={NOW.isoformat()}) survived_purge={alive} "
                   f"insert={mode} {vmsg} {fmt_result(res)}")


def c4_past_positive_offset():
    exp = (NOW - dt.timedelta(hours=4)).astimezone(TZ_POS14).isoformat()
    store, _ = new_store()
    mode = add_record(store, "past-pos", exp)
    res = do_purge(store)
    alive = "past-pos" in ids_of(store)
    return (not alive), (f"expires_at={exp} (now={NOW.isoformat()}) purged={not alive} "
                         f"insert={mode} {fmt_result(res)}")


def c5_z_suffixed_same_second():
    exp = NOW.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    store, _ = new_store()
    mode = add_record(store, "past-z", exp)
    res = do_purge(store)
    alive = "past-z" in ids_of(store)
    return (not alive), (f"expires_at={exp} (now={NOW.isoformat()}) expired-Z-same-second "
                         f"purged={not alive} insert={mode} {fmt_result(res)}")


def c6_invalid_non_expiry_preserved():
    values = {
        "non-expiry": "!",
        "year-zero": "0000-01-01T00:00:00+00:00",
        "invalid-date": "2020-02-30T00:00:00+00:00",
        "invalid-clock": "2020-01-01T24:59:00+00:00",
    }
    store, _ = new_store()
    for name, val in values.items():
        add_record(store, name, val)
    res = do_purge(store)
    alive = sorted(r for r in ids_of(store) if r in values)
    ok = len(alive) == len(values)
    return ok, f"surviving={alive} expected={sorted(values)} {fmt_result(res)}"


def c7_null_expiry_preserved():
    store, _ = new_store()
    mode = add_record(store, "no-expiry", None)
    res = do_purge(store)
    alive = "no-expiry" in ids_of(store)
    return alive, f"expires_at=NULL survived_purge={alive} insert={mode} {fmt_result(res)}"


def c8_future_utc_preserved():
    exp = (NOW + dt.timedelta(hours=2)).isoformat()
    store, _ = new_store()
    mode = add_record(store, "future-utc", exp)
    res = do_purge(store)
    alive = "future-utc" in ids_of(store)
    return alive, f"expires_at={exp} survived_purge={alive} insert={mode} {fmt_result(res)}"


def c9_past_utc_purged():
    exp = (NOW - dt.timedelta(hours=2)).isoformat()
    store, _ = new_store()
    mode = add_record(store, "past-utc", exp)
    res = do_purge(store)
    alive = "past-utc" in ids_of(store)
    return (not alive), f"expires_at={exp} purged={not alive} insert={mode} {fmt_result(res)}"


def c10_equality_boundary():
    exp = NOW.isoformat()
    store, _ = new_store()
    mode = add_record(store, "equal-now", exp)
    res = do_purge(store)
    alive = "equal-now" in ids_of(store)
    return (not alive), (f"expires_at={exp} equals GC reference instant purged={not alive} "
                         f"insert={mode} {fmt_result(res)}")


def c11_fractional_future_preserved():
    exp = (NOW + dt.timedelta(seconds=1)).isoformat()
    store, _ = new_store()
    mode = add_record(store, "frac-future", exp)
    res = do_purge(store)
    alive = "frac-future" in ids_of(store)
    return alive, f"expires_at={exp} fractional-future survived_purge={alive} insert={mode}"


def c12_fractional_past_purged():
    exp = (NOW - dt.timedelta(seconds=1)).isoformat()
    store, _ = new_store()
    mode = add_record(store, "frac-past", exp)
    res = do_purge(store)
    alive = "frac-past" in ids_of(store)
    return (not alive), f"expires_at={exp} fractional-past purged={not alive} insert={mode}"


def _supersede_case(field):
    store, _ = new_store()
    add_record(store, "expired-old", "2020-01-01T00:00:00+00:00")
    kwargs = {"supersedes_id": "expired-old"} if field == "supersedes_id" \
        else {"superseded_by_id": "expired-old"}
    add_record(store, "live-new", None, **kwargs)
    res = do_purge(store)
    alive = "expired-old" in ids_of(store)
    return alive, (f"expired record referenced via {field} by a live record survived={alive} "
                   f"{fmt_result(res)}")


def c13_supersedes_protection():
    return _supersede_case("supersedes_id")


def c14_superseded_by_protection():
    return _supersede_case("superseded_by_id")


def c15_soft_deleted_removed():
    store, _ = new_store()
    mode = add_record(store, "soft-deleted", None, is_deleted=1)
    res = do_purge(store)
    alive = "soft-deleted" in ids_of(store)
    return (not alive), f"is_deleted=1 row purged={not alive} insert={mode} {fmt_result(res)}"


def _seed_aux(store, table, record_id, statuses):
    cols = {c[0].lower(): c for c in columns_of(store, table)}
    if not cols:
        raise RuntimeError(f"no columns for {table}")
    seeded = []
    for status in statuses:
        values = {}
        for low, c in cols.items():
            name, ptype, notnull, dflt, pk = c
            if pk:
                values[name] = f"probe-{table}-{status or 'x'}-{name}"
                continue
            if dflt is not None:
                continue
            if low == "id":
                values[name] = f"probe-{table}-{status or 'x'}-id"
            elif low.endswith("_id"):
                if "cand" in low:
                    values[name] = f"probe-cand-{table}"
                elif "artifact" in low:
                    values[name] = "probe-artifact"
                else:
                    values[name] = record_id
            elif "json" in low:
                values[name] = "{}"
            elif low in ("status", "state"):
                values[name] = status
            elif low == "expires_at":
                values[name] = None
            elif low in ("created_at", "updated_at", "created", "updated", "timestamp"):
                values[name] = NOW.isoformat()
            elif low in ("type", "kind", "ref_type", "role", "source", "namespace"):
                values[name] = "probe"
            elif notnull:
                values[name] = generic_value(name, ptype)
        if not values:
            raise RuntimeError(f"cannot build row for {table}")
        order = list(values)
        ph = ",".join("?" for _ in order)
        db_exec(store, f"INSERT INTO {table} ({','.join(order)}) VALUES ({ph})",
                [values[n] for n in order])
        seeded.append(status)
    return seeded


def _aux_protection(kind, table_kw, statuses):
    store, _ = new_store()
    all_tables = tables_of(store)
    targets = [t for t in all_tables if table_kw(t) and t.lower() != "memory_records"]
    if not targets:
        return False, (f"no {kind} table in the shipped SQLite memory schema "
                       f"(tables={all_tables})"), "env-missing"
    add_record(store, "expired-protected", "2020-01-01T00:00:00+00:00")
    add_record(store, "live-record", None)
    target = targets[0]
    errors = []
    for table in targets:
        try:
            _seed_aux(store, table, "expired-protected", statuses)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{table}:{type(exc).__name__}:{exc}"[:80])
            continue
        do_purge(store)
        alive = "expired-protected" in ids_of(store)
        if alive:
            return True, (f"expired record protected by live {kind} row in {table} "
                          f"survived={alive}")
        return False, (f"expired record referenced by a live {kind} row in {table} was purged")
    return False, (f"could not seed a {kind} row: " + " | ".join(errors)[:180]), "here"


def c16_candidate_protection():
    ok, obs, scope = _aux_protection("candidate",
                                     lambda t: "cand" in t.lower(),
                                     ("pending", "active", None))
    return ok, obs


def c17_artifact_protection():
    ok, obs, scope = _aux_protection("artifact-reference",
                                     lambda t: any(k in t.lower()
                                                   for k in ("artifact", "reference", "edge")),
                                     ("reference", "artifact", None))
    return ok, obs


def c18_postgres_backend():
    return False, ("no PostgreSQL server available in this probe environment, so the "
                   "_postgres_purgeable_rows path could not be executed here; the shared "
                   "canonical predicate is covered statically by c2")


def main():
    run_check("c1", "The installed published release is 0.1.24 or newer (the release that "
                    "first contains merge 6d67500 / PR #829) and the backend under test is the "
                    "shipped SQLite memory store.",
              c1_version_backend, False)
    run_check("c2", "The installed package's purge_soft_deleted reuses the canonical expiry "
                    "predicates (sqlite expiry_clause/expiry_bind_params and postgres "
                    "EXPIRY_CLAUSE) instead of comparing expires_at as text.",
              c2_merge_present, True)
    run_check("c3", "Physical memory garbage collection preserves a live record whose expires_at "
                    "is a future instant expressed in a negative UTC offset.",
              c3_future_negative_offset, True)
    run_check("c4", "Physical memory garbage collection deletes an expired record whose "
                    "expires_at is expressed in a positive UTC offset.",
              c4_past_positive_offset, True)
    run_check("c5", "Physical memory garbage collection deletes an expired record whose "
                    "expires_at is a Z-suffixed instant in the same second as the GC "
                    "reference instant.",
              c5_z_suffixed_same_second, True)
    run_check("c6", "Physical memory garbage collection preserves records whose expires_at is a "
                    "non-expiry marker or a calendar/clock-invalid timestamp.",
              c6_invalid_non_expiry_preserved, True)
    run_check("c7", "Physical memory garbage collection preserves a record that has no "
                    "expires_at at all.",
              c7_null_expiry_preserved, False)
    run_check("c8", "Physical memory garbage collection preserves a record with a plain future "
                    "UTC expires_at.",
              c8_future_utc_preserved, False)
    run_check("c9", "Physical memory garbage collection deletes a record with a plain past UTC "
                    "expires_at.",
              c9_past_utc_purged, False)
    run_check("c10", "Physical memory garbage collection deletes a record whose expires_at "
                     "equals the garbage-collection reference instant.",
              c10_equality_boundary, True)
    run_check("c11", "Physical memory garbage collection preserves a record whose expires_at "
                     "is a fractional future instant.",
              c11_fractional_future_preserved, False)
    run_check("c12", "Physical memory garbage collection deletes a record whose expires_at is a "
                     "fractional past instant.",
              c12_fractional_past_purged, False)
    run_check("c13", "The existing supersession protection still keeps an expired record that a "
                     "live record supersedes out of the purge set.",
              c13_supersedes_protection, False)
    run_check("c14", "The existing supersession protection still keeps an expired record that a "
                     "live record references as superseded_by out of the purge set.",
              c14_superseded_by_protection, False)
    run_check("c15", "The existing behaviour of physically removing soft-deleted rows is "
                     "preserved.",
              c15_soft_deleted_removed, False)
    run_check("c16", "The existing candidate protection keeps an expired record that a live "
                     "candidate row references out of the purge set.",
              c16_candidate_protection, False)
    run_check("c17", "The existing artifact-reference protection keeps an expired record that a "
                     "live artifact-reference row points at out of the purge set.",
              c17_artifact_protection, False)
    run_check("c18", "The PostgreSQL purge path applies the same canonical expiry predicate at "
                     "runtime against a live PostgreSQL server.",
              c18_postgres_backend, False, scope="env-missing")
    print("DONE")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print("CHECK " + json.dumps({"id": "fatal", "claim": "probe ran to completion",
                                     "pass": False, "observed": f"{type(exc).__name__}: {exc}",
                                     "bug_specific": False, "scope": "here"}), flush=True)
    print("DONE")
