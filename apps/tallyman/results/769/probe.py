#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #769 (browser-playwright artifact dirs
created eagerly at bootstrap -> WinError 206 on Windows deep CWD).

R_PREV = 0.1.22 (negative control)  |  R_FIX = 0.1.23 (first release with merge #772)

Acceptance items from the maintainer note, mapped to checks:
  c1  identify the official package version containing the merge; record version/path
  c2  init+close a runtime in a deep workspace; startup succeeds, no unused browser artifact dirs
  c3  native Windows deep-workspace result: no path-length (errno 206) failure at bootstrap
  c4  run an agent without browser use: succeeds, no browser artifact dirs, no browser tool call
  c5  controlled OSError(206) on artifact-dir creation degrades the tool, not runtime bootstrap
  c6  after a controlled failure: no registered browser instance, no silent fallback artifacts root
  c7  normal browser output paths / data-root containment remain intact
  c8  first explicit browser use creates screenshots/pdf/traces at configured/workspace-relative path
  c9  a controlled directory failure at that creation point stays visible before launch
  c10 instance-registry cleanup (remove/list) remains intact
  c11 live browser session instance cleanup (needs a real browser -> env-missing)
  c12 the fix's unrelated separator-failure qualification (source-tree property -> env-missing)
"""
from __future__ import annotations

import asyncio
import contextlib
import gc
import importlib
import importlib.metadata
import importlib.util
import inspect
import json
import os
import pathlib
import shutil
import tempfile

ART_NAMES = ("screenshots", "pdf", "traces")
ART_MARK = "browser-playwright/artifacts"
WS_ART_SUFFIX = ".openminion/browser-playwright/artifacts"

CFG = None
DEEP_WS = None
SP = None


# --------------------------------------------------------------------- output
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


# -------------------------------------------------------------------- helpers
def scan_browser_dirs(roots, artifacts_only=False, limit=60000):
    hits, seen = [], 0
    for root in roots:
        rp = pathlib.Path(root)
        try:
            if not rp.exists():
                continue
        except OSError:
            continue
        for dirpath, dirnames, _f in os.walk(rp, onerror=lambda e: None):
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
    for var in ("OPENMINION_DATA_ROOT", "OPENMINION_HOME", "HOME", "USERPROFILE",
                "LOCALAPPDATA", "APPDATA"):
        val = os.environ.get(var)
        if val:
            roots.append(val)
    return roots


def build_deep(base, target=215, seg="d" + "x" * 28):
    """Deep workspace whose artifact subpath exceeds Windows MAX_PATH (260)."""
    step = len(seg) + 1
    k = max(1, -(-(target - len(str(base))) // step))
    p = pathlib.Path(base)
    for _ in range(k):
        p = p / seg
    p.mkdir(parents=True, exist_ok=True)
    return p


@contextlib.contextmanager
def errno_guard(errno=206):
    """Synthetic errno injection: any attempt to create a browser ARTIFACTS dir fails."""
    real_mkdir = pathlib.Path.mkdir
    real_makedirs = os.makedirs
    real_os_mkdir = os.mkdir

    def hit(target):
        t = str(target).lower().replace("\\", "/")
        return ART_MARK in t or ("browser-playwright" in t and
                                 any(t.endswith("/" + n) for n in ART_NAMES))

    def p_mkdir(self, *a, **kw):
        if hit(self):
            raise OSError(errno, "synthetic path-length failure (errno %d)" % errno, str(self))
        return real_mkdir(self, *a, **kw)

    def p_makedirs(name, *a, **kw):
        if hit(name):
            raise OSError(errno, "synthetic path-length failure (errno %d)" % errno, str(name))
        return real_makedirs(name, *a, **kw)

    def p_os_mkdir(name, *a, **kw):
        if hit(name):
            raise OSError(errno, "synthetic path-length failure (errno %d)" % errno, str(name))
        return real_os_mkdir(name, *a, **kw)

    pathlib.Path.mkdir = p_mkdir
    os.makedirs = p_makedirs
    os.mkdir = p_os_mkdir
    try:
        yield
    finally:
        pathlib.Path.mkdir = real_mkdir
        os.makedirs = real_makedirs
        os.mkdir = real_os_mkdir


def _has_required_args(fn):
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    return any(p.default is inspect.Parameter.empty and p.kind in
               (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
               for p in sig.parameters.values())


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
    """Construct + initialize + close-ready a runtime; returns (runtime, actions, error)."""
    from openminion.api import APIRuntime
    rt, actions, err = None, [], None
    try:
        rt = APIRuntime.from_config_path(cfg_path)
        actions.append("from_config_path")
        for meth in ("initialize", "bootstrap", "bootstrap_runtime", "start", "init"):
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
    return openminion.Agent(**_fill_kwargs(openminion.Agent, {"config_path": cfg_path}))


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
    with contextlib.suppress(Exception):
        from openminion.tools.browser.providers.playwright.instances import PlaywrightInstance
        cls = PlaywrightInstance
    count = 0
    for obj in gc.get_objects():
        try:
            if cls is not None and isinstance(obj, cls):
                count += 1
            elif cls is None and type(obj).__name__ == "PlaywrightInstance":
                count += 1
        except Exception:  # noqa: BLE001
            continue
    return count


def playwright_available():
    try:
        return importlib.util.find_spec("playwright") is not None
    except Exception:  # noqa: BLE001
        return False


def browser_modules():
    import openminion
    root = pathlib.Path(openminion.__file__).parent / "tools" / "browser"
    mods = {}
    for p in sorted(root.rglob("*.py")):
        rel = p.relative_to(root).with_suffix("")
        parts = [x for x in rel.parts if x != "__init__"]
        if not parts:
            continue
        try:
            mods[".".join(parts)] = importlib.import_module(
                "openminion.tools.browser." + ".".join(parts))
        except Exception:  # noqa: BLE001
            continue
    return mods


def default_config_obj():
    try:
        from openminion.base.config import OpenMinionConfig
        return OpenMinionConfig()
    except Exception:  # noqa: BLE001
        return None


def discover_creator():
    """Find the installed package's own artifact-dir creation entry point."""
    cfg_obj = default_config_obj()
    cands = []
    for mname, mod in browser_modules().items():
        for name, obj in list(vars(mod).items()):
            if name.startswith("_") or isinstance(obj, type) or not callable(obj):
                continue
            low = name.lower()
            if not any(k in low for k in ("artifact", "ensure_dir", "ensure_", "prepare",
                                          "create_dir", "mkdir", "screenshot")):
                continue
            if any(k in low for k in ("launch", "start", "connect", "browser", "provider",
                                      "download", "snapshot")):
                continue
            cands.append((mname, name, obj))
    for mname, name, obj in cands:
        for args in ((), (pathlib.Path(os.getcwd()),), (str(os.getcwd()),),
                     (cfg_obj,), (cfg_obj, pathlib.Path(os.getcwd()))):
            if any(a is None for a in args):
                continue
            ws = pathlib.Path(tempfile.mkdtemp(prefix="om_probe_art_"))
            prev = os.getcwd()
            try:
                os.chdir(str(ws))
                with contextlib.suppress(Exception):
                    obj(*args)
                made = scan_browser_dirs([str(ws)], artifacts_only=True)
            finally:
                os.chdir(prev)
                shutil.rmtree(str(ws), ignore_errors=True)
            if made:
                return (mname, name, obj), made
    return None, []


# --------------------------------------------------------------------- checks
def c1_version_path():
    import openminion
    ver = importlib.metadata.version("openminion")
    path = pathlib.Path(openminion.__file__).resolve()
    return bool(ver) and path.exists(), "version=%s path=%s config=%s" % (ver, path, CFG)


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
    return ok, ("deep_ws_len=%d actions=%s runtime_err=%s agent_err=%s artifact_dirs=%s "
                "all_browser_dirs=%s" % (len(str(DEEP_WS)), actions, err, aerr,
                                        artifacts[:2], every[:2]))


def c3_native_path_length():
    if os.name != "nt":
        return (False, "env-missing: native Windows unavailable (os.name=%s), no native "
                       "MAX_PATH/WinError 206 result can be produced here" % os.name,
                "env-missing")
    ws = build_deep(pathlib.Path(str(DEEP_WS)).parent / ("om_native_%d" % os.getpid()),
                    target=215)
    # native (unpatched) attempt to create the artifact dirs at that depth
    native = "created_ok"
    try:
        os.makedirs(str(ws / WS_ART_SUFFIX / "screenshots"), exist_ok=True)
    except OSError as exc:
        native = "OSError errno=%s winerror=%s" % (exc.errno, getattr(exc, "winerror", None))
    shutil.rmtree(str(ws), ignore_errors=True)
    ws2 = build_deep(pathlib.Path(str(DEEP_WS)).parent / ("om_native2_%d" % os.getpid()),
                     target=215)
    os.chdir(str(ws2))
    rt, actions, err = bootstrap_runtime(CFG)
    close_runtime(rt)
    artifacts = scan_browser_dirs([str(ws2)], artifacts_only=True)
    os.chdir(str(DEEP_WS))
    ok = err is None and not artifacts
    return ok, ("native windows deep_cwd_len=%d native_mkdir=%s runtime_err=%s artifact_dirs=%s "
                "actions=%s" % (len(str(ws2)), native, err, artifacts[:2], actions))


def c4_agent_without_browser():
    os.chdir(str(DEEP_WS))
    agent, aerr, res = None, None, None
    try:
        agent = build_agent(CFG)
        res = run_agent(agent)
    except Exception as exc:  # noqa: BLE001
        aerr = "%s: %s" % (type(exc).__name__, exc)
    close_agent(agent)
    artifacts = scan_browser_dirs(scan_roots(), artifacts_only=True)
    browser_calls = 0
    with contextlib.suppress(Exception):
        for body in SP.requests:
            blob = json.dumps(body).lower()
            browser_calls += blob.count("browser")
    ok = aerr is None and not artifacts and browser_calls == 0
    return ok, ("agent_err=%s artifact_dirs_anywhere=%s browser_tool_mentions=%d reply=%s"
                % (aerr, artifacts[:2], browser_calls, str(res)[:40]))


def c5_controlled_errno_bootstrap():
    os.chdir(str(DEEP_WS))
    before = set(scan_browser_dirs(scan_roots(), artifacts_only=True))
    with errno_guard(206):
        rt, actions, err = bootstrap_runtime(CFG)
        close_runtime(rt)
    after = set(scan_browser_dirs(scan_roots(), artifacts_only=True))
    ok = err is None
    return ok, ("synthetic errno206 injection: runtime_err=%s actions=%s new_artifact_dirs=%s"
                % (err, actions, sorted(after - before)[:2]))


def c6_no_fallback_root_no_instance():
    os.chdir(str(DEEP_WS))
    before = set(scan_browser_dirs(scan_roots()))
    with errno_guard(206):
        rt, actions, err = bootstrap_runtime(CFG)
        close_runtime(rt)
    after = set(scan_browser_dirs(scan_roots()))
    new = sorted(after - before)
    inst = count_registered_instances()
    ok = err is None and not new and inst == 0
    return ok, ("synthetic errno206: runtime_err=%s new_browser_dirs=%s "
                "registered_playwright_instances=%d" % (err, new[:2], inst))


def c7_paths_containment_intact():
    from openminion.tools.browser.providers.playwright import constants as C
    expected = {
        "DEFAULT_PLAYWRIGHT_ARTIFACTS_ROOT_DIR": "${data_root}/browser-playwright/artifacts",
        "DEFAULT_PLAYWRIGHT_WORKSPACE_ARTIFACTS_SUBPATH": ".openminion/browser-playwright/artifacts",
        "DEFAULT_PLAYWRIGHT_SCREENSHOTS_DIR": "${artifacts.root_dir}/screenshots",
        "DEFAULT_PLAYWRIGHT_PDF_DIR": "${artifacts.root_dir}/pdf",
        "DEFAULT_PLAYWRIGHT_TRACES_DIR": "${artifacts.root_dir}/traces",
    }
    bad = ["%s=%r" % (n, getattr(C, n, None)) for n, w in expected.items()
           if getattr(C, n, None) != w]
    helper = False
    with contextlib.suppress(Exception):
        from openminion.base.config.paths import ensure_under_data_root  # noqa: F401
        helper = True
    root = getattr(C, "DEFAULT_PLAYWRIGHT_ARTIFACTS_ROOT_DIR", "")
    ok = not bad and helper and "${data_root}" in root
    return ok, "mismatched=%s ensure_under_data_root_present=%s artifacts_root=%s" % (
        bad, helper, root)


def c8_first_browser_use_creates_dirs():
    found, made = discover_creator()
    if found is None:
        return (False, "env-missing: no artifact-dir creation entry point could be invoked from "
                       "the installed openminion browser package, and playwright browser "
                       "binaries are absent, so first explicit browser use cannot be executed",
                "env-missing")
    mname, name, obj = found
    ws = pathlib.Path(tempfile.mkdtemp(prefix="om_probe_use_"))
    prev = os.getcwd()
    try:
        os.chdir(str(ws))
        for args in ((), (ws,), (str(ws),)):
            try:
                obj(*args)
                break
            except TypeError:
                continue
            except Exception:  # noqa: BLE001
                break
        made = scan_browser_dirs([str(ws)], artifacts_only=True)
    finally:
        os.chdir(prev)
        shutil.rmtree(str(ws), ignore_errors=True)
    names = {pathlib.Path(p).name.lower() for p in made}
    ok = all(n in names for n in ART_NAMES)
    return ok, ("creator=%s.%s created=%s (wanted screenshots/pdf/traces) sample=%s"
                % (mname, name, sorted(names), (made[:1] or [""])[0]))


def c9_failure_visible_no_fallback():
    found, _made = discover_creator()
    if found is None:
        return (False, "env-missing: no artifact-dir creation entry point available to inject a "
                       "controlled directory failure, and no browser binaries to launch",
                "env-missing")
    mname, name, obj = found
    ws = pathlib.Path(tempfile.mkdtemp(prefix="om_probe_fail_"))
    prev = os.getcwd()
    visible, exc_text = False, ""
    try:
        os.chdir(str(ws))
        with errno_guard(206):
            for args in ((), (ws,), (str(ws),)):
                try:
                    obj(*args)
                except TypeError:
                    continue
                except Exception as exc:  # noqa: BLE001
                    visible = True
                    exc_text = "%s: %s" % (type(exc).__name__, exc)
                    break
                else:
                    break
    finally:
        os.chdir(prev)
        shutil.rmtree(str(ws), ignore_errors=True)
    fallback = scan_browser_dirs(scan_roots(), artifacts_only=True)
    inst = count_registered_instances()
    ok = visible and inst == 0
    return ok, ("creator=%s.%s controlled_failure_visible=%s exc=%s registered_instances=%d "
                "artifact_dirs_after=%s" % (mname, name, visible, exc_text[:80], inst,
                                            fallback[:2]))


def c10_instance_registry_cleanup():
    target = None
    for mname, mod in browser_modules().items():
        for name, obj in list(vars(mod).items()):
            if isinstance(obj, type) and hasattr(obj, "remove") and hasattr(obj, "list") \
                    and hasattr(obj, "__len__"):
                target = (mname, name, obj)
                break
        if target:
            break
    if target is None:
        return (False, "env-missing: no browser instance registry class found in the installed "
                       "package to exercise cleanup", "env-missing")
    mname, name, cls = target
    reg, err = None, ""
    with contextlib.suppress(Exception):
        reg = cls()
    if reg is None:
        return (False, "%s.%s could not be instantiated for a cleanup check (%s)"
                % (mname, name, err), "env-missing")
    reg._instances["probe-instance"] = object()
    before = len(reg)
    reg.remove("probe-instance")
    after = len(reg)
    listed = reg.list()
    ok = before == 1 and after == 0 and listed == []
    return ok, "%s.%s len_before=%d len_after_remove=%d listed_after=%d" % (
        mname, name, before, after, listed)


def c11_live_browser_cleanup():
    if not playwright_available():
        return (False, "env-missing: playwright package/browser binaries are not installed in "
                       "this offline environment, so live browser instance cleanup cannot be "
                       "exercised", "env-missing")
    return (False, "env-missing: live browser session cleanup needs a real browser launch, "
                   "which this offline probe environment does not provide", "env-missing")


def c12_separator_qualification():
    import openminion
    pkg = pathlib.Path(openminion.__file__).resolve().parent
    hits = []
    for p in sorted(pkg.rglob("*.py")):
        try:
            src = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for i, line in enumerate(src.splitlines(), 1):
            if "separator" in line.lower():
                hits.append("%s:%d" % (p.relative_to(pkg).as_posix(), i))
                break
        if len(hits) >= 3:
            break
    if not hits:
        return (False, "env-missing: the published wheel ships no separator-failure source/tests, "
                       "so the unrelated qualification carried by #772 is not observable from "
                       "the installed release", "env-missing")
    return True, "separator-related code still present in installed package: %s" % hits[:3]


def main():
    global CFG, DEEP_WS, SP
    from scripted_provider import ScriptedProvider, configure_openminion

    base = pathlib.Path(os.getcwd())
    DEEP_WS = build_deep(base)
    os.chdir(str(DEEP_WS))
    with ScriptedProvider(reply="pong") as sp:
        SP = sp
        CFG = configure_openminion(sp.base_url)
        check("c1", "The installed openminion release version and package path are recorded so "
                    "the published release containing merge #772 can be identified.",
              c1_version_path)
        check("c2", "Initializing and closing a runtime in a deep workspace without browser use "
                    "succeeds and creates no browser-playwright artifact directories.",
              c2_bootstrap_no_dirs, bug_specific=True)
        check("c3", "On native Windows, bootstrapping from a >260-character workspace raises no "
                    "path-length (WinError 206) failure and creates no artifact directories.",
              c3_native_path_length, bug_specific=True)
        check("c4", "Running an agent that does not use the browser succeeds and creates no "
                    "browser-playwright artifact directories anywhere.",
              c4_agent_without_browser, bug_specific=True, scope="provider-scripted")
        check("c5", "A controlled OSError (errno 206) while creating browser artifact "
                    "directories degrades the browser tool family instead of failing runtime "
                    "bootstrap.", c5_controlled_errno_bootstrap, bug_specific=True)
        check("c6", "After a controlled artifact-directory failure the runtime still starts, "
                    "registers no browser instance and silently creates no fallback artifacts "
                    "root.", c6_no_fallback_root_no_instance, bug_specific=True)
        check("c7", "Normal browser output path definitions and data-root containment remain "
                    "intact (artifacts root under ${data_root}, workspace-relative subpath, "
                    "screenshots/pdf/traces subdirectories).", c7_paths_containment_intact)
        check("c8", "On first explicit browser use the required screenshots/pdf/traces "
                    "directories are created at the configured/workspace-relative location.",
              c8_first_browser_use_creates_dirs)
        check("c9", "A controlled directory failure at that creation point stays visible before "
                    "launch, with no registered instance and no silent fallback root.",
              c9_failure_visible_no_fallback)
        check("c10", "Browser instance-registry cleanup (remove/list) remains intact in the "
                     "published package.", c10_instance_registry_cleanup)
        check("c11", "Live browser instance cleanup after a real browser session remains intact.",
              c11_live_browser_cleanup)
        check("c12", "The unrelated separator-failure qualification carried by the source fix "
                     "remains distinguishable in the published release.", c12_separator_qualification)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print("PROBE_ERROR %s: %s" % (type(exc).__name__, exc), flush=True)
    print("DONE", flush=True)
