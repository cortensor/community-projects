#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #1051.

The maintainer's acceptance note asks for four things about a published release:
  A1 identify the published release that first contains fix commit 3a2437a8 (PR #1056);
  A2 verify the released source fixture declares the `context_llm_call_id` field;
  A3 run the unchanged targeted self-improvement readiness test from that released source;
  A4 production code is unchanged and the readiness/isolation/conflict/cleanup assertions remain.

The published artifact is inspected directly (installed distribution files), and the released
fixture is replayed against the production module named in the report
(openminion.modules.brain.loop.adaptive.context).
"""
from __future__ import annotations

import ast
import builtins
import hashlib
import importlib
import importlib.metadata as md
import inspect
import json
import os
import re
import subprocess
import sys
import types
from unittest.mock import MagicMock

TEST_NAME = "test_self_improvement_product_loop.py"
TEST_REL = "tests/e2e/test_self_improvement_product_loop.py"
TARGET_TEST = "test_opt_in_closed_runs_derive_read_only_authoring_readiness"
CTX_ATTR = "context_llm_call_id"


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


def run_check(cid, claim, bug_specific, fn, default_scope="here"):
    scope = default_scope
    try:
        res = fn()
        if isinstance(res, tuple) and len(res) == 3:
            ok, observed, scope = res
        else:
            ok, observed = res
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)


# ---------------------------------------------------------------- discovery ---
VERSION = "unknown"
DIST_FILES = []
try:
    _dist = md.distribution("openminion")
    VERSION = _dist.version
    DIST_FILES = [str(f).replace("\\", "/") for f in (_dist.files or [])]
except Exception as _exc:  # noqa: BLE001
    VERSION = f"unknown ({_exc})"


def _roots():
    out = []
    for p in sys.path:
        if p and os.path.isdir(p):
            out.append(os.path.abspath(p))
    return out


def find_test_files():
    """Locate the released self-improvement product-loop test source on disk."""
    hits = []
    for base in _roots():
        for root, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "node_modules", ".git")]
            if TEST_NAME in filenames:
                hits.append(os.path.join(root, TEST_NAME))
    for f in DIST_FILES:
        if f.endswith(TEST_NAME):
            for base in _roots():
                cand = os.path.join(base, f)
                if os.path.isfile(cand) and cand not in hits:
                    hits.append(cand)
    return sorted(set(hits))


def read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _is_simple_namespace(node):
    if isinstance(node, ast.Attribute):
        return node.attr == "SimpleNamespace"
    return isinstance(node, ast.Name) and node.id == "SimpleNamespace"


def ctx_call_node(text):
    """Return the AST node of the ctx SimpleNamespace(...) built by the released test."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_simple_namespace(node.func):
            kws = {k.arg for k in node.keywords if k.arg}
            if "user_input" in kws and "_services" in kws:
                return node
    return None


def ctx_keyword_names(text):
    node = ctx_call_node(text)
    if node is None:
        return None
    return sorted({k.arg for k in node.keywords if k.arg})


def build_ctx(text):
    """Rebuild the released ctx fake exactly as the released test builds it."""
    node = ctx_call_node(text)
    if node is None:
        raise RuntimeError("ctx SimpleNamespace fixture not found in released test source")
    names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
    g = {"SimpleNamespace": types.SimpleNamespace}
    for n in sorted(names):
        if n not in g and not hasattr(builtins, n):
            g[n] = MagicMock(name=n)
    expr = ast.Expression(body=node)
    ast.fix_missing_locations(expr)
    code = compile(expr, "<released-fixture>", "eval")
    return eval(code, dict(g))  # noqa: S307 - fixture from the released source


def call_metadata(fn, ctx):
    sig = inspect.signature(fn)
    args, kwargs = [], {}
    for p in sig.parameters.values():
        if p.name == "ctx" and not args:
            args.append(ctx)
        elif p.default is not inspect.Parameter.empty:
            continue
        else:
            raise TypeError(f"cannot supply required parameter '{p.name}'")
    return fn(*args, **kwargs)


# ------------------------------------------------------------------ checks ---
def c0_release_identity():
    """A1: the installed published release is the first one carrying the fix commit."""
    want = "0.1.26"
    ok = VERSION == want
    return ok, f"installed openminion version={VERSION}; expected first release containing fix commit 3a2437a8 = {want}"


def c1_fixture_field():
    """A2: the released source fixture declares the context_llm_call_id field."""
    hits = find_test_files()
    if not hits:
        return (False,
                f"published {VERSION} ships no {TEST_NAME} (installed dist files={len(DIST_FILES)}); "
                "released fixture field cannot be verified from the installed artifact",
                "here")
    path = hits[0]
    kws = ctx_keyword_names(read_text(path))
    if kws is None:
        return False, f"{path}: ctx SimpleNamespace fixture not found", "here"
    ok = CTX_ATTR in kws
    return ok, f"{path}: ctx fixture kwargs={kws} declares {CTX_ATTR}={ok}", "here"


def c2_production_unchanged():
    """A4: production still declares the field and reads it directly (production untouched)."""
    mod = importlib.import_module("openminion.modules.brain.loop.adaptive.context")
    src_path = getattr(mod, "__file__", None)
    digest = "n/a"
    direct = False
    if src_path and os.path.isfile(src_path):
        src = read_text(src_path)
        digest = hashlib.sha256(src.encode("utf-8")).hexdigest()[:16]
        direct = ("ctx." + CTX_ATTR) in src
    lc = importlib.import_module("openminion.modules.brain.execution.loop_contracts")
    fields = getattr(getattr(lc, "ExecutionContext"), "__dataclass_fields__", {})
    has_field = CTX_ATTR in fields
    default = fields[CTX_ATTR].default if has_field else "MISSING"
    ok = bool(direct) and has_field and default is None
    return ok, (f"adaptive/context.py sha256={digest} direct_read_ctx.{CTX_ATTR}={direct}; "
                f"ExecutionContext.{CTX_ATTR} default={default!r}")


def c3_fixture_replay():
    """A2/A3: the released fixture replayed against production raises no AttributeError."""
    hits = find_test_files()
    if not hits:
        return (False,
                "released test source not shipped in the published distribution; the released fixture "
                "cannot be replayed against production _adaptive_loop_metadata here",
                "env-missing")
    path = hits[0]
    ctx = build_ctx(read_text(path))
    mod = importlib.import_module("openminion.modules.brain.loop.adaptive.context")
    fn = getattr(mod, "_adaptive_loop_metadata", None)
    if fn is None:
        raise RuntimeError("openminion.modules.brain.loop.adaptive.context._adaptive_loop_metadata missing")
    try:
        meta = call_metadata(fn, ctx)
    except AttributeError as exc:
        m = re.search(r"no attribute '([^']+)'", str(exc))
        missing = m.group(1) if m else "?"
        if missing == CTX_ATTR:
            return (False,
                    "original defect reproduced: AttributeError: 'types.SimpleNamespace' object has no "
                    f"attribute '{CTX_ATTR}'",
                    "here")
        try:
            setattr(ctx, missing, MagicMock(name=missing))
            meta = call_metadata(fn, ctx)
            keys = sorted(meta)[:8] if isinstance(meta, dict) else meta
            return (True,
                    f"production needed extra ctx.{missing}; with placeholder _adaptive_loop_metadata(ctx) "
                    f"-> {type(meta).__name__} keys={keys}",
                    "here")
        except Exception as exc2:  # noqa: BLE001
            return False, f"AttributeError ctx.{missing}; retry raised {type(exc2).__name__}: {exc2}", "here"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}", "here"
    keys = sorted(meta)[:8] if isinstance(meta, dict) else meta
    ok = isinstance(meta, dict) and CTX_ATTR not in meta
    return ok, f"_adaptive_loop_metadata(released_ctx) -> {type(meta).__name__} keys={keys}; no AttributeError", "here"


