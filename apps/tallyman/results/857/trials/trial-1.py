#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #857.

SQLiteSessionStore(":memory:").close() leaked the mkdtemp'd
"openminion-session-store-*" directory; construction failures after the
temp root was created also leaked it.

Acceptance items from the maintainer note:
  A1 identify the installed package version/artifact
  A2 memory-store create/close removes the temp dir
  A3 repeated close is idempotent
  A4 owned construction-failure cleanup (no leak when __init__ fails)
  A5 caller-supplied persistent path is untouched by close()
  A6 deletion failure followed by a later explicit close still cleans up
  A7 live PostgreSQL qualification is not available here (env-missing)
"""
from __future__ import annotations

import contextlib
import glob
import io
import json
import os
import shutil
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
    except Exception as exc:  # noqa: BLE001 - probe must keep going
        ok, observed = False, f"exception: {type(exc).__name__}: {exc}"
    tail = buf.getvalue().strip().splitlines()
    extra = (" | " + tail[-1][:100]) if tail else ""
    emit(cid, claim, ok, str(observed) + extra, bug_specific, scope)


def _scan_roots():
    roots = []
    cands = [tempfile.gettempdir(), os.getcwd()]
    for var in ("OPENMINION_DATA_ROOT", "OPENMINION_HOME", "HOME"):
        val = os.environ.get(var)
        if val:
            cands.append(val)
    for cand in cands:
        try:
            roots.append(str(Path(cand).resolve()))
        except OSError:
            roots.append(str(cand))
    return roots


def _temp_store_dirs():
    found = set()
    for root in _scan_roots():
        for p in glob.glob(os.path.join(root, PREFIX + "*")):
            try:
                found.add(str(Path(p).resolve()))
            except OSError:
                found.add(os.path.abspath(p))
    return found


def _new_store():
    from openminion.modules.session.storage.store import SQLiteSessionStore

    return SQLiteSessionStore(":memory:")


# --- A1: identify the published artifact under test -------------------------
def c_version():
    import openminion
    from importlib import metadata

    ver = None
    for dist_name in ("openminion", "openminion-session"):
        try:
            ver = metadata.version(dist_name)
            break
        except Exception:  # noqa: BLE001
            continue
    if ver is None:
        ver = getattr(openminion, "__version__", None)
    mod = sys.modules.get("openminion.modules.session.storage.store")
    path = str(getattr(mod, "__file__", "?")) if mod is not None else "?"
    ok = bool(ver) and "openminion" in path
    return ok, f"installed openminion=={ver} store_module={path}"


# --- A2: memory store create/close must not leak the temp dir ---------------
def c_close_removes_temp():
    store = _new_store()
    try:
        root = getattr(store, "_temp_root", None)
        if root is None:
            return False, "store._temp_root is None - no temp root to test"
        root = Path(root)
        created = root.exists() and root.name.startswith(PREFIX)
        store.close()
        after = root.exists()
        return (created and not after), (
            f"temp_root={root.name} existed_before_close={created} "
            f"exists_after_close={after}"
        )
    finally:
        with contextlib.suppress(Exception):
            store.close()


# --- A3: repeated close is idempotent ---------------------------------------
def c_repeated_close():
    store = _new_store()
    try:
        root = Path(getattr(store, "_temp_root"))
        store.close()
        first_absent = not root.exists()
        err = None
        try:
            store.close()
        except Exception as exc:  # noqa: BLE001
            err = f"{type(exc).__name__}: {exc}"
        second_absent = not root.exists()
        return (first_absent and second_absent and err is None), (
            f"absent_after_first_close={first_absent} "
            f"absent_after_second_close={second_absent} second_close_error={err}"
        )
    finally:
        with contextlib.suppress(Exception):
            store.close()


# --- A4: the owned temp root reference is released on close ------------------
def c_reference_released():
    store = _new_store()
    try:
        root = Path(getattr(store, "_temp_root"))
        store.close()
        temp_attr = getattr(store, "_temp_root", None)
        owned_attr = getattr(store, "_owned_temp_root", None)
        released = owned_attr is None and (
            temp_attr is None or not Path(temp_attr).exists()
        )
        return released, (
            f"_temp_root={temp_attr!r} _owned_temp_root={owned_attr!r} "
            f"dir_exists={root.exists()}"
        )
    finally:
        with contextlib.suppress(Exception):
            store.close()


# --- A5: failed construction after temp root creation must clean up ---------
def c_construction_failure_cleanup():
    from openminion.modules.session.storage.store import SQLiteSessionStore

    before = _temp_store_dirs()
    target = None
    for name in (
        "_migrate",
        "_finalize_module_metadata",
        "_initialize_store_components",
    ):
        if hasattr(SQLiteSessionStore, name):
            target = name
            break
    if target is None:
        return False, (
            "no injection point among _migrate/_finalize_module_metadata/"
            "_initialize_store_components"
        )
    original = getattr(SQLiteSessionStore, target)

    def boom(*args, **kwargs):
        raise RuntimeError("probe-injected init failure at " + target)

    setattr(SQLiteSessionStore, target, boom)
    raised = None
    try:
        SQLiteSessionStore(":memory:")
    except Exception as exc:  # noqa: BLE001
        raised = type(exc).__name__
    finally:
        setattr(SQLiteSessionStore, target, original)
    leaked = sorted(_temp_store_dirs() - before)
    return (raised is not None and not leaked), (
        f"injected_failure_at={target} init_raised={raised} "
        f"leftover_dirs={[Path(p).name for p in leaked]}"
    )


# --- A6: caller-supplied persistent path must survive close() ---------------
def c_persistent_path_untouched():
    from openminion.modules.session.storage.store import SQLiteSessionStore

    work = Path(tempfile.mkdtemp(prefix="probe-persist-"))
    db = work / "session.db"
    before = _temp_store_dirs()
    store = SQLiteSessionStore(str(db))
    created_temp = sorted(_temp_store_dirs() - before)
    existed_after_create = db.exists()
    parent_exists_before = work.exists()
    store.close()
    db_after = db.exists()
    parent_after = work.exists()
    leftover = sorted(_temp_store_dirs() - before)
    ok = (
        not created_temp
        and not leftover
        and parent_exists_before
        and parent_after
        and db_after == existed_after_create
    )
    return ok, (
        f"db={db.name} existed_after_create={existed_after_create} "
        f"db_exists_after_close={db_after} caller_dir_intact={parent_after} "
        f"temp_dirs_created={created_temp}"
    )


# --- A7: deletion failure followed by a later explicit close ---------------
def c_delete_failure_then_later_close():
    store = _new_store()
    try:
        root = Path(getattr(store, "_temp_root"))
        real_rmtree = shutil.rmtree
        state = {"failed": False}

        def failing(path, *args, **kwargs):
            if not state["failed"] and os.path.abspath(str(path)) == os.path.abspath(
                str(root)
            ):
                state["failed"] = True
                raise OSError(13, "Permission denied", str(path))
            return real_rmtree(path, *args, **kwargs)

        first_err = None
        shutil.rmtree = failing
        try:
            store.close()
        except Exception as exc:  # noqa: BLE001
            first_err = f"{type(exc).__name__}: {exc}"
        finally:
            shutil.rmtree = real_rmtree
        survived = root.exists()
        second_err = None
        try:
            store.close()
        except Exception as exc:  # noqa: BLE001
            second_err = f"{type(exc).__name__}: {exc}"
        gone = not root.exists()
        return (gone and second_err is None), (
            f"first_close_error={first_err} dir_survived_failed_delete={survived} "
            f"second_close_error={second_err} dir_after_later_close_exists={not gone}"
        )
    finally:
        with contextlib.suppress(Exception):
            store.close()


# --- A8: live PostgreSQL qualification is not possible here -----------------
def c_postgres_live():
    import socket

    sock = socket.socket()
    sock.settimeout(1.5)
    reason = ""
    reachable = False
    try:
        sock.connect(("127.0.0.1", 5432))
        reachable = True
    except OSError as exc:
        reason = f"{type(exc).__name__}: {exc}"
    finally:
        sock.close()
    return False, (
        f"no live PostgreSQL server on 127.0.0.1:5432 ({reason or 'reachable'})"
        if not reachable
        else "PostgreSQL port reachable but this probe does not run live PostgreSQL qualification"
    )


def main():
    check(
        "c1",
        "The installed published openminion artifact/version is identified for this release.",
        c_version,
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
        "A repeated close() on a memory store is idempotent: no exception and no temp directory left behind.",
        c_repeated_close,
        bug_specific=True,
    )
    check(
        "c4",
        "After close() the store no longer holds an owned reference to the removed temp directory.",
        c_reference_released,
        bug_specific=True,
    )
    check(
        "c5",
        "A failed __init__ after the temp root was created cleans up the owned temp directory instead of leaking it.",
        c_construction_failure_cleanup,
        bug_specific=True,
    )
    check(
        "c6",
        "A caller-supplied persistent database path is not deleted or replaced by close() and creates no temp dir.",
        c_persistent_path_untouched,
        bug_specific=False,
    )
    check(
        "c7",
        "When temp-directory deletion fails, a later explicit close() still removes the temp directory.",
        c_delete_failure_then_later_close,
        bug_specific=True,
    )
    check(
        "c8",
        "Live PostgreSQL-backed session store cleanup would require a real PostgreSQL server.",
        c_postgres_live,
        bug_specific=False,
        scope="env-missing",
    )
    print("DONE")


if __name__ == "__main__":
    main()
