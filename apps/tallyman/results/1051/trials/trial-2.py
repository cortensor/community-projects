#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1051 (ctx fake missing context_llm_call_id).

Acceptance items taken from the maintainer's note:
  A1 identify a published release containing fix commit 3a2437a8 (PR #1056);
  A2 verify the released source fixture declares the `context_llm_call_id` field;
  A3 run the unchanged targeted self-improvement readiness test from that released source;
  A4 production code is unchanged and the readiness/isolation/conflict/cleanup assertions remain.

The published wheels install no tests/ tree, so the released fixture/test are taken from the
published SOURCE distribution served by the reachable package index; production behaviour is
checked against the installed published package.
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
import types
import urllib.parse
import urllib.request
import zipfile

TEST_NAME = "test_self_improvement_product_loop.py"
TEST_REL = "tests/e2e/test_self_improvement_product_loop.py"
TARGET_TEST = "test_opt_in_closed_runs_derive_read_only_authoring_readiness"
CTX_ATTR = "context_llm_call_id"
EXPECTED_FIX_RELEASE = "0.1.26"
PREV_RELEASE = "0.1.25"


def emit(cid, claim, ok, observed, bug_specific, scope):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed).replace("\n", " ").replace("\r", " ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec), flush=True)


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


VERSION = "unknown"
DIST_FILES = []
try:
    _dist = md.distribution("openminion")
    VERSION = _dist.version
    DIST_FILES = [str(f).replace("\\", "/") for f in (_dist.files or [])]
except Exception:  # noqa: BLE001
    pass


# ------------------------------------------------------------ package index ---
def _config_blobs():
    blobs = []
    try:
        p = subprocess.run([sys.executable, "-m", "pip", "config", "list"],
                           capture_output=True, text=True, timeout=60)
        blobs.append(p.stdout or "")
    except Exception:  # noqa: BLE001
        pass
    for path in (os.path.join(os.path.expanduser("~"), ".pip", "pip.conf"),
                 os.path.join(os.path.expanduser("~"), ".config", "pip", "pip.conf"),
                 os.path.join(sys.prefix, "pip.conf"),
                 "/etc/pip.conf"):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                blobs.append(fh.read())
        except Exception:  # noqa: BLE001
            pass
    return blobs


def index_candidates():
    cands = []

    def add(u):
        u = (u or "").strip().strip('"').strip("'")
        if u and u not in cands:
            cands.append(u)

    for var in ("PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_FIND_LINKS"):
        add(os.environ.get(var, ""))
    for blob in _config_blobs():
        for m in re.finditer(r"(?im)^[^\n=]*?(?:index-url|find-links)\s*=\s*(.+?)\s*$", blob):
            add(m.group(1))
    return cands


def _http_bytes(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "tallyman-probe/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _simple_urls(base):
    b = base.rstrip("/")
    if b.endswith("/simple"):
        yield b + "/openminion/"
    else:
        yield b + "/simple/openminion/"


def index_listing():
    versions, links, notes = [], [], []
    for base in index_candidates():
        if os.path.isdir(base):
            for f in sorted(os.listdir(base)):
                m = re.match(r"openminion-([0-9][^-]*)\.(?:tar\.gz|tgz|zip)$", f)
                if m:
                    versions.append(m.group(1))
                    links.append((os.path.join(base, f), "find-links"))
            continue
        if not base.startswith("http"):
            continue
        for simple in _simple_urls(base):
            try:
                page = _http_bytes(simple).decode("utf-8", "replace")
            except Exception as exc:  # noqa: BLE001
                notes.append(f"{simple} -> {type(exc).__name__}")
                continue
            for href in re.findall(r"""href=["']([^"']+)["']""", page):
                url = urllib.parse.urljoin(simple, href)
                name = os.path.basename(urllib.parse.urlparse(url).path)
                m = re.match(r"openminion-([0-9][^-]*)\.(?:tar\.gz|tgz|zip)$", name)
                if m:
                    versions.append(m.group(1))
                    links.append((url, simple))
    return sorted(set(versions)), links, "; ".join(notes)[:200]


_SDIST = {"done": False}


def sdist_state():
    if _SDIST["done"]:
        return _SDIST
    _SDIST["done"] = True
    _SDIST.update({"path": None, "root": None, "test_file": None, "versions": [], "info": ""})
    versions, links, notes = index_listing()
    _SDIST["versions"] = versions
    target = None
    for url, origin in links:
        if EXPECTED_FIX_RELEASE in url:
            target = (url, origin)
            break
    if target is None:
        for url, origin in links:
            if VERSION in url:
                target = (url, origin)
                break
    if target is None:
        _SDIST["info"] = (f"no source distribution published on the reachable index "
                          f"(sdists found={len(links)}, notes={notes})")
        return _SDIST
    url, origin = target
    try:
        if url.startswith("http"):
            data = _http_bytes(url, timeout=180)
            fd, path = tempfile.mkstemp(suffix=".sdist")
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
        else:
            path = url
    except Exception as exc:  # noqa: BLE001
        _SDIST["info"] = f"source distribution download failed for {url}: {type(exc).__name__}: {exc}"
        return _SDIST
    dest = tempfile.mkdtemp(prefix="released-src-")
    try:
        if path.endswith(".zip"):
            with zipfile.ZipFile(path) as zf:
                zf.extractall(dest)
        else:
            with tarfile.open(path) as tf:
                tf.extractall(dest)
    except Exception as exc:  # noqa: BLE001
        _SDIST["info"] = f"source distribution extract failed: {type(exc).__name__}: {exc}"
        return _SDIST
    root = dest
    for child in sorted(os.listdir(dest)):
        if os.path.isdir(os.path.join(dest, child)):
            root = os.path.join(dest, child)
            break
    _SDIST["path"] = path
    _SDIST["root"] = root
    for r, _dirs, files in os.walk(root):
        if TEST_NAME in files:
            _SDIST["test_file"] = os.path.join(r, TEST_NAME)
            break
    _SDIST["info"] = (f"source dist {os.path.basename(url)} via {origin}, root={os.path.basename(root)}, "
                      f"released test file {'found' if _SDIST['test_file'] else 'absent'}")
    return _SDIST


def ensure_pytest():
    try:
        import pytest
        return True, f"pytest {pytest.__version__} already installed"
    except Exception:  # noqa: BLE001
        pass
    try:
        import pip  # noqa: F401
    except Exception:  # noqa: BLE001
        try:
            subprocess.run([sys.executable, "-m", "ensurepip", "--default-pip"],
                           capture_output=True, text=True, timeout=180)
        except Exception:  # noqa: BLE001
            pass
    try:
        p = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet",
                            "--disable-pip-version-check", "--no-input", "pytest"],
                           capture_output=True, text=True, timeout=300)
        if p.returncode == 0:
            import pytest
            return True, f"installed pytest {pytest.__version__} from the reachable index"
        tail = ((p.stdout or "") + (p.stderr or "")).strip()[-160:]
        return False, f"pip install pytest failed rc={p.returncode}: {tail}"
    except Exception as exc:  # noqa: BLE001
        return False, f"pip unavailable: {type(exc).__name__}: {exc}"


