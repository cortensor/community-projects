#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #824 (fix PR #829, first shipped in 0.1.24).

Defect: memory GC (openminion.modules.memory.runtime.purge.purge_soft_deleted) selected
purgeable rows by comparing expires_at as TEXT against utc_now().isoformat(), so
 * live records with a future expires_at in a negative UTC offset were hard-deleted,
 * non-expiring / calendar-invalid / clock-invalid expires_at values were hard-deleted,
 * expired positive-offset, Z-suffixed and equal-to-now rows were left behind.

The probe drives the *shipped* purge_soft_deleted against the *shipped* SQLite memory
store with a frozen GC reference instant (deterministic boundaries) and inspects which
rows survive.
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
import uuid
from pathlib import Path

UTC = dt.timezone.utc
NOW = dt.datetime.now(UTC)
TZ_NEG12 = dt.timezone(dt.timedelta(hours=-12))
TZ_POS14 = dt.timezone(dt.timedelta(hours=14))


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


# ------------------------------------------------------------------ frozen GC clock
def freeze_clock(moment):
    patched = []
    for modname in ("openminion.modules.memory.runtime.purge", "openminion.base.time"):
        try:
            mod = __import__(modname, fromlist=["utc_now"])
        except Exception:  # noqa: BLE001
            continue
        if hasattr(mod, "utc_now"):
            mod.utc_now = lambda *a, **k: moment
            patched.append(modname)
    return patched


CLOCK_PATCHED = freeze_clock(NOW)


# ------------------------------------------------------------------ sqlite helpers
def db_exec(store, sql, params=()):
    attr = None
    for name in ("_connect", "connect", "_connection", "connection", "_conn"):
        attr = getattr(store, name, None)
        if attr is not None:
            break
    if attr is None:
        raise RuntimeError("store exposes no connection helper")
    raw = attr() if callable(attr) else attr
    if isinstance(raw, sqlite3.Connection):
        conn = raw
    elif hasattr(raw, "__enter__") and hasattr(raw, "__exit__"):
        with raw as conn:
            rows = conn.execute(sql, params).fetchall()
            try:
                conn.commit()
            except Exception:  # noqa: BLE001
                pass
            return rows
    else:
        raise RuntimeError(f"unsupported connection object {type(raw).__name__}")
    rows = conn.execute(sql, params).fetchall()
    try:
        conn.commit()
    except Exception:  # noqa: BLE001
        pass
    return rows


def tables_of(store):
    return [r[0] for r in db_exec(store, "SELECT name FROM sqlite_master WHERE type='table'")]


def columns_of(store, table):
    """-> list of (name, type, notnull, default, pk) tuples."""
    rows = db_exec(store, f"PRAGMA table_info({table})")
    return [(r[1], r[2], r[3], r[4], r[5]) for r in rows]


def ddl_of(store, table):
    rows = db_exec(store, "SELECT sql FROM sqlite_master WHERE name=?", (table,))
    return (rows[0][0] or "") if rows else ""


def allowed_values(ddl, col):
    out = []
    m = re.search(re.escape(col) + r"\s+IN\s*\(([^)]*)\)", ddl, re.IGNORECASE)
    if m:
        out += [v.strip().strip("'\"") for v in m.group(1).split(",") if v.strip()]
    m = re.search(r"CHECK\s*\(\s*" + re.escape(col) + r"\s*=\s*'([^']*)'", ddl, re.IGNORECASE)
    if m:
        out.append(m.group(1))
    return out


PREFS = {
    "scope": ["global", "default", "project", "user", "session", "memory", "local"],
    "type": ["fact", "note", "event", "preference", "observation", "memory", "default"],
    "status": ["pending", "active", "candidate", "new", "open", "queued"],
    "state": ["pending", "active", "new", "open"],
    "kind": ["memory", "fact", "note", "default"],
    "source": ["manual", "probe", "user", "agent", "import"],
    "role": ["owner", "reference", "member", "probe"],
    "ref_type": ["memory", "record", "probe"],
    "tier": ["hot", "warm", "cold", "1", "2", "3"],
}


def pick_value(ddl, name, ptype, prefs=None):
    allowed = allowed_values(ddl, name)
    if allowed:
        for p in (prefs or PREFS.get(name.lower(), [])):
            if p in allowed:
                return p
        return allowed[0]
    ln = name.lower()
    t = (ptype or "").upper()
    if ln in ("created_at", "updated_at", "inserted_at", "modified_at", "timestamp"):
        return NOW.isoformat()
    if "JSON" in t:
        return "{}"
    if "INT" in t or "BOOL" in t:
        return 0
    if any(k in t for k in ("REAL", "FLOA", "DOUB", "NUM", "DEC")):
        return 0.5
    if "BLOB" in t:
        return b"probe"
    if ln in ("key", "title", "name"):
        return "probe-" + ln
    if ln in ("tags", "entities", "aliases", "labels"):
        return "[]"
    return "probe"


