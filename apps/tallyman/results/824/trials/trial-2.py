#!/usr/bin/env python3
"""DISCOVERY run: report the exact published API/schema of the SQLite memory store
and the purge runtime, so the real acceptance probe can drive them."""
from __future__ import annotations

import inspect
import json
import sqlite3
import tempfile
from pathlib import Path


def emit(cid, claim, ok, observed):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                 "observed": str(observed)[:300],
                                 "bug_specific": False, "scope": "here"},
                                ensure_ascii=False), flush=True)


def run(cid, claim, fn):
    try:
        ok, obs = fn()
    except Exception as exc:
        ok, obs = False, f"EXC {type(exc).__name__}: {exc}"
    emit(cid, claim, ok, obs)


def c1():
    from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore
    return True, inspect.signature(SQLiteMemoryStore.__init__)


def c2():
    from openminion.modules.memory.runtime.purge import purge_soft_deleted
    return True, inspect.signature(purge_soft_deleted)


def c3():
    import dataclasses
    from openminion.modules.memory.models import MemoryRecord
    names = [f.name for f in dataclasses.fields(MemoryRecord)]
    return True, f"MemoryRecord fields={names}"


def c4():
    from openminion.modules.memory.runtime import purge
    names = [n for n, _ in inspect.getmembers(purge, inspect.isfunction)]
    return True, f"purge module functions={names}"


def c5():
    from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore
    out = []
    tmp = tempfile.mkdtemp()
    for label, fn in (
        ("noargs", lambda: SQLiteMemoryStore()),
        ("Path", lambda: SQLiteMemoryStore(Path(tmp) / "m.db")),
        ("str", lambda: SQLiteMemoryStore(str(Path(tmp) / "m.db"))),
        ("dir-str", lambda: SQLiteMemoryStore(tmp)),
    ):
        try:
            s = fn()
            out.append(f"{label}:OK:{type(s).__name__}")
        except Exception as exc:
            out.append(f"{label}:{type(exc).__name__}:{exc}"[:60])
    return True, " | ".join(out)


def c6():
    from openminion.modules.memory.runtime import purge
    src = inspect.getsource(purge.purge_soft_deleted)
    return True, src[:290]


def c7():
    from openminion.modules.memory.runtime import purge
    fn = getattr(purge, "_sqlite_purgeable_ids", None)
    if fn is None:
        return False, "no _sqlite_purgeable_ids"
    return True, inspect.getsource(fn)[:290]


def c8():
    from openminion.modules.memory.runtime import purge
    for name in ("_postgres_purgeable_rows", "purge_soft_deleted"):
        fn = getattr(purge, name, None)
        if fn is not None and name == "_postgres_purgeable_rows":
            return True, inspect.getsource(fn)[:290]
    return False, "no _postgres_purgeable_rows"


def c9():
    from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore
    names = [n for n in dir(SQLiteMemoryStore)
             if not n.startswith("__") and any(k in n.lower() for k in
             ("put", "list", "search", "retrieve", "delete", "candidate", "artifact",
              "conn", "db", "init", "schema", "memory"))]
    return True, f"store methods={names}"


def c10():
    import openminion
    pkg = Path(openminion.__file__).resolve().parent
    src = (pkg / "modules" / "memory" / "runtime" / "purge.py").read_text("utf-8")
    i = src.find("def purge_soft_deleted")
    return True, src[i:i + 290] if i >= 0 else "not found"


def c11():
    from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore
    tmp = tempfile.mkdtemp()
    store = SQLiteMemoryStore(Path(tmp) / "m.db")
    conns = [n for n in dir(store) if "conn" in n.lower()]
    for n in conns:
        try:
            v = getattr(store, n)
            if isinstance(v, sqlite3.Connection):
                tables = [r[0] for r in v.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                return True, f"attr={n} tables={tables}"
        except Exception as exc:
            return False, f"attr={n} {type(exc).__name__}: {exc}"
    return False, f"no sqlite conn attr; conn-ish attrs={conns}"


def c12():
    from openminion.modules.memory.storage.sqlite.store import SQLiteMemoryStore
    tmp = tempfile.mkdtemp()
    store = SQLiteMemoryStore(Path(tmp) / "m.db")
    conn = None
    for n in dir(store):
        try:
            v = getattr(store, n)
        except Exception:
            continue
        if isinstance(v, sqlite3.Connection):
            conn = v
            break
    if conn is None:
        return False, "no conn"
    ddl = conn.execute(
        "SELECT sql FROM sqlite_master WHERE name='memory_records'").fetchone()
    cols = [(r[1], r[2], r[3], r[4], r[5]) for r in
            conn.execute("PRAGMA table_info(memory_records)").fetchall()]
    return True, f"ddl={str(ddl[0])[:120]} cols={cols}"


def main():
    run("d1", "SQLiteMemoryStore constructor signature", c1)
    run("d2", "purge_soft_deleted signature", c2)
    run("d3", "MemoryRecord fields", c3)
    run("d4", "purge module function names", c4)
    run("d5", "SQLiteMemoryStore construction attempts", c5)
    run("d6", "purge_soft_deleted source head", c6)
    run("d7", "_sqlite_purgeable_ids source head", c7)
    run("d8", "_postgres_purgeable_rows source head", c8)
    run("d9", "SQLiteMemoryStore relevant methods", c9)
    run("d10", "purge.py purge_soft_deleted source text", c10)
    run("d11", "sqlite schema tables of the store", c11)
    run("d12", "memory_records DDL and columns", c12)
    print("DONE")


if __name__ == "__main__":
    main()
