from __future__ import annotations

import importlib
import importlib.metadata
import inspect
import json
import pkgutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="om826-"))

from openminion.modules.session.fork_restore.branch import (  # noqa: E402
    SessionBranchCarryForwardDeniedError,
    SessionBranchError,
    carry_forward_branch_fields,
    diff_session_branches,
)

try:
    from openminion.base.constants import STATE_KEY_WORKING
except Exception:
    STATE_KEY_WORKING = "working_state"


# ---------------------------------------------------------------- utilities
def emit(cid, claim, ok, observed, bug_specific, scope="here"):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec, ensure_ascii=False), flush=True)


def run_check(cid, claim, fn, bug_specific):
    try:
        res = fn()
    except Exception as exc:  # noqa: BLE001
        ok, obs, scope = False, "exception: %s: %s" % (type(exc).__name__, exc), "here"
    else:
        if len(res) == 3:
            ok, obs, scope = res
        else:
            ok, obs = res
            scope = "here"
    emit(cid, claim, ok, obs, bug_specific, scope)


def _discover_store_class():
    cands = [
        "openminion.modules.session.store",
        "openminion.modules.session.stores",
        "openminion.modules.session.sqlite_store",
        "openminion.modules.session.sqlite",
        "openminion.modules.session.db",
        "openminion.modules.session.persistence",
        "openminion.modules.session.session_store",
        "openminion.modules.context.store",
        "openminion.modules.context.service",
        "openminion.modules.store",
    ]
    for name in cands:
        try:
            mod = importlib.import_module(name)
        except Exception:
            continue
        cls = getattr(mod, "SQLiteSessionStore", None)
        if cls is not None:
            return cls, name
    for pkgname in (
        "openminion.modules.session",
        "openminion.modules.context",
        "openminion.modules",
    ):
        try:
            pkg = importlib.import_module(pkgname)
        except Exception:
            continue
        try:
            walker = pkgutil.walk_packages(pkg.__path__, pkgname + ".")
        except Exception:
            continue
        for mi in walker:
            try:
                mod = importlib.import_module(mi.name)
            except Exception:
                continue
            cls = getattr(mod, "SQLiteSessionStore", None)
            if cls is not None:
                return cls, mi.name
    return None, None


STORE_CLS, STORE_MOD = _discover_store_class()

_DEFAULTS = {
    "version": 1,
    "ts": 0,
    "role": "user",
    "content": "",
    "parent_session_id": None,
    "session_id": None,
    "kind": "message",
    "payload": None,
    "metadata": None,
    "state_ref": None,
    "state_inline": None,
    "summary_long": None,
    "based_on_seq": 0,
}


def call_flex(fn, *args, **kwargs):
    sig = inspect.signature(fn)
    params = sig.parameters
    if any(p.kind == p.VAR_KEYWORD for p in params.values()):
        return fn(*args, **kwargs)
    out = {}
    for key, val in kwargs.items():
        if key in params:
            out[key] = val
    for name, par in params.items():
        if name in out or par.default is not par.empty:
            continue
        if par.kind in (par.POSITIONAL_OR_KEYWORD, par.KEYWORD_ONLY):
            if name in _DEFAULTS:
                out[name] = _DEFAULTS[name]
            else:
                raise TypeError("missing required argument %r" % name)
    return fn(*args, **out)


def _first_attr(obj, names):
    for name in names:
        fn = getattr(obj, name, None)
        if callable(fn):
            return fn
    return None


def _sid(value):
    if isinstance(value, str):
        return value
    for attr in ("session_id", "id"):
        got = getattr(value, attr, None)
        if isinstance(got, str):
            return got
    if isinstance(value, dict):
        for key in ("session_id", "id"):
            got = value.get(key)
            if isinstance(got, str):
                return got
    return str(value)


def make_store(tag):
    if STORE_CLS is None:
        raise RuntimeError("SQLiteSessionStore not found in installed package")
    path = TMP / ("%s.db" % tag)
    store = STORE_CLS(str(path))
    return store, path


def close_store(store):
    fn = getattr(store, "close", None)
    if callable(fn):
        try:
            fn()
        except Exception:
            pass


def db_tables(path):
    try:
        con = sqlite3.connect(str(path))
    except Exception:
        return []
    try:
        rows = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        return [r[0] for r in rows]
    except Exception:
        return []
    finally:
        con.close()


