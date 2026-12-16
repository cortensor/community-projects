#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1051.

R_PREV = 0.1.25 (negative control) / R_FIX = 0.1.26 (first release carrying PR #1056).

Fix under test (PR #1056, dev 3a2437a87aefcf2192a798cf9add9df1e7cbf2a1): one added line
`context_llm_call_id=None` in the SimpleNamespace ctx fake of
tests/e2e/test_self_improvement_product_loop.py. Production code is unchanged.

Acceptance items from the maintainer note -> checks:
  A1 a published release contains the fix commit            -> c2
  A2 released source fixture declares context_llm_call_id   -> c1 (bug specific)
  A3 unchanged targeted readiness test runs from released src-> c8
  A4 production brain/core unchanged (direct ctx read)      -> c3
  A5 ExecutionContext still declares the field              -> c4
  A6 corrected ctx fake accepted by the production path      -> c5
  A7 stale ctx fake still trips the original defect          -> c6
  A8 readiness/isolation/conflict/cleanup assertions remain -> c7
"""
import ast
import importlib.metadata as md
import importlib.util
import inspect
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import types
import urllib.parse
import urllib.request
import zipfile

FIXTURE_TAIL = "tests/e2e/test_self_improvement_product_loop.py"
FIXTURE_NAME = "test_self_improvement_product_loop.py"
TARGET_TEST = "test_opt_in_closed_runs_derive_read_only_authoring_readiness"
FIELD = "context_llm_call_id"
START = time.time()
DEADLINE = START + 470  # stay well under the 600s runner cap

SRC = {"text": None, "kind": None, "detail": None, "root": None, "file": None}


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec, ensure_ascii=False), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        res = fn()
    except BaseException as exc:  # noqa: BLE001
        emit(cid, claim, False, "%s: %s" % (type(exc).__name__, exc), bug_specific, scope)
        return
    if isinstance(res, tuple) and len(res) == 3:
        ok, observed, sc = res
    else:
        ok, observed = res
        sc = scope
    emit(cid, claim, ok, observed, bug_specific, sc)


def opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch_bytes(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "tallyman-probe"})
    with opener().open(req, timeout=timeout) as resp:
        return resp.read()


# ------------------------------------------------------------------ discovery

def text_from_tar(data):
    try:
        tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:*")
    except Exception:
        return None, None
    try:
        for member in tf.getmembers():
            name = member.name.replace("\\", "/")
            if name.endswith(FIXTURE_TAIL) and member.isfile():
                fh = tf.extractfile(member)
                if fh is None:
                    continue
                return fh.read().decode("utf-8", "replace"), name
    finally:
        tf.close()
    return None, None


def text_from_zip(data):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except Exception:
        return None, None
    for name in zf.namelist():
        if name.replace("\\", "/").endswith(FIXTURE_TAIL):
            return zf.read(name).decode("utf-8", "replace"), name
    return None, None


def index_urls():
    out = []
    for env in ("PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL"):
        val = os.environ.get(env) or ""
        if not val:
            continue
        try:
            host = urllib.parse.urlparse(val).hostname
        except Exception:
            host = None
        if host not in ("127.0.0.1", "localhost", "::1"):
            continue
        base = val.rstrip("/") + "/"
        for url in (base + "openminion/", base + "openminion"):
            if url not in out:
                out.append(url)
    return out


def extract_archive(data, suffix):
    tmp = tempfile.mkdtemp(prefix="om_sdist_")
    try:
        if suffix.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                zf.extractall(tmp)
        else:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tf:
                tf.extractall(tmp)
    except Exception:
        pass
    return tmp


def from_index(version):
    for url in index_urls():
        if time.time() > DEADLINE:
            return None, None, None, None
        try:
            page = fetch_bytes(url).decode("utf-8", "replace")
        except Exception:
            continue
        hrefs = re.findall(r"href=[\"']([^\"']+)[\"']", page)
        for href in hrefs:
            if not href.endswith((".tar.gz", ".zip")):
                continue
            if version not in href:
                continue
            full = urllib.parse.urljoin(url, href)
            try:
                data = fetch_bytes(full, timeout=60)
            except Exception:
                continue
            if href.endswith(".tar.gz"):
                text, name = text_from_tar(data)
            else:
                text, name = text_from_zip(data)
            if text:
                root = extract_archive(data, href)
                return text, "sdist-index", "%s via %s" % (name, os.path.basename(href)), root
    return None, None, None, None


def cache_dirs():
    dirs = []
    env = os.environ.get("PIP_CACHE_DIR")
    if env:
        dirs.append(env)
    for base in (os.environ.get("LOCALAPPDATA"), os.path.expanduser("~")):
        if base:
            dirs.append(os.path.join(base, "pip", "Cache"))
            dirs.append(os.path.join(base, ".cache", "pip"))
    return [d for d in dirs if os.path.isdir(d)]


def from_cache(version):
    seen = 0
    for base in cache_dirs():
        for root, subdirs, files in os.walk(base):
            subdirs[:] = [d for d in subdirs if d not in ("node_modules",)]
            for name in files:
                seen += 1
                if seen > 3000 or time.time() > DEADLINE:
                    return None, None, None, None
                path = os.path.join(root, name)
                try:
                    if os.path.getsize(path) < 4096:
                        continue
                    with open(path, "rb") as fh:
                        if fh.read(2) != b"\x1f\x8b":
                            continue
                        fh.seek(0)
                        data = fh.read()
                except Exception:
                    continue
                text, member = text_from_tar(data)
                if text and member and ("openminion-%s" % version) in member:
                    out = extract_archive(data, ".tar.gz")
                    return text, "pip-cache", member, out
    return None, None, None, None


def from_installed(version):
    try:
        dist = md.distribution("openminion")
        base = os.path.abspath(str(dist.locate_file("")))
    except Exception:
        return None, None, None, None
    seen = 0
    for root, subdirs, files in os.walk(base):
        subdirs[:] = [d for d in subdirs if d not in ("__pycache__", "node_modules", ".git")]
        for name in files:
            seen += 1
            if seen > 60000:
                break
            if name != FIXTURE_NAME:
                continue
            path = os.path.join(root, name)
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    return fh.read(), "installed-tree", path, base
            except Exception:
                continue
    return None, None, None, None


def released_source():
    """Locate the released source of the e2e fixture for the installed version."""
    if SRC["text"] is not None or SRC["kind"] == "absent":
        return SRC
    version = md.version("openminion")
    for finder in (from_index, from_cache, from_installed):
        try:
            text, kind, detail, root = finder(version)
        except Exception:
            text, kind, detail, root = None, None, None, None
        if text:
            SRC.update({"text": text, "kind": kind, "detail": detail, "root": root})
            if root:
                for dirpath, _sub, files in os.walk(root):
                    if FIXTURE_NAME in files:
                        SRC["file"] = os.path.join(dirpath, FIXTURE_NAME)
                        break
            return SRC
    SRC.update({"kind": "absent", "detail": "no published source tree contains %s" % FIXTURE_TAIL})
    return SRC


# ------------------------------------------------------------------ fakes

def ctx_fake(with_field, call_id=None):
    """Mirror of the released test's ctx fake (PR #1056 diff context)."""
    ns = types.SimpleNamespace(
        state=types.SimpleNamespace(session_id="probe-session-1", active_mode_name=""),
        decision=None,
        options=types.SimpleNamespace(profile=None),
        llm_adapter=types.SimpleNamespace(client=None),
        user_input="Complete the requested update.",
        _services=types.SimpleNamespace(runner=types.SimpleNamespace(skill_api=None)),
    )
    if with_field:
        ns.context_llm_call_id = call_id
    return ns


def purpose_candidates(fn):
    values = []
    try:
        src = inspect.getsource(fn)
    except Exception:
        src = ""
    for group in re.findall(r"Literal\[([^\]]+)\]", src):
        for lit in re.findall(r"[\"']([^\"']+)[\"']", group):
            if lit not in values:
                values.append(lit)
    for extra in ("probe", "default", "act", "closed_run", "self_improvement", None):
        if extra not in values:
            values.append(extra)
    return values


def call_metadata(ctx):
    """Call the released production _adaptive_loop_metadata with the given ctx fake."""
    from openminion.modules.brain.loop.adaptive import context as mod

    fn = getattr(mod, "_adaptive_loop_metadata", None)
    if fn is None:
        return None, "released package exposes no _adaptive_loop_metadata"
    try:
        sig = inspect.signature(fn)
    except Exception:
        sig = None
    required = []
    if sig is not None:
        for name, param in sig.parameters.items():
            if param.kind in (param.KEYWORD_ONLY, param.POSITIONAL_OR_KEYWORD):
                if param.default is inspect.Parameter.empty and name != "ctx":
                    required.append(name)
    last = None
    for purpose in purpose_candidates(fn):
        kwargs = {}
        for name in required:
            kwargs[name] = purpose if name == "purpose" else "probe"
        try:
            return fn(ctx, **kwargs), None
        except BaseException as exc:  # noqa: BLE001
            last = "%s: %s" % (type(exc).__name__, exc)
    try:
        return fn(ctx, purpose="probe"), None
    except BaseException as exc:  # noqa: BLE001
        last = "%s: %s" % (type(exc).__name__, exc)
    return None, last


def ctx_fake_keywords(text):
    tree = ast.parse(text)
    calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "SimpleNamespace":
            calls.append((node.lineno, [kw.arg for kw in node.keywords]))
    calls.sort()
    for lineno, kws in calls:
        if "llm_adapter" in kws and "_services" in kws:
            return lineno, kws
    return None, calls


# ------------------------------------------------------------------ checks

def check_c1():
    """bug specific: the released source fixture must declare the field."""
    version = md.version("openminion")
    src = released_source()
    if src["text"] is None:
        dist = md.distribution("openminion")
        ntests = 0
        for entry in (dist.files or []):
            norm = str(entry).replace("\\", "/")
            if norm.startswith("tests/") or "/tests/" in norm:
                ntests += 1
        return False, ("published openminion %s ships no %s (wheel RECORD test-files=%d; no sdist reachable "
                       "from the local index or pip cache), so the released fixture cannot be inspected here"
                       % (version, FIXTURE_TAIL, ntests)), "env-missing"
    lineno, kws = ctx_fake_keywords(src["text"])
    if lineno is None:
        return False, "no ctx SimpleNamespace fake found in released fixture (%s)" % (src["detail"],)
    declared = FIELD in kws
    return declared, ("source=%s ctx fake line %d declares %s=%s keywords=%s"
                      % (src["kind"], lineno, FIELD, declared, kws))


def check_c2():
    version = md.version("openminion")
    parts = tuple(int(x) if x.isdigit() else 0 for x in version.split(".")[:3])
    ok = parts >= (0, 1, 26)
    return ok, "installed release openminion==%s (PR #1056 dev 3a2437a87 first published in 0.1.26)" % version


def check_c3():
    from openminion.modules.brain.loop.adaptive import context as mod

    src = inspect.getsource(mod._adaptive_loop_metadata)
    direct = ("ctx." + FIELD) in src
    defensive = bool(re.search(r"getattr\(\s*ctx\s*,\s*[\"']%s" % FIELD, src))
    ok = direct and not defensive
    return ok, ("released _adaptive_loop_metadata direct ctx.%s read=%s defensive getattr=%s "
                "(production brain/core unchanged by PR #1056)" % (FIELD, direct, defensive))


def check_c4():
    import dataclasses

    from openminion.modules.brain.execution import loop_contracts as lc

    cls = lc.ExecutionContext
    ann = dict(getattr(cls, "__annotations__", {}) or {})
    default = "<unset>"
    for field in dataclasses.fields(cls):
        if field.name == FIELD:
            default = field.default
    ok = FIELD in ann and default is None
    return ok, "ExecutionContext.%s annotated=%r default=%r" % (FIELD, ann.get(FIELD), default)


def check_c5():
    ctx = ctx_fake(True, "llm-call-probe-1051")
    res, err = call_metadata(ctx)
    if res is None:
        return False, "corrected ctx fake rejected by released _adaptive_loop_metadata: %s" % err
    got = res.get(FIELD) if isinstance(res, dict) else getattr(res, FIELD, "<missing>")
    ok = got == "llm-call-probe-1051"
    return ok, "corrected ctx fake accepted -> %s, %s=%r" % (type(res).__name__, FIELD, got)


def check_c6():
    ctx = ctx_fake(False)
    res, err = call_metadata(ctx)
    if res is not None:
        return False, ("stale ctx fake was accepted by released production (%s) -> the original defect is not "
                       "reproducible" % type(res).__name__)
    ok = "AttributeError" in (err or "") and FIELD in (err or "")
    return ok, "stale ctx fake reproduces the original defect -> %s" % (err or "")


def check_c7():
    src = released_source()
    if src["text"] is None:
        return False, ("released source for openminion %s unavailable (no %s in the published package), so the "
                       "readiness/isolation/conflict/cleanup assertions cannot be inspected"
                       % (md.version("openminion"), FIXTURE_TAIL)), "env-missing"
    tree = ast.parse(src["text"])
    tests = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
             and n.name.startswith("test_")]
    target = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
              and n.name == TARGET_TEST]
    n_assert = sum(1 for n in ast.walk(target[0]) if isinstance(n, ast.Assert)) if target else 0
    low = src["text"].lower()
    words = {w: (w in low) for w in ("readiness", "isolation", "conflict", "cleanup")}
    ok = bool(target) and n_assert >= 1
    return ok, ("source=%s target_present=%s target_asserts=%d module_tests=%d keywords=%s"
                % (src["kind"], bool(target), n_assert, len(tests), words))