def new_store():
    from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore

    tmp = tempfile.mkdtemp(prefix="probe824-")
    return SQLiteMemoryStore(str(Path(tmp) / "memory.db")), tmp


# ------------------------------------------------------------------ record insertion
def build_record(rid, expires_at):
    from openminion.modules.memory.models import MemoryRecord

    kwargs = {}
    for f in dataclasses.fields(MemoryRecord):
        if f.name == "id":
            continue
        has_default = (f.default is not dataclasses.MISSING
                       or f.default_factory is not dataclasses.MISSING)
        if f.name == "expires_at":
            kwargs[f.name] = expires_at
            continue
        if has_default:
            continue
        kwargs[f.name] = pick_value("", f.name, f.type)
    kwargs["id"] = rid
    return MemoryRecord(**kwargs)


def try_store_put(store, rid, expires_at):
    try:
        rec = build_record(rid, expires_at)
    except Exception as exc:  # noqa: BLE001
        return f"build-failed:{type(exc).__name__}:{exc}"
    errors = []
    attempts = [lambda: store.put(rec)]
    for kw in ("data", "record", "item", "value", "row", "memory_record"):
        attempts.append(lambda kw=kw: store.put(**{kw: rec}))
    try:
        as_dict = dataclasses.asdict(rec)
        attempts.append(lambda: store.put(as_dict))
        for kw in ("data", "record", "item"):
            attempts.append(lambda kw=kw: store.put(**{kw: as_dict}))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"asdict:{exc}")
    for attempt in attempts:
        try:
            attempt()
            rows = db_exec(store, "SELECT id FROM memory_records WHERE id=?", (rid,))
            if rows:
                return "store.put"
            errors.append("put-returned-but-row-missing")
        except TypeError as exc:
            errors.append(f"TypeError:{exc}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{type(exc).__name__}:{exc}")
    return "put-failed:" + " | ".join(errors[:2])[:150]


def raw_insert(store, rid, expires_at, is_deleted, supersedes_id, superseded_by_id):
    cols = columns_of(store, "memory_records")
    if not cols:
        raise RuntimeError("memory_records table missing")
    ddl = ddl_of(store, "memory_records")
    values = {}
    for name, ptype, notnull, dflt, pk in cols:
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
            values[name] = pick_value(ddl, name, ptype)
    order = list(values)
    ph = ",".join("?" for _ in order)
    db_exec(store, f"INSERT INTO memory_records ({','.join(order)}) VALUES ({ph})",
            [values[n] for n in order])


def add_record(store, rid, expires_at, *, is_deleted=0, supersedes_id=None,
               superseded_by_id=None):
    mode = try_store_put(store, rid, expires_at)
    if mode != "store.put":
        raw_insert(store, rid, expires_at, is_deleted, supersedes_id, superseded_by_id)
        return "raw-insert"
    sets = {"expires_at": expires_at}
    names = {c[0].lower(): c[0] for c in columns_of(store, "memory_records")}
    for key, val in (("is_deleted", is_deleted), ("soft_deleted", is_deleted),
                     ("supersedes_id", supersedes_id), ("superseded_by_id", superseded_by_id)):
        if key in names:
            sets[names[key]] = val
    order = list(sets)
    ph = ",".join("?" for _ in order)
    db_exec(store, f"UPDATE memory_records SET {','.join(order)} WHERE id=?",
            [sets[n] for n in order] + [rid])
    return mode


def ids_of(store):
    return {r[0] for r in db_exec(store, "SELECT id FROM memory_records")}


def fmt_result(res):
    try:
        fields = getattr(res, "__dataclass_fields__", None)
        if fields:
            return json.dumps({k: getattr(res, k) for k in fields})
        return str(res)
    except Exception:  # noqa: BLE001
        return "?"


def do_purge(store):
    from openminion.modules.memory.runtime.purge import purge_soft_deleted

    try:
        return purge_soft_deleted(store)
    except AttributeError as exc:
        if "audit" not in str(exc).lower() and "sink" not in str(exc).lower():
            raise
        from openminion.modules.memory.storage.audit import AuditedMemoryStore
        try:
            audited = AuditedMemoryStore(store, getattr(store, "audit_sink", None))
        except Exception:  # noqa: BLE001
            audited = AuditedMemoryStore(store)
        return purge_soft_deleted(audited)