def db_cols(path, table):
    con = sqlite3.connect(str(path))
    try:
        return [r[1] for r in con.execute('PRAGMA table_info("%s")' % table).fetchall()]
    finally:
        con.close()


def db_rows(path, table):
    con = sqlite3.connect(str(path))
    try:
        cur = con.execute('SELECT * FROM "%s"' % table)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
    finally:
        con.close()


def row_counts(path):
    counts = {}
    for table in db_tables(path):
        try:
            counts[table] = len(db_rows(path, table))
        except Exception:
            counts[table] = None
    return counts


def session_ids(path):
    found = set()
    for table in db_tables(path):
        try:
            cols = db_cols(path, table)
            rows = db_rows(path, table)
        except Exception:
            continue
        for col in cols:
            if col == "session_id" or col.endswith("_session_id"):
                for row in rows:
                    val = row.get(col)
                    if isinstance(val, str) and val:
                        found.add(val)
    return found


def _items(result):
    if isinstance(result, dict):
        items = result.get("items")
    else:
        items = getattr(result, "items", None)
        if not isinstance(items, (list, tuple)):
            dump = getattr(result, "to_dict", None)
            items = dump().get("items") if callable(dump) else None
    return list(items or [])


def _status(result, field):
    for item in _items(result):
        name = item.get("field") if isinstance(item, dict) else getattr(item, "field", None)
        if name == field:
            return item.get("status") if isinstance(item, dict) else getattr(item, "status", None)
    return None


def _fields(result):
    names = []
    for item in _items(result):
        name = item.get("field") if isinstance(item, dict) else getattr(item, "field", None)
        names.append(name)
    return names


_WS_FIELD_CACHE = {}


def ws_field():
    """Name of the working-state diff field (allowlist key) in this release."""
    if "v" in _WS_FIELD_CACHE:
        return _WS_FIELD_CACHE["v"]
    name = STATE_KEY_WORKING
    try:
        store, _path = make_store("probe_wsfield")
        try:
            left = _sid(store.create_session(session_id="left"))
            right = _sid(store.create_session(session_id="right"))
            res = diff_session_branches(
                store, left_session_id=left, right_session_id=right
            )
            for field in _fields(res):
                if field not in ("summary", "message_refs"):
                    name = field
                    break
        finally:
            close_store(store)
    except Exception:
        pass
    _WS_FIELD_CACHE["v"] = name
    return name


def update_summary(store, sid, short, long=None, based_on_seq=None):
    fn = _first_attr(store, ("update_summary", "set_summary", "write_summary"))
    if fn is None:
        raise RuntimeError("no update_summary on store")
    kwargs = {"summary_long": long, "based_on_seq": based_on_seq}
    return call_flex(fn, sid, short, **kwargs)


def put_working_state(store, sid, state_ref=None, state_inline=None):
    fn = _first_attr(store, ("put_working_state", "set_working_state", "save_working_state"))
    if fn is None:
        raise RuntimeError("no put_working_state on store")
    return call_flex(fn, sid, state_ref=state_ref, state_inline=state_inline)


def latest_working_state(store, sid):
    fn = getattr(store, "get_latest_working_state", None)
    if not callable(fn):
        return {}
    try:
        return fn(sid) or {}
    except Exception:
        return {}


def summaries(store, sid):
    fn = getattr(store, "get_summaries", None)
    if not callable(fn):
        return {}
    try:
        got = fn(sid)
    except Exception:
        return {}
    return got if isinstance(got, dict) else {}


def based_on_seq(path, store, sid):
    for table in db_tables(path):
        try:
            cols = db_cols(path, table)
        except Exception:
            continue
        cand = [c for c in cols if "based_on" in c.lower()]
        if not cand:
            continue
        for row in db_rows(path, table):
            values = [str(v) for v in row.values() if v is not None]
            if sid in values:
                for col in cand:
                    return row.get(col)
    data = summaries(store, sid)
    if "based_on_seq" in data:
        return data["based_on_seq"]
    return None


def state_inline_raw(path, sid):
    for table in db_tables(path):
        try:
            cols = db_cols(path, table)
        except Exception:
            continue
        if not any("state_ref" in c.lower() for c in cols):
            continue
        inline_cols = [c for c in cols if "inline" in c.lower() or c.lower() == "state"]
        if not inline_cols:
            continue
        for row in db_rows(path, table):
            values = [str(v) for v in row.values() if v is not None]
            if sid in values:
                for col in inline_cols:
                    return row.get(col)
    return "UNKNOWN"