# --------------------------------------------------------------- fixture AST ---
def _is_sns(node):
    if isinstance(node, ast.Attribute):
        return node.attr == "SimpleNamespace"
    return isinstance(node, ast.Name) and node.id == "SimpleNamespace"


def ctx_kwargs(text):
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_sns(node.func):
            kws = {k.arg for k in node.keywords if k.arg}
            if "user_input" in kws and "_services" in kws:
                return sorted(kws)
    return None


def _call_metadata(fn, ctx):
    sig = inspect.signature(fn)
    kwargs = {}
    for p in sig.parameters.values():
        if p.name == "ctx":
            kwargs[p.name] = ctx
        elif p.default is inspect.Parameter.empty:
            raise TypeError(f"unsupported required parameter '{p.name}'")
    return fn(**kwargs)


# ------------------------------------------------------------------- checks ---
def c1_release_identity():
    st = sdist_state()
    versions = st.get("versions") or []
    ok = VERSION == EXPECTED_FIX_RELEASE
    extra = "; no reachable index listing"
    if versions:
        def key(v):
            return [int(x) if x.isdigit() else 0 for x in re.split(r"[.\-+]", v)[:4]]
        srt = sorted(set(versions), key=key)
        if EXPECTED_FIX_RELEASE in srt:
            i = srt.index(EXPECTED_FIX_RELEASE)
            prev = srt[i - 1] if i > 0 else None
            ok = ok and prev == PREV_RELEASE
            extra = f"; index publishes {srt[-6:]}, predecessor of {EXPECTED_FIX_RELEASE} = {prev}"
        else:
            ok = False
            extra = f"; index publishes {srt[-6:]}, {EXPECTED_FIX_RELEASE} not listed"
    return ok, (f"installed openminion={VERSION} (first release that can contain fix commit "
                f"3a2437a8 = {EXPECTED_FIX_RELEASE}){extra}")


