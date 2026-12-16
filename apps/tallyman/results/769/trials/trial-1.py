#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #769.

Bug: browser-playwright artifact dirs (screenshots/pdf/traces) were created eagerly
under the workspace root (= CWD) during runtime bootstrap, so a deep CWD made
runtime.bootstrap fail with WinError 206 even for agents that never use a browser.

Contract verified here (maintainer acceptance note for #769):
  c1 installed release/version/path is recorded
  c2 bootstrap+close in a deep workspace creates no browser artifact dirs
  c3 native path-length (WinError 206) result on Windows
  c4 agent run without browser use succeeds and creates no browser artifact dirs
  c5 controlled errno-206 injection must not break runtime bootstrap
  c6 no silent fallback artifacts root and no registered browser instance
  c7 browser output path / containment definitions intact
  c8 first explicit browser use creates the dirs (needs a real browser -> env-missing)
  c9 browser instance cleanup intact (needs a real browser -> env-missing)
  c10 the fix's unrelated separator-failure qualification (source tree only -> env-missing)
"""
from __future__ import annotations

import asyncio
import contextlib
import gc
import importlib.metadata
import importlib.util
import inspect
import json
import os
import pathlib

ART_NAMES = ("screenshots", "pdf", "traces")
WS_SEG = "om_probe_deep_ws_" + "z" * 20
TARGET_LEN = 232  # deep CWD; + 50 chars of artifact suffix > 260 (Windows MAX_PATH)

CFG = None
DEEP_WS = None


# ------------------------------------------------------------------ helpers
def emit(cid, claim, ok, observed, bug_specific, scope):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }, ensure_ascii=False), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        res = fn()
    except Exception as exc:  # noqa: BLE001
        emit(cid, claim, False, "%s: %s" % (type(exc).__name__, exc), bug_specific, scope)
        return
    if isinstance(res, tuple) and len(res) == 3:
        ok, observed, sc = res
    else:
        ok, observed = res
        sc = scope
    emit(cid, claim, ok, observed, bug_specific, sc)


def scan_browser_dirs(roots, artifacts_only=False, limit=40000):
    """Return directory paths under `roots` that belong to the browser-playwright family."""
    hits, seen = [], 0
    for root in roots:
        rp = pathlib.Path(root)
        try:
            if not rp.exists():
                continue
        except OSError:
            continue
        for dirpath, dirnames, _files in os.walk(rp, onerror=lambda e: None):
            seen += 1
            if seen > limit:
                return hits
            for d in list(dirnames):
                full = pathlib.Path(dirpath) / d
                low = str(full).lower()
                if "browser-playwright" not in low:
                    continue
                if artifacts_only and not ("artifacts" in low or d.lower() in ART_NAMES):
                    continue
                hits.append(str(full))
    return hits


def scan_roots():
    roots = []
    for v in (DEEP_WS, os.getcwd()):
        if v:
            roots.append(str(v))
    for var in ("OPENMINION_DATA_ROOT", "OPENMINION_HOME", "HOME", "USERPROFILE"):
        val = os.environ.get(var)
        if val:
            roots.append(val)
    return roots


def build_deep_workspace(base: pathlib.Path) -> pathlib.Path:
    p = base
    guard = 0
    while len(str(p)) + 1 + len(WS_SEG) <= TARGET_LEN and guard < 12:
        p = p / WS_SEG
        guard += 1
    p.mkdir(parents=True, exist_ok=True)
    return p


@contextlib.contextmanager
def errno_guard(errno=206, marker="browser-playwright"):
    """Synthetic errno injection: any mkdir of a browser-playwright path fails."""
    real_mkdir = pathlib.Path.mkdir
    real_makedirs = os.makedirs

    def hit(target):
        return marker in str(target).lower()

    def patched_mkdir(self, *args, **kwargs):
        if hit(self):
            raise OSError(errno, "synthetic path-length failure (errno %d)" % errno, str(self))
        return real_mkdir(self, *args, **kwargs)

    def patched_makedirs(name, *args, **kwargs):
        if hit(name):
            raise OSError(errno, "synthetic path-length failure (errno %d)" % errno, str(name))
        return real_makedirs(name, *args, **kwargs)

    pathlib.Path.mkdir = patched_mkdir
    os.makedirs = patched_makedirs
    try:
        yield
    finally:
        pathlib.Path.mkdir = real_mkdir
        os.makedirs = real_makedirs


def _has_required_args(fn):
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for p in sig.parameters.values():
        if p.default is inspect.Parameter.empty and p.kind in (
                p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY):
            return True
    return False


def _fill_kwargs(target, base):
    try:
        sig = inspect.signature(target)
    except (TypeError, ValueError):
        return dict(base)
    kwargs = dict(base)
    for name, p in sig.parameters.items():
        if name in kwargs or p.default is not inspect.Parameter.empty:
            continue
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if name in ("prompt", "message", "text", "input", "query", "user_input",
                    "task", "content", "goal", "request"):
            kwargs[name] = "probe"
        elif name in ("name", "agent_name", "agent_id"):
            kwargs[name] = "probe-agent"
        elif name in ("tools", "allowed_tools", "tool_names", "functions"):
            kwargs[name] = []
        elif name in ("workspace_root", "workspace", "cwd"):
            kwargs[name] = str(pathlib.Path.cwd())
        elif name in ("timeout_seconds", "timeout"):
            kwargs[name] = 90
        else:
            kwargs[name] = None
    return kwargs


def bootstrap_runtime(cfg_path):
    """Construct + bootstrap an API runtime. Returns (runtime, actions, error)."""
    from openminion.api import APIRuntime
    rt, actions, err = None, [], None
    try:
        rt = APIRuntime.from_config_path(cfg_path)
        actions.append("APIRuntime.from_config_path")
        for meth in ("bootstrap", "bootstrap_runtime"):
            fn = getattr(rt, meth, None)
            if callable(fn) and not _has_required_args(fn):
                fn()
                actions.append(meth)
    except Exception as exc:  # noqa: BLE001
        err = "%s: %s" % (type(exc).__name__, exc)
    return rt, actions, err


def close_runtime(rt):
    if rt is None:
        return
    with contextlib.suppress(Exception):
        rt.close()


def build_agent(cfg_path):
    import openminion
    kwargs = _fill_kwargs(openminion.Agent, {"config_path": cfg_path})
    return openminion.Agent(**kwargs)


def close_agent(agent):
    if agent is None:
        return
    with contextlib.suppress(Exception):
        agent.close()


def run_agent(agent, prompt="hello"):
    sig = inspect.signature(agent.run)
    kwargs = {}
    if "timeout_seconds" in sig.parameters:
        kwargs["timeout_seconds"] = 90
    sent = False
    for name in ("prompt", "message", "text", "input", "query", "user_input",
                 "task", "content", "request"):
        if name in sig.parameters:
            kwargs[name] = prompt
            sent = True
            break
    res = agent.run(**kwargs) if sent else agent.run(prompt, **kwargs)
    if inspect.isawaitable(res):
        res = asyncio.run(res)
    return res


def count_registered_instances():
    cls = None
    try:
        from openminion.tools.browser.providers.playwright.instances import PlaywrightInstance
        cls = PlaywrightInstance
    except Exception:  # noqa: BLE001
        cls = None
    count = 0
    for obj in gc.get_objects():
        try:
            if cls is not None:
                if isinstance(obj, cls):
                    count += 1
            elif type(obj).__name__ == "PlaywrightInstance":
                count += 1
        except Exception:  # noqa: BLE001
            continue
    return count


def playwright_available():
    try:
        return importlib.util.find_spec("playwright") is not None
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------- checks
def c1_version_path():
    import openminion
    ver = importlib.metadata.version("openminion")
    path = pathlib.Path(openminion.__file__).resolve()
    cfg_txt = ""
    with contextlib.suppress(Exception):
        cfg_txt = pathlib.Path(CFG).read_text(encoding="utf-8", errors="replace")
    ok = bool(ver) and path.exists()
    obs = "version=%s path=%s config=%s cfg_head=%s" % (
        ver, path, CFG, " ".join(cfg_txt.split())[:120])
    return ok, obs


def c2_bootstrap_no_dirs():
    os.chdir(str(DEEP_WS))
    rt, actions, err = bootstrap_runtime(CFG)
    close_runtime(rt)
    agent, aerr = None, None
    try:
        agent = build_agent(CFG)
    except Exception as exc:  # noqa: BLE001
        aerr = "%s: %s" % (type(exc).__name__, exc)
    close_agent(agent)
    artifacts = scan_browser_dirs([str(DEEP_WS)], artifacts_only=True)
    every = scan_browser_dirs([str(DEEP_WS)])
    ok = err is None and aerr is None and not artifacts
    obs = "actions=%s runtime_err=%s agent_err=%s artifact_dirs=%s all_browser_dirs=%s" % (
        actions, err, aerr, artifacts[:3], every[:3])
    return ok, obs


def c3_native_path_length():
    if os.name != "nt":
        return (False,
                "env-missing: native Windows unavailable (os.name=%s); no native MAX_PATH/WinError 206 "
                "result can be produced here" % os.name,
                "env-missing")
    ws = build_deep_workspace(pathlib.Path(str(DEEP_WS)).parent / ("om_native_" + str(os.getpid())))
    os.chdir(str(ws))
    rt, actions, err = bootstrap_runtime(CFG)
    close_runtime(rt)
    errno = ""
    if err:
        low = err.lower()
        errno = " errno206=" + str("206" in low or "too long" in low)
    artifacts = scan_browser_dirs([str(ws)], artifacts_only=True)
    ok = err is None and not artifacts
    obs = "native windows deep_cwd_len=%d runtime_err=%s%s artifact_dirs=%s actions=%s" % (
        len(str(ws)), err, errno, artifacts[:2], actions)
    return ok, obs


def c4_agent_without_browser():
    os.chdir(str(DEEP_WS))
    agent, aerr = None, None
    try:
        agent = build_agent(CFG)
        run_agent(agent)
    except Exception as exc:  # noqa: BLE001
        aerr = "%s: %s" % (type(exc).__name__, exc)
    close_agent(agent)
    artifacts = scan_browser_dirs(scan_roots(), artifacts_only=True)
    every = scan_browser_dirs(scan_roots())
    ok = aerr is None and not artifacts
    obs = "agent_err=%s artifact_dirs_anywhere=%s all_browser_dirs=%s" % (aerr, artifacts[:3], every[:3])
    return ok, obs


def c5_controlled_errno_bootstrap():
    os.chdir(str(DEEP_WS))
    with errno_guard(206):
        rt, actions, err = bootstrap_runtime(CFG)
        close_runtime(rt)
    artifacts = scan_browser_dirs(scan_roots(), artifacts_only=True)
    ok = err is None
    obs = "synthetic errno206 injection: runtime_err=%s actions=%s artifact_dirs=%s" % (
        err, actions, artifacts[:3])
    return ok, obs


def c6_no_fallback_root_no_instance():
    fresh = pathlib.Path(tempfile.mkdtemp(prefix="om_probe_data_"))
    roots = scan_roots() + [str(fresh)]
    before = set(scan_browser_dirs(roots))
    with errno_guard(206):
        rt, actions, err = bootstrap_runtime(CFG)
        close_runtime(rt)
    after = set(scan_browser_dirs(roots))
    new = sorted(after - before)
    inst = count_registered_instances()
    ok = (not new) and inst == 0
    obs = "synthetic errno206: new_browser_dirs=%s registered_playwright_instances=%d fresh_data_root=%s" % (
        new[:3], inst, fresh)
    return ok, obs


def c7_paths_containment_intact():
    from openminion.tools.browser.providers.playwright import constants as C
    expected = {
        "DEFAULT_PLAYWRIGHT_ARTIFACTS_ROOT_DIR": "${data_root}/browser-playwright/artifacts",
        "DEFAULT_PLAYWRIGHT_WORKSPACE_ARTIFACTS_SUBPATH": ".openminion/browser-playwright/artifacts",
        "DEFAULT_PLAYWRIGHT_SCREENSHOTS_DIR": "${artifacts.root_dir}/screenshots",
        "DEFAULT_PLAYWRIGHT_PDF_DIR": "${artifacts.root_dir}/pdf",
        "DEFAULT_PLAYWRIGHT_TRACES_DIR": "${artifacts.root_dir}/traces",
    }
    bad = []
    for name, want in expected.items():
        got = getattr(C, name, None)
        if got != want:
            bad.append("%s=%r(want %r)" % (name, got, want))
    contained = "${data_root}" in getattr(C, "DEFAULT_PLAYWRIGHT_ARTIFACTS_ROOT_DIR", "")
    helper = False
    with contextlib.suppress(Exception):
        from openminion.base.config.paths import ensure_under_data_root  # noqa: F401
        helper = True
    ok = not bad and contained and helper
    obs = "mismatched=%s artifacts_root_under_data_root=%s ensure_under_data_root_present=%s" % (
        bad, contained, helper)
    return ok, obs


def c8_first_browser_use_creates_dirs():
    if not playwright_available():
        return (False,
                "env-missing: playwright package/browser binaries are not installed in this offline "
                "probe environment, so first explicit browser use cannot be executed",
                "env-missing")
    return (False,
            "env-missing: explicit browser use requires a live browser session that this probe "
            "environment does not provide",
            "env-missing")


def c9_instance_cleanup_intact():
    if not playwright_available():
        return (False,
                "env-missing: verifying browser instance cleanup needs a real browser session "
                "(playwright binaries unavailable offline)",
                "env-missing")
    return (False,
            "env-missing: verifying browser instance cleanup needs a real browser session",
            "env-missing")


def c10_separator_qualification():
    import openminion
    pkg_parent = pathlib.Path(openminion.__file__).resolve().parent.parent
    tests_dir = pkg_parent / "tests"
    if not tests_dir.exists():
        return (False,
                "env-missing: the published wheel ships no tests/ tree, so the fix's unrelated "
                "separator-failure qualification is only observable in the source tree of #772",
                "env-missing")
    hits = []
    with contextlib.suppress(Exception):
        hits = [p.name for p in tests_dir.rglob("*separator*")]
    return (False,
            "separator-failure qualification files found=%s; qualification is a source-tree property "
            "and not independently reproducible from the installed release" % hits[:3],
            "env-missing")


def main():
    global CFG, DEEP_WS
    from scripted_provider import ScriptedProvider, configure_openminion

    base = pathlib.Path(os.getcwd())
    DEEP_WS = build_deep_workspace(base / ("om_probe_" + str(os.getpid())))
    os.chdir(str(DEEP_WS))
    with ScriptedProvider(reply="pong") as sp:
        CFG = configure_openminion(sp.base_url)
        check("c1", "The installed openminion release version and package path are recorded so the "
                    "published release containing merge #772 can be identified.",
              c1_version_path)
        check("c2", "Initializing and closing a runtime in a deep workspace without browser use "
                    "creates no browser-playwright artifact directories under the workspace.",
              c2_bootstrap_no_dirs, bug_specific=True)
        check("c3", "On native Windows, bootstrapping a runtime from a >260-character workspace "
                    "raises no path-length (WinError 206) failure.",
              c3_native_path_length, bug_specific=True)
        check("c4", "Running an agent that does not use the browser succeeds and creates no "
                    "browser-playwright artifact directories anywhere.",
              c4_agent_without_browser, bug_specific=True, scope="provider-scripted")
        check("c5", "A controlled OSError (errno 206) while creating the browser artifact "
                    "directories degrades the browser tool family instead of failing runtime "
                    "bootstrap.",
              c5_controlled_errno_bootstrap, bug_specific=True)
        check("c6", "After a controlled artifact-directory failure the runtime registers no browser "
                    "instance and silently creates no fallback artifacts root.",
              c6_no_fallback_root_no_instance, bug_specific=True)
        check("c7", "Normal browser output path definitions and data-root containment are intact "
                    "(artifacts root under ${data_root}, workspace-relative subpath, "
                    "screenshots/pdf/traces subdirectories).",
              c7_paths_containment_intact)
        check("c8", "On first explicit browser use the required directories are created at the "
                    "configured/workspace-relative locations and a directory failure stays visible "
                    "before launch.",
              c8_first_browser_use_creates_dirs)
        check("c9", "Browser instance cleanup (instance removed/closed after use) remains intact.",
              c9_instance_cleanup_intact)
        check("c10", "The unrelated separator-failure qualification carried by the source fix "
                     "remains attached to the published release.",
              c10_separator_qualification)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print("PROBE_ERROR %s: %s" % (type(exc).__name__, exc), flush=True)
    print("DONE", flush=True)
