#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #857 (R_PREV 0.1.24 -> R_FIX 0.1.25).

SQLiteSessionStore(":memory:") created an mkdtemp'd "openminion-session-store-*"
directory; close() never removed it, and a failed __init__ after the temp root
was created leaked it too (leaving the record store open as well).

Acceptance items from the maintainer note:
  A1 identify the installed package version/artifact
  A2 memory-store create/close removes the owned temp dir
  A3 repeated close is idempotent and the owned reference is released
  A4 owned construction-failure cleanup (temp dir removed + record store closed)
  A5 caller-supplied persistent path is untouched by close()
  A6 deletion failure followed by a later explicit close still cleans up
  A7 live PostgreSQL qualification (unavailable here -> env-missing)
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import socket
import sqlite3
import sys
import tempfile
from pathlib import Path

PREFIX = "openminion-session-store-"


def emit(cid, claim, ok, observed, bug_specific, scope="here"):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed).replace("\n", " ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    sys.stdout.write("CHECK " + json.dumps(rec, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def check(cid, claim, fn, bug_specific, scope="here"):
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            result = fn()
    except Exception as exc:  # noqa: BLE001 - probe must keep going
        result = (False, f"exception: {type(exc).__name__}: {exc}")
    if isinstance(result, tuple) and len(result) == 3:
        ok, observed, scope = result
    else:
        ok, observed = result
    emit(cid, claim, ok, observed, bug_specific, scope)


def _store_mod():
    import openminion.modules.session.storage.store as store_mod

    return store_mod


def _store_cls():
    return _store_mod().SQLiteSessionStore


def _short(value):
    if value is None:
        return "None"
    try:
        return Path(value).name
    except Exception:  # noqa: BLE001
        return str(value)[:60]


class _MkdtempSpy:
    """Records temp dirs created by the store under test (no global scanning)."""

    def __init__(self, extra_modules=()):
        self.paths = []
        self._extra = [m for m in extra_modules if m is not None]
        self._saved = []

    def __enter__(self):
        self._orig = tempfile.mkdtemp

        def spy(*args, **kwargs):
            path = self._orig(*args, **kwargs)
            self.paths.append(Path(path))
            return path

        tempfile.mkdtemp = spy
        for mod in self._extra:
            if mod is not tempfile and hasattr(mod, "mkdtemp"):
                self._saved.append((mod, mod.mkdtemp))
                mod.mkdtemp = spy
        return self

    def __exit__(self, *exc):
        tempfile.mkdtemp = self._orig
        for mod, orig in self._saved:
            mod.mkdtemp = orig
        return False

    def owned(self):
        return [p for p in self.paths if p.name.startswith(PREFIX)]


def _iter_attr_values(obj, depth=2, seen=None):
    if seen is None:
        seen = set()
    if obj is None or id(obj) in seen:
        return
    seen.add(id(obj))
    values = []
    try:
        attrs = vars(obj)
    except Exception:  # noqa: BLE001
        attrs = None
    if isinstance(attrs, dict):
        values.extend(list(attrs.values()))
    for klass in type(obj).__mro__:
        slots = getattr(klass, "__slots__", ()) or ()
        if isinstance(slots, str):
            slots = (slots,)
        for name in slots:
            try:
                values.append(getattr(obj, name))
            except Exception:  # noqa: BLE001
                pass
    for value in values:
        yield value
        if depth > 1:
            yield from _iter_attr_values(value, depth - 1, seen)


def _alive(conn):
    try:
        conn.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return "closed"
    except Exception:  # noqa: BLE001
        return "unknown"
    return "open"


def _conn_state(obj):
    if obj is None:
        return "none"
    states = []
    for value in _iter_attr_values(obj, depth=2):
        if isinstance(value, sqlite3.Connection):
            states.append(_alive(value))
        elif "conn" in type(value).__name__.lower() and callable(
            getattr(value, "execute", None)
        ):
            states.append(_alive(value))
    if not states:
        return "none"
    return "+".join(sorted(set(states)))


# --- A1: identify the published artifact under test -------------------------
def c_artifact():
    store_mod = _store_mod()
    from importlib import metadata

    dist = ver = None
    for name in ("openminion", "openminion-session"):
        try:
            ver = metadata.version(name)
            dist = name
            break
        except Exception:  # noqa: BLE001
            continue
    mod_file = str(getattr(store_mod, "__file__", "") or "")
    ok = bool(ver) and "openminion" in mod_file
    return ok, f"{dist}=={ver} store={Path(mod_file).name}"


# --- A2: memory store create/close must not leak the temp dir ---------------
def c_close_removes_temp():
    store = _store_cls()(":memory:")
    try:
        root = getattr(store, "_temp_root", None)
        if root is None:
            return False, "no _temp_root attribute on the store"
        root = Path(root)
        prefix_ok = root.name.startswith(PREFIX)
        existed = root.exists()
        store.close()
        after = root.exists()
        return bool(prefix_ok and existed and not after), (
            f"prefix_ok={int(prefix_ok)} existed={int(existed)} "
            f"exists_after_close={int(after)}"
        )
    finally:
        with contextlib.suppress(Exception):
            store.close()


# --- A3: repeated close is idempotent and the owned reference is released ---
def c_repeated_close():
    store = _store_cls()(":memory:")
    try:
        root = Path(getattr(store, "_temp_root"))
        store.close()
        absent1 = not root.exists()
        err = None
        try:
            store.close()
        except Exception as exc:  # noqa: BLE001
            err = type(exc).__name__
        absent2 = not root.exists()
        temp_attr = getattr(store, "_temp_root", None)
        owned_attr = getattr(store, "_owned_temp_root", None)
        released = owned_attr is None and (
            temp_attr is None or not Path(temp_attr).exists()
        )
        ok = absent1 and absent2 and err is None and released
        return ok, (
            f"absent_after_first={int(absent1)} absent_after_second={int(absent2)} "
            f"second_close_error={err} ref_released={int(released)}"
        )
    finally:
        with contextlib.suppress(Exception):
            store.close()


# --- A4: failed construction after temp-root creation must clean up ---------
def c_construction_failure_cleanup():
    store_mod = _store_mod()
    cls = store_mod.SQLiteSessionStore
    captured = {}
    orig_init = cls.__init__

    def wrapper(self, *args, **kwargs):
        try:
            return orig_init(self, *args, **kwargs)
        except BaseException:
            captured["obj"] = self
            raise

    candidates = [
        name
        for name in (
            "_migrate",
            "_finalize_module_metadata",
            "_initialize_store_components",
        )
        if hasattr(cls, name)
    ]
    if not candidates:
        import re

        try:
            import inspect

            src = inspect.getsource(cls.__init__)
        except Exception:  # noqa: BLE001
            src = ""
        candidates = [
            name
            for name in re.findall(r"self\.(_[A-Za-z0-9_]+)\(", src)
            if name
            not in ("_init_hybrid_store_and_temp_root", "_build_default_hybrid_store")
        ]

    segments = []
    ok_all = True
    saw_stage = False
    for stage in candidates:
        original = getattr(cls, stage, None)
        if original is None:
            continue

        def _boom(*args, **kwargs):
            raise RuntimeError(f"injected failure in {stage}")

        cls.__init__ = wrapper
        setattr(cls, stage, _boom)
        captured.clear()
        try:
            with _MkdtempSpy(extra_modules=[store_mod]) as spy:
                raised = None
                try:
                    cls(":memory:")
                except BaseException as exc:  # noqa: BLE001
                    raised = type(exc).__name__
                owned = spy.owned()
        finally:
            setattr(cls, stage, original)
            cls.__init__ = orig_init

        obj = captured.get("obj")
        if not owned:
            root = getattr(obj, "_temp_root", None)
            owned = [Path(root)] if root is not None else []
        if not owned:
            segments.append(f"{stage}:no_temp_root_created")
            continue
        saw_stage = True
        leaked = any(p.exists() for p in owned)
        conn = _conn_state(obj)
        segments.append(f"{stage}:raised={raised}/leaked={int(leaked)}/conn={conn}")
        if leaked or conn == "open":
            ok_all = False

    observed = " | ".join(segments)
    if not saw_stage:
        return False, f"no construction stage reached temp-root creation: {observed}"
    return ok_all, observed


# --- A5: caller-supplied persistent path must survive close() ---------------
def c_persistent_path():
    store_mod = _store_mod()
    caller_dir = Path(tempfile.mkdtemp(prefix="probe-caller-"))
    try:
        db = caller_dir / "sessions.db"
        with _MkdtempSpy(extra_modules=[store_mod]) as spy:
            store = _store_cls()(str(db))
            owned_created = spy.owned()
            close_err = None
            try:
                store.close()
            except Exception as exc:  # noqa: BLE001
                close_err = type(exc).__name__
        db_exists = db.exists()
        caller_intact = caller_dir.exists()
        session_dirs = len(owned_created)
        temp_attr = getattr(store, "_temp_root", None)
        owned_attr = getattr(store, "_owned_temp_root", None)
        ok = bool(db_exists and caller_intact and session_dirs == 0 and not close_err)
        return ok, (
            f"db_exists_after_close={int(db_exists)} "
            f"caller_dir_intact={int(caller_intact)} "
            f"session_temp_dirs_created={session_dirs} "
            f"store_temp_root={_short(temp_attr)} "
            f"owned_temp_root={_short(owned_attr)}"
        )
    finally:
        shutil.rmtree(caller_dir, ignore_errors=True)


# --- A6: a failed deletion must not block a later explicit close ------------
def c_delete_failure_then_close():
    store_mod = _store_mod()
    store = _store_cls()(":memory:")
    root = getattr(store, "_temp_root", None)
    if root is None:
        return False, "no _temp_root attribute on the store"
    root = Path(root)

    real_rmtree = shutil.rmtree
    mod_had = hasattr(store_mod, "rmtree")
    mod_rmtree = getattr(store_mod, "rmtree", None)

    def failing(path, *args, **kwargs):
        raise PermissionError(f"injected rmtree failure: {path}")

    shutil.rmtree = failing
    if mod_had:
        store_mod.rmtree = failing
    first_err = None
    try:
        store.close()
    except Exception as exc:  # noqa: BLE001
        first_err = type(exc).__name__
    finally:
        shutil.rmtree = real_rmtree
        if mod_had:
            store_mod.rmtree = mod_rmtree

    survived = root.exists()
    later_err = None
    try:
        store.close()
    except Exception as exc:  # noqa: BLE001
        later_err = type(exc).__name__
    removed = not root.exists()
    ok = bool(first_err and survived and later_err is None and removed)
    return ok, (
        f"first_close_error={first_err} "
        f"dir_survived_failed_delete={int(survived)} "
        f"later_close_error={later_err} "
        f"removed_after_later_close={int(removed)}"
    )


# --- A7: live PostgreSQL qualification is not available here ----------------
def c_postgres_live():
    try:
        with socket.create_connection(("127.0.0.1", 5432), timeout=2):
            pass
    except OSError as exc:
        return (
            False,
            f"live PostgreSQL unavailable ({type(exc).__name__} on 127.0.0.1:5432)",
            "env-missing",
        )
    try:
        import psycopg  # noqa: F401

        with psycopg.connect(
            "host=127.0.0.1 port=5432 dbname=postgres user=postgres connect_timeout=3",
            connect_timeout=3,
        ):
            pass
        return True, "live PostgreSQL connection succeeded on 127.0.0.1:5432", "here"
    except Exception as exc:  # noqa: BLE001
        return (
            False,
            f"live PostgreSQL unavailable ({type(exc).__name__}: {exc})"[:300],
            "env-missing",
        )


def main():
    check(
        "c1",
        "The published openminion artifact under test is identified by version and module.",
        c_artifact,
        bug_specific=False,
    )
    check(
        "c2",
        "Creating and closing an in-memory SQLiteSessionStore removes the owned "
        "'openminion-session-store-*' temporary directory.",
        c_close_removes_temp,
        bug_specific=True,
    )
    check(
        "c3",
        "Closing an in-memory SQLiteSessionStore twice is idempotent and releases the "
        "owned temporary-root reference.",
        c_repeated_close,
        bug_specific=True,
    )
    check(
        "c4",
        "A construction failure after the temporary root is created still removes that "
        "directory and closes the record store before re-raising.",
        c_construction_failure_cleanup,
        bug_specific=True,
    )
    check(
        "c5",
        "A caller-supplied persistent database path and its directory are untouched by "
        "close() and no owned session temp directory is created for it.",
        c_persistent_path,
        bug_specific=False,
    )
    check(
        "c6",
        "When removal of the owned temp directory fails, a later explicit close() "
        "still removes it.",
        c_delete_failure_then_close,
        bug_specific=True,
    )
    check(
        "c7",
        "Live PostgreSQL qualification of the session store (PostgreSQL-shaped injected "
        "stores are not live qualification).",
        c_postgres_live,
        bug_specific=False,
        scope="env-missing",
    )
    sys.stdout.write("DONE\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