def c2_fixture_field():
    st = sdist_state()
    tf = st.get("test_file")
    if not tf:
        return (False,
                f"released test source unavailable ({st.get('info')}); the published wheel installs "
                f"{len(DIST_FILES)} files and ships no tests/ tree, so the released fixture field "
                f"cannot be read from the published artifact",
                "env-missing")
    with open(tf, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    kws = ctx_kwargs(text)
    if kws is None:
        return (False, f"released {tf}: ctx SimpleNamespace fixture not found", "here")
    ok = CTX_ATTR in kws
    return ok, f"released {tf}: ctx fixture kwargs={kws} declares {CTX_ATTR}={ok}"


def c3_targeted_test_runs():
    st = sdist_state()
    tf, root = st.get("test_file"), st.get("root")
    if not tf or not root:
        return (False,
                f"released test source unavailable ({st.get('info')}); the targeted readiness test "
                f"cannot be run from the released source here",
                "env-missing")
    have, info = ensure_pytest()
    if not have:
        return (False, f"{info}; the targeted readiness test cannot be run with its dependencies here",
                "env-missing")
    env = dict(os.environ)
    src = os.path.join(root, "src")
    if os.path.isdir(os.path.join(src, "openminion")):
        env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"{tf}::{TARGET_TEST}"]
    try:
        p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=300)
    except Exception as exc:  # noqa: BLE001
        return (False, f"pytest invocation failed: {type(exc).__name__}: {exc}", "here")
    out = ((p.stdout or "") + "\n" + (p.stderr or "")).strip()
    tail = out[-240:]
    missing_mod = ("ModuleNotFoundError" in out) or ("No module named" in out)
    scope = "env-missing" if (missing_mod and p.returncode != 0) else "here"
    return (p.returncode == 0, f"pytest rc={p.returncode}: {tail}", scope)