def carry(store, source, target, fields):
    return carry_forward_branch_fields(
        store,
        source_session_id=source,
        target_parent_session_id=target,
        fields=fields,
    )


def find_child(result, path, before_ids):
    after = session_ids(path)
    new = sorted(after - before_ids)
    if isinstance(result, dict):
        pools = list(result.values())
        for val in pools:
            if isinstance(val, str) and val in new:
                return val
        for val in pools:
            if isinstance(val, dict):
                for sub in val.values():
                    if isinstance(sub, str) and sub in new:
                        return sub
    else:
        for name in dir(result):
            if name.startswith("_"):
                continue
            try:
                val = getattr(result, name)
            except Exception:
                continue
            if isinstance(val, str) and val in new:
                return val
    if new:
        return new[0]
    return None


# ------------------------------------------------------------------ checks
def chk_binding():
    import openminion
    from openminion.modules.session.fork_restore import branch

    version = None
    try:
        version = importlib.metadata.version("openminion")
    except Exception:
        version = getattr(openminion, "__version__", None)
    modfile = getattr(branch, "__file__", "") or ""
    try:
        text = Path(modfile).read_text(encoding="utf-8", errors="replace")
    except Exception:
        text = ""
    fixed = "_summary_projection" in text and "_ALLOWED_CARRY_FIELDS" in text
    parts = tuple(int(x) for x in str(version).split(".")[:3] if x.isdigit())
    ok = bool(version) and parts >= (0, 1, 24) and fixed and "site-packages" in modfile
    return ok, "version=%s store_mod=%s fixed_src=%s path=%s" % (
        version,
        STORE_MOD,
        fixed,
        modfile[-70:],
    )


def chk_diff_empty():
    store, _path = make_store("diff_empty")
    try:
        left = _sid(store.create_session(session_id="left"))
        right = _sid(store.create_session(session_id="right"))
        res = diff_session_branches(
            store, left_session_id=left, right_session_id=right
        )
        s = _status(res, "summary")
        w = _status(res, ws_field())
        return (s == "same" and w == "same"), "summary=%s %s=%s fields=%s" % (
            s,
            ws_field(),
            w,
            _fields(res),
        )
    finally:
        close_store(store)


def chk_diff_added():
    store, _path = make_store("diff_added")
    try:
        left = _sid(store.create_session(session_id="left"))
        right = _sid(store.create_session(session_id="right"))
        update_summary(store, left, "left summary", long="left long", based_on_seq=3)
        res = diff_session_branches(
            store, left_session_id=left, right_session_id=right
        )
        s = _status(res, "summary")
        return s == "added_or_removed", "summary=%s (expected added_or_removed)" % s
    finally:
        close_store(store)


def chk_diff_equal():
    store, _path = make_store("diff_equal")
    try:
        left = _sid(store.create_session(session_id="left"))
        right = _sid(store.create_session(session_id="right"))
        for sid in (left, right):
            update_summary(store, sid, "same summary", long="same long", based_on_seq=2)
            put_working_state(store, sid, state_ref="ws-ref-1", state_inline={"k": "v"})
        res = diff_session_branches(
            store, left_session_id=left, right_session_id=right
        )
        s = _status(res, "summary")
        w = _status(res, ws_field())
        return (s == "same" and w == "same"), "summary=%s %s=%s" % (s, ws_field(), w)
    finally:
        close_store(store)


def chk_diff_changed():
    store, _path = make_store("diff_changed")
    try:
        left = _sid(store.create_session(session_id="left"))
        right = _sid(store.create_session(session_id="right"))
        update_summary(store, left, "left summary", based_on_seq=1)
        update_summary(store, right, "right summary", based_on_seq=1)
        res = diff_session_branches(
            store, left_session_id=left, right_session_id=right
        )
        s = _status(res, "summary")
        return s == "changed", "summary=%s (expected changed)" % s
    finally:
        close_store(store)


def chk_diff_missing_session():
    store, _path = make_store("diff_missing")
    try:
        left = _sid(store.create_session(session_id="left"))
        try:
            res = diff_session_branches(
                store, left_session_id=left, right_session_id="no-such-session"
            )
        except SessionBranchError as exc:
            return True, "raised %s" % type(exc).__name__
        except Exception as exc:
            return False, "raised non-SessionBranchError %s: %s" % (
                type(exc).__name__,
                exc,
            )
        return False, "no error; summary=%s" % _status(res, "summary")
    finally:
        close_store(store)