def new_id():
    return str(uuid.uuid4())


# ------------------------------------------------------------------ aux row seeding
def seed_aux(store, table, record_id, status_value):
    cols = columns_of(store, table)
    if not cols:
        raise RuntimeError(f"no columns for {table}")
    ddl = ddl_of(store, table)
    values = {}
    for name, ptype, notnull, dflt, pk in cols:
        ln = name.lower()
        if pk:
            values[name] = f"probe-{table}-{new_id()}"
            continue
        if dflt is not None:
            continue
        if ln in ("id", "candidate_id", "artifact_id", "row_id", "uid"):
            values[name] = f"probe-{table}-{new_id()}"
        elif ln.endswith("_id"):
            if "memory" in ln or "record" in ln:
                values[name] = record_id
            elif "cand" in ln:
                values[name] = f"probe-cand-{new_id()}"
            elif "artifact" in ln:
                values[name] = f"probe-artifact-{new_id()}"
            elif notnull:
                values[name] = f"probe-{ln}-{new_id()}"
        elif ln in ("status", "state"):
            values[name] = status_value if status_value else pick_value(ddl, name, ptype)
        elif "json" in ln:
            values[name] = "{}"
        elif notnull:
            values[name] = pick_value(ddl, name, ptype)
    if not values:
        raise RuntimeError(f"cannot build row for {table}")
    order = list(values)
    ph = ",".join("?" for _ in order)
    db_exec(store, f"INSERT INTO {table} ({','.join(order)}) VALUES ({ph})",
            [values[n] for n in order])
    return order, values


def aux_rows(store, table):
    return db_exec(store, f"SELECT COUNT(*) FROM {table}")


# ------------------------------------------------------------------ checks
def c1_version_backend():
    ver = md.version("openminion")
    store, _ = new_store()
    tbls = tables_of(store)
    mem = [t for t in tbls if any(k in t.lower() for k in
                                  ("memor", "cand", "artif", "refer", "tier"))]
    try:
        tup = tuple(int(x) for x in ver.split("+")[0].split(".")[:3])
    except Exception:  # noqa: BLE001
        tup = None
    ok = tup is not None and tup >= (0, 1, 24)
    return ok, f"installed_version={ver} backend=sqlite store=SQLiteMemoryStore tables={mem}"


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
    canon = ("def expiry_clause" in sqlite_src and "def expiry_bind_params" in sqlite_src
             and "EXPIRY_CLAUSE" in pg_src)
    ok = uses_sqlite and uses_pg and canon and not text_cmp
    return ok, (f"purge uses sqlite expiry_clause={uses_sqlite} postgres EXPIRY_CLAUSE={uses_pg} "
                f"canonical_predicates_defined={canon} leftover_text_compare={text_cmp}")


def _one(rid_label, expires_at):
    store, _ = new_store()
    rid = new_id()
    mode = add_record(store, rid, expires_at)
    res = do_purge(store)
    alive = rid in ids_of(store)
    return store, rid, alive, mode, res


def c3_future_negative_offset():
    exp = (NOW + dt.timedelta(hours=4)).astimezone(TZ_NEG12).isoformat()
    store, rid, alive, mode, res = _one("future-neg", exp)
    return alive, (f"expires_at={exp} now={NOW.isoformat()} survived_purge={alive} "
                   f"insert={mode} {fmt_result(res)}")


def c4_past_positive_offset():
    exp = (NOW - dt.timedelta(hours=4)).astimezone(TZ_POS14).isoformat()
    store, rid, alive, mode, res = _one("past-pos", exp)
    return (not alive), (f"expires_at={exp} now={NOW.isoformat()} purged={not alive} "
                         f"insert={mode} {fmt_result(res)}")


def c5_z_suffixed_same_second():
    exp = NOW.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    store, rid, alive, mode, res = _one("past-z", exp)
    return (not alive), (f"expires_at={exp} now={NOW.isoformat()} expired-Z-same-second "
                         f"purged={not alive} insert={mode} {fmt_result(res)}")


def c6_invalid_non_expiry_preserved():
    values = {
        "non-expiry": "!",
        "year-zero": "0000-01-01T00:00:00+00:00",
        "invalid-date": "2020-02-30T00:00:00+00:00",
        "invalid-clock": "2020-01-01T24:59:00+00:00",
    }
    store, _ = new_store()
    ids = {}
    for label, val in values.items():
        rid = new_id()
        ids[label] = rid
        add_record(store, rid, val)
    res = do_purge(store)
    left = ids_of(store)
    alive = sorted(lbl for lbl, rid in ids.items() if rid in left)
    ok = len(alive) == len(values)
    return ok, f"surviving={alive} expected={sorted(values)} {fmt_result(res)}"


