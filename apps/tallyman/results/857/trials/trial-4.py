#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #857.

SQLiteSessionStore(":memory:") created an mkdtemp'd "openminion-session-store-*"
directory; close() never removed it, and a failed __init__ after the temp root
was created leaked it too (leaving the record store open as well).

Acceptance items from the maintainer note:
  A1 identify the installed package version/artifact
  A2 memory-store create/close removes the temp dir
  A3 repeated close is idempotent and the owned reference is released
  A4 owned construction-failure cleanup (temp dir + record store)
  A5 caller-supplied persistent path is untouched by close()
  A6 deletion failure followed by a later explicit close still cleans up
  A7 live PostgreSQL qualification is not available here (env-missing)
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import socket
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
            ok, observed = fn()
    except Exception as exc:  # noqa: BLE001 - the probe must keep going
        ok, observed = False, f"exception: {type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)


def _store_cls():
    from openminion.modules.session.storage.store import SQLiteSessionStore

    return SQLiteSessionStore


class _MkdtempSpy:
    """Records temp dirs created by the store under test (no global scanning)."""

    def __init__(self):
        self.paths = []

    def __enter__(self):
        self._orig = tempfile.mkdtemp

        def spy(*args, **kwargs):
            path = self._orig(*args, **kwargs)
            self.paths.append(Path(path))
            return path

        tempfile.mkdtemp = spy
        return self

    def __exit__(self, *exc):
        tempfile.mkdtemp = self._orig
        return False

    def owned(self):
        return [p for p in self.paths if p.name.startswith(PREFIX)]


# --- A1: identify the published artifact under test -------------------------
def c_artifact():
    import openminion.modules.session.storage.store as store_mod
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
    cls = _store_cls()
    stages = [
        n
        for n in (
            "_migrate",
            "_finalize_module_metadata",
            "_initialize_store_components",
        )
        if hasattr(cls, n)
    ]
    if not stages:
        return False, "no injectable init stage found"
    summary = []
    all_ok = True
    for stage in stages:
        original = getattr(cls, stage)
        spy = _MkdtempSpy()

        def boom(*args, **kwargs):
            raise RuntimeError("probe-injected init failure at " + stage)

        setattr(cls, stage, boom)
        exc = None
        try:
            with spy:
                cls(":memory:")
        except Exception as err:  # noqa: BLE001
            exc = err
        finally:
            setattr(cls, stage, original)

        raised = type(exc).__name__ if exc is not None else None
        owned = spy.owned()
        leaked = [p.name for p in owned if p.exists()]
        inst = None
        tb = exc.__traceback__ if exc is not None else None
        while tb is not None:
            cand = tb.tb_frame.f_locals.get("self")
            if isinstance(cand, cls):
                inst = cand
            tb = tb.tb_next
        conn = getattr(inst, "_conn", None) if inst is not None else None
        if conn is None:
            conn_state = "none"
        else:
            try:
                conn.execute("select 1")
                conn_state = "open"
            except Exception:  # noqa: BLE001
                conn_state = "closed"
        stage_ok = (
            raised is not None
            and bool(owned)
            and not leaked
            and conn_state != "open"
        )
        all_ok = all_ok and stage_ok
        summary.append(
            f"{stage}:raised={raised}/leaked={len(leaked)}/conn={conn_state}"
        )
    return all_ok, " | ".join(summary)


# --- A5: caller-supplied persistent path must survive close() ---------------
def c_persistent_path():
    cls = _store_cls()
    work = Path(tempfile.mkdtemp(prefix="probe-persist-"))
    db = work / "session.db"
    spy = _MkdtempSpy()
    store = None
    with spy:
        store = cls(str(db))
    created = spy.owned()
    existed = db.exists()
    temp_attr = getattr(store, "_temp_root", None)
    owned_attr = getattr(store, "_owned_temp_root", None)
    store.close()
    db_after = db.exists()
    dir_after = work.exists()
    still_there = [p.name for p in created if p.exists()]
    ok = (
        existed
        and db_after
        and dir_after
        and not created
        and not still_there
        and temp_attr is None
    )
    return ok, (
        f"db_exists_after_close={int(db_after)} caller_dir_intact={int(dir_after)} "
        f"session_temp_dirs_created={len(created)} "
        f"store_temp_root={temp_attr} owned_temp_root={owned_attr}"
    )


# --- A6: deletion failure followed by a later explicit close ---------------
def c_delete_failure_then_later_close():
    store = _store_cls()(":memory:")
    try:
        root = Path(getattr(store, "_temp_root"))
        real_rmtree = shutil.rmtree
        state = {"failed": False}

        def failing_rmtree(path, *args, **kwargs):
            try:
                same = os.path.abspath(str(path)) == os.path.abspath(str(root))
            except Exception:  # noqa: BLE001
                same = False
            if same and not state["failed"]:
                state["failed"] = True
                raise OSError(13, "Permission denied", str(path))
            return real_rmtree(path, *args, **kwargs)

        err1 = None
        shutil.rmtree = failing_rmtree
        try:
            store.close()
        except Exception as exc:  # noqa: BLE001
            err1 = type(exc).__name__
        finally:
            shutil.rmtree = real_rmtree
        survived = root.exists()
        err2 = None
        try:
            store.close()
        except Exception as exc:  # noqa: BLE001
            err2 = type(exc).__name__
        gone = not root.exists()
        return (gone and err2 is None), (
            f"first_close_error={err1} dir_survived_failed_delete={int(survived)} "
            f"later_close_error={err2} removed_after_later_close={int(gone)}"
        )
    finally:
        with contextlib.suppress(Exception):
            store.close()


# --- A7: live PostgreSQL qualification is not possible here -----------------
def c_postgres_live():
    sock = socket.socket()
    sock.settimeout(1.5)
    try:
        sock.connect(("127.0.0.1", 5432))
        state = "port-reachable"
    except OSError as exc:
        state = type(exc).__name__
    finally:
        sock.close()
    return False, f"live PostgreSQL unavailable ({state} on 127.0.0.1:5432)"


def main():
    check(
        "c1",
        "The published openminion package version and artifact under test are identified.",
        c_artifact,
        bug_specific=False,
    )
    check(
        "c2",
        "SQLiteSessionStore(':memory:').close() removes the owned openminion-session-store-* temp directory.",
        c_close_removes_temp,
        bug_specific=True,
    )
    check(
        "c3",
        "A repeated close() is idempotent and the store releases its owned temp-root reference.",
        c_repeated_close,
        bug_specific=True,
    )
    check(
        "c4",
        "A failed __init__ after the temp root was created cleans up the owned temp directory and the record store.",
        c_construction_failure_cleanup,
        bug_specific=True,
    )
    check(
        "c5",
        "A caller-supplied persistent database path is not deleted by close() and creates no session temp directory.",
        c_persistent_path,
        bug_specific=False,
    )
    check(
        "c6",
        "When temp-directory deletion fails, a later explicit close() still removes the temp directory.",
        c_delete_failure_then_later_close,
        bug_specific=True,
    )
    check(
        "c7",
        "Live PostgreSQL-backed session store cleanup would require a real PostgreSQL server.",
        c_postgres_live,
        bug_specific=False,
        scope="env-missing",
    )
    print("DONE")


if __name__ == "__main__":
    main()