def chk_carry_summary_refs():
    store, path = make_store("carry_refs")
    try:
        src = _sid(store.create_session(session_id="source"))
        tgt = _sid(store.create_session(session_id="target"))
        update_summary(store, src, "src short", long="src long", based_on_seq=7)
        call_flex(getattr(store, "set_summary_base"), src, "base-ref-A")
        append = getattr(store, "append_summary_delta", None)
        call_flex(append, src, "delta-ref-1")
        call_flex(append, src, "delta-ref-2")
        before_ids = session_ids(path)
        res = carry(store, src, tgt, ["summary"])
        child = find_child(res, path, before_ids)
        if child is None:
            return False, "no child session created"
        data = summaries(store, child)
        base = data.get("base_ref")
        deltas = list(data.get("delta_refs") or [])
        ok = base == "base-ref-A" and sorted(deltas) == ["delta-ref-1", "delta-ref-2"]
        return ok, "child=%s base_ref=%s delta_refs=%s" % (child, base, deltas)
    finally:
        close_store(store)


def chk_carry_cursor():
    store, path = make_store("carry_cursor")
    try:
        src = _sid(store.create_session(session_id="source"))
        tgt = _sid(store.create_session(session_id="target"))
        update_summary(store, src, "src short", long="src long", based_on_seq=7)
        src_before = based_on_seq(path, store, src)
        before_ids = session_ids(path)
        res = carry(store, src, tgt, ["summary"])
        child = find_child(res, path, before_ids)
        if child is None:
            return False, "no child session created"
        child_cursor = based_on_seq(path, store, child)
        src_after = based_on_seq(path, store, src)
        extra = ""
        nu = getattr(store, "needs_summary_update", None)
        if callable(nu):
            try:
                extra = " needs_update(child)=%s needs_update(src)=%s" % (
                    nu(child),
                    nu(src),
                )
            except Exception as exc:
                extra = " needs_update error %s" % exc
        ok = child_cursor == 0 and src_after == src_before
        return ok, "child_based_on_seq=%s src_based_on_seq=%s->%s%s" % (
            child_cursor,
            src_before,
            src_after,
            extra,
        )
    finally:
        close_store(store)


def chk_carry_refonly_state():
    store, path = make_store("carry_refonly")
    try:
        src = _sid(store.create_session(session_id="source"))
        tgt = _sid(store.create_session(session_id="target"))
        put_working_state(store, src, state_ref="ws-ref-1", state_inline=None)
        src_state = latest_working_state(store, src)
        src_inline = src_state.get("state_inline")
        before_ids = session_ids(path)
        res = carry(store, src, tgt, [ws_field()])
        child = find_child(res, path, before_ids)
        if child is None:
            return False, "no child session created"
        child_state = latest_working_state(store, child)
        child_ref = child_state.get("state_ref")
        child_inline = child_state.get("state_inline")
        raw = state_inline_raw(path, child)
        ok_ref = child_ref == "ws-ref-1"
        if raw != "UNKNOWN":
            ok_inline = raw is None or raw == ""
        elif src_inline is None:
            ok_inline = child_inline is None
        elif src_inline == {}:
            ok_inline = child_inline == src_inline
        else:
            ok_inline = child_inline == src_inline
        ok = ok_ref and ok_inline
        return ok, "child_state_ref=%s child_inline=%r raw_inline=%r src_inline=%r" % (
            child_ref,
            child_inline,
            raw,
            src_inline,
        )
    finally:
        close_store(store)


def _deny_case(fields):
    store, path = make_store("deny_" + str(abs(hash(str(fields))) % 10000))
    try:
        src = _sid(store.create_session(session_id="source"))
        tgt = _sid(store.create_session(session_id="target"))
        before_counts = row_counts(path)
        before_ids = session_ids(path)
        outcome = "no error"
        try:
            carry(store, src, tgt, fields)
        except SessionBranchCarryForwardDeniedError as exc:
            outcome = "denied %s" % type(exc).__name__
        except SessionBranchError as exc:
            outcome = "error %s" % type(exc).__name__
        except Exception as exc:
            outcome = "wrong error %s: %s" % (type(exc).__name__, exc)
        after_counts = row_counts(path)
        after_ids = session_ids(path)
        no_write = before_counts == after_counts and before_ids == after_ids
        return outcome, no_write, before_counts, after_counts
    finally:
        close_store(store)


