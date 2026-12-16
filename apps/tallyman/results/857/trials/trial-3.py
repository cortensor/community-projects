#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #857 (diagnostic trial 3)."""
from __future__ import annotations

import contextlib
import glob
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
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, f"exception: {type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)


def _scan_roots():
    roots = []
    for cand in [
        tempfile.gettempdir(),
        os.getcwd(),
        os.environ.get("OPENMINION_DATA_ROOT", ""),
        os.environ.get("OPENMINION_HOME", ""),
        os.environ.get("HOME", ""),
    ]:
        if not cand:
            continue
        try:
            roots.append(str(Path(cand).resolve()))
        except OSError:
            roots.append(str(cand))
    return roots


def _temp_store_dirs():
    found = {}
    for root in _scan_roots():
        for p in glob.glob(os.path.join(root, PREFIX + "*")):
            try:
                key = str(Path(p).resolve())
            except OSError:
                key = os.path.abspath(p)
            found[key] = root
    return found


def _store_cls():
    from openminion.modules.session.storage.store import SQLiteSessionStore

    return SQLiteSessionStore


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


def c_close_removes_temp():
    store = _store_cls()(":memory:")
    try:
        root = getattr(store, "_temp_root", None)
        if root is None:
            return False, "no _temp_root attribute"
        root = Path(root)
        prefix_ok = root.name.startswith(PREFIX)
        existed = root.exists()
        store.close()
        after = root.exists()
        return bool(prefix_ok and existed and not after), (
            f"prefix_ok={int(prefix_ok)} existed={int(existed)} after_close={int(after)}"
        )
    finally:
        with contextlib.suppress(Exception):
            store.close()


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
            f"absent1={int(absent1)} absent2={int(absent2)} err2={err} "
            f"ref_released={int(released)}"
        )
    finally:
        with contextlib.suppress(Exception):
            store.close()


def c_construction_failure_cleanup():
    import tempfile as tempfile_mod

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
    orig_mkdtemp = tempfile_mod.mkdtemp
    summary = []
    all_ok = True
    for stage in stages:
        original = getattr(cls, stage)
        created = []

        def spy(*args, _orig=orig_mkdtemp, **kwargs):
            p = _orig(*args, **kwargs)
            created.append(Path(p))
            return p

        def boom(*args, **kwargs):
            raise RuntimeError("probe-injected init failure at " + stage)

        tempfile_mod.mkdtemp = spy
        setattr(cls, stage, boom)
        exc = None
        try:
            cls(":memory:")
        except Exception as err:  # noqa: BLE001
            exc = err
        finally:
            setattr(cls, stage, original)
            tempfile_mod.mkdtemp = orig_mkdtemp

        raised = type(exc).__name__ if exc is not None else None
        owned = [p for p in created if p.name.startswith(PREFIX)]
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
        stage_ok = raised is not None and bool(owned) and not leaked and conn_state != "open"
        all_ok = all_ok and stage_ok
        summary.append(
            f"{stage}:raised={raised}/leaked={len(leaked)}/conn={conn_state}"
        )
    return all_ok, " | ".join(summary)


def c_persistent_path():
    cls = _store_cls()
    work = Path(tempfile.mkdtemp(prefix="probe-persist-"))
    db = work / "session.db"
    before = _temp_store_dirs()
    store = cls(str(db))
    mid = _temp_store_dirs()
    created = sorted(mid - before)
    existed = db.exists()
    temp_attr = getattr(store, "_temp_root", None)
    owned_attr = getattr(store, "_owned_temp_root", None)
    hybrid = getattr(store, "_hybrid_store", None)
    blob_root = getattr(hybrid, "blob_root", None)
    fallback_root = getattr(hybrid, "fallback_root", None)
    store.close()
    after = _temp_store_dirs()
    leftover = sorted(after - before)
    db_after = db.exists()
    dir_after = work.exists()
    obs = (
        f"db_exists={int(db_after)} caller_dir={int(dir_after)} "
        f"created={[Path(p).name for p in created]} "
        f"leftover={[Path(p).name for p in leftover]} "
        f"store_temp_root={temp_attr} owned={owned_attr} "
        f"blob_root={blob_root} fallback={fallback_root}"
    )
    ok = existed and db_after and dir_after and not created and not leftover
    return ok, obs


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
            f"err1={err1} survived={int(survived)} err2={err2} gone={int(gone)}"
        )
    finally:
        with contextlib.suppress(Exception):
            store.close()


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
    check("c1", "The published openminion package version and artifact under test are identified.", c_artifact, False)
    check("c2", "SQLiteSessionStore(':memory:').close() removes the owned openminion-session-store-* temp directory.", c_close_removes_temp, True)
    check("c3", "A repeated close() is idempotent and the store releases its owned temp-root reference.", c_repeated_close, True)
    check("c4", "A failed __init__ after the temp root was created cleans up the owned temp directory and record store.", c_construction_failure_cleanup, True)
    check("c5", "A caller-supplied persistent database path is not deleted by close() and creates no temp directory.", c_persistent_path, False)
    check("c6", "When temp-directory deletion fails, a later explicit close() still removes the temp directory.", c_delete_failure_then_later_close, True)
    check("c7", "Live PostgreSQL-backed session store cleanup would require a real PostgreSQL server.", c_postgres_live, False, scope="env-missing")
    print("DONE")


if __name__ == "__main__":
    main()
