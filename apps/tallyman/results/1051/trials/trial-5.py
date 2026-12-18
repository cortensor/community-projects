#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1051.

R_PREV = 0.1.25 (negative control) / R_FIX = 0.1.26 (first release carrying PR #1056).

Fix under test (PR #1056, dev 3a2437a87aefcf2192a798cf9add9df1e7cbf2a1): one added line
`context_llm_call_id=None` in the SimpleNamespace ctx fake of
tests/e2e/test_self_improvement_product_loop.py. Production code is unchanged.

Maintainer acceptance items -> checks
  A1 a published release contains the fix commit            -> c2 (release identity)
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
import site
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
FIX_VERSION = (0, 1, 26)
START = time.time()
DEADLINE = START + 400
SRC = {"kind": None, "detail": "", "text": None, "file": None, "root": None}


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


def left():
    return max(0.0, DEADLINE - time.time())


# ------------------------------------------------------------------ discovery

def dist_base():
    dist = md.distribution("openminion")
    return dist, os.path.abspath(str(dist.locate_file("")))


def harness_root(base):
    parts = base.replace("\\", "/").split("/")
    for i, part in enumerate(parts):
        if part == "tallyman":
            return "/".join(parts[:i + 1])
    up = base
    for _ in range(4):
        up = os.path.dirname(up)
    return up


def search_roots():
    _dist, base = dist_base()
    roots = []
    harness = harness_root(base)
    if os.path.isdir(harness):
        roots.append((harness, "release-tree"))
    extra = []
    for getter in (site.getusersitepackages,):
        try:
            for p in getter():
                if os.path.isdir(p):
                    extra.append(p)
        except Exception:
            pass
    for p in list(sys.path):
        low = p.lower()
        if p and ("site-packages" in low or "dist-packages" in low) and os.path.isdir(p):
            extra.append(p)
    seen = {os.path.abspath(base)}
    for p in extra:
        ap = os.path.abspath(p)
        if ap in seen:
            continue
        seen.add(ap)
        roots.append((ap, "shared-local"))
    return roots


def walk_files(root, budget, cap=250000):
    out = []
    end = time.time() + budget
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules", "__pycache__")]
        for name in filenames:
            out.append(os.path.join(dirpath, name))
            if len(out) >= cap or time.time() > end:
                return out
        if time.time() > end:
            return out
    return out


def archive_fixture(data, suffix, version):
    """Return (fixture_text, member_name, extracted_root) for an archive, else None."""
    root = None
    try:
        if suffix.endswith(".zip") or suffix.endswith(".whl"):
            zf = zipfile.ZipFile(io.BytesIO(data))
            names = zf.namelist()
            for name in names:
                if name.replace("\\", "/").endswith(FIXTURE_TAIL):
                    text = zf.read(name).decode("utf-8", "replace")
                    root = tempfile.mkdtemp(prefix="om_src_")
                    with zipfile.ZipFile(io.BytesIO(data)) as z2:
                        z2.extractall(root)
                    return text, name, root
        else:
            tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:*")
            members = tf.getmembers()
            for member in members:
                if member.name.replace("\\", "/").endswith(FIXTURE_TAIL) and member.isfile():
                    fh = tf.extractfile(member)
                    if fh is None:
                        continue
                    text = fh.read().decode("utf-8", "replace")
                    tf.close()
                    root = tempfile.mkdtemp(prefix="om_src_")
                    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as t2:
                        t2.extractall(root)
                    return text, member.name, root
            tf.close()
    except Exception:
        return None
    return None


def local_index_bases():
    bases = []
    for env in ("PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL"):
        val = os.environ.get(env) or ""
        if val:
            bases.append(val)
    conf_paths = [os.path.join(sys.prefix, "pip.ini"), os.path.join(sys.prefix, "pip.conf"),
                  os.path.join(os.path.expanduser("~"), "pip", "pip.conf"),
                  os.path.join(os.path.expanduser("~"), ".pip", "pip.conf"),
                  os.path.join(os.environ.get("APPDATA", ""), "pip", "pip.ini")]
    for path in conf_paths:
        try:
            text = open(path, "r", encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip().lower()
            val = val.strip()
            if key in ("index-url", "extra-index-url") and val:
                bases.append(val)
    out = []
    for base in bases:
        try:
            host = urllib.parse.urlparse(base).hostname
        except Exception:
            host = None
        if host not in ("127.0.0.1", "localhost", "::1"):
            continue
        base = base.rstrip("/") + "/"
        for url in (base + "openminion/", base + "simple/openminion/", base):
            if url not in out:
                out.append(url)
    return out


def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "tallyman-probe"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as resp:
        return resp.read()


def from_index(version):
    for url in local_index_bases():
        if left() < 30:
            break
        try:
            page = http_get(url).decode("utf-8", "replace")
        except Exception:
            continue
        for href in re.findall(r"href=[\"']([^\"']+)[\"']", page):
            if not href.endswith((".tar.gz", ".zip")):
                continue
            if version not in href:
                continue
            full = urllib.parse.urljoin(url, href)
            try:
                data = http_get(full, timeout=60)
            except Exception:
                continue
            suffix = ".zip" if href.endswith(".zip") else ".tar.gz"
            hit = archive_fixture(data, suffix, version)
            if hit:
                text, member, root = hit
                return text, "published-sdist", member, root
    return None


def discover():
    version = md.version("openminion")
    hits = []
    for root, kind in search_roots():
        if left() < 60:
            break
        files = walk_files(root, budget=min(120.0, max(20.0, left() - 45)))
        archives = [f for f in files
                    if f.lower().endswith((".tar.gz", ".zip", ".whl"))
                    and ("openminion" in os.path.basename(f).lower())]
        for path in archives:
            name = os.path.basename(path)
            try:
                with open(path, "rb") as fh:
                    data = fh.read()
            except Exception:
                continue
            suffix = ".zip" if name.lower().endswith((".zip", ".whl")) else ".tar.gz"
            hit = archive_fixture(data, suffix, version)
            if hit:
                text, member, root_dir = hit
                release_specific = ("openminion-%s" % version) in member or (version in name)
                hits.append((release_specific, text, "archive:%s" % name, root_dir))
                if release_specific:
                    return hits[0]
        plain = [f for f in files if os.path.basename(f) == FIXTURE_NAME]
        for path in plain:
            release_specific = version in path
            try:
                text = open(path, "r", encoding="utf-8", errors="replace").read()
            except Exception:
                continue
            hits.append((release_specific, text, "file:%s" % path, path))
    idx = from_index(version)
    if idx:
        hits.insert(0, (True, idx[0], idx[1], idx[2]))
    if not hits:
        return None
    release_hits = [h for h in hits if h[0]]
    best = release_hits[0] if release_hits else hits[0]
    return {"release_specific": best[0], "text": best[1], "detail": best[2], "root": best[3]}


def released_source():
    if SRC["kind"] is not None:
        return SRC
    version = md.version("openminion")
    try:
        found = discover()
    except BaseException as exc:  # noqa: BLE001
        found = None
        SRC["detail"] = "discovery error: %s: %s" % (type(exc).__name__, exc)
    if found:
        SRC.update({
            "kind": "release-source" if found["release_specific"] else "shared-local-copy",
            "text": found["text"],
            "detail": found["detail"],
            "root": found["root"],
            "file": found["root"] if found["root"] and found["root"].endswith(FIXTURE_NAME) else None,
        })
        if SRC["file"] is None:
            SRC["file"] = find_fixture_in_root(found["root"])
    else:
        dist, _base = dist_base()
        ntests = sum(1 for e in (dist.files or [])
                     if "/tests/" in str(e).replace("\\", "/"))
        SRC.update({
            "kind": "absent",
            "text": None,
            "detail": ("published wheel RECORD ships %d test files; no published source tree, sdist or archive "
                       "for openminion %s was reachable in this environment" % (ntests, version)),
        })
    return SRC


def find_fixture_in_root(root):
    if not root or not os.path.isdir(root):
        return None
    for dirpath, _sub, files in os.walk(root):
        if FIXTURE_NAME in files:
            return os.path.join(dirpath, FIXTURE_NAME)
    return None


def repo_root_of_fixture(path):
    if not path:
        return None
    root = os.path.dirname(os.path.abspath(path))
    for _ in range(4):
        root = os.path.dirname(root)
    return root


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
    for extra in ("probe", "default", "act", "closed_run", "self_improvement"):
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


def deep_contains(obj, needle, depth=0):
    if depth > 6:
        return False
    if isinstance(obj, str):
        return needle in obj
    if isinstance(obj, dict):
        for key, value in obj.items():
            if needle in str(key):
                return True
            if deep_contains(value, needle, depth + 1):
                return True
        return False
    if isinstance(obj, (list, tuple, set)):
        return any(deep_contains(v, needle, depth + 1) for v in obj)
    return False


# ------------------------------------------------------------------ checks

def check_c1():
    """bug specific: the released source fixture must declare the field."""
    version = md.version("openminion")
    src = released_source()
    if src["kind"] != "release-source" or src["text"] is None:
        return False, ("no release-specific published source for openminion %s: %s (found=%s)"
                       % (version, src["detail"], src["kind"])), "env-missing"
    lineno, kws = ctx_fake_keywords(src["text"])
    if lineno is None:
        return False, "no ctx SimpleNamespace fake in the released fixture (%s)" % src["detail"]
    declared = FIELD in kws
    return declared, ("released source=%s ctx fake line %d declares %s=%s keywords=%s"
                      % (src["detail"], lineno, FIELD, declared, kws))


def check_c2():
    version = md.version("openminion")
    parts = tuple(int(x) if x.isdigit() else 0 for x in version.split(".")[:3])
    ok = parts >= FIX_VERSION
    return ok, ("installed published release openminion==%s; PR #1056 dev 3a2437a87 is first published in "
                "0.1.26 (fix present=%s)" % (version, ok))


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
    keys = sorted(res)[:8] if isinstance(res, dict) else type(res).__name__
    carried = deep_contains(res, "llm-call-probe-1051")
    return True, ("corrected ctx fake accepted -> %s keys=%s call-id recorded=%s"
                  % (type(res).__name__, keys, carried))


def check_c6():
    ctx = ctx_fake(False)
    res, err = call_metadata(ctx)
    if res is not None:
        return False, ("stale ctx fake was accepted by the released production code (%s), so the original defect "
                       "is not reproducible" % type(res).__name__)
    ok = "AttributeError" in (err or "") and FIELD in (err or "")
    return ok, "stale ctx fake reproduces the original defect -> %s" % (err or "")


def check_c7():
    src = released_source()
    if src["kind"] != "release-source" or src["text"] is None:
        return False, ("released source unavailable for openminion %s (%s), so the readiness/isolation/conflict/"
                       "cleanup assertions cannot be inspected" % (md.version("openminion"), src["detail"]),
                       ), "env-missing"
    tree = ast.parse(src["text"])
    tests = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
             and n.name.startswith("test_")]
    target = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
              and n.name == TARGET_TEST]
    n_assert = sum(1 for n in ast.walk(target[0]) if isinstance(n, ast.Assert)) if target else 0
    low = src["text"].lower()
    words = {w: (w in low) for w in ("readiness", "isolation", "conflict", "cleanup")}
    ok = bool(target) and n_assert >= 1
    return ok, ("released source=%s target_present=%s target_asserts=%d module_tests=%d keywords=%s"
                % (src["kind"], bool(target), n_assert, len(tests), words))


def check_c8():
    version = md.version("openminion")
    src = released_source()
    if src["kind"] != "release-source" or src["text"] is None:
        return False, ("no released source tree for openminion %s to run %s::%s from (published package omits "
                       "the tests/ tree)" % (version, FIXTURE_TAIL, TARGET_TEST)), "env-missing"
    if importlib.util.find_spec("pytest") is None:
        return False, ("pytest is not installed in this probe environment (only the published openminion release "
                       "is present), so the released targeted test cannot be executed here"), "env-missing"
    target_file = src.get("file") or find_fixture_in_root(src.get("root"))
    if not target_file or not os.path.exists(target_file):
        return False, ("released fixture found but not executable from disk (%s)" % src["detail"],), "env-missing"
    workdir = repo_root_of_fixture(target_file) or os.getcwd()
    env = dict(os.environ)
    tmp_home = tempfile.mkdtemp(prefix="om_home_")
    for key in ("HOME", "USERPROFILE", "OPENMINION_HOME", "OPENMINION_DATA_ROOT"):
        env[key] = tmp_home
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--no-header",
           "%s::%s" % (target_file, TARGET_TEST)]
    try:
        proc = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, text=True, timeout=200)
    except subprocess.TimeoutExpired:
        return False, ("pytest run of the released targeted test timed out after 200s (no model endpoint/network "
                       "in this environment)"), "env-missing"
    out = (proc.stdout or "") + (proc.stderr or "")
    tail = " ".join(out.split())[-230:]
    if proc.returncode == 0 and "skipped" not in out.lower():
        return True, "pytest exit=0 on the released targeted test | %s" % tail, "here"
    if "skipped" in out.lower():
        return False, "released targeted test was SKIPPED (opt-in) instead of executed | %s" % tail, "env-missing"
    if FIELD in out and "AttributeError" in out:
        return False, "released targeted test still fails with the original defect | %s" % tail, "here"
    if ("ModuleNotFoundError" in out) or ("ImportError" in out) or ("No module named" in out):
        return False, "released targeted test cannot run: missing test dependency | %s" % tail, "env-missing"
    return False, "pytest exit=%s on the released targeted test | %s" % (proc.returncode, tail), "here"


run("c1", "The published source for this release contains tests/e2e/test_self_improvement_product_loop.py whose "
          "ctx fake declares context_llm_call_id (PR #1056 fixture correction).", check_c1, bug_specific=True)
run("c2", "A published release containing the fix commit 3a2437a87 (PR #1056) is the installed release.",
    check_c2, bug_specific=True)
run("c3", "Released production brain/core code is unchanged and still reads ctx.context_llm_call_id directly.",
    check_c3)
run("c4", "The released ExecutionContext still declares context_llm_call_id with default None, the field the "
          "corrected fixture mirrors.", check_c4)
run("c5", "The corrected ctx fake declaring context_llm_call_id is accepted by the released "
          "_adaptive_loop_metadata instead of raising.", check_c5)
run("c6", "The stale ctx fake (pre-fix fixture shape) still reproduces the original AttributeError against the "
          "released production code.", check_c6)
run("c7", "The released test module keeps the targeted readiness test with its assertions and the "
          "isolation/conflict/cleanup coverage.", check_c7)
run("c8", "The unchanged targeted self-improvement readiness test runs from the released source with its "
          "dependencies.", check_c8)
print("DONE", flush=True)