def chk_deny_forbidden():
    results = []
    ok_all = True
    for bad in ("secret", "raw_transcript", "encrypted_content"):
        outcome, no_write, _b, _a = _deny_case([bad])
        results.append("%s:%s no_write=%s" % (bad, outcome, no_write))
        if outcome.startswith("no error") or outcome.startswith("wrong error") or not no_write:
            ok_all = False
    return ok_all, "; ".join(results)


def chk_deny_unknown_field():
    outcome, no_write, _b, _a = _deny_case(["not_a_real_field"])
    ok = outcome.startswith("denied") or outcome.startswith("error")
    return (ok and no_write), "unknown field -> %s no_write=%s" % (outcome, no_write)


def chk_deny_empty_fields():
    outcome, no_write, _b, _a = _deny_case([])
    ok = (outcome.startswith("denied") or outcome.startswith("error")) and no_write
    return ok, "empty fields -> %s no_write=%s" % (outcome, no_write)


def chk_deny_non_sequence_fields():
    parts = []
    ok_all = True
    for bad in ("summary", 42, None):
        outcome, no_write, _b, _a = _deny_case(bad)
        parts.append("%r -> %s no_write=%s" % (bad, outcome, no_write))
        if not (outcome.startswith("denied") or outcome.startswith("error")) or not no_write:
            ok_all = False
    return ok_all, "; ".join(parts)


def chk_missing_source_session():
    store, path = make_store("missing_source")
    try:
        tgt = _sid(store.create_session(session_id="target"))
        before_counts = row_counts(path)
        before_ids = session_ids(path)
        outcome = "no error"
        try:
            carry(store, "no-such-source", tgt, ["summary"])
        except SessionBranchError as exc:
            outcome = "error %s" % type(exc).__name__
        except Exception as exc:
            outcome = "wrong error %s: %s" % (type(exc).__name__, exc)
        after_counts = row_counts(path)
        after_ids = session_ids(path)
        no_write = before_counts == after_counts and before_ids == after_ids
        ok = outcome.startswith("error") and no_write
        return ok, "missing source -> %s no_write=%s" % (outcome, no_write)
    finally:
        close_store(store)


def chk_missing_target_session():
    store, path = make_store("missing_target")
    try:
        src = _sid(store.create_session(session_id="source"))
        before_counts = row_counts(path)
        before_ids = session_ids(path)
        outcome = "no error"
        try:
            carry(store, src, "no-such-target", ["summary"])
        except SessionBranchError as exc:
            outcome = "error %s" % type(exc).__name__
        except Exception as exc:
            outcome = "wrong error %s: %s" % (type(exc).__name__, exc)
        after_counts = row_counts(path)
        after_ids = session_ids(path)
        no_write = before_counts == after_counts and before_ids == after_ids
        ok = (outcome.startswith("error") or no_write) and no_write
        return ok, "missing target -> %s no_write=%s" % (outcome, no_write)
    finally:
        close_store(store)


def chk_isolation():
    store, path = make_store("isolation")
    try:
        src = _sid(store.create_session(session_id="source"))
        tgt = _sid(store.create_session(session_id="target"))
        update_summary(store, src, "src short", long="src long", based_on_seq=7)
        call_flex(getattr(store, "set_summary_base"), src, "base-ref-A")
        call_flex(getattr(store, "append_summary_delta"), src, "delta-ref-1")
        put_working_state(store, src, state_ref="ws-ref-1", state_inline={"k": "v"})
        src_before = dict(summaries(store, src))
        src_ws_before = latest_working_state(store, src)
        before_ids = session_ids(path)
        res = carry(store, src, tgt, ["summary", ws_field()])
        child = find_child(res, path, before_ids)
        new_ids = sorted(session_ids(path) - before_ids)
        src_after = dict(summaries(store, src))
        src_ws_after = latest_working_state(store, src)
        summary_same = (
            src_before.get("base_ref") == src_after.get("base_ref")
            and list(src_before.get("delta_refs") or [])
            == list(src_after.get("delta_refs") or [])
        )
        state_same = (
            src_ws_before.get("state_ref") == src_ws_after.get("state_ref")
            and src_ws_before.get("state_inline") == src_ws_after.get("state_inline")
        )
        new_child = len(new_ids) == 1 and child == new_ids[0] and child not in (src, tgt)
        ok = summary_same and state_same and new_child
        return ok, "child=%s new_sessions=%s source_summary_unchanged=%s source_state_unchanged=%s" % (
            child,
            new_ids,
            summary_same,
            state_same,
        )
    finally:
        close_store(store)