def c4_assertions_retained():
    st = sdist_state()
    tf = st.get("test_file")
    if not tf:
        return (False, f"released test source unavailable ({st.get('info')}); the targeted test body "
                       f"cannot be inspected", "env-missing")
    with open(tf, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    tree = ast.parse(text)
    fns = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    target = [n for n in fns if n.name == TARGET_TEST]
    if not target:
        return (False, f"released {tf}: {TARGET_TEST} not present in the released source", "here")
    asserts = sum(1 for n in ast.walk(target[0]) if isinstance(n, ast.Assert))
    markers = [k for k in ("readiness", "isolation", "conflict", "cleanup") if k in text.lower()]
    ok = asserts > 0 and len(target) == 1
    return ok, (f"released source keeps {len(fns)} test functions; targeted fn assert statements={asserts}; "
                f"readiness/isolation/conflict/cleanup markers={markers}")


def c5_production_unchanged():
    mod = importlib.import_module("openminion.modules.brain.loop.adaptive.context")
    src_path = getattr(mod, "__file__", "") or ""
    src = ""
    if src_path and os.path.isfile(src_path):
        with open(src_path, "r", encoding="utf-8", errors="replace") as fh:
            src = fh.read()
    digest = hashlib.sha256(src.encode("utf-8")).hexdigest()[:16]
    direct = ("ctx." + CTX_ATTR) in src
    lc = importlib.import_module("openminion.modules.brain.execution.loop_contracts")
    fields = getattr(getattr(lc, "ExecutionContext"), "__dataclass_fields__", {})
    has_field = CTX_ATTR in fields
    default = fields[CTX_ATTR].default if has_field else "MISSING"
    stale = types.SimpleNamespace(user_input="x", options=types.SimpleNamespace(profile=None),
                                  llm_adapter=types.SimpleNamespace(client=None))
    defect = "no AttributeError raised"
    try:
        fn = getattr(mod, "_adaptive_loop_metadata")
        _call_metadata(fn, stale)
    except AttributeError as exc:
        defect = f"AttributeError: {exc}"
    except TypeError as exc:
        defect = f"call shape unsupported: {exc}"
    except Exception as exc:  # noqa: BLE001
        defect = f"{type(exc).__name__}: {exc}"
    ok = bool(direct) and has_field and default is None
    return ok, (f"adaptive/context.py sha256={digest}; direct read ctx.{CTX_ATTR}={direct}; "
                f"ExecutionContext.{CTX_ATTR} default={default!r}; stale-fake behaviour: {defect[:90]}")


def c6_released_source_matches_package():
    st = sdist_state()
    root = st.get("root")
    if not root:
        return (False, f"released source unavailable ({st.get('info')}); the released source cannot be "
                       f"compared with the installed published package", "env-missing")
    mod = importlib.import_module("openminion.modules.brain.loop.adaptive.context")
    inst_path = getattr(mod, "__file__", "") or ""
    rel = None
    for r, _dirs, files in os.walk(root):
        if "context.py" in files and r.replace("\\", "/").endswith("/adaptive"):
            rel = os.path.join(r, "context.py")
            break
    if not rel or not inst_path:
        return (False, "released adaptive/context.py not found in the extracted released source",
                "env-missing")
    with open(rel, "rb") as fh:
        a = hashlib.sha256(fh.read()).hexdigest()[:16]
    with open(inst_path, "rb") as fh:
        b = hashlib.sha256(fh.read()).hexdigest()[:16]
    return a == b, f"released source adaptive/context.py sha256={a} vs installed published package sha256={b}"


def c7_fixed_shape_ctx_accepted():
    mod = importlib.import_module("openminion.modules.brain.loop.adaptive.context")
    fn = getattr(mod, "_adaptive_loop_metadata")
    ctx = types.SimpleNamespace(user_input="x", options=types.SimpleNamespace(profile=None),
                                llm_adapter=types.SimpleNamespace(client=None),
                                **{CTX_ATTR: None})
    meta = _call_metadata(fn, ctx)
    keys = sorted(meta)[:8] if isinstance(meta, dict) else meta
    ok = isinstance(meta, dict) and CTX_ATTR not in meta
    return ok, (f"ctx fake declaring {CTX_ATTR}=None is accepted by production _adaptive_loop_metadata -> "
                f"{type(meta).__name__} keys={keys}")


run_check("c1", "A1: the installed published release is the first release containing fix commit 3a2437a8 (PR #1056).",
          True, c1_release_identity)
run_check("c2", "A2: the released source fixture for the self-improvement product loop declares the context_llm_call_id field.",
          True, c2_fixture_field)
run_check("c3", "A3: the unchanged targeted self-improvement readiness test passes when run from the released source with its dependencies.",
          True, c3_targeted_test_runs)
run_check("c4", "A4: the targeted readiness test and its readiness/isolation/conflict/cleanup assertions remain in the released source.",
          False, c4_assertions_retained)
run_check("c5", "A4: production code is unchanged - ExecutionContext still declares context_llm_call_id=None and the adaptive metadata reader still reads ctx.context_llm_call_id.",
          False, c5_production_unchanged)
run_check("c6", "A4: the released source and the installed published package carry identical production code for the adaptive context module.",
          False, c6_released_source_matches_package)
run_check("c7", "A2: a ctx fake declaring context_llm_call_id=None (the fixed fixture shape) is accepted by production without AttributeError.",
          False, c7_fixed_shape_ctx_accepted)
print("DONE", flush=True)