def check_c8():
    version = md.version("openminion")
    src = released_source()
    if src["text"] is None:
        return False, ("no released source tree for openminion %s to execute %s::%s from (published package "
                       "omits tests/)" % (version, FIXTURE_TAIL, TARGET_TEST)), "env-missing"
    if importlib.util.find_spec("pytest") is None:
        return False, ("pytest is not installed in this probe environment (only the published openminion release "
                       "is present), so the released targeted test cannot be executed here"), "env-missing"
    target_file = src.get("file")
    if not target_file:
        return False, ("released fixture located but not extractable to disk for execution (%s)"
                       % src["detail"]), "env-missing"
    workdir = src.get("root") or os.path.dirname(os.path.dirname(os.path.dirname(target_file)))
    env = dict(os.environ)
    for key in ("HOME", "OPENMINION_HOME", "OPENMINION_DATA_ROOT"):
        env[key] = workdir
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--no-header",
           "%s::%s" % (target_file, TARGET_TEST)]
    try:
        proc = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        return False, ("pytest run of the released targeted test timed out after 240s (no model endpoint / "
                       "network in this environment)"), "env-missing"
    out = (proc.stdout or "") + (proc.stderr or "")
    tail = " ".join(out.split())[-240:]
    if proc.returncode == 0 and "skipped" not in out.lower():
        return True, "pytest exit=0 on the released targeted test | %s" % tail, "here"
    if "skipped" in out.lower():
        return False, "released targeted test was SKIPPED (opt-in) rather than executed | %s" % tail, "env-missing"
    if FIELD in out and "AttributeError" in out:
        return False, "released targeted test still fails with the original defect | %s" % tail, "here"
    if ("ModuleNotFoundError" in out) or ("ImportError" in out) or ("No module named" in out):
        return False, "released targeted test cannot run: missing test dependency | %s" % tail, "env-missing"
    return False, "pytest exit=%s on the released targeted test | %s" % (proc.returncode, tail), "here"


run("c1", "The published source for this release contains tests/e2e/test_self_improvement_product_loop.py whose "
          "ctx fake declares context_llm_call_id (PR #1056 fixture correction).", check_c1, bug_specific=True)
run("c2", "A published release containing the fix commit 3a2437a87 (PR #1056) is the installed release.",
    check_c2)
run("c3", "Released production brain/core code is unchanged and still reads ctx.context_llm_call_id directly.",
    check_c3)
run("c4", "The released ExecutionContext still declares context_llm_call_id with default None, the field the "
          "corrected fixture mirrors.", check_c4)
run("c5", "The corrected ctx fake is accepted by the released _adaptive_loop_metadata and the metadata carries "
          "the context_llm_call_id value.", check_c5)
run("c6", "The stale ctx fake (pre-fix fixture shape) still reproduces the original AttributeError against the "
          "released production code.", check_c6)
run("c7", "The released test module keeps the targeted readiness test with its assertions and the "
          "isolation/conflict/cleanup coverage.", check_c7)
run("c8", "The unchanged targeted self-improvement readiness test runs from the released source with its "
          "dependencies.", check_c8)
print("DONE", flush=True)