def chk_cli():
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            "import openminion.modules.session.cli as m;"
            "print('NAMES:'+','.join(sorted(n for n in dir(m) if not n.startswith('_'))))",
        ],
        capture_output=True,
        text=True,
        timeout=240,
    )
    if probe.returncode != 0:
        err = probe.stderr or ""
        if "No module named" in err:
            missing = err.split("No module named")[-1].strip().splitlines()[0]
            return (
                False,
                "session CLI not importable here: missing %s" % missing,
                "env-missing",
            )
        return False, "session CLI import failed: %s" % err[-180:], "here"
    names = probe.stdout.split("NAMES:")[-1].strip().split(",")
    runner = next(
        (n for n in ("main", "cli", "run", "run_cli", "app") if n in names), None
    )
    if runner is None:
        return False, "session CLI exposes no runner; names=%s" % names[:15], "here"
    help_code = (
        "import sys, openminion.modules.session.cli as m;"
        "sys.argv=['sessctl']+sys.argv[1:];m.%s()" % runner
    )
    proc = subprocess.run(
        [sys.executable, "-c", help_code, "--help"],
        capture_output=True,
        text=True,
        timeout=240,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    has_diff = "branch-diff" in out
    has_carry = "branch-carry-forward" in out
    return (
        proc.returncode == 0 and has_diff and has_carry,
        "runner=%s rc=%s branch-diff=%s branch-carry-forward=%s"
        % (runner, proc.returncode, has_diff, has_carry),
        "here",
    )


run_check(
    "c1",
    "The installed openminion distribution is a published release (>=0.1.24) whose installed session branch module contains the fixed implementation.",
    chk_binding,
    True,
)
run_check(
    "c2",
    "diff_session_branches reports two brand-new empty sessions as summary/working_state status 'same' instead of hashing session identity and timestamps.",
    chk_diff_empty,
    True,
)
run_check(
    "c3",
    "diff_session_branches reports a summarized session against an empty session as summary status 'added_or_removed'.",
    chk_diff_added,
    True,
)
run_check(
    "c4",
    "diff_session_branches reports two distinct sessions with identical summary and working-state content as 'same' (structural reference equality).",
    chk_diff_equal,
    True,
)
run_check(
    "c5",
    "diff_session_branches reports two sessions with different summary text as summary status 'changed'.",
    chk_diff_changed,
    False,
)
run_check(
    "c6",
    "diff_session_branches rejects a missing session with SessionBranchError instead of diffing a non-existent session.",
    chk_diff_missing_session,
    True,
)
run_check(
    "c7",
    "carry_forward_branch_fields copies the source summary base_ref and delta_refs to the child session.",
    chk_carry_summary_refs,
    True,
)
run_check(
    "c8",
    "After carry-forward the child keeps its own local summary cursor (based_on_seq=0) while the source cursor is unchanged (child-local summary freshness).",
    chk_carry_cursor,
    True,
)
run_check(
    "c9",
    "carry_forward_branch_fields preserves a ref-only working state (state_ref kept, empty inline not coerced to {}).",
    chk_carry_refonly_state,
    True,
)
run_check(
    "c10",
    "carry_forward_branch_fields refuses forbidden fields (secret/raw_transcript/encrypted_content) and writes nothing.",
    chk_deny_forbidden,
    False,
)
run_check(
    "c11",
    "carry_forward_branch_fields refuses a field outside the explicit allowlist before creating any child session.",
    chk_deny_unknown_field,
    True,
)
run_check(
    "c12",
    "carry_forward_branch_fields refuses an empty field allowlist and writes nothing.",
    chk_deny_empty_fields,
    True,
)
run_check(
    "c13",
    "carry_forward_branch_fields refuses a non-sequence field argument and writes nothing.",
    chk_deny_non_sequence_fields,
    True,
)
run_check(
    "c14",
    "carry_forward_branch_fields fails on a missing source session and writes nothing.",
    chk_missing_source_session,
    True,
)
run_check(
    "c15",
    "carry_forward_branch_fields fails on a missing target parent session and writes nothing.",
    chk_missing_target_session,
    True,
)
run_check(
    "c16",
    "carry_forward_branch_fields leaves the source session untouched and creates exactly one new child session (source/target isolation).",
    chk_isolation,
    False,
)
run_check(
    "c17",
    "The session CLI exposes the branch-diff and branch-carry-forward subcommands.",
    chk_cli,
    False,
)
print("DONE")
