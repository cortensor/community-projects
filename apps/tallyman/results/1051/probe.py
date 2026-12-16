#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1051 (ctx fake missing context_llm_call_id).

Acceptance items taken from the maintainer's note (PR #1056, dev 3a2437a8):
  A1 identify a published release containing fix commit 3a2437a8;
  A2 verify the released source fixture declares the `context_llm_call_id` field;
  A3 run the unchanged targeted self-improvement readiness test from that released source;
  A4 production code is unchanged and the readiness/isolation/conflict/cleanup assertions remain.

The published wheels install no tests/ tree, so the released fixture/test are taken from the
published SOURCE distribution (pip), and production behaviour is checked against the installed
published package.
"""
from __future__ import annotations

import ast
import hashlib
import importlib
import importlib.metadata as md
import inspect
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
import types
import urllib.request
import zipfile
from unittest.mock import MagicMock

CTX_ATTR = "context_llm_call_id"
TEST_NAME = "test_self_improvement_product_loop.py"
TEST_REL = "tests/e2e/test_self_improvement_product_loop.py"
TARGET_TEST = "test_opt_in_closed_runs_derive_read_only_authoring_readiness"
EXPECTED_FIX_RELEASE = "0.1.26"
PREV_RELEASE = "0.1.25"

try:
    _D = md.distribution("openminion")
    VERSION = _D.version
    DIST_FILES = [str(f).replace("\\", "/") for f in (_D.files or [])]
except Exception:  # noqa: BLE001
    VERSION, DIST_FILES = "unknown", []
WHEEL_HAS_TEST = any(f.endswith(TEST_NAME) for f in DIST_FILES)


def emit(cid, claim, ok, observed, bug_specific, scope):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed).replace("\n", " ").replace("\r", " ")[:300],
        "bug_specific": bool(bug_specific), "scope": scope,
    }), flush=True)


def run_check(cid, claim, bug_specific, fn):
    scope = "here"
    try:
        res = fn()
        if isinstance(res, tuple) and len(res) == 3:
            ok, observed, scope = res
        elif isinstance(res, tuple) and len(res) == 2:
            ok, observed = res
        else:
            ok, observed = bool(res), ""
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)


# ----------------------------------------------------------- released source ---
def _scan_roots():
    roots = [os.getcwd(), os.path.expanduser("~"), "/tmp", "/var/tmp", "/root",
             "/opt", "/srv", "/wheels", "/packages", "/pypi", "/var/cache",
             os.path.dirname(os.path.dirname(sys.executable))]
    for p in list(sys.path):
        if p and os.path.isdir(p):
            roots.append(os.path.dirname(p))
    out, seen = [], set()
    for r in roots:
        if r and os.path.isdir(r) and r not in seen:
            seen.add(r)
            out.append(r)
    return out


def scan_sdist_files(version):
    hits, deadline = [], time.time() + 40
    for base in _scan_roots():
        if time.time() > deadline:
            break
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules", ".git", "site-packages")]
            if time.time() > deadline:
                break
            for f in files:
                if f.startswith(f"openminion-{version}") and f.endswith((".tar.gz", ".tgz", ".zip")):
                    hits.append(os.path.join(root, f))
    return sorted(set(hits))


def local_findlinks(version):
    dirs = []
    for hit in scan_sdist_files(version):
        d = os.path.dirname(hit)
        if d not in dirs:
            dirs.append(d)
    for base in _scan_roots():
        for root, _dirs, files in os.walk(base):
            if any(f.startswith(f"openminion-{version}") and f.endswith(".whl") for f in files):
                if root not in dirs:
                    dirs.append(root)
            break
    return dirs[:6]


def _pip(cmd, timeout):
    try:
        p = subprocess.run([sys.executable, "-m", "pip"] + cmd, capture_output=True,
                           text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + "\n" + (p.stderr or "")
    except Exception as exc:  # noqa: BLE001
        return -1, f"{type(exc).__name__}: {exc}"


def obtain_sdist(version):
    """Return (archive_path, note) for the published source distribution of `version`."""
    notes = []
    dl = tempfile.mkdtemp(prefix="sdist-dl-")
    strategies = [
        ("pip download (default index)",
         ["download", "--no-deps", "--no-binary", ":all:", "-d", dl, "-v", f"openminion=={version}"]),
        ("pip download --no-build-isolation",
         ["download", "--no-deps", "--no-binary", ":all:", "--no-build-isolation",
          "-d", dl, "-v", f"openminion=={version}"]),
    ]
    for ld in local_findlinks(version):
        strategies.append((f"pip download --no-index --find-links {ld}",
                           ["download", "--no-deps", "--no-binary", ":all:", "--no-index",
                            "--find-links", ld, "-d", dl, "-v", f"openminion=={version}"]))
    for label, cmd in strategies:
        rc, blob = _pip(cmd, 240)
        for f in sorted(os.listdir(dl)):
            if f.startswith(f"openminion-{version}") and f.endswith((".tar.gz", ".tgz", ".zip")):
                return os.path.join(dl, f), f"{label}: {f}"
        for m in re.finditer(r"(https?://\S+openminion-" + re.escape(version) + r"\.(?:tar\.gz|tgz|zip))", blob):
            url = m.group(1).split("#")[0]
            try:
                data = urllib.request.urlopen(url, timeout=180).read()
            except Exception as exc:  # noqa: BLE001
                notes.append(f"fetch {url} -> {type(exc).__name__}")
                continue
            path = os.path.join(dl, os.path.basename(url))
            with open(path, "wb") as fh:
                fh.write(data)
            return path, f"fetched {url}"
        notes.append(f"{label} rc={rc}: {' '.join(blob.strip().split())[-150:]}")
    for hit in scan_sdist_files(version):
        return hit, f"found on local filesystem: {hit}"
    return None, "; ".join(notes)[:280]


_SD = {}


def sdist_state():
    if _SD:
        return _SD
    _SD.update({"archive": None, "root": None, "test_file": None, "note": ""})
    if WHEEL_HAS_TEST:
        _SD.update({"note": "the installed published distribution itself ships the test source"})
        return _SD
    path, note = obtain_sdist(VERSION)
    _SD["note"] = note
    if not path:
        return _SD
    dest = tempfile.mkdtemp(prefix="released-src-")
    try:
        if path.endswith(".zip"):
            with zipfile.ZipFile(path) as zf:
                zf.extractall(dest)
        else:
            with tarfile.open(path) as tf:
                tf.extractall(dest)
    except Exception as exc:  # noqa: BLE001
        _SD["note"] = f"extract failed: {type(exc).__name__}: {exc}"
        return _SD
    root = dest
    for child in sorted(os.listdir(dest)):
        if os.path.isdir(os.path.join(dest, child)):
            root = os.path.join(dest, child)
            break
    _SD["archive"] = path
    _SD["root"] = root
    for r, _dirs, files in os.walk(root):
        if TEST_NAME in files:
            _SD["test_file"] = os.path.join(r, TEST_NAME)
            break
    _SD["note"] = (f"{note}; extracted to {os.path.basename(root)}; released test file "
                   f"{'found' if _SD['test_file'] else 'ABSENT'}")
    return _SD


# --------------------------------------------------------------- fixture AST ---
def _is_sns(node):
    if isinstance(node, ast.Attribute):
        return node.attr == "SimpleNamespace"
    return isinstance(node, ast.Name) and node.id == "SimpleNamespace"


def ctx_kwargs(text):
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call) and _is_sns(node.func):
            kws = {k.arg for k in node.keywords if k.arg}
            if "user_input" in kws and "_services" in kws:
                return sorted(kws)
    return None


def call_meta(fn, ctx):
    sig = inspect.signature(fn)
    args, kwargs = [], {}
    params = list(sig.parameters.values())
    required = [p for p in params if p.default is inspect.Parameter.empty]
    ctx_param = next((p for p in required if p.name in ("ctx", "context")), None)
    if ctx_param is None and len(required) == 1:
        ctx_param = required[0]
    for p in required:
        val = ctx if (ctx_param is not None and p.name == ctx_param.name) else MagicMock(name=p.name)
        if p.kind == p.POSITIONAL_ONLY:
            args.append(val)
        else:
            kwargs[p.name] = val
    return fn(*args, **kwargs)


def _read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


# ------------------------------------------------------------------- checks ---
def c1_release_identity():
    st = sdist_state()
    ok = VERSION == EXPECTED_FIX_RELEASE
    return ok, (f"installed published openminion={VERSION}; the first release able to contain fix "
                f"commit 3a2437a8 is {EXPECTED_FIX_RELEASE} (predecessor {PREV_RELEASE}); "
                f"released source: {st.get('note')[:150]}")


def c2_fixture_field():
    st = sdist_state()
    tf = st.get("test_file")
    if not tf:
        return (False,
                f"released test source not reachable ({st.get('note')}); the published wheel installs "
                f"{len(DIST_FILES)} files and ships no tests/ tree, so the released fixture's "
                f"declared field cannot be read from the published artifact",
                "env-missing")
    kws = ctx_kwargs(_read(tf))
    if kws is None:
        return (False, f"released {tf}: ctx SimpleNamespace fixture not found", "here")
    ok = CTX_ATTR in kws
    return ok, f"released {tf}: ctx fixture kwargs={kws} declares {CTX_ATTR}={ok}"


def c3_targeted_test():
    st = sdist_state()
    tf, root = st.get("test_file"), st.get("root")
    if not tf or not root:
        return (False,
                f"released test source not reachable ({st.get('note')}); the unchanged targeted "
                f"readiness test cannot be run from the released source here",
                "env-missing")
    rc, blob = _pip(["install", "--quiet", "--disable-pip-version-check", "--no-input",
                     "pytest"], 200)
    if rc != 0:
        try:
            import pytest  # noqa: F401
        except Exception:  # noqa: BLE001
            return (False, f"pytest unavailable (pip rc={rc}: {' '.join(blob.split())[-120:]}); "
                           f"the targeted test cannot be run with its dependencies here",
                    "env-missing")
    src = os.path.join(root, "src")
    env = dict(os.environ)
    if os.path.isdir(os.path.join(src, "openminion")):
        env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"{tf}::{TARGET_TEST}"]
    try:
        p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=240)
    except Exception as exc:  # noqa: BLE001
        return (False, f"pytest invocation failed: {type(exc).__name__}: {exc}", "here")
    out = ((p.stdout or "") + "\n" + (p.stderr or "")).strip()
    missing = set(re.findall(r"No module named '([^']+)'", out))
    if p.returncode != 0 and missing:
        mods = sorted(missing)[:3]
        rc2, blob2 = _pip(["install", "--quiet", "--disable-pip-version-check", "--no-input"] + mods, 200)
        notes = f"installed missing deps {mods} rc={rc2}" if rc2 == 0 else f"could not install {mods}: rc={rc2}"
        try:
            p2 = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=240)
            out2 = ((p2.stdout or "") + "\n" + (p2.stderr or "")).strip()
            if p2.returncode == 0:
                return (True, f"{notes}; targeted test from released source passed: {out2[-180:]}", "here")
            out = out2
            p = p2
        except Exception as exc:  # noqa: BLE001
            return (False, f"{notes}; retry failed: {type(exc).__name__}: {exc}", "here")
    scope = "env-missing" if (p.returncode != 0 and missing) else "here"
    return p.returncode == 0, f"pytest rc={p.returncode}: {out[-240:]}", scope


def c4_assertions_retained():
    st = sdist_state()
    tf = st.get("test_file")
    if not tf:
        return (False, f"released test source not reachable ({st.get('note')}); the targeted test body "
                       f"cannot be inspected", "env-missing")
    text = _read(tf)
    tree = ast.parse(text)
    fns = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    target = [n for n in fns if n.name == TARGET_TEST]
    if not target:
        return (False, f"released {tf}: {TARGET_TEST} not present in the released source", "here")
    asserts = sum(1 for n in ast.walk(target[0]) if isinstance(n, ast.Assert))
    low = text.lower()
    markers = [k for k in ("readiness", "isolation", "conflict", "cleanup") if k in low]
    ok = asserts > 0 and len(target) == 1
    return ok, (f"released source keeps {len(fns)} test functions; targeted fn asserts={asserts}; "
                f"readiness/isolation/conflict/cleanup markers={markers}")


def c5_production_unchanged():
    mod = importlib.import_module("openminion.modules.brain.loop.adaptive.context")
    path = getattr(mod, "__file__", "") or ""
    src = _read(path) if path and os.path.isfile(path) else ""
    digest = hashlib.sha256(src.encode("utf-8")).hexdigest()[:16]
    direct = ("ctx." + CTX_ATTR) in src
    lc = importlib.import_module("openminion.modules.brain.execution.loop_contracts")
    fields = getattr(getattr(lc, "ExecutionContext"), "__dataclass_fields__", {})
    has_field = CTX_ATTR in fields
    default = fields[CTX_ATTR].default if has_field else "MISSING"
    stale = types.SimpleNamespace(user_input="x", options=types.SimpleNamespace(profile=None),
                                  llm_adapter=types.SimpleNamespace(client=None))
    try:
        call_meta(getattr(mod, "_adaptive_loop_metadata"), stale)
        defect = "no AttributeError (production read is defensive)"
    except AttributeError as exc:
        defect = f"AttributeError: {exc}"
    except Exception as exc:  # noqa: BLE001
        defect = f"{type(exc).__name__}: {exc}"
    ok = bool(direct) and has_field and default is None
    return ok, (f"adaptive/context.py sha256={digest}; direct read ctx.{CTX_ATTR}={direct}; "
                f"ExecutionContext.{CTX_ATTR} default={default!r}; stale ctx fake -> {defect[:80]}")


def c6_released_vs_installed():
    st = sdist_state()
    root = st.get("root")
    if not root:
        return (False, f"released source not reachable ({st.get('note')}); released source cannot be "
                       f"compared with the installed published package", "env-missing")
    rel = None
    for r, _dirs, files in os.walk(root):
        if "context.py" in files and r.replace("\\", "/").endswith("/adaptive"):
            rel = os.path.join(r, "context.py")
            break
    mod = importlib.import_module("openminion.modules.brain.loop.adaptive.context")
    inst = getattr(mod, "__file__", "") or ""
    if not rel or not inst:
        return (False, "released adaptive/context.py not found in the extracted released source",
                "env-missing")
    with open(rel, "rb") as fh:
        a = hashlib.sha256(fh.read()).hexdigest()[:16]
    with open(inst, "rb") as fh:
        b = hashlib.sha256(fh.read()).hexdigest()[:16]
    return a == b, f"released source adaptive/context.py sha256={a} vs installed published package sha256={b}"


def c7_fixed_shape_ctx():
    mod = importlib.import_module("openminion.modules.brain.loop.adaptive.context")
    ctx = types.SimpleNamespace(user_input="x", options=types.SimpleNamespace(profile=None),
                                llm_adapter=types.SimpleNamespace(client=None), **{CTX_ATTR: None})
    meta = call_meta(getattr(mod, "_adaptive_loop_metadata"), ctx)
    keys = sorted(meta)[:8] if isinstance(meta, dict) else meta
    ok = isinstance(meta, dict) and CTX_ATTR not in meta
    return ok, (f"ctx fake declaring {CTX_ATTR}=None (the fixed fixture shape) is accepted by "
                f"production _adaptive_loop_metadata -> {type(meta).__name__} keys={keys}")


def c8_published_artifact_provides_test():
    st = sdist_state()
    provided = bool(st.get("test_file")) or WHEEL_HAS_TEST
    where = ("published source distribution" if st.get("test_file")
             else ("installed wheel" if WHEEL_HAS_TEST else "no published artifact found"))
    return (True if provided else False,
            f"installed wheel ships {len(DIST_FILES)} files, test source in wheel={WHEEL_HAS_TEST}; "
            f"targeted test source provided by: {where}; {st.get('note')[:120]}",
            "here" if provided else "env-missing")


run_check("c1", "A1: the installed published release is the first release containing fix commit 3a2437a8 (PR #1056).",
          True, c1_release_identity)
run_check("c2", "A2: the released source fixture for the self-improvement product loop declares the context_llm_call_id field.",
          True, c2_fixture_field)
run_check("c3", "A3: the unchanged targeted self-improvement readiness test passes when run from the released source with its dependencies.",
          True, c3_targeted_test)
run_check("c4", "A4: the targeted readiness test and its readiness/isolation/conflict/cleanup assertions remain in the released source.",
          False, c4_assertions_retained)
run_check("c5", "A4: production code is unchanged - ExecutionContext still declares context_llm_call_id=None and the adaptive metadata reader still reads ctx.context_llm_call_id.",
          False, c5_production_unchanged)
run_check("c6", "A4: the released source and the installed published package carry identical production code for the adaptive context module.",
          False, c6_released_vs_installed)
run_check("c7", "A2: a ctx fake declaring context_llm_call_id=None (the fixed fixture shape) is accepted by production without AttributeError.",
          False, c7_fixed_shape_ctx)
run_check("c8", "A2/A3: the published release provides the targeted self-improvement readiness test source in a published artifact.",
          False, c8_published_artifact_provides_test)
print("DONE", flush=True)