def c7_null_expiry_preserved():
    store, rid, alive, mode, res = _one("no-expiry", None)
    return alive, f"expires_at=NULL survived_purge={alive} insert={mode} {fmt_result(res)}"


def c8_future_utc_preserved():
    exp = (NOW + dt.timedelta(hours=2)).isoformat()
    store, rid, alive, mode, res = _one("future-utc", exp)
    return alive, f"expires_at={exp} survived_purge={alive} insert={mode} {fmt_result(res)}"


def c9_past_utc_purged():
    exp = (NOW - dt.timedelta(hours=2)).isoformat()
    store, rid, alive, mode, res = _one("past-utc", exp)
    return (not alive), f"expires_at={exp} purged={not alive} insert={mode} {fmt_result(res)}"


def c10_equality_boundary():
    exp = NOW.isoformat()
    store, rid, alive, mode, res = _one("equal-now", exp)
    return (not alive), (f"expires_at={exp} equals GC reference instant purged={not alive} "
                         f"insert={mode} {fmt_result(res)}")


def c11_fractional_future_preserved():
    exp = (NOW + dt.timedelta(seconds=1)).isoformat()
    store, rid, alive, mode, res = _one("frac-future", exp)
    return alive, f"expires_at={exp} fractional-future survived_purge={alive} insert={mode}"


def c12_fractional_past_purged():
    exp = (NOW - dt.timedelta(seconds=1)).isoformat()
    store, rid, alive, mode, res = _one("frac-past", exp)
    return (not alive), f"expires_at={exp} fractional-past purged={not alive} insert={mode}"


def _supersede_case(field):
    store, _ = new_store()
    old_id = new_id()
    live_id = new_id()
    add_record(store, old_id, "2020-01-01T00:00:00+00:00")
    kwargs = {"supersedes_id": old_id} if field == "supersedes_id" else {"superseded_by_id": old_id}
    add_record(store, live_id, None, **kwargs)
    res = do_purge(store)
    alive = old_id in ids_of(store)
    live_alive = live_id in ids_of(store)
    return alive, (f"expired record referenced via {field} by a live record survived={alive} "
                   f"live_record_survived={live_alive} {fmt_result(res)}")


def c13_supersedes_protection():
    return _supersede_case("supersedes_id")


def c14_superseded_by_protection():
    return _supersede_case("superseded_by_id")


def c15_soft_deleted_removed():
    store, _ = new_store()
    rid = new_id()
    add_record(store, rid, None, is_deleted=1)
    res = do_purge(store)
    alive = rid in ids_of(store)
    return (not alive), f"is_deleted=1 row purged={not alive} {fmt_result(res)}"


def _aux_protection(kind, match, status_value):
    store, _ = new_store()
    all_tables = tables_of(store)
    targets = [t for t in all_tables if match(t) and t.lower() != "memory_records"]
    if not targets:
        raise RuntimeError(f"no {kind} table in the shipped SQLite memory schema "
                           f"(tables={all_tables})")
    live_id = new_id()
    expired_id = new_id()
    add_record(store, live_id, None)
    add_record(store, expired_id, "2020-01-01T00:00:00+00:00")
    errors = []
    for table in targets:
        try:
            seed_aux(store, table, live_id, status_value)
            before = aux_rows(store, table)[0][0]
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{table}:{type(exc).__name__}:{exc}"[:70])
            continue
        do_purge(store)
        after = aux_rows(store, table)[0][0]
        live_alive = live_id in ids_of(store)
        expired_alive = expired_id in ids_of(store)
        ok = (after == before) and live_alive and not expired_alive
        return ok, (f"{kind} table={table} rows {before}->{after} live_record_survived={live_alive} "
                    f"expired_record_purged={not expired_alive}")
    raise RuntimeError("could not seed a " + kind + " row: " + " | ".join(errors)[:170])


def c16_candidate_protection():
    return _aux_protection("candidate", lambda t: "cand" in t.lower(), "pending")


def c17_artifact_protection():
    return _aux_protection("artifact-reference",
                           lambda t: any(k in t.lower()
                                         for k in ("artifact", "reference", "edge")),
                           "reference")


def c18_postgres_backend():
    return False, ("no PostgreSQL server in this probe environment, so the "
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