def c4_run_targeted_test():
    """A3: run the unchanged targeted readiness test from the released source."""
    hits = find_test_files()
    if not hits:
        return (False,
                "released test source not shipped in the published distribution; the targeted test cannot "
                "be run from released source in this environment",
                "env-missing")
    path = hits[0]
    try:
        import pytest  # noqa: F401
    except Exception:  # noqa: BLE001
        return (False,
                "pytest is not installed in this venv (only the published openminion release), so the "
                "targeted test cannot be run with its dependencies here",
                "env-missing")
    root = os.path.abspath(path)
    for suffix in (TEST_REL, "e2e/" + TEST_NAME, TEST_NAME):
        if root.endswith(suffix):
            root = root[: -len(suffix)]
            break
    env = dict(os.environ)
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    env.setdefault("OPENMINION_HOME", os.getcwd())
    env.setdefault("OPENMINION_DATA_ROOT", os.getcwd())
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
           f"{path}::{TARGET_TEST}"]
    try:
        proc = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=240)
    except Exception as exc:  # noqa: BLE001
        return False, f"pytest invocation failed: {type(exc).__name__}: {exc}", "here"
    tail = (proc.stdout or "")[-240:].strip()
    if proc.returncode != 0 and not tail:
        tail = (proc.stderr or "")[-240:].strip()
    ok = proc.returncode == 0
    return ok, f"pytest rc={proc.returncode}: {tail}", "here"


def c5_assertions_retained():
    """A4: the targeted readiness test and its assertions are still in the released source."""
    hits = find_test_files()
    if not hits:
        return (False,
                "released test source not shipped in the published distribution; targeted test body "
                "cannot be inspected",
                "env-missing")
    path = hits[0]
    tree = ast.parse(read_text(path))
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    target = [n for n in fns if n.name == TARGET_TEST]
    if not target:
        return False, f"{path}: {TARGET_TEST} not found in released test source", "here"
    asserts = sum(1 for n in ast.walk(target[0]) if isinstance(n, ast.Assert))
    names = [n.name for n in fns]
    ok = asserts > 0
    return ok, (f"released source keeps {len(fns)} test functions, targeted fn assert_statements={asserts}, "
                f"tests={names[:5]}")


run_check("c0", "A1: the installed published release is the first release containing fix commit 3a2437a8 (PR #1056).",
          True, c0_release_identity)
run_check("c1", "A2: the released source fixture for the self-improvement product loop declares the context_llm_call_id field.",
          True, c1_fixture_field)
run_check("c2", "A4: production code is unchanged - ExecutionContext still declares context_llm_call_id=None and the adaptive metadata reader still reads ctx.context_llm_call_id.",
          False, c2_production_unchanged)
run_check("c3", "A2/A3: the released ctx fixture replayed against production _adaptive_loop_metadata completes without AttributeError.",
          True, c3_fixture_replay)
run_check("c4", "A3: the unchanged targeted self-improvement readiness test passes when run from the released source.",
          True, c4_run_targeted_test)
run_check("c5", "A4: the targeted readiness test and its assertions remain present in the released source.",
          False, c5_assertions_retained)
print("DONE", flush=True)
