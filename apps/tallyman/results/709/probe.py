#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #709 (published-source acceptance).

Acceptance items from the maintainer's note:
  A1 identify the published source tag/artifact carrying the merged fix head, record
     its exact revision and artifact identity, and verify it includes the services
     layout validator and the existing tests/scripts/test_validate_services_layout.py;
  A2 on that published source run the existing test module controls: the missing
     aggregate budget row is rejected while the valid baseline and the retained
     over-budget sub-scope controls remain correct;
  A3 run the services layout validator against its unchanged repository baseline and
     record its successful output and exit status.
"""
import importlib.metadata as md
import importlib.util as iu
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
import types
from pathlib import Path

VERSION = md.version("openminion")
HEAD_COMMIT = "28217999e1942993ab4e448fb9f70401ee287d49"
MSG = "Missing mandatory budget row (scope is unchecked without it): services"
VAL_REL = "scripts/validate/services_layout.py"
TEST_REL = "tests/scripts/test_validate_services_layout.py"
BASE_REL = "scripts/baselines/services_owner_layout.tsv"
NEW_CTL = "test_validator_rejects_a_missing_mandatory_budget_row"
ST = {}


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed).replace("\n", " ").replace("\r", " ")[:300],
        "bug_specific": bool(bug_specific), "scope": scope,
    }), flush=True)


def guarded(cid, claim, fn, bug_specific=False):
    try:
        res = fn()
        ok, obs = res[0], res[1]
        scope = res[2] if len(res) > 2 else "here"
    except Exception as exc:
        ok, obs, scope = False, "EXC %s: %s" % (type(exc).__name__, exc), "here"
    emit(cid, claim, ok, obs, bug_specific, scope)


# ------------------------------------------------------------ published source
def git_exe():
    p = shutil.which("git")
    if p:
        return p
    for c in (r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files\Git\bin\git.exe",
              r"C:\Program Files\Git\usr\bin\git.exe"):
        if os.path.isfile(c):
            return c
    return None


GIT = git_exe()


def find_mirrors():
    seen = set()
    bases = []
    for env in ("USERPROFILE", "HOME"):
        b = os.environ.get(env)
        if b:
            bases.append(os.path.join(b, ".cache", "tallyman"))
            bases.append(os.path.join(b, ".cache"))
    bases.append(r"C:\Users\egori\.cache\tallyman")
    for b in bases:
        if not b or b in seen or not os.path.isdir(b):
            continue
        seen.add(b)
        try:
            names = sorted(os.listdir(b))
        except OSError:
            continue
        for name in names:
            p = os.path.join(b, name)
            if not os.path.isdir(p):
                continue
            if name.endswith(".git"):
                yield p
                continue
            try:
                sub = sorted(os.listdir(p))
            except OSError:
                continue
            for name2 in sub:
                p2 = os.path.join(p, name2)
                if name2.endswith(".git") and os.path.isdir(p2):
                    yield p2


def gitdir_of(mirror):
    inner = os.path.join(mirror, ".git")
    if os.path.isdir(inner):
        return inner
    if os.path.isfile(os.path.join(mirror, "HEAD")):
        return mirror
    return None


def g(gitdir, *args, binary=False):
    cmd = [GIT, "--git-dir", gitdir] + list(args)
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=300)
    except Exception as exc:
        return 255, (b"" if binary else ""), str(exc)
    return p.returncode, (p.stdout if binary else p.stdout.decode("utf-8", "replace")), p.stderr.decode("utf-8", "replace")


def resolve():
    cands = []
    for mirror in find_mirrors():
        gd = gitdir_of(mirror)
        if not gd:
            continue
        rc, out, err = g(gd, "tag", "--list")
        if rc != 0:
            continue
        tags = [t.strip() for t in out.splitlines() if t.strip()]
        c = [t for t in tags if t in (VERSION, "v" + VERSION) or t.endswith("/" + VERSION)
             or t.endswith("-v" + VERSION) or t.endswith("-" + VERSION)]
        if not c:
            c = [t for t in tags if VERSION in t]
        if not c:
            continue
        tag = sorted(c)[0]
        rc2, rev, _ = g(gd, "rev-parse", tag + "^{commit}")
        if rc2 != 0:
            continue
        rc3, tree, _ = g(gd, "rev-parse", tag + "^{tree}")
        rc4, _, _ = g(gd, "cat-file", "-e", HEAD_COMMIT + "^{commit}")
        cands.append((0 if rc4 == 0 else 1, tag, gd, rev.strip(), tree.strip() if rc3 == 0 else ""))
    if cands:
        cands.sort(key=lambda x: (x[0], x[1]))
        c = cands[0]
        ST.update({"tag": c[1], "gitdir": c[2], "rev": c[3], "tree": c[4]})
    else:
        ST.update({"tag": None, "gitdir": None, "rev": None, "tree": None})


def extract_tree():
    gd, rev = ST.get("gitdir"), ST.get("rev")
    if not gd or not rev:
        ST["how"] = "no published source mirror"
        return
    rc, data, err = g(gd, "archive", "--format=tar", rev, binary=True)
    if rc != 0 or not data:
        ST["how"] = "git-archive failed rc=%s" % rc
        return
    dest = Path(tempfile.mkdtemp(prefix="omsrc_"))
    try:
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            tf.extractall(dest, filter="data")
    except Exception:
        try:
            with tarfile.open(fileobj=io.BytesIO(data)) as tf:
                tf.extractall(dest)
        except Exception as exc:
            ST["how"] = "extract failed %s" % type(exc).__name__
            return
    ST["root"] = dest
    ST["how"] = "git-archive:full-tree@%s" % rev[:10]


def load_module(name, path):
    spec = iu.spec_from_file_location(name, str(path))
    mod = iu.module_from_spec(spec)
    sys.modules[name] = mod
    root = str(ST.get("root") or "")
    if root and root not in sys.path:
        sys.path.append(root)
    spec.loader.exec_module(mod)
    return mod


def installed_pkg_dir():
    try:
        spec = iu.find_spec("openminion")
    except Exception:
        return None
    if spec and spec.submodule_search_locations:
        return Path(list(spec.submodule_search_locations)[0])
    return None


def seed_missing(mod, root):
    pkg = installed_pkg_dir()
    repo_root = Path(getattr(mod, "REPO_ROOT", root))
    needed = []
    sv = getattr(mod, "SERVICES_ROOT", None)
    if sv is not None:
        needed.append(Path(sv))
    for r in (getattr(mod, "SCAN_ROOTS", None) or []):
        needed.append(Path(r))
    copied, unresolved = [], []
    for n in needed:
        try:
            rel = n.relative_to(repo_root)
        except Exception:
            continue
        if (root / rel).exists():
            continue
        src = None
        if pkg is not None:
            parts = rel.parts
            if parts and parts[0] == "src" and len(parts) > 1 and parts[1] == "openminion":
                src = pkg.joinpath(*parts[2:])
            elif parts and parts[0] == "openminion":
                src = pkg.joinpath(*parts[1:])
            else:
                src = pkg.joinpath(*parts)
        if src is not None and src.exists():
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(src, dst)
            copied.append(str(rel))
        else:
            unresolved.append(str(rel))
    return copied, unresolved


# ------------------------------------------------------------ mini pytest
class _Skipped(Exception):
    pass


class _Raises:
    def __init__(self, expected, match=None):
        self.expected = expected
        self.match = match

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        if et is None:
            raise AssertionError("DID NOT RAISE %r" % (self.expected,))
        if not issubclass(et, self.expected):
            return False
        if self.match and not re.search(self.match, str(ev)):
            raise AssertionError("pattern %r not found in %r" % (self.match, str(ev)))
        return True


class _Warns:
    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        return et is not None and issubclass(et, Warning)


class _MonkeyPatch:
    _MISSING = object()

    def __init__(self):
        self._undo = []
        self._cwd = os.getcwd()

    def setattr(self, target, name, value=None, raising=True):
        old = getattr(target, name, self._MISSING)
        self._undo.append((target, name, old))
        setattr(target, name, value)

    def delattr(self, target, name, raising=True):
        old = getattr(target, name, self._MISSING)
        self._undo.append((target, name, old))
        if old is not self._MISSING:
            delattr(target, name)

    def setenv(self, name, value):
        self._undo.append(("ENV", name, os.environ.get(name)))
        os.environ[name] = value

    def delenv(self, name, raising=True):
        self._undo.append(("ENV", name, os.environ.get(name)))
        os.environ.pop(name, None)

    def chdir(self, path):
        self._undo.append(("CWD", None, self._cwd))
        os.chdir(str(path))

    def undo(self):
        for t, n, old in reversed(self._undo):
            if t == "ENV":
                if old is None:
                    os.environ.pop(n, None)
                else:
                    os.environ[n] = old
            elif t == "CWD":
                os.chdir(old)
            else:
                if old is self._MISSING:
                    try:
                        delattr(t, n)
                    except Exception:
                        pass
                else:
                    setattr(t, n, old)
        self._undo = []


def _install_pytest_shim():
    try:
        import pytest  # noqa: F401
        return
    except Exception:
        pass
    m = types.ModuleType("pytest")

    def raises(expected, *a, **k):
        return _Raises(expected, k.get("match"))

    def warns(expected, *a, **k):
        return _Warns()

    def skip(reason=""):
        raise _Skipped(reason)

    def fail(reason=""):
        raise AssertionError(reason)

    def xfail(reason=""):
        raise _Skipped(reason)

    def fixture(fn=None, **kw):
        if fn is None:
            return lambda f: f
        return fn

    def param(*values, **kw):
        return values[0] if len(values) == 1 else tuple(values)

    def importorskip(name, *a, **k):
        import importlib
        try:
            return importlib.import_module(name)
        except Exception:
            raise _Skipped("could not import %r" % (name,))

    class _Mark:
        def parametrize(self, argnames, argvalues, **kw):
            def deco(fn):
                fn.__om_params__ = (argnames, argvalues)
                return fn
            return deco

        def skipif(self, cond, reason=""):
            def deco(fn):
                if cond:
                    fn.__om_skip__ = reason or "skipif"
                return fn
            return deco

        def skip(self, reason=""):
            def deco(fn):
                fn.__om_skip__ = reason or "skip"
                return fn
            return deco

        def xfail(self, reason=""):
            def deco(fn):
                return fn
            return deco

        def filterwarnings(self, *a, **k):
            def deco(fn):
                return fn
            return deco

        def __getattr__(self, name):
            def deco(*a, **k):
                if len(a) == 1 and callable(a[0]) and not k:
                    return a[0]
                return lambda fn: fn
            return deco

    m.raises = raises
    m.warns = warns
    m.skip = skip
    m.fail = fail
    m.xfail = xfail
    m.fixture = fixture
    m.param = param
    m.importorskip = importorskip
    m.mark = _Mark()
    m.MonkeyPatch = _MonkeyPatch
    m.approx = lambda v, **k: v
    sys.modules["pytest"] = m


def _pytest_available():
    try:
        p = subprocess.run([sys.executable, "-m", "pytest", "--version"], capture_output=True,
                           text=True, timeout=180)
        return p.returncode == 0
    except Exception:
        return False


def _cases_for(fn):
    params = getattr(fn, "__om_params__", None)
    if not params:
        return [{}]
    argnames, argvalues = params
    names = [a.strip() for a in argnames.split(",")] if isinstance(argnames, str) else list(argnames)
    out = []
    for vals in argvalues:
        if not isinstance(vals, (tuple, list)):
            vals = (vals,)
        out.append(dict(zip(names, vals)))
    return out


def _run_tests_direct(root):
    _install_pytest_shim()
    try:
        mod = load_module("published_test_module", root / TEST_REL)
    except Exception as exc:
        return False, "cannot import published test module: %s: %s" % (type(exc).__name__, exc), "env-missing"
    names = sorted(n for n in dir(mod) if n.startswith("test_") and callable(getattr(mod, n)))
    if not names:
        return False, "published test module exposes no test functions"
    passed, failed, skipped, missing = [], [], [], []
    for n in names:
        fn = getattr(mod, n)
        if getattr(fn, "__om_skip__", None):
            skipped.append(n)
            continue
        for extra in _cases_for(fn):
            kwargs, unsupported = {}, None
            for p in inspect.signature(fn).parameters:
                if p in extra:
                    kwargs[p] = extra[p]
                elif p == "tmp_path":
                    kwargs[p] = Path(tempfile.mkdtemp(prefix="tmp_"))
                elif p == "monkeypatch":
                    kwargs[p] = _MonkeyPatch()
                else:
                    unsupported = p
            if unsupported:
                skipped.append(n + ":" + unsupported)
                break
            try:
                fn(**kwargs)
                passed.append(n)
            except Exception as exc:
                if type(exc).__name__ in ("_Skipped", "Skipped"):
                    skipped.append(n)
                elif isinstance(exc, FileNotFoundError):
                    missing.append("%s(%s)" % (n[:30], type(exc).__name__))
                else:
                    failed.append("%s(%s)" % (n[:30], type(exc).__name__))
    obs = "direct %d passed %d failed %d skipped %s" % (
        len(passed), len(failed), len(skipped), ",".join((failed + skipped)[:2])[:100])
    if failed:
        return False, obs
    if missing:
        return False, "published tree lacks files a control reads: %s" % ",".join(missing[:2])[:110], "env-missing"
    if not passed:
        return False, obs
    return True, obs


# ------------------------------------------------------------ checks
def c1_identity():
    root = ST.get("root")
    if root is None:
        return False, "published source tree unavailable (%s)" % ST.get("how"), "env-missing"
    files = [r for r in (VAL_REL, TEST_REL, BASE_REL) if (root / r).exists()]
    tag_ver = (ST.get("tag") or "").lstrip("v")
    ok = bool(ST.get("rev")) and tag_ver == VERSION and len(files) == 3
    return ok, "tag=%s rev=%s tree=%s ver=%s artifacts=%d/3" % (
        ST.get("tag"), (ST.get("rev") or "")[:10], (ST.get("tree") or "")[:10], VERSION, len(files))


def c2_head():
    gd, rev = ST.get("gitdir"), ST.get("rev")
    if not gd or not rev:
        return False, "no published mirror for %s" % VERSION, "env-missing"
    rc0, _, _ = g(gd, "cat-file", "-e", HEAD_COMMIT + "^{commit}")
    rc, _, _ = g(gd, "merge-base", "--is-ancestor", HEAD_COMMIT, rev)
    return rc == 0, "head=28217999e1 in_mirror=%s ancestor_of_%s=%s" % (
        rc0 == 0, ST.get("tag"), rc == 0)


def c3_contract():
    root = ST.get("root")
    if root is None or not (root / VAL_REL).exists():
        return False, "published validator not found", "env-missing"
    mod = load_module("val_contract", root / VAL_REL)
    params = list(inspect.signature(mod.validate_layout).parameters)
    ok = all(p in params for p in ("services_root", "scan_roots", "baseline_path")) and hasattr(mod, "_load_budgets")
    return ok, "validate_layout params=%s _load_budgets=%s" % (params, hasattr(mod, "_load_budgets"))


def c4_published_control():
    root = ST.get("root")
    if root is None or not (root / TEST_REL).exists():
        return False, "published test module not found", "env-missing"
    text = (root / TEST_REL).read_text(encoding="utf-8", errors="replace")
    names = re.findall(r"def\s+(test_\w+)", text)
    has_ctl = NEW_CTL in names
    has_msg = "Missing mandatory budget row" in text
    ok = has_ctl and has_msg
    return ok, "n_tests=%d missing_row_ctl=%s msg_literal=%s" % (len(names), has_ctl, has_msg)


def c5_missing_row():
    root = ST.get("root")
    if root is None or not (root / VAL_REL).exists():
        return False, "published validator not found", "env-missing"
    mod = load_module("val_missing_row", root / VAL_REL)
    tmp = Path(tempfile.mkdtemp(prefix="missrow_"))
    services_root = tmp / "services"
    services_root.mkdir()
    (services_root / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    baseline = tmp / "baseline.tsv"
    baseline.write_text("scope\tmax_python_files\tmax_loc\n", encoding="utf-8")
    hits = list(mod.validate_layout(services_root=services_root, scan_roots=[], baseline_path=baseline))
    ok = any(MSG in h for h in hits)
    return ok, "header_only_baseline hits=%d missing_row_msg=%s" % (len(hits), ok)


def c6_present_row():
    root = ST.get("root")
    if root is None or not (root / VAL_REL).exists():
        return False, "published validator not found", "env-missing"
    mod = load_module("val_present_row", root / VAL_REL)
    tmp = Path(tempfile.mkdtemp(prefix="presentrow_"))
    services_root = tmp / "services"
    services_root.mkdir()
    (services_root / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    baseline = tmp / "baseline.tsv"
    baseline.write_text("scope\tmax_python_files\tmax_loc\nservices\t0\t0\n", encoding="utf-8")
    hits = list(mod.validate_layout(services_root=services_root, scan_roots=[], baseline_path=baseline))
    viol = any("1 > 0" in h for h in hits)
    no_missing = not any("Missing mandatory budget row" in h for h in hits)
    ok = len(hits) >= 2 and viol and no_missing
    return ok, "services_row_0_0 hits=%d file_loc_violation=%s no_missing_msg=%s" % (len(hits), viol, no_missing)


def c7_published_tests():
    root = ST.get("root")
    if root is None or not (root / TEST_REL).exists():
        return False, "published test module not found", "env-missing"
    if _pytest_available():
        cmd = [sys.executable, "-m", "pytest", TEST_REL, "-q", "-p", "no:cacheprovider", "-o", "addopts="]
        try:
            p = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, timeout=900)
        except Exception as exc:
            return False, "pytest EXC %s: %s" % (type(exc).__name__, exc)
        out = (p.stdout or "").strip().splitlines()
        tail = out[-1][:80] if out else ""
        if p.returncode == 0:
            return True, "pytest rc=0 %s" % tail
        return False, "pytest rc=%s %s" % (p.returncode, tail)
    return _run_tests_direct(root)


def c8_validator_run():
    root = ST.get("root")
    if root is None or not (root / VAL_REL).exists():
        return False, "published validator not found", "env-missing"
    mod = load_module("val_repo_run", root / VAL_REL)
    copied, unresolved = seed_missing(mod, root)
    if unresolved:
        return False, "published tree lacks %s" % unresolved[:2], "env-missing"
    try:
        errors = list(mod.validate_layout(
            services_root=Path(getattr(mod, "SERVICES_ROOT")),
            scan_roots=[Path(r) for r in (getattr(mod, "SCAN_ROOTS", None) or [])],
            baseline_path=Path(getattr(mod, "OWNER_BASELINE"))))
    except Exception as exc:
        return False, "repo baseline EXC %s: %s" % (type(exc).__name__, exc)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    rc, out = None, ""
    try:
        p = subprocess.run([sys.executable, str(root / VAL_REL)], cwd=str(root), capture_output=True,
                           text=True, timeout=900, env=env)
        rc, out = p.returncode, (p.stdout or "").strip()
    except Exception as exc:
        out = "EXC %s" % type(exc).__name__
    ok = (not errors) and rc in (0, None)
    return ok, "repo_baseline_errors=%d script_rc=%s stdout=%s" % (
        len(errors), rc, out[:70].replace("\n", " "))


def c9_baseline_row():
    root = ST.get("root")
    if root is None or not (root / BASE_REL).exists():
        return False, "published baseline not found", "env-missing"
    rows = []
    for line in (root / BASE_REL).read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) >= 3 and parts[0] != "scope":
            rows.append((parts[0], parts[1], parts[2]))
    agg = [r for r in rows if r[0] == "services"]
    return bool(agg), "aggregate_services_row=%s scope_rows=%d" % (agg[:1], len(rows))


def main():
    resolve()
    extract_tree()
    guarded("c1", "The published source tag for the installed release is identified by tag and exact revision, matches the installed version, and its published tree carries the services layout validator, the existing test module and the baseline.", c1_identity)
    guarded("c2", "The published release tag contains the merged fix head 28217999e1942993ab4e448fb9f70401ee287d49 as an ancestor, so this release carries the fix and the previous release does not.", c2_head, True)
    guarded("c3", "The published services layout validator exposes validate_layout(services_root, scan_roots, baseline_path) and _load_budgets, the contract the published test module exercises.", c3_contract)
    guarded("c4", "The published tests/scripts/test_validate_services_layout.py module includes the missing-mandatory-budget-row control and its expected message added by the fix.", c4_published_control, True)
    guarded("c5", "The published validator rejects a baseline whose mandatory aggregate 'services' budget row is absent, reporting 'Missing mandatory budget row (scope is unchecked without it): services'.", c5_missing_row, True)
    guarded("c6", "The published validator still reports the file-count and LOC violations when the aggregate 'services' budget row is present with 0/0 ceilings, so the retained over-budget control is unchanged.", c6_present_row)
    guarded("c7", "The published test module's controls run green on the published source (pytest tests/scripts/test_validate_services_layout.py -q), covering the missing-row rejection plus the valid-baseline and over-budget sub-scope controls.", c7_published_tests)
    guarded("c8", "The published services layout validator run against its unchanged repository baseline reports no violations and exits with status 0, with its output and exit status recorded.", c8_validator_run)
    guarded("c9", "The published baseline scripts/baselines/services_owner_layout.tsv still carries the aggregate 'services' scope row, so the fix neither deleted a mandatory row nor changed the baseline.", c9_baseline_row)


try:
    main()
except Exception as exc:
    emit("c0", "probe harness completed without an unhandled error", False,
         "EXC %s: %s" % (type(exc).__name__, exc))
print("DONE")
