#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #783 (brain per-loop read cache).

The per-loop read cache (installed modules/brain/loop/tools/cache.py) must not
serve stale read results after writes it does not recognise.

  R_PREV = 0.1.23 -> negative control (stale reads are served)
  R_FIX  = 0.1.24 -> first release containing merged fix PR #786
"""
from __future__ import annotations

import importlib
import inspect
import json
import pathlib


# ---------------------------------------------------------------- cache module
def _load_cache_module():
    errors = []
    for name in (
        "openminion.modules.brain.loop.tools.cache",
        "brain.loop.tools.cache",
        "modules.brain.loop.tools.cache",
    ):
        try:
            mod = importlib.import_module(name)
        except Exception as exc:
            errors.append("%s: %s" % (name, exc))
            continue
        if hasattr(mod, "LoopCache"):
            return mod
        errors.append("%s: no LoopCache" % name)
    raise RuntimeError("cannot import LoopCache: " + "; ".join(errors))


CACHE_MOD = _load_cache_module()
LoopCache = CACHE_MOD.LoopCache
TOOLS_DIR = pathlib.Path(CACHE_MOD.__file__).resolve().parent


# -------------------------------------------- duck-typed tool result envelope
class _ActionResult:
    def __init__(self, status="success"):
        self.status = status
        self.message = ""


class _ToolResult:
    """Mirrors the envelope the tools engine passes to LoopCache put/invalidate."""

    def __init__(self, status="success", job=None, output="ok"):
        self.action_result = _ActionResult(status)
        self.job = job
        self.output = output
        self.error = None if status == "success" else "boom"


OK_RESULT = _ToolResult()


def _invalidate(cache, tool_name, args, result):
    """Call whichever invalidation entry point this release exposes."""
    fn = None
    for attr in ("invalidate_for_tool", "invalidate_for_write"):
        candidate = getattr(cache, attr, None)
        if callable(candidate):
            fn = candidate
            break
    if fn is None:
        raise RuntimeError("LoopCache exposes no invalidation API")
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        params = {}
    positional = [
        p
        for p in params.values()
        if p.name != "self"
        and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
    ]
    variadic = any(p.kind == p.VAR_POSITIONAL for p in params.values())
    if variadic or len(positional) >= 3:
        return fn(tool_name, args, result)
    if len(positional) == 2:
        return fn(tool_name, args)
    return fn(tool_name)


def _put(cache, tool, args, result=OK_RESULT):
    try:
        cache.put(tool, args, result)
    except TypeError:
        cache.put(tool, args)


def _cached(cache, tool, args):
    return cache.get(tool, args) is not None


def _scan_tools_dir():
    """Return (sources_with_cache_get, sources_with_invalidate_and_put)."""
    gets, invs = [], []
    try:
        files = sorted(TOOLS_DIR.rglob("*.py"))
    except Exception:
        files = []
    for f in files:
        try:
            src = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if "loop_cache.get(" in src:
            gets.append((f.name, src))
        if "loop_cache.put(" in src and (
            "invalidate_for_tool(" in src or "invalidate_for_write(" in src
        ):
            invs.append((f.name, src))
    return gets, invs


# ------------------------------------------------------------------- reporting
def emit(cid, claim, ok, observed, bug_specific, scope="here"):
    obs = " ".join(str(observed).split())
    if len(obs) > 300:
        obs = obs[:297] + "..."
    print(
        "CHECK "
        + json.dumps(
            {
                "id": cid,
                "claim": claim,
                "pass": bool(ok),
                "observed": obs,
                "bug_specific": bool(bug_specific),
                "scope": scope,
            }
        ),
        flush=True,
    )


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:
        ok, observed = False, "exception: %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, observed, bug_specific, scope)


# --------------------------------------------------------------------- checks
def c_pathless_reads():
    def fn():
        stale = []
        for tool in ("code.grep", "file.find"):
            cache = LoopCache()
            args = {"pattern": "needle"}
            _put(cache, tool, args, OK_RESULT)
            if not _cached(cache, tool, args):
                return False, "%s not cached" % tool
            _invalidate(cache, "file.write", {"path": "a.py"}, OK_RESULT)
            if _cached(cache, tool, args):
                stale.append(tool)
        if stale:
            return False, "stale " + ",".join(stale)
        return True, "grep+find dropped"

    return fn


def c_unclassified_writers():
    def fn():
        stale = []
        for tool in ("exec.run", "mcp.github.create_file", "artifact.write"):
            cache = LoopCache()
            read_args = {"path": "c.py"}
            _put(cache, "file.read", read_args, OK_RESULT)
            if not _cached(cache, "file.read", read_args):
                return False, "read not cached"
            _invalidate(cache, tool, {"path": "c.py"}, OK_RESULT)
            if _cached(cache, "file.read", read_args):
                stale.append(tool)
        if stale:
            return False, "stale " + ",".join(stale)
        return True, "exec+mcp+artifact invalidated"

    return fn


def c_aliases():
    def fn():
        stale = []
        for alias in ("filename", "file_path", "destination"):
            cache = LoopCache()
            read_args = {"path": "d.py"}
            _put(cache, "file.read", read_args, OK_RESULT)
            _invalidate(cache, "file.write", {alias: "d.py"}, OK_RESULT)
            if _cached(cache, "file.read", read_args):
                stale.append(alias)
        if stale:
            return False, "stale " + ",".join(stale)
        return True, "aliases invalidated"

    return fn


def c_known_write_control():
    def fn():
        cache = LoopCache()
        read_args = {"path": "a.py"}
        _put(cache, "file.read", read_args, OK_RESULT)
        _invalidate(cache, "file.write", {"path": "a.py"}, OK_RESULT)
        if _cached(cache, "file.read", read_args):
            return False, "known write not invalidated"
        return True, "known write invalidated"

    return fn


def c_failed_write():
    def fn():
        cache = LoopCache()
        read_args = {"path": "e.py"}
        _put(cache, "file.read", read_args, OK_RESULT)
        _invalidate(cache, "file.write", {"path": "e.py"}, _ToolResult(status="error"))
        if _cached(cache, "file.read", read_args):
            return False, "stale after failed write"
        return True, "failed write invalidated"

    return fn


def c_no_effect_status():
    def fn():
        dropped = []
        for status in ("blocked", "needs_user"):
            cache = LoopCache()
            read_args = {"path": "f.py"}
            _put(cache, "file.read", read_args, OK_RESULT)
            _invalidate(cache, "file.write", {"path": "f.py"}, _ToolResult(status=status))
            if not _cached(cache, "file.read", read_args):
                dropped.append(status)
        if dropped:
            return False, "cache wrongly dropped"
        return True, "cache kept"

    return fn


def c_dir_neighbor():
    def fn():
        cache = LoopCache()
        read_args = {"path": "proj"}
        _put(cache, "file.list_dir", read_args, OK_RESULT)
        if not _cached(cache, "file.list_dir", read_args):
            return False, "list_dir not cached"
        _invalidate(cache, "file.write", {"path": "proj/new.py"}, OK_RESULT)
        if _cached(cache, "file.list_dir", read_args):
            return False, "stale list_dir"
        return True, "list_dir dropped"

    return fn


def c_order_unit():
    def fn():
        cache = LoopCache()
        read_args = {"path": "g.py"}
        new = _ToolResult(output="new")
        _put(cache, "file.read", read_args, _ToolResult(output="old"))
        _invalidate(cache, "file.write", {"path": "g.py"}, OK_RESULT)
        _put(cache, "file.read", read_args, new)
        if cache.get("file.read", read_args) is not new:
            return False, "fresh read lost"
        return True, "fresh read served"

    return fn


def c_installed_call_path():
    gets, invs = _scan_tools_dir()
    if not gets or not invs:
        return False, "cache call sites not found"
    best = None
    for name, src in invs:
        pos = [
            src.find(n)
            for n in ("invalidate_for_tool(", "invalidate_for_write(")
            if src.find(n) != -1
        ]
        put_pos = src.find("loop_cache.put(")
        if pos and put_pos != -1 and min(pos) < put_pos:
            best = (name, min(pos), put_pos)
            break
    ok = best is not None
    return ok, "get=%d inv<put=%s" % (len(gets), bool(best))


def c_released_artifact():
    ver = None
    try:
        from importlib.metadata import distributions

        for dist in distributions():
            name = (dist.metadata["Name"] or "").lower()
            if name in ("openminion", "openminion-core"):
                ver = dist.version
                break
    except Exception:
        ver = None
    if ver is None:
        try:
            import openminion

            ver = getattr(openminion, "__version__", None)
        except Exception:
            ver = None
    if ver is None:
        ver = "unknown"
    text = str(pathlib.Path(CACHE_MOD.__file__).resolve())
    installed = ("site-packages" in text or "dist-packages" in text) and ".git" not in text
    new = hasattr(LoopCache, "invalidate_for_tool")
    old = hasattr(LoopCache, "invalidate_for_write")
    if str(ver).startswith("0.1.24"):
        ok = new and installed
    elif str(ver).startswith("0.1.23"):
        ok = old and not new and installed
    else:
        ok = (new or old) and installed
    return ok, "%s installed=%s tool_api=%s write_api=%s" % (ver, installed, new, old)


def c_env_missing():
    return (
        False,
        "needs release artifact provenance, hosted CI logs and live-provider "
        "unrelated-task isolation; not observable from installed package",
    )


# ----------------------------------------------------------------------- main
def main():
    run(
        "c1",
        "A known file write invalidates cached pathless reads (code.grep, file.find), so "
        "their results are not served stale after the file changed.",
        c_pathless_reads(),
        bug_specific=True,
    )
    run(
        "c2",
        "A write tool outside the known writer set (exec.run, MCP tool, artifact writer) "
        "invalidates cached reads instead of leaving the loop with stale file content.",
        c_unclassified_writers(),
        bug_specific=True,
    )
    run(
        "c3",
        "A write using the alias path argument names 'filename', 'file_path' or "
        "'destination' invalidates the cached read of that file.",
        c_aliases(),
        bug_specific=True,
    )
    run(
        "c4",
        "Control: a known file write with the 'path' key invalidates the cached read of the "
        "same file.",
        c_known_write_control(),
    )
    run(
        "c5",
        "A failed (error-status) write still invalidates cached reads, because a failed call "
        "is not proof that nothing changed.",
        c_failed_write(),
    )
    run(
        "c6",
        "A pre-dispatch denial (blocked / needs_user) does not invalidate cached reads, "
        "because such a call never reached the tool.",
        c_no_effect_status(),
        bug_specific=True,
    )
    run(
        "c7",
        "A cached directory read (file.list_dir) is invalidated when a file inside that "
        "directory is written (stale-read neighbour).",
        c_dir_neighbor(),
        bug_specific=True,
    )
    run(
        "c8",
        "Invalidating before caching the tool's own fresh result keeps the fresh read "
        "available (causal order invalidate-then-put).",
        c_order_unit(),
    )
    run(
        "c9",
        "The installed tool call path consults the per-loop cache for reads and invalidates "
        "the cache before caching the tool's own result.",
        c_installed_call_path(),
    )
    run(
        "c10",
        "The released artifact containing the merge is identified: the installed openminion "
        "distribution (not a dev checkout) and its LoopCache invalidation API generation "
        "agree with the released version.",
        c_released_artifact(),
    )
    run(
        "c11",
        "Unrelated-task isolation and truthful outcome metadata for the release are "
        "confirmed from release/CI provenance and hosted logs.",
        c_env_missing(),
        scope="env-missing",
    )
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
